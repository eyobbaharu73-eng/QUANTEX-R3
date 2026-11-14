# End-to-end evidence report (QUANTEX_ULTIMATE_PAPER_CANDIDATE_20261029_RC2)

Three kinds of evidence are kept apart and are **not interchangeable**.

## A. Unit and fixture tests - DONE (pass)
- 21 scripts, 918 assertions, 0 failures (see `VALIDATION_REPORT.md`), including real `_execute` fills through the real simulator and broker, accounting, persistence, restart, kill switch and lifecycle.
- **Fixture end-to-end session** (`tests/fixture_e2e_paper_session.py`): the REAL `SymbolWorker`/`QuantexUltimate` pipeline (real features, model training, regime/consensus/risk gates, simulator, broker, TradeDatabase) on a **SYNTHETIC random-walk feed with the network mocked**. It is code evidence only; it says nothing about markets.

| step | observed |
|---|---|
| startup + initial training | `startup_ok=True`, broker mode `paper`, dry_run `True`, model trained `True`, fitted features `33` |
| the strategy's own decision on the first closed candle | `HOLD` (confidence 0.0, grade C, regime range) - **HOLD was not forced into a trade**; strategy-generated fill: `False` |
| FIXTURE ONLY: injected BUY candidate through the real `execute_candidate` | executed `True`; entry 28840.208458; stop 28778.8; target 28896.7; size 0.011048765 units (notional $318.65); entry fee 0.318649 = notional x 0.001 (`True`) |
| slippage | entry vs last close 0.0494 %; model expectation at jitter 1 = 0.0423 % (jitter is random in 0.7-1.3) with ATR fraction 0.000818 read from the real feature frame |
| restart | a fresh worker restored the open paper position: `True` |

**This injected trade is NOT a strategy-generated trade.** It exists only to exercise fill, fee, slippage, position and persistence code with the RC2 changes.

## B. Real public-market-data operational test - **NOT RUN**
Blocker: the build sandbox cannot resolve any exchange host (`api.kraken.com: 000 Could not resolve host: api.kraken.com; api.binance.com: 000 Could not resolve host: api.binance.com; api.exchange.coinbase.com: 000 Could not resolve host: api.exchange.coinbase.com; www.okx.com: 000 Could not resolve host: www.okx.com; api.bybit.com: 000 Could not resolve host: api.bybit.com`). Therefore: no public candle was received or validated here, closed-candle handling was not observed on real data, and no market session was run.
Exact read-only command to run on Windows (after `setup_windows.bat`):
```
.venv\Scripts\python.exe quantex_connectivity_check.py
```
It must end `CONNECTIVITY RESULT: PASS`. Then the bounded smoke test in `RELEASE_NOTES.md` (BTC/USDT, 5m, dry-run on, no forced trade).

## C. Completed strategy-generated simulated trades - **NONE**
No strategy-generated simulated trade has been observed in any environment for this release. Passing A does not establish B or C.
