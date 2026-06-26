# Syphonix Operator Pack — Orchestration

**Participant:** Lanval Jerome O'Garro Jr · **Event:** Model to Market — The Quantitative Hack

Syphonix gives **AI-native control** (no order API key): you run the strategy by
directing **chat agents** in Syphon Aether — natural-language control, human-in-loop,
continuous feedback, with memory injection and agent handoffs. This pack turns the
*entire* quant-hack strategy (the risk wall, the three-strategy book, the AI regime
governor, the score-aware posture, the rule compliance) into a brief, a data packet,
prompts, an output schema, and a worked example for **each** chat.

> Syphonix's own risk philosophy matches ours exactly: *"Risk isn't a post-trade
> report — it's a pre-trade constraint."* That is the Risk Guardian.

## The five chats map onto our architecture

```
   OUR LAYER (quant-hack)            →   SYPHONIX CHAT            →  ROLE
   ───────────────────────────────────────────────────────────────────────────
   Market data + regime features     →   MARKET ANALYST          →  sense
   AI regime governor (read)         →       (perceive the market, classify regime)
   ───────────────────────────────────────────────────────────────────────────
   Strategy book + portfolio constr. →   STRATEGY ADVISOR        →  reason (alpha)
                                          (propose the target book from 3 strategies)
   ───────────────────────────────────────────────────────────────────────────
   Portfolio vol-target + score model →  RISK ADVISOR            →  reason (sizing)
                                          (size to the Final Score; set budgets)
   ───────────────────────────────────────────────────────────────────────────
   ★ THE RISK WALL ★ (hard caps)     →   RISK GUARDIAN           →  veto (survival)
                                          (approve/deny every order vs hard limits)
   ───────────────────────────────────────────────────────────────────────────
   Exchange client (idempotent)      →   TASK EXECUTOR           →  act
                                          (place ONLY approved orders, reconcile)
```

This is the same one-directional flow as the code, and the **golden rule is
identical**: *the Task Executor never places an order the Risk Guardian has not
approved.* The Guardian is a hard, non-bypassable gate.

## "4 chats" vs the five roles

You named five roles; the platform advertises **4 pre-trained agents**. Both work:

- **If the live UI exposes 5 chats** — use the five packs as-is.
- **If it exposes 4** — merge **Risk Advisor + Risk Guardian** into one **"Risk"**
  chat that runs in two modes: first *advise* (size to the score), then *guard*
  (veto vs the hard caps). The packs are written so this merge is a copy-paste of
  the Guardian's hard-limit section into the Advisor's system prompt. Everything
  else is unchanged.

The other natural 4-way split (if the platform's four are fixed as
Analyst / Strategy / Risk / Executor) collapses Advisor+Guardian the same way.

## The operating loop (every 15–30 min during live trading)

```
1. MARKET ANALYST   → regime verdict (risk_on/neutral/risk_off/stress) + per-class read
2. STRATEGY ADVISOR → target book: which of the 3 strategies fire, desired direction/size
3. RISK ADVISOR     → convert to position sizes vs the Final Score + apply regime budgets
4. RISK GUARDIAN    → APPROVE / TRIM / REJECT each order vs the hard caps  ← survival gate
5. TASK EXECUTOR    → place ONLY approved orders; read back fills; reconcile; report
   └─ feed fills + equity back to step 1 (continuous loop)
```

A 15-minute cadence is deliberate: the official Sharpe is computed on **15-minute**
equity returns, so acting on that grid keeps turnover sane and the Sharpe sample
clean (we clear the 8-observation minimum easily).

## Cadence by phase

| When | Action |
|---|---|
| Pre-launch (15–21 Jun) | Paste each agent's **system brief** + `shared_context.json` into its chat (memory injection). Dry-run the loop on historical data. |
| Each round (22/23/24 Jun) | Run the loop every 15–30 min. Risk Discipline resets each round — re-confirm caps at each round open. |
| Finals (24–26 Jun) | Same loop; leaderboard blinded, so trust the system, monitor, and log. |
| Each close 22:00 | Task Executor flattens per the calendar; snapshot for the round audit. |

## The non-negotiables every agent is told

1. **Survive first.** Forced liquidation = elimination. Never approach the 30% stop-out.
2. **The Guardian is final.** No order without approval. No exceptions, no overrides.
3. **Discipline is the strategy** (Compendium): protect capital, define exits, respect
   leverage, size to volatility, let probability work, never revenge-trade.
4. **Score-aware:** 70% of the score is Return — be return-seeking, but bounded so
   Drawdown/Sharpe/Discipline (45% combined) stay strong and we are never eliminated.

## Files in this pack

```
syphonix/
  00_ORCHESTRATION.md          ← this file
  README.md                    ← quick start
  agents/01_market_analyst.md  ← brief · data · prompts · output schema · example · guardrails
  agents/02_strategy_advisor.md
  agents/03_risk_advisor.md
  agents/04_risk_guardian.md
  agents/05_task_executor.md
  data/shared_context.json     ← the memory injection (canonical numbers)
  data/shared_context.md       ← human-readable version
  code/schemas.py              ← Pydantic output schemas (validate every agent's reply)
  code/briefing.py             ← generates the per-cycle data packet to paste into chats
  code/preflight.py            ← Risk Guardian pre-trade check (reuses the real risk wall)
```
