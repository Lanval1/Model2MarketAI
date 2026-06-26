# Team Workstreams (Section 9)

Split into parallel tracks from day one; each owns a vertical slice and
integrates daily. Map directly onto the repo so ownership is unambiguous.

| Track | Owns | Packages |
|---|---|---|
| **Infrastructure** | Exchange client, risk wall, Northflank deploy, watchdog, alerting, crash recovery, chaos testing | `execution/`, `risk/`, `monitoring/`, deploy config |
| **Strategy / Quant** | Signal research, backtesting, portfolio construction, vol targeting, parameter robustness | `signals/`, `portfolio/`, `backtest/` |
| **AI Layer / Pitch** | Claude regime agent, Pydantic schemas, fallbacks, decision logging, finals deck from the logs | `ai_layer/`, `monitoring/alerts.py` (DecisionLog), `docs/` |

## Daily integration

- One shared `main` branch; each track on short-lived feature branches.
- Integrate at a fixed daily time; the smoke test + `pytest` must stay green.
- The **risk wall API is frozen first** — every track depends on it, so its
  interface (`RiskWall.check`, `flatten_orders`) changes only by agreement.

## Solo / pair fallback

If competing solo or as a pair, sequence the *same* work in the *same* order:

1. Infrastructure (exchange client + risk wall + deploy + alerting)
2. Strategy (signals + portfolio + backtest)
3. AI overlay + decision logging + deck

…and protect the **lock-down hardening day (Jun 20–21)** no matter what slips.

## The two scoreboards, divided by the lock

- **Before Jun 21 lock (~70% effort):** engineering — Infrastructure + Strategy.
- **After the lock (~30% effort):** narrative — AI Layer / Pitch builds the deck
  live from the decision log while the machine trades untouched.
