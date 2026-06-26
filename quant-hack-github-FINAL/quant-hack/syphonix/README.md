# Syphonix Operator Pack — Quick Start

AI-native control for **Model to Market: The Quantitative Hack**. Syphonix gives no
order API key — you run the strategy by directing **chat agents** (Syphon Aether).
This pack turns the entire quant-hack strategy into a brief, data, prompts, an
output schema, and a worked example for each chat.

**Read first:** `00_ORCHESTRATION.md` (how the agents hand off; the golden rule;
the "4 vs 5 chats" mapping).

## The five chats (collapse to four if the UI shows four — see orchestration)

| # | Chat | Our layer | One-line job |
|---|---|---|---|
| 1 | **Market Analyst** | regime sense | read the market → regime verdict + per-class risk budgets |
| 2 | **Strategy Advisor** | alpha | propose the target book from the 3 strategies |
| 3 | **Risk Advisor** | sizing | size to the Final Score (return-seeking, bounded) |
| 4 | **Risk Guardian** | ★ risk wall ★ | APPROVE / TRIM / REJECT every order — the survival gate |
| 5 | **Task Executor** | execution | place only approved orders; reconcile; report |

## Setup (once, pre-launch)

1. Open each chat. Paste its **system prompt** (top of each `agents/0X_*.md`).
2. Paste `data/shared_context.json` into each as memory (the canonical numbers).
3. Confirm each replies "ready".
4. Dry-run the loop on historical data before 21 Jun.

## Each live cycle (every 15–30 min)

```
1. Run:  PYTHONPATH=src:. python syphonix/code/briefing.py   (→ market/signals/sizing packet)
2. Market Analyst   ← paste [MARKET]  → regime verdict JSON
3. Strategy Advisor ← paste regime + [SIGNALS] → target book JSON
4. Risk Advisor     ← paste target book + [SIZING] → sized orders JSON
5. Run:  preflight.py on the sized orders → deterministic APPROVE/TRIM/REJECT
6. Risk Guardian    ← paste sized orders + preflight → ruling JSON  (the veto)
7. Task Executor    ← paste approved ruling → place, reconcile → execution report
   └─ feed fills/equity back into the next cycle
```

Validate any agent's JSON reply before using it:
```bash
PYTHONPATH=src:. python -c "from syphonix.code.schemas import validate; \
validate('risk_guardian', open('reply.json').read())"
```

## The supporting code (reuses the real engine)

| File | What it does |
|---|---|
| `code/cycle_driver.py` | **the compliant accelerator** — pre-fills all 4 chat prompts with live numbers, runs the real risk wall as ground truth, validates every reply, and flags any Risk-chat divergence before you execute |
| `code/briefing.py` | builds the per-cycle data packet from the real strategy engine |
| `code/preflight.py` | runs the **real risk wall** on proposed orders → ground-truth Guardian ruling |
| `code/schemas.py` | Pydantic schemas to validate every agent's structured reply |

In live use, feed real platform prices into `briefing.py`'s `PriceHistory` instead
of the demo mock feed — everything downstream is identical.

## The non-negotiables (told to every agent)

1. **Survive first** — forced liquidation = elimination; never approach 30% stop-out.
2. **The Guardian is final** — no order without approval, no overrides.
3. **Discipline is the strategy** — protect capital, define exits, respect leverage.
4. **Score-aware** — 70% is Return, so be return-seeking, but bounded so
   Drawdown/Sharpe/Discipline (45%) stay strong and we are never eliminated.

## Honest note
This pack encodes the optimal *posture* and exact rule-alignment. It cannot
guarantee a win — the score is relative to unknown competitors in real markets.
What it guarantees is discipline: a return-seeking book that is structurally
incapable of the one outcome that ends the competition.
