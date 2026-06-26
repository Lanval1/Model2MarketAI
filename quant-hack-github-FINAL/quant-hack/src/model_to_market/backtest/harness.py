"""Backtester harness — and the shared trading loop.

The same `step_once` logic runs in the backtest and (wrapped in a scheduler) in
the live week, so what we test is what trades. Per the plan: build the harness
against dummy data now, swap in the live client on day one — nothing else moves.

Flow each step:
    refresh marks -> update history -> (periodically) AI regime assess ->
    portfolio target book -> diff vs current positions -> RISK WALL gate ->
    execute approved orders -> mark equity -> drawdown breaker.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from model_to_market.ai_layer.regime_agent import RegimeAgent
from model_to_market.core import AssetClass, Order, Side, UNIVERSE, asset_class_of
from model_to_market.execution.base import ExchangeClient
from model_to_market.monitoring.alerts import Alerter, DecisionLog
from model_to_market.portfolio.construction import PortfolioConstructor
from model_to_market.risk.risk_wall import RiskWall
from model_to_market.signals.history import PriceHistory


@dataclass
class EngineResult:
    equity_curve: list[float] = field(default_factory=list)
    trades: int = 0
    rejects: int = 0
    halts: int = 0
    traded_notional: float = 0.0   # sum of |qty*price| over all fills (for turnover)
    crypto_gross_frac: list[float] = field(default_factory=list)  # per-step crypto gross / equity

    # --- metrics ---------------------------------------------------------
    def returns(self) -> np.ndarray:
        e = np.asarray(self.equity_curve, dtype=float)
        if e.size < 2:
            return np.empty(0)
        return np.diff(e) / e[:-1]

    def sharpe(self, steps_per_year: int = 365 * 24 * 60) -> float:
        r = self.returns()
        if r.size < 2 or np.std(r) == 0:
            return 0.0
        return float(np.mean(r) / np.std(r) * np.sqrt(steps_per_year))

    def max_drawdown(self) -> float:
        e = np.asarray(self.equity_curve, dtype=float)
        if e.size == 0:
            return 0.0
        peak = np.maximum.accumulate(e)
        return float(np.max((peak - e) / peak))

    def total_return(self) -> float:
        if len(self.equity_curve) < 2:
            return 0.0
        return self.equity_curve[-1] / self.equity_curve[0] - 1.0

    def hit_rate(self) -> float:
        """Fraction of steps with a positive return — a stability gauge."""
        r = self.returns()
        if r.size == 0:
            return 0.0
        return float(np.mean(r > 0))

    def turnover(self, steps_per_year: int = 365 * 24 * 60) -> float:
        """Annualised turnover: how many times the book trades its own equity
        per year. Low turnover is preferred (less cost, more robust); the plan
        ranks candidates on Sharpe AND turnover, not raw P&L."""
        e = np.asarray(self.equity_curve, dtype=float)
        if e.size < 2:
            return 0.0
        mean_eq = float(np.mean(e)) or 1.0
        n = e.size - 1
        per_step = (self.traded_notional / mean_eq) / max(n, 1)
        return per_step * steps_per_year


class TradingEngine:
    def __init__(self, client: ExchangeClient, constructor: PortfolioConstructor,
                 risk_wall: RiskWall, agent: RegimeAgent | None = None,
                 alerter: Alerter | None = None, log: DecisionLog | None = None,
                 symbols: list[str] | None = None, regime_every: int = 60,
                 track_exposure: bool = False):
        self.client = client
        self.constructor = constructor
        self.risk = risk_wall
        self.agent = agent
        self.alerter = alerter or Alerter()
        self.log = log
        self.symbols = symbols or list(UNIVERSE.keys())
        self.regime_every = regime_every
        self.track_exposure = track_exposure
        self.hist = PriceHistory()
        self._step = 0
        self._regime_mult = {ac: 1.0 for ac in AssetClass}

    def step_once(self, result: EngineResult) -> None:
        self._step += 1
        # 1. marks + history (trust the exchange for state)
        marks = self.client.get_marks(self.symbols)
        self.hist.update(marks)
        account = self.client.get_account_state()
        equity = account.equity(marks)
        result.equity_curve.append(equity)
        if self.track_exposure:
            cg = sum(abs(p.qty * marks[s]) for s, p in account.positions.items()
                     if s in marks and asset_class_of(s) == AssetClass.CRYPTO)
            result.crypto_gross_frac.append(cg / equity if equity > 0 else 0.0)

        # 2. drawdown breaker
        tripped = self.risk.update_equity(equity)
        if tripped:
            result.halts += 1
            self.alerter.drawdown_trip(self.risk.state.peak_equity and
                                       1 - equity / self.risk.state.peak_equity)
            for o in self.risk.flatten_orders(account):
                self._execute(o, account, marks, result, force=True)
            return  # no new risk while halted
        if self.risk.is_halted():
            return

        # 3. AI regime assessment (periodic)
        if self.agent and self._step % self.regime_every == 0:
            verdict = self.agent.assess(self.hist, self.symbols)
            self._regime_mult = {
                AssetClass.FX: verdict.fx_mult, AssetClass.GOLD: verdict.gold_mult,
                AssetClass.SILVER: verdict.silver_mult, AssetClass.CRYPTO: verdict.crypto_mult,
            }
            self.risk.apply_regime_multipliers(self._regime_mult)

        # 4. portfolio target -> order diffs
        book = self.constructor.build(self.hist, equity, self._regime_mult)
        for sym, target_notional in book.target_notional.items():
            mark = marks[sym]
            cur_qty = account.positions[sym].qty if sym in account.positions else 0.0
            target_qty = target_notional / mark if mark else 0.0
            delta = target_qty - cur_qty
            if abs(delta * mark) < 0.001 * equity:   # ignore dust rebalances
                continue
            side = Side.BUY if delta > 0 else Side.SELL
            order = Order(symbol=sym, side=side, qty=abs(delta),
                          reason=f"rebalance step={self._step}")
            self._execute(order, account, marks, result)

    def _execute(self, order: Order, account, marks, result: EngineResult,
                 force: bool = False) -> None:
        if not force:
            decision = self.risk.check(order, account, marks)
            if self.log:
                self.log.risk_decision(order.symbol, decision.approved,
                                       decision.reason.value, decision.detail)
            if not decision.approved:
                result.rejects += 1
                return
        fill = self.client.place_order(order)
        result.trades += 1
        if fill.price > 0:
            result.traded_notional += abs(fill.qty * fill.price)
        if self.log:
            self.log.trade(fill)
        # keep local view roughly in sync; the next step re-reads exchange truth
        account = self.client.get_account_state()


class BacktestHarness:
    """Drives the engine against the MockExchangeClient's synthetic feed."""

    def __init__(self, client, constructor, risk_wall, agent=None,
                 symbols=None, regime_every=60, log=None, track_exposure=False):
        self.engine = TradingEngine(client, constructor, risk_wall, agent,
                                    symbols=symbols, regime_every=regime_every, log=log,
                                    track_exposure=track_exposure)
        self.client = client

    def run(self, steps: int = 2000, warmup: int = 260) -> EngineResult:
        result = EngineResult()
        # warmup: build history without trading so strategies have a window
        for _ in range(warmup):
            self.client.step()
            self.engine.hist.update(self.client.get_marks(self.engine.symbols))
        for _ in range(steps):
            self.client.step()
            self.engine.step_once(result)
        # end-of-competition liquidation (Jun 26 close)
        account = self.client.get_account_state()
        marks = self.client.get_marks(self.engine.symbols)
        for o in self.engine.risk.flatten_orders(account):
            self.client.place_order(o)
        final = self.client.get_account_state()
        result.equity_curve.append(final.equity(marks))
        return result
