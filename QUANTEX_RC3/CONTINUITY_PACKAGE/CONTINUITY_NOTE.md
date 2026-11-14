# CONTINUITY_NOTE.md
### For picking this project back up, in any tool, any time. Not a special-format "prompt" for a particular AI — just the honest state of things.

## What this package is
QUANTEX's Stage F1 (multi-symbol paper-trading scanner) plus a runtime
stabilization pass (RS-1) that fixed a confirmed bug causing most
watchlist symbols to go offline permanently. Read `CURRENT_STATE.md` in
this same folder for the precise, currently-accurate state — it
supersedes anything else in this package that it disagrees with, since
it was written last and re-verified against the actual files.

## What to do with a new AI session
Upload this whole `CONTINUITY_PACKAGE/` folder plus the actual source
files (`quantex_engine.py`, `multi_symbol.py`, `app.py`,
`static/script.js`, `static/style.css`). Ask it to read `CURRENT_STATE.md`
first, and — this matters — ask it to verify claims against the actual
uploaded code before acting on them, the same way this session did
before trusting anything in an earlier round of documents that turned
out to describe a different, unrelated codebase. That mismatch cost
real time to untangle; the instruction to re-verify rather than trust
prior documentation is the single most useful thing to carry forward.

## The one thing still missing
`templates/index.html`. If you have it, add it before asking for further
dashboard-rendering work — nothing in this package can help with that
file's own bugs without actually having it.
