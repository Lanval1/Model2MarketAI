"""Typed, validated configuration.

Phase 0 checklist item: "Accounts and keys provisioned ... ready to receive
credits the moment they land." This module is that receiver. Copy .env.example
to .env and fill values; nothing is hard-coded and no secret lives in the repo.

All risk numbers live here too, so the risk wall and portfolio layer read one
authoritative source of truth.
"""
from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class RiskLimits(BaseSettings):
    """Hard limits enforced by the risk wall.

    Tuned for the OFFICIAL scoring function (70% Return · 15% Drawdown · 10%
    Sharpe · 5% Risk Discipline) under the inviolable constraint that forced
    liquidation = instant elimination. So: take enough return-seeking risk to
    rank on the 70% return weight, but bound leverage and drawdown HARD so a
    stop-out (margin level 30%) is effectively impossible and no Risk-Discipline
    threshold is ever even approached. 'Survive first' (Compendium Part I)."""
    model_config = SettingsConfigDict(env_prefix="RISK_", extra="ignore")

    # Portfolio-level — return-seeking but bounded
    target_annual_vol: float = 0.35          # raised from a Sharpe-only 0.10: 70% of the score is RETURN
    max_gross_exposure_mult: float = 6.0     # operating leverage target (gross/equity)
    hard_max_leverage: float = 12.0          # ABSOLUTE ceiling — far below the 28x discipline line
    daily_drawdown_halt: float = 0.10        # flatten + cool off if breached
    cooldown_minutes: int = 45

    # Margin safety — keep margin LEVEL far above the 30% stop-out (elimination)
    min_margin_level: float = 1.0            # de-risk if equity/used_margin falls below this

    # Risk-Discipline caps (rules: single-instr >90% / net-dir >95% for ≥30min lose points).
    # We cap instantaneously well inside them so the 30-minute clock never even starts.
    max_single_instrument_frac: float = 0.40 # any one instrument <= 40% of gross notional
    max_net_directional_frac: float = 0.85   # |net|/gross <= 85% (rule line is 95%)

    # Per-asset-class risk budget (fraction of total risk). Crypto capped tightly.
    budget_fx: float = 0.45
    budget_gold: float = 0.20
    budget_silver: float = 0.20
    budget_crypto: float = 0.15              # the variance lives here — keep it small

    # Per-position
    max_position_pct_equity: float = 0.50    # |notional| of any one symbol <= 50% equity


class Settings(BaseSettings):
    """Top-level settings + credentials. Missing credentials are allowed in
    Phase 0 so the system runs fully against the mock exchange."""
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # --- venue / mode ---
    mode: str = Field(default="mock", description="'mock' (Phase 0) or 'live' (Syphonix)")
    starting_capital: float = 1_000_000.0    # $1M virtual credits

    # --- participant identity (submission attribution) ---
    participant_name: str = "Lanval Jerome O'Garro Jr"

    # --- provisioned stack credentials (filled when credits land) ---
    syphonix_api_key: str = ""
    syphonix_base_url: str = "https://api.syphonix.example"  # TODO: real base URL at kickoff
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-4-8"
    doubleword_api_key: str = ""             # cheap async/batch inference
    northflank_token: str = ""

    # --- monitoring ---
    alert_webhook_url: str = ""              # Telegram or Discord incoming webhook
    heartbeat_seconds: int = 300

    # --- ai layer cadence ---
    regime_loop_minutes: int = 30

    # --- persistence (state that must survive a crash/restart) ---
    state_dir: str = "data"

    risk: RiskLimits = Field(default_factory=RiskLimits)


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
