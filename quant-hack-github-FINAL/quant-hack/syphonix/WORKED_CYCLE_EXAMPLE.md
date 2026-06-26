# Worked Cycle — one full pass through the 4 chats

Illustrative numbers from the engine (mock feed). In live trading, replace the
market numbers with real Syphonix prices and the fills with the platform's actual
fills. Run the chats in order; copy each chat's JSON answer into the next.

---

## CHAT 1 — Market Analyst  (you paste)
```
CYCLE 14 — 14:00 BST. Market packet:
crypto_vol_ratio: 0.98
gold/silver ratio z-score: -1.51
BTC-ETH spread z-score: +0.10
realised vol by instrument:
  fx: AUDUSD=0.00062 EURCHF=0.00053 EURGBP=0.00065 EURUSD=0.00059 GBPUSD=0.00059 USDCAD=0.00049 USDCHF=0.00061 USDJPY=0.00066
  gold: XAUUSD=0.00151  silver: XAGUSD=0.00216
  crypto: BARUSD=0.01199 BTCUSD=0.01190 ETHUSD=0.01174 SOLUSD=0.01182 XRPUSD=0.01306
News/catalysts now: none
Return the REGIME VERDICT JSON + rationale.
```
**Reply:**
```json
{"regime":"neutral","confidence":0.6,
 "volatility_state":{"fx":"normal","gold":"normal","silver":"normal","crypto":"normal"},
 "budget_multiplier":{"fx":1.0,"gold":1.0,"silver":1.0,"crypto":0.6},
 "catalysts":[],"dollar_correlation_warning":false,
 "rationale":"Crypto vol ~1x calm, no catalysts -> neutral; hold crypto at 0.6."}
```

## CHAT 2 — Strategy Advisor  (paste Chat 1 JSON + signals)
```
CYCLE 14. Regime verdict (from Chat 1): {paste Chat 1 reply}
Signals packet:
  gold_silver_ratio_reversion: XAUUSD +0.50, XAGUSD -0.50
  fx_timeseries_momentum: AUDUSD +0.85, EURCHF -0.76, EURGBP -0.65, EURUSD -0.77, GBPUSD +0.26, USDCAD +0.70, USDCHF +0.40, USDJPY -0.11
  crypto_btc_eth_relval: (no signal / inside no-trade band)
Return the TARGET BOOK JSON. Respect the no-trade bands.
```
**Reply:**
```json
{"targets":{"AUDUSD":0.85,"USDCAD":0.70,"EURCHF":-0.76,"EURUSD":-0.77,"EURGBP":-0.65,"USDCHF":0.40,"GBPUSD":0.26,"USDJPY":-0.11,"XAUUSD":0.50,"XAGUSD":-0.50},
 "active_strategies":["fx_momentum","gold_silver_ratio"],
 "flat_instruments":["BTCUSD","ETHUSD","SOLUSD","XRPUSD","BARUSD"],
 "notes":"Ratio z=-1.51 -> long gold/short silver (market-neutral). 8 FX momentum legs. Crypto flat."}
```

## CHAT 3 — Risk (Advisor+Guardian)  (paste Chat 2 JSON + multipliers + sizing + account)
```
CYCLE 14. Target book (from Chat 2): {paste Chat 2 reply}
Regime budget multipliers (from Chat 1): {"fx":1.0,"gold":1.0,"silver":1.0,"crypto":0.6}
Suggested sizing (briefing.py [SIZING]):
  AUDUSD buy $218,792 · USDCAD buy $216,563 · EURCHF sell $215,614 · EURUSD sell $207,701 · EURGBP sell $162,199 · USDCHF buy $99,509 · GBPUSD buy $67,829 · USDJPY sell $24,772 · XAUUSD buy $24,584 · XAGUSD sell $16,060
Account: equity $1,020,000, peak $1,020,000, leverage 0x, margin level n/a, open positions none.
Preflight (preflight.py): leverage 1.23x, margin level 24.4, largest-instrument 17%, net-directional 0%, no breaches, all approve.
SIZE then GUARD. Return the final RISK JSON.
```
**Reply (abbreviated — all 10 approved with stops):**
```json
{"orders":[
  {"symbol":"AUDUSD","side":"buy","approved_notional_usd":218792,"stop_pct":0.4,"take_profit_pct":0.8,"decision":"approve","reason":"ok"},
  {"symbol":"XAUUSD","side":"buy","approved_notional_usd":24584,"stop_pct":0.8,"take_profit_pct":1.6,"decision":"approve","reason":"ok"},
  {"symbol":"XAGUSD","side":"sell","approved_notional_usd":16060,"stop_pct":1.2,"take_profit_pct":2.4,"decision":"approve","reason":"ok"}],
 "halt_active":false,"projected_leverage_x":1.23,"projected_margin_level":24.4,
 "projected_largest_instrument_frac":0.17,"projected_net_directional_frac":0.0,
 "verdict":"Leverage 1.23x, net-directional 0%, largest 17% — far inside caps; all approved with stops."}
```

## CHAT 4 — Task Executor  (paste Chat 3 approved orders)
```
CYCLE 14. Execute the APPROVED orders only (from Chat 3): {paste Chat 3 reply}
Place each at the approved notional/side with a fresh client order id, attach the
stop/take-profit, read back the fill. Return the EXECUTION REPORT JSON.
```
**Reply:**
```json
{"fills":[{"symbol":"AUDUSD","side":"buy","requested_notional_usd":218792,"filled_notional_usd":218770,"avg_price":0.6612,"slippage_pips":0.2,"status":"filled","client_order_id":"c14-audusd-01"}],
 "resulting_positions":{"AUDUSD":330900,"XAUUSD":10.45,"XAGUSD":-528},
 "rejected_or_partial":[],"book_reconciled":true,
 "summary":"10/10 filled within ~0.5 pip; stops attached; net-directional ~0; reconciled vs exchange."}
```

---

**Mechanics:** run a chat → copy its JSON → paste into the next chat's prompt where
the placeholder is, plus live numbers. The four chats pass a JSON baton down the
chain each cycle (every 15–30 min). This is a **piloted** loop — a human runs each
step; nothing trades on its own.
