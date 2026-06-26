# CYCLE DRIVER — one-page live guide

The compliant accelerator. It **prepares and checks**; *you* execute in the chats.
It never places an order and never touches the platform — that is what keeps it
inside the rules (no API automation, no chat scripting).

---

## Once, before the round

```bash
cd quant-hack
pip install -r requirements.txt
PYTHONPATH=src:. python syphonix/code/cycle_driver.py --demo   # rehearse the flow
```
Open the 4 Syphonix chats and paste each SETUP block from `PASTE_READY_4_CHATS.md`.
Confirm each replies "ready".

## Build `prices.json` from the Syphonix feed

The driver needs recent bars per instrument. Make a JSON file mapping each of the
15 symbols to a list of recent close prices (oldest → newest):

```json
{
  "AUDUSD": [0.6601, 0.6603, ...], "EURCHF": [...], "EURGBP": [...], "EURUSD": [...],
  "GBPUSD": [...], "USDCAD": [...], "USDCHF": [...], "USDJPY": [...],
  "XAUUSD": [...], "XAGUSD": [...],
  "BARUSD": [...], "BTCUSD": [...], "ETHUSD": [...], "SOLUSD": [...], "XRPUSD": [...]
}
```

- **How many bars?** ≥ **240** per symbol for full signal coverage (gold/silver
  ratio needs 240; crypto 180; FX 121). Fewer works — those strategies just stay
  flat until they have enough history.
- **Where from?** However Syphonix lets you read recent candles — export/download
  closes, copy from the chart, or have the **Market Analyst chat read its own live
  feed** and skip the file (then you supply that chat's reply, and only the
  `[SIZING]`/preflight numbers come from the engine on whatever history you have).
- Same bar interval for all symbols (15-min bars line up with the official Sharpe).
- Keep appending new bars to the lists as the round goes on, or regenerate the file
  each cycle.

## Each cycle (every 15–30 min) — the keystrokes

```bash
PYTHONPATH=src:. python syphonix/code/cycle_driver.py \
    --prices prices.json --equity <YOUR_EQUITY> --peak <PEAK_EQUITY> --cycle <N>
```

Then, in order:

1. The driver prints **CHAT 1 prompt** (pre-filled). **Copy it → paste into the
   Market Analyst chat.**
2. Copy the chat's JSON reply → paste back into the terminal → type a line `END`.
   - `✓ valid` → it auto-builds the next prompt. `✗ invalid` → fix/re-paste.
3. It prints **CHAT 2 prompt** (Chat 1's reply already embedded). Paste into the
   Strategy Advisor chat → paste its reply back → `END`.
4. It prints **CHAT 3 prompt** (target book + multipliers + **engine sizing** +
   **preflight ground truth** embedded). Paste into the Risk chat → reply → `END`.
5. **Read the cross-check:**
   - `✓ Risk chat matches the deterministic risk wall — safe to execute.` → go.
   - `⚠ RISK CHAT DIVERGES …` → it lists each mismatch. **Execute the CODE's
     preflight sizes for the flagged legs, not the chat's.** The risk wall wins.
6. It prints **CHAT 4 prompt** (only the approved orders). Paste into the Task
   Executor chat. **This is the one place an order is actually placed — by you.**
   Paste the execution report back → `END`.
7. Cycle logged to `data/cycle_log.jsonl`. Repeat next interval.

## Reading the divergence flags

| Flag | Meaning | Action |
|---|---|---|
| `X: chat $A vs code $B` | Risk chat sized a leg differently | use **$B** (code) |
| `X: chat approved but code REJECTS` | chat allowed a trade a cap forbids | **drop it** |
| `missing stops on: X` | approved leg without a stop | **don't place** until a stop is set |
| `chat leverage > hard cap` | book over the 12x ceiling | **trim** to the code's sizes |

The rule: when the chat and the code disagree, the **code's risk wall is final** —
exactly the golden rule, enforced automatically.

## Round close (22:00) & halts

- At the 22:00 cutoff or any drawdown halt, tell the **Task Executor**: *"Flatten
  all positions and confirm a flat book."* Risk Discipline resets next round.
- If the driver ever shows a halt or you're unsure: **do nothing and flatten.** A
  missed cycle costs nothing; an eliminated account costs everything.

## Troubleshooting

- `✗ reply INVALID` → the chat added prose or broke the JSON. Re-prompt: *"reply
  with ONLY the JSON schema, no extra text."*
- All targets flat / few orders → normal in quiet markets (no-trade bands). Don't
  force trades.
- Prices file error → check all 15 symbols are present and lists are equal-ish
  length and numeric.

> Compliance line, restated: this tool computes and validates. Every order is
> placed by **you** in the Syphonix chat. No automation touches the platform.
