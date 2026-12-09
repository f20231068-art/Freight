# Invoice-to-Decision Agent (freight AP)

Takes an uploaded or emailed freight invoice to a decision (Approved, Exception, Rejected, Duplicate) with
the reasoning visible at every step. Rules in code decide. Models read the page and answer closed
questions; they can hold an invoice or stop a rejection, never approve one that a check failed.

## Run it

Needs Python 3.11+, [uv](https://docs.astral.sh/uv/) and Node.js. Copy `.env.example` to `.env`
and put your keys in it.

```
python tasks.py setup      # install dependencies, once
python tasks.py demo       # load demo purchase orders and history (wipes the local database)
python tasks.py start      # build the UI and serve everything on http://127.0.0.1:8000
```

`demo` and `start` make real, paid calls. `start` and `demo` override `EXTERNAL_CALLS` in `.env`;
set it in your shell to change that. Stop the server before running `demo` again.

| Service | What it does | What it receives |
| --- | --- | --- |
| Sarvam | Reads every PDF. Splits a file with several pages into its invoices, and gets the page text when Jev or the signature check needs it | The whole PDF, including any bank details; only the last four digits are stored |
| Jev, via OpenRouter | Matches differently worded lines; checks before a rejection; takes a second look before approval | Line descriptions, page text and PO lines, bank numbers masked; no-retention providers requested |
| Gemini Decision 1, via OpenRouter | Looks for a signature or stamp; reads the tax rules and chooses the tax case | A picture of each page, bank details blacked out, the tax rules and the values read; no training, but **zero retention is not available** |

**Every invoice needs a sign-off on some page, or it is rejected:** a signature, a stamp, or a
typed name or named authority at a signatory line. Many genuine invoices carry none: set
`REQUIRE_SIGNATURE=false` to turn the check off.

**Tax is checked against the [tax rules](docs/TAX_RULES.md).** Gemini says which of five cases
applies; tax that is not expected, missing, or said to be inside the prices holds the invoice, and so
does tax above 12% (15% on fuel). The AP lead can change the rules on the **Tax rules** screen and
check held invoices again. Set `CHECK_TAX=false` to turn it off.

Upload the files in `demo_invoices/` to see each outcome. [docs/DEMO.md](docs/DEMO.md) is a
walkthrough; [docs/WORKFLOW.md](docs/WORKFLOW.md) describes every step and rule in order.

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

## Hosting it (Render, free)

`render.yaml` and the `Dockerfile` run the whole product as one free Render web service. On
render.com choose **New → Blueprint**, pick this repository and fill in the values it asks for:

| Variable | What to put |
| --- | --- |
| `SITE_PASSWORD` | A password for the whole site; the browser asks for it (any user name) |
| `PAYMENT_PASSWORD` | The password asked for before marking an invoice paid |
| `SARVAM_API_KEY`, `OPENROUTER_API_KEY` | Your keys, typed into Render only |
| `DATABASE_URL` | A Postgres connection string, to keep data (below); treat it as a password |

`BANK_FINGERPRINT_KEY` is generated by Render.

- **To keep data,** create a free [Neon](https://neon.tech) Postgres project **in Singapore**,
  the region of the service (a screen refresh makes hundreds of queries, so a far region is very
  slow), and set `DATABASE_URL` to its connection string. Invoices, original PDFs, decisions and
  the audit log then survive restarts and redeploys. Do not change `BANK_FINGERPRINT_KEY` after.
- **Without `DATABASE_URL` nothing is kept:** the database is inside the container, which a free
  service replaces after 15 minutes idle (waking takes about a minute).
- The demo data is loaded only into an empty database, by the built-in sample reader, at no cost.
- Uploads are read for real, with your keys.

**Email intake (optional).** Connect the inbox on your computer first (below). Then on Render open
**Environment → Secret Files** and add `gmail_token.json` and `gmail.json` from `~/.freight-ap/`,
with those exact names. Never commit them or paste them anywhere else.

- It works with or without `SITE_PASSWORD`. Without one, anyone with the link can read the
  invoices from your inbox.
- At each start it looks back 7 days with `DATABASE_URL` (what is already imported is skipped),
  or 24 hours without it.
- The inbox is read only while the service is awake. Press **Check now** after opening the site.
- Without `SITE_PASSWORD` anyone with the link can act as the AP lead and spend your API credit.

## What it does

| Screen | What it does |
| --- | --- |
| Inbox, Data review, Exceptions | The work queues. Process, confirm uncertain values, approve, reject |
| Invoice | The original page, the decision and what the PO covers; **Open logs** shows all 14 stages |
| Duplicates | Both originals side by side, why they were flagged, and which to keep |
| Approved | Ready to pay or paid, mark as paid (AP lead only, with the payment password), CSV export |
| Rejected | Rejected, duplicate and superseded invoices, the reason, and a note for the vendor |
| Purchase orders | Approved, cleared, approved but not cleared, reserved, left and expiry; rules; create, edit, download PDF |
| Vendors | Approved vendors, their other names, MC, USDOT, tax ID, domain and bank (last 4 only); the AP lead adds or changes them and can recheck bills held for an unknown vendor |
| Recycle bin | Deleted invoices (any invoice page has a Delete button that asks for confirmation and a reason). They leave every list, PO balance and duplicate check; Restore brings one back and checks it again |
| Tax rules | When sales tax is expected, by charge and state; the AP lead edits them and can recheck held invoices |

On your computer everything is saved in SQLite (`var/app.db`), with original files in
`var/storage/` and a copy of each in the database. The money
ledger and the audit log are append-only.

## Limits

- **No sign-in.** The name at the top right is a switcher, so anyone who can reach the server can
  act as anyone. Locally it listens on this computer only. Hosted, `SITE_PASSWORD` is one shared
  password, not a sign-in per person.
- PDF only, by upload or from one Gmail inbox. No draft replies or labels in Gmail.
- The signature check finds a mark. It cannot tell whose it is or whether they may sign.
- The tax rules are company policy written from public guidance, not tax advice, and cover only some
  states. Tax rates are checked only against a maximum, not the rate due where the work was done.
- Real documents have been tried only in small numbers; no accuracy rate is claimed. The demo
  files are generated and fictional.
- There is no overview or audit screen. The audit log is in the database and each invoice's log.

## Tests

```
python tasks.py test       # all tests; no network
python tasks.py lint
uv run python -m evals.runners.po_matching   # 506 PO rule cases, also part of the tests
```

The PO eval tests the rules on structured data, not on reading PDFs. Rules are written out in
[docs/PO_MATCHING.md](docs/PO_MATCHING.md); choices and conflicts are in
[docs/DECISIONS.md](docs/DECISIONS.md). The design system is in [web/DESIGN.md](web/DESIGN.md).

## Environment

Nothing is required for tests: external calls default to
`replay`, which never touches the network. `uv run python -m scripts.check_sarvam` sends the 17
sample PDFs to Sarvam for real and compares each value with what was printed.

| Variable | Needed for |
| --- | --- |
| `EXTERNAL_CALLS` | `replay` (default), `live`, `record` |
| `EXTERNAL_CACHE_BYPASS` | Call the service even when a response is cached |
| `SARVAM_API_KEY` | Reading every invoice; without it nothing can be read |
| `OPENROUTER_API_KEY`, `JEV_MODEL`, `OPENROUTER_MODEL` | Jev decisions and other LLM tasks |
| `GMAIL_CLIENT_SECRET_PATH`, `GMAIL_MAILBOX` | Email intake; both optional |
| `GMAIL_DIR` | Where the sign-in files are kept; default `~/.freight-ap` |
| `REQUIRE_SIGNATURE`, `SIGNATURE_MODEL` | Signature check; on by default |
| `CHECK_TAX` | Tax check, with the same model; on by default |
| `BANK_FINGERPRINT_KEY` | Comparing bank details without storing them |
| `PAYMENT_PASSWORD` | Asked before marking an invoice paid |
| `SITE_PASSWORD` | When hosting: one password for every page and call (not `/api/health`) |
| `DATABASE_URL` | SQLite by default; a Postgres address when hosting |
| `STORAGE_DIR`, `CALL_CACHE_DIR` | Optional path overrides |

## Layout

| Path | Contents |
| --- | --- |
| `app/pipeline/` | Stages S0 to S13, the worker, duplicate groups and every human action |
| `app/rules/` | PO matching and allotment, line checks, tolerance, vendor matching, duplicates |
| `app/gmail/` | Read-only email intake |
| `app/extraction/` | Sarvam Document AI reads every PDF |
| `app/llm/` | Jev's questions, the signature check and the tax check; shapes recorded in `docs/api-probes/` |
| `app/tax_rules.py` | The tax rules document and its versions |
| `app/external/` | Cache by request hash, retries, bank-detail redaction |
| `app/ledger.py`, `app/po_pdf.py` | PO money movements; the PO as a PDF |
| `app/api/` | HTTP API and the screens' data |
| `app/demo/` | Demo data and invoice generator |
| `app/models.py`, `app/db.py`, `migrations/` | Tables; writes take the lock before the first read |
| `web/` | React front end |
