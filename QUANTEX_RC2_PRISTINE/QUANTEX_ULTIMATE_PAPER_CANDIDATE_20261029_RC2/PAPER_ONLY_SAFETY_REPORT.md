# Paper-only safety report (QUANTEX_ULTIMATE_PAPER_CANDIDATE_20261029_RC2)

## Security boundary (stated accurately)
RC2 prevents unintended order submission, amendment, cancellation or reconciliation **through the production application and its supported interfaces**: the dashboard/API, configuration and
environment variables, objects attached to production classes, direct calls to internal helpers, subclasses, tampered runtime attributes, retry paths and the legacy CLI.
It does **not** and cannot claim protection against code deliberately executed by someone who already controls the Python process (they can import `ccxt` themselves, patch modules, or edit the source). Public read-only market data still uses `ccxt` through `DataFetcher`, which holds no credentials and is never given any.

## Why the F-01 design is stronger than RC1
RC1 kept an order-submission helper in the runtime and relied on `isinstance(gateway, SimulatedOrderGateway)`. RC2 contains no order-submission, cancellation, balance or reconciliation code in any runtime module (verified by an AST scan of every root `.py`, allow-list = empty). Simulated fills are computed in memory by `ExecutionSimulator` + `BrokerAdapter`/`ExecutionEngine._simulate_order`; nothing is labelled dry-run by a boolean alone - there is no other implementation to switch to.

## Execution routes inspected
| route | what happens in RC2 | tested by |
|---|---|---|
| `POST /api/start` (any payload: `dry_run:false`, `testnet:true`, `execution_backend:"exchange"`, `market_data_mode:"testnet"`, credentials, with `QUANTEX_ALLOW_LIVE_TRADING`+token set) | always forced to `dry_run=True`, `testnet=False`, `execution_backend="paper"`, `market_data_mode="public"`; worker config has no credentials | p0 section 8 (8 payloads x checks), `test_execution_safety_boundary.py`, `test_security_fixes.py` |
| `QuantexUltimate._execute` (strategy) | simulator (fail-closed) -> `BrokerAdapter` paper fill inside the halt gate | `test_rc2_*` |
| `BrokerAdapter.place_order` / `_paper_fill` / `_testnet_fill` / `set_mode` | only `paper` fills; testnet/real/unknown refuse; `set_mode` accepts only `paper`; attached executor is not retained | p0 section 5 |
| `ExecutionEngine.place_order` / `place_bracket` / `emergency_kill` / `release_kill` / `get_balance` | simulation only; halt shared; no balance call | p0 sections 1-2 |
| `ExecutionEngine._place_live`, `_init_exchange`, `_reconcile_order` | refuse (`PaperOnlyReleaseError`), touch nothing | p0 section 3 |
| `ExecutionEngine(dry_run=False/0/None/"")`, `dry_run` assignment, class-level monkeypatch, `__dict__` writes | refused / no exchange code left to reach | p0 sections 2, 4 |
| attached hostile exchange/gateway/executor/submitter in any attribute | never read, never called | p0 sections 1, 5, 6 |
| `python quantex_engine.py` legacy CLI | `LegacyLoopUnsupportedError` | `test_legacy_cli_boundary.py` |
| `/api/halt`, `/api/halt/release` | halt/release the shared simulated-fill gate; token-protected when a token is configured | halt test |
| `DataFetcher.fetch` / `_raw_fetch` / `fetch_latest_observation` | public read-only OHLCV; no credentials; observation has no cache fallback | hostile spy, public paper mode, sim tests |
| scanner / workers (`MultiSymbolScanner`, `SymbolWorker`) | no exchange object other than `DataFetcher`; lifecycle tested | lifecycle tests |
| `tests/_reference_order_protocol.py` | test-only; not imported by any runtime module (AST-enforced) | p0 section 6 |

## Hostile-object results (every check asserts the spy's call list is EMPTY, not merely that an exception was raised)
- Recording spy as `ExecutionEngine._ex`, as `BrokerAdapter` executor, and a hostile `ReferenceGateway`-derived submitter attached to every attribute slot: 0 calls through `place_order`, `place_bracket`, `emergency_kill`, `release_kill`, `get_balance`, `_place_live`, `_init_exchange`, `_reconcile_order`, `_paper_fill`, `_testnet_fill`.
- `ccxt` replaced by a constructor recorder: 0 clients constructed by paper construction, refused constructions, `_init_exchange`, or any hostile-payload route.
- AST scan of 13 runtime modules: 0 calls to `create_order`, `create_market_order`, `create_limit_order`, `cancel_order`, `cancel_all_orders`, `edit_order`, `withdraw`, `transfer`, `fetch_balance`, `fetch_order(s)`, `fetch_open_orders`, `fetch_closed_orders`, `fetch_my_trades`, `set_leverage`, `set_margin_mode`.
- Results: `test_paper_only_boundary_p0.py` 97 PASS / 0 FAIL; `test_hostile_exchange_spy.py` 28 / 0; `test_execution_safety_boundary.py` 37 / 0; `test_security_fixes.py` 42 / 0; `test_legacy_cli_boundary.py` 23 / 0.
- Mutation evidence: against the RC1 tree the corresponding checks fail / the same attack reproduces (`docs/evidence/audit_findings_RC1_vs_RC2.txt`).

## Remaining risks (honest)
- `ccxt` remains importable; a process-controller could build an authenticated client (out of scope by definition).
- The halt is per process (a restart starts un-halted); every transition is audited in `logs/execution_halt.jsonl`.
- Windows behaviour is not verified.
