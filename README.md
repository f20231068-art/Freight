# Invoice-to-Decision Agent (freight AP)

Takes an uploaded or emailed freight invoice to a decision (Approved, Exception, Rejected, Duplicate) with
the reasoning visible at every step. Rules decide; models only read documents or answer closed
questions.

## Run it

Needs Python 3.11+, [uv](https://docs.astral.sh/uv/) and Node.js. Copy `.env.example` to `.env`
and put your keys in it.

```
python tasks.py setup      # install dependencies, once
python tasks.py demo       # load demo purchase orders and history (wipes the local database)
python tasks.py start      # build the UI and serve everything on http://127.0.0.1:8000
```

`demo` and `start` make real, paid calls: **Sarvam reads every PDF**, and Jev (through OpenRouter)
answers closed questions about invoice lines. Each whole PDF is sent to Sarvam, including any bank
details printed on it; only the last four digits are stored. `start` and `demo` override `EXTERNAL_CALLS` in `.env`; set it in your
shell to change that. Stop the server before running `demo` again.

Upload the files in `demo_invoices/` to see each outcome. [docs/DEMO.md](docs/DEMO.md) is a
walkthrough.

## Invoices by email (optional)

1. In Google Cloud Console, enable the **Gmail API**, create an OAuth client and download its
   JSON. A **Desktop app** client needs nothing more. A **Web application** client also needs
   `http://localhost:8765/` under **Authorised redirect URIs**.
2. Either publish the app (below), or add the inbox address under **Test users**.
3. Put the inbox address in `.env` as `GMAIL_MAILBOX` (optional; it stops a wrong sign-in).
4. Run `python tasks.py gmail "<path to the downloaded JSON>"` and sign in as the inbox.

While `start` is running, the app reads the inbox when it starts and then **every hour**. Change the
interval (5 minutes to 24 hours) on the **Settings** screen, or press **Check now** to read it at once. Mail from any sender is accepted. Each invoice attached to it
is imported and processed; other attachments are left out and named on the Inbox.

- Access is **read-only**: the app cannot send, label or delete mail.
- Only mail that arrives after you connect is imported. `demo` resets that point to now.
- Left out: quotes, statements, credit notes, reminders, bills of lading, delivery and rate
  documents, and anything that is not a PDF, including an invoice sent as Word or Excel. Sarvam
  says what each PDF is, so every PDF attached to a mail is sent to it. A PDF it cannot read is
  imported, so that the failure shows.
- Images, invoices written in the email body and mail in Spam are not picked up.
- **The sender is not verified.** An emailed invoice that passes every check is approved like an
  uploaded one. Use a dedicated inbox.
- The JSON is copied to, and the sign-in token kept in, `~/.freight-ap/`.
- While the consent screen is in *Testing*, Google expires the sign-in after 7 days. Publishing
  the app (Google Auth Platform, Audience, **Publish app**) removes the test-user list; sign-in
  then shows an "unverified app" warning you can continue past.

## What it does

| Screen | What it does |
| --- | --- |
| Inbox, Data review, Exceptions | The work queues. Process, confirm uncertain values, approve, reject |
| Invoice | The original page, the decision and what the PO covers; **Open logs** shows all 14 stages |
| Duplicates | Both originals side by side, why they were flagged, and which to keep |
| Approved | Ready to pay or paid, mark as paid (AP lead only, with the payment password), CSV export |
| Rejected | Rejected, duplicate and superseded invoices, the reason, and a note for the vendor |
| Purchase orders | Approved, cleared, approved but not cleared, reserved, left and expiry; rules; create, edit, download PDF |

Everything is saved in SQLite (`var/app.db`), with original files in `var/storage/`. The money
ledger and the audit log are append-only.

## Limits

- **No sign-in.** The name at the top right is a switcher, so anyone who can reach the server can
  act as anyone. It listens on this computer only. Do not expose it.
- PDF only, by upload or from one Gmail inbox. No draft replies or labels in Gmail.
- Accuracy has not been measured on real invoices. The demo files are generated and fictional.
- Overview, and Rules and audit screens are not built. There is no vendor screen: a vendor is added
  when you save a purchase order for them.

## Tests

```
python tasks.py test       # all tests; no network
python tasks.py lint
uv run python -m evals.runners.po_matching   # 504 PO rule cases, also part of the tests
```

The PO eval tests the rules on structured data, not on reading PDFs. Rules are written out in
[docs/PO_MATCHING.md](docs/PO_MATCHING.md); choices and conflicts are in
[docs/DECISIONS.md](docs/DECISIONS.md). The design system is in [web/DESIGN.md](web/DESIGN.md).

## Environment

Nothing is required for tests: external calls default to
`replay`, which never touches the network. `uv run python scripts/check_sarvam.py` sends the 16
sample PDFs to Sarvam for real and compares each value with what was printed.

| Variable | Needed for |
| --- | --- |
| `EXTERNAL_CALLS` | `replay` (default), `live`, `record` |
| `EXTERNAL_CACHE_BYPASS` | Call the service even when a response is cached |
| `SARVAM_API_KEY` | Reading every invoice; without it nothing can be read |
| `OPENROUTER_API_KEY`, `JEV_MODEL`, `OPENROUTER_MODEL` | Jev decisions and other LLM tasks |
| `GMAIL_CLIENT_SECRET_PATH`, `GMAIL_MAILBOX` | Email intake; both optional |
| `GMAIL_DIR` | Where the sign-in files are kept; default `~/.freight-ap` |
| `BANK_FINGERPRINT_KEY` | Comparing bank details without storing them |
| `DATABASE_URL`, `STORAGE_DIR`, `CALL_CACHE_DIR` | Optional path overrides |

## Layout

| Path | Contents |
| --- | --- |
| `app/pipeline/` | Stages S0 to S13, the worker, duplicate groups and every human action |
| `app/rules/` | PO matching and allotment, line checks, tolerance, vendor matching, duplicates |
| `app/gmail/` | Read-only email intake |
| `app/extraction/` | Sarvam Document AI reads every PDF |
| `app/llm/jev.py` | Jev client, checked against a live response in `docs/api-probes/` |
| `app/external/` | Cache by request hash, retries, bank-detail redaction |
| `app/ledger.py`, `app/po_pdf.py` | PO money movements; the PO as a PDF |
| `app/api/` | HTTP API and the screens' data |
| `app/demo/` | Demo data and invoice generator |
| `app/models.py`, `app/db.py`, `migrations/` | Tables; writes take the lock before the first read |
| `web/` | React front end |
