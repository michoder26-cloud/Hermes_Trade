# Backtest Comparison: Mock AI vs DeepSeek R1
**Date:** 2026-07-05  
**System:** Claw Trade (`/home/tktf/Claw_Trade`)  
**Symbol:** XAU/USD (GC=F) · **Interval:** 1h · **Initial balance:** $10,000

---

## ⚠️ Critical blocker: DeepSeek R1 (LLM) run could NOT be executed

The OpenRouter API key in `/home/tktf/Claw_Trade/.env` is a **placeholder**
(`OPENROUTER_API_KEY=***`, 3 chars). No real `sk-or-v1-…` key exists anywhere
on the system (checked `.env`, shell env, bash profiles, and a repo-wide
search — only test fixtures found). All LLM calls return
`401 - Missing Authentication header`.

**To complete the LLM half of this comparison**, a real OpenRouter API key
must be added to `.env`:
```
OPENROUTER_API_KEY=sk-or-v1-<your real key>
```
Then run:
```
cd /home/tktf/Claw_Trade && source venv/bin/activate
python3 scratch/compare_mock_vs_llm.py
```

### Root-cause bug found while setting this up
Even with a valid key, `MasterOrchestrator(mode="BACKTEST")` silently fails
to use mock AI: line 28 sets `USE_MOCK_AI=true`, but the constructor later
lazy-imports `mt5_connector`, which calls `load_dotenv(override=True)` at
module level and **re-reads `.env`, resetting `USE_MOCK_AI` back to `false`**.
Result: backtests that are supposed to be free/fast actually hit the paid
LLM endpoint (and fail with 401 when no key). The comparison script works
around this by neutering `load_dotenv` after the first call and re-asserting
the env var after construction.

---

## ✅ Mock AI results (free, deterministic, 0 API calls)

| Scenario | Period | Sample | Candles | Trades | Win% | Net P&L | Return% | Final Bal | PF | MaxDD% | Sharpe |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **Mock AI (1 month)** | Jun 01–30, 2026 | n=24 | 466 | 4 | 25.0% | **−$3,300.22** | −33.00% | $6,699.78 | 0.26 | −33.00% | −9.03 |
| **Mock AI (1 week, dense)** | Jun 01–07, 2026 | n=8 | 109 | 4 | 75.0% | **+$5,334.38** | +53.34% | $15,334.38 | 4.13 | −17.02% | 8.93 |
| **Mock AI (1 week, n=24)** | Jun 01–07, 2026 | n=24 | 109 | 0 | — | $0.00 | 0.00% | $10,000.00 | — | 0.00% | 0.00 |

All three confirmed **0 API calls** (true mock mode), each completing in <1s.

### Notes on the mock results
- **1-month (n=24):** Only 4 trades in the month (2 buy / 2 sell), 1 win / 3
  losses → heavily negative. Mock logic is conservative and sample_every_n=24
  (≈1 analysis/day on 1h data) yields few entries.
- **1-week dense (n=8):** More frequent sampling (≈every 4h) → 4 trades, 3
  winners → strong positive week. Illustrates how sensitive outcomes are to
  sampling density and the small sample size.
- **1-week n=24:** 0 trades — too few analysis rounds in a single week with
  daily sampling. **This is why the LLM week test must use denser sampling
  (n=8) to be a fair comparison.**

### ⚠️ Sample-size caveat
4 trades is **statistically meaningless** for win-rate/profit comparison.
These numbers show the pipeline runs end-to-end, *not* that mock strategy is
good or bad. A meaningful comparison needs dozens of trades.

---

## ❌ DeepSeek R1 (1 week) — NOT RUN (no API key)

| Field | Value |
|---|---|
| Status | **Blocked — 401 auth error** |
| Period planned | Jun 01–07, 2026 (n=8 sampling) |
| Est. analyses | ~14 |
| Est. API calls | ~14 × 5 agents = ~70 |
| Est. cost | ~$0.50–1.00 (DeepSeek R1 is cheap) |
| Est. time | ~5–15 min |
| Real cost incurred | **$0.00** (all calls failed at auth) |

---

## Cost projection for the originally-requested 1-month LLM run
For reference (per the task's own estimate), a full 1-month DeepSeek R1
backtest at n=24 would be ~19 analyses × 5 agents ≈ 95 calls (cheap), but the
task's "2,112 rounds" figure assumed much denser sampling. At n=8 over a full
month (~466 candles) it'd be ~58 analyses × 5 ≈ 290 calls — still only a few
dollars with DeepSeek R1, but ~1–2 hours of wall-clock time.

---

## Files produced / modified
- `scratch/compare_mock_vs_llm.py` — full 3-scenario comparison script
  (ready to run once an API key is added). Includes API-call counter, env
  protection against the `load_dotenv` clobber bug, and per-scenario trade
  history dumps.
- `scratch/compare_mock_results.json` — the 3 mock scenarios' results above.

## Recommendation
1. Add a real OpenRouter key to `.env`, then run the script to get the LLM
   half. Expected incremental cost is well under $1 for the 1-week run.
2. Fix the `load_dotenv(override=True)` in `mt5_connector.py` (move it out of
   module scope, or guard it) — it currently defeats the BACKTEST-mode mock
   flag and silently routes backtests to the paid LLM.
3. Use denser sampling (n=8) and/or a longer window for any real comparison,
   since 4 trades is too few to draw conclusions.
