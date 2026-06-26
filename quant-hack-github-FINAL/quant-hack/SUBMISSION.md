# Technology Submission — Model to Market: The Quantitative Hack

**Participant:** Lanval Jerome O'Garro Jr

Per the competition rules (Section 9), this submission provides the four required
items: the repository, an overview of partner technologies, our data usage, and a
demonstration of how the project works.

---

## 1. Repository

This repository contains the full project: the deterministic trading core, the
risk wall, the AI regime layer, the strategy research, the score optimisation, the
chaos-hardening, and the Syphonix AI-native operator packs.

```
src/model_to_market/   the engine: signals · risk · portfolio · ai_layer · execution · live · research · backtest
config/                typed, rule-aligned, score-tuned settings
scripts/               smoke test · backtest · research · score optimiser · chaos test · submission gate
syphonix/              AI-native operator packs (the 4 chats) + paste-ready prompts + worked cycle
deploy/                Dockerfile + Northflank spec (autonomous-bot path)
docs/                  phase docs · rules compliance · score strategy · research notes
tests/                 37 tests (risk wall · execution · AI · live infra · research · score)
```

## 2. Partner technologies used

| Technology | Role in the project | Where |
|---|---|---|
| **Syphonix** | The competition venue. Control is **AI-native** (chat agents, no order API key for this event). We drive the four chats — Market Analyst, Strategy Advisor, Risk (Advisor+Guardian), Task Executor — to run the strategy. | `syphonix/` |
| **Anthropic (Claude)** | The reasoning layer. Claude powers the regime/risk governor: it classifies the market regime and modulates per-asset-class risk budgets via a Pydantic-validated, fail-safe schema. It never fires an order — it governs risk. | `src/.../ai_layer/`, `syphonix/agents/01_market_analyst.md` |
| **Pydantic** | Type-safe, validated agent outputs. Every AI/chat output is forced into a strict schema with bounds and a conservative fallback — critical for safely putting an LLM in a trading loop. | `src/.../ai_layer/schemas.py`, `syphonix/code/schemas.py` |
| **Northflank** | Hosts the autonomous-bot path (container + persistent volume + health checks + self-healing). Used for the API-mode design; on Syphonix's chat-control model the same engine instead computes the data that drives the chats. | `Dockerfile`, `deploy/` |
| **Python / NumPy / pandas** | The deterministic quant core: signals, inverse-vol weighting, portfolio vol-targeting, the risk wall, and the research/score harnesses. | `src/`, `scripts/` |

## 3. Data usage

- **Competition historical data** (organiser-provided): used for backtesting,
  parameter selection, and dry-running the loop before launch.
- **Synthetic scenario data** (`src/.../research/scenarios.py`): structured market
  paths (mean-reverting metals, trending FX, cointegrated crypto, volatility-shock
  stress, and a pure-noise control) used to validate that each strategy harvests
  the structure it targets and earns ≈0 on noise — the honesty check against
  spurious edge. The absolute Sharpe on synthetic data is not meaningful; the
  ranking, correlation, and robustness are the transferable findings.
- **Live platform prices** (during the event): read in-chat / fed to the briefing
  generator each cycle to produce real signals and sizing.
- No external/third-party market-data feeds and no personal data are used.

## 4. Demonstration — how it works

The system is one coherent design across code and chats:

```
Market data → Regime (Claude, validated) → Strategy book (3 strategies)
            → Risk sizing (score-aware) → ★ Risk wall (hard veto) ★ → Execution
```

**Run it (all green today, on the simulator):**

```bash
pip install -r requirements.txt
PYTHONPATH=src:. python scripts/day_one_smoke_test.py     # auth · price · place+cancel · read-back
PYTHONPATH=src:. python scripts/run_backtest.py 3000      # full stack → Sharpe / drawdown
PYTHONPATH=src:. python scripts/research.py 6 900         # strategy research: rank · correlation · robustness
PYTHONPATH=src:. python scripts/optimize_score.py 4 600   # tune posture to the official Final Score
PYTHONPATH=src:. python scripts/chaos_test.py             # 7/7 failure-injection checks
PYTHONPATH=src:. python scripts/submission_check.py       # rules + tests + chaos gate → lock manifest
python -m pytest -q                                        # 37 tests
```

**The Syphonix run (AI-native control):** see `syphonix/README.md` and
`syphonix/PASTE_READY_4_CHATS.md` — the setup + per-cycle prompts for the four
chats, and `syphonix/WORKED_CYCLE_EXAMPLE.md` for one full cycle end to end.

**The thesis:** the official score is 70% Return, 15% Drawdown, 10% Sharpe, 5% Risk
Discipline. We take calibrated, diversified, return-seeking risk — bounded so hard
that forced liquidation (elimination) is impossible and Risk Discipline stays at
100 — and let over-leveraged competitors thin the field around us. Survive first;
score second. (`docs/SCORE_STRATEGY.md`.)

## Honesty notes (for the judges)

- The deterministic core, risk wall, research, score model, and chaos suite are
  **real and tested** (37 passing).
- The **Syphonix integration is designed from the platform's described model**, not
  yet verified against the live UI; the engine that feeds the chats is real.
- **No win is guaranteed** — the score is relative to unknown competitors in real
  markets. What is engineered is the optimal posture, exact rule-alignment, and a
  system structurally incapable of the one outcome that ends the competition.

## Intellectual property

All project code and materials are owned by the participant (Section 9). Access is
provided to the organiser solely to ensure judging fairness and integrity.
