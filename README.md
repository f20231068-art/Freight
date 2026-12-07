# Invoice-to-Decision Agent (freight AP)

Takes freight invoices from email or upload to a decision (Approved, Exception, Rejected,
Duplicate) with the reasoning visible at every step.

**Status:** database, record/replay layer, and PO matching with PO checks. There is no PDF
extraction, pipeline or UI yet. See [docs/PLAN.md](docs/PLAN.md) and
[docs/DECISIONS.md](docs/DECISIONS.md).

## PO checks

The rules are written out in [docs/PO_MATCHING.md](docs/PO_MATCHING.md). Their eval set (439 cases)
is in [evals/po_matching/](evals/po_matching/README.md):

```
uv run python -m evals.runners.po_matching   # also part of `python tasks.py test`
uv run python -m scripts.probe_jev           # one real Jev call; needs OPENROUTER_API_KEY
```

The eval tests the rules on structured invoice data, not on reading PDFs.

## Setup

Needs Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```
python tasks.py setup      # install dependencies
python tasks.py migrate    # create var/app.db
python tasks.py test       # run tests
python tasks.py lint
python tasks.py api        # http://127.0.0.1:8000/api/health
```

`make <task>` does the same where make is installed.

## Environment

Copy `.env.example` to `.env`. Nothing is required for tests: external calls default to
`replay`, which never touches the network.

| Variable | Needed for |
| --- | --- |
| `EXTERNAL_CALLS` | `replay` (default), `live`, `record` |
| `EXTERNAL_CACHE_BYPASS` | Call the service even when a response is cached |
| `SARVAM_API_KEY` | Tier 2 extraction (M3) |
| `OPENROUTER_API_KEY`, `JEV_MODEL`, `OPENROUTER_MODEL` | Jev decisions and other LLM tasks |
| `GMAIL_CLIENT_SECRET_PATH`, `GMAIL_MAILBOX` | Email intake (v2) |
| `BANK_FINGERPRINT_KEY` | Comparing bank details without storing them |
| `DATABASE_URL`, `STORAGE_DIR`, `CALL_CACHE_DIR` | Optional path overrides |

## What exists

| Path | Contents |
| --- | --- |
| `app/models.py` | The 16 documented tables plus `jobs`, `users` and `po_lines` |
| `app/rules/` | PO matching M1-M4, line checks, tolerance rules |
| `app/llm/jev.py` | Jev client (not yet verified against a live response) |
| `app/db.py` | Engine; `write_session` takes the write lock before the first read |
| `app/types.py` | Money as integer cents, UTC-only datetimes |
| `app/external/` | Cache by request hash, retries, bank-detail redaction |
| `migrations/` | Alembic; ledger and audit log are append-only by trigger |
