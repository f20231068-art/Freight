# Invoice-to-Decision Agent (freight AP)

Takes freight invoices from email or upload to a decision (Approved, Exception, Rejected,
Duplicate) with the reasoning visible at every step.

**Status:** database, record/replay layer, PO matching with PO checks, vendor matching, duplicate
scoring and resolution rules, and a front end that runs on sample data. There is no PDF extraction,
pipeline or API behind it yet. See [docs/PLAN.md](docs/PLAN.md) and
[docs/DECISIONS.md](docs/DECISIONS.md).

## The front end

```
python tasks.py web        # http://localhost:5173
```

| Screen | What it does |
| --- | --- |
| Inbox, Data review, Exceptions | The work queues; a PO number opens the PO in a new tab |
| Invoice | Route through the stages, the page, the decision and what the PO covers |
| Duplicates | Both invoices side by side, why they were flagged, and which to keep |
| Approved | Everything ready to pay or paid, with CSV export |
| Purchase orders | Balances, and each PO's terms compared with the invoice you came from |

Every company and invoice on screen is fictional, nothing is saved, and uploaded files stay in the
browser. A new tab starts again from the sample data, and PO balances do not change when you
approve something. PO pages and invoice pages are drawn from records, not scanned files. PO
matching, PO scores, duplicate scores and duplicate choices come from the real rules; the other
pipeline stages are illustrative. Regenerate it with `uv run python -m scripts.make_ui_sample`.
The design system is in [web/DESIGN.md](web/DESIGN.md).

## PO checks

The rules are written out in [docs/PO_MATCHING.md](docs/PO_MATCHING.md). Their eval set (504 cases)
is in [evals/po_matching/](evals/po_matching/README.md):

```
uv run python -m evals.runners.po_matching   # also part of `python tasks.py test`
uv run python -m scripts.probe_jev           # one real Jev call; needs OPENROUTER_API_KEY
```

The eval tests the rules on structured invoice data, not on reading PDFs.

## Duplicate checks

`app/rules/duplicates.py` scores a pair of invoices and applies the hard rules (DUP-01 to DUP-04).
`app/rules/duplicate_resolution.py` decides which choices a person is offered, which one is
suggested and when a second approver is needed. Nothing is resolved automatically. Tests are in
`tests/rules/test_duplicates.py`.

## Setup

Needs Python 3.11+, [uv](https://docs.astral.sh/uv/) and Node.js.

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
| `app/rules/` | PO matching and allotment, line checks, tolerance rules, vendor matching, duplicates |
| `web/` | React front end on sample data |
| `app/llm/jev.py` | Jev client, checked against a live response in `docs/api-probes/` |
| `app/db.py` | Engine; `write_session` takes the write lock before the first read |
| `app/types.py` | Money as integer cents, UTC-only datetimes |
| `app/external/` | Cache by request hash, retries, bank-detail redaction |
| `migrations/` | Alembic; ledger and audit log are append-only by trigger |
