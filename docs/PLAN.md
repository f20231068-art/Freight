# Build plan: Invoice-to-Decision Agent (freight AP)

Written 2026-12-07. Sources, in order of precedence: LOGIC doc, UX doc, build brief.
Every conflict or assumption is logged in [DECISIONS.md](DECISIONS.md) and referenced here as D-nn.

## Status on 2026-12-07

Built and working: upload, stages S0 to S13, PO ledger, duplicate review, PO create, edit and PDF,
the screens, demo data. Email intake (read-only) added on 8 December. Not built: Gmail labels and drafts, Docling fallback, SSE, extraction accuracy gates and
corpus, public datasets, the Vendors, Overview and Rules screens. The milestone table below is the
original plan, not a record of progress.

## 0. Update 2026-12-07: due 2026-12-10, upload only

Decided by the owner: ready by **10 December** (with time for a video), PDF upload only, Gmail in v2,
Jev for closed decisions, GPT-6 Luna for other LLM use.

| Day | Work |
| --- | --- |
| 7 Dec | M0 (done), PO matching and PO checks with their eval set (part of M5), corpus generator |
| 8 Dec | Tier 1 and Sarvam extraction, arithmetic and tax, duplicate scoring and groups |
| 9 Dec | Pipeline, PO ledger, API with live updates, Inbox and invoice workspace |
| 10 Dec | Duplicates, PO and exception screens, demo data, video |

The full brief does not fit in this time. **Proposed for v2, unless you object:** Gmail (decided),
Docling fallback, public datasets, growing the corpus past what the demo and gates need,
gold-labelling mode, rule preview-impact, saved filters, shortcuts and bulk actions, same-day
reversal, and the edge cases among E01–E64 that need any of the above. Sections 2 and 5 below describe
the original full plan.

## 1. What is being built

A pipeline (S0–S13) that takes a freight invoice from Gmail or upload to one of four outcomes
(Approved, Exception, Rejected, Duplicate), with every step visible, and an analyst dashboard
on top of it. Rules decide; models only read documents or answer closed questions.

## 2. Milestones

Built strictly in this order. A milestone is done only when its tests pass and its definition of done holds.

| # | Contents | Definition of done | Needs from you |
| --- | --- | --- | --- |
| M0 | Skeleton, settings, DB models + migration, record/replay layer | `pytest` green; `alembic upgrade head` on a fresh DB | — |
| M1 | Corpus generator, 8+ layouts, variants, scan simulation, gold JSON, test split | ≥ 120 documents; `python -m evals list` shows counts per variant | — |
| M2 | Extraction schema, Tier 1 text-layer extractor, extraction metrics | Tier 1 gates on the digital set | — |
| M3 | Sarvam probe + client, escalation, Docling fallback, cache | Probe committed; Tier 2 gates on scans; replay runs offline | **Sarvam key and credit** |
| M4 | Normalisation, completeness, arithmetic, tax T1–T8, line patterns, FSC and detention checks | Tax and line-pattern tests pass | — |
| M5 | Vendor match, PO match M1–M4, ledger, TOL-01…07 | Ledger property tests and concurrency test pass | — |
| M6 | Duplicate scoring, groups, resolutions, authorisation | Worked examples score 93 and 61 | — |
| M7 | Runner S0–S13, invalidation, re-run, approval gate, LLM tasks, reason templates | All 64 edge-case scenarios pass | **OpenRouter key** (replay stubs until then) |
| M8 | API + SSE | Contract tests per endpoint | — |
| M9 | Inbox, upload, invoice workspace | Playwright: upload → live stages → decision; edit → stale → re-run | — |
| M10 | Remaining tabs, empty/loading/error states, gold-labelling mode | Playwright smoke per tab | — |
| M11 | Gmail intake, labels, draft replies | Live test with a test mailbox | **OAuth client + test mailbox** |
| M12 | Demo seed, DEMO.md, full eval report, corpus ≥ 300, public datasets | `make demo`; `make eval` all gates green | Real invoices (optional) |

Test order inside M4–M7: write the rule and scoring tests from brief section 6.3 first, then the code.

Where the brief's items land when no milestone names them:

| Item | Milestone |
| --- | --- |
| OpenRouter probe and client, five LLM tasks and their labelled eval sets (≥ 100 each) | M7 |
| Gmail probe, `MailSource` interface (C10), EDI 210 stub (C13) | M11 |
| Public dataset download scripts and `LICENSES.md` | M12 |
| Baseline file and regression check (`evals/baseline.json`) | M2 onwards |

## 3. File layout

```
app/
  api/           FastAPI routers
  external/      record/replay cache, retry, redaction (shared by every outside client)
  pipeline/      stages/s00_intake.py … s13_gate.py, runner.py, invalidation.py
  extraction/    text_layer.py, sarvam_client.py, docling_fallback.py, schema.py, normalise.py
  rules/         completeness, math, tax, vendor, duplicates, po, tolerance, policy, freight
  duplicates/    normalise.py, candidates.py, signals.py, score.py, groups.py
  ledger/        po_ledger.py
  llm/           openrouter_client.py, tasks/
  intake/        mail_source.py, gmail_client.py, gmail_watcher.py, upload.py, edi210.py (stub)
  messaging/     templates.py, drafts.py
  worker.py, models.py, db.py, settings.py, types.py, enums.py
migrations/      Alembic
web/             React + Vite + TypeScript + Tailwind
evals/           generator/, datasets/, gold/, runners/, real/ (git-ignored), metrics.py, report.py
tests/           unit/, rules/, scenarios/, property/, ui/
docs/            PLAN.md, DECISIONS.md, api-probes/
seed/            vendors.csv, pos.csv, demo_invoices/
storage/         originals by SHA-256 (git-ignored)
tasks.py         task runner (Windows has no make; the Makefile calls this)
```

Additions to the brief's layout: `app/external/`, `rules/freight` (C4, C5, C7, C8), `worker.py`, `tasks.py`.

## 4. Design choices that shape everything else

| Area | Choice |
| --- | --- |
| Rule functions | Pure: take a context snapshot, return `{rule_id, version, outcome, reason_params, evidence}`. No DB or network inside. |
| Pipeline flow | Only "cannot continue" results stop a run (unreadable file, untrusted values, duplicate group). Business exceptions accumulate through S12 so the analyst sees all of them (D-11). |
| Money | `Decimal` in Python, integer cents in the database. Floats are rejected at the column type (D-25). |
| Concurrency | `BEGIN IMMEDIATE` around reserve and approve; ledger is the only source of balances. |
| Idempotency | Stage results are reused by input hash, except S9, S11 and S13, which depend on other invoices (D-14). |
| External calls | One base client: cache by request hash, timeout, retries 2 s / 8 s / 30 s, redaction before anything is stored (D-19, D-20, D-32). |
| Live updates | Worker writes `run_steps`; the API streams them over SSE by polling the table. No broker. |
| Time | UTC in the database; a `Clock` object is injected so date rules are testable and demo data does not go stale. |
| Users | No login for the demo; a user switcher (two analysts, one lead) so permissions, second approver and segregation of duties are real (open question Q7). |

## 5. Demo cut line

The scope is large. The order above already puts the decision engine before the UI, so if time runs short,
these can slip without breaking the UX doc's demo flow: public datasets (5.2), Docling fallback,
Gmail push (keep the 1-minute poll), corpus growth from 120 to 300, saved filters, keyboard shortcuts.
Nothing is dropped without your agreement.

## 6. Risks

| Risk | Effect | Mitigation |
| --- | --- | --- |
| Sarvam array annotations are undocumented | Line-item confidence and boxes may be unavailable | Probe first in M3; fall back to row-level confidence |
| Sarvam is tuned for Indian languages | US layouts may miss the scan gates | Measured by evals (C12); `advanced` mode (₹2.50/page) as an option |
| Scan eval costs money | ₹100 signup credit covers about 100 pages | Cache every result; estimate pages before each live run |
| Generated corpus flatters Tier 1 | Gates pass, real invoices fail | Fixed test split never used for tuning; ConfBench and your real set reported separately |
| Docling is a large dependency | Slow install | Optional extra; tests use replay |
| 64 scenarios depend on many fixtures | M7 is the largest milestone | Scenario fixtures built from the M1 generator |

## 7. Open questions

Work continues with the stated default; change any of them and I will update DECISIONS.md.

| # | Question | Default until answered |
| --- | --- | --- |
| Q2 | Sarvam API key (owner will provide) and a spend limit? | Replay stubs, gates not claimed |
| Q3 | OpenRouter API key, for Jev and GPT-6 Luna? | Wording match only; unclear lines go to the analyst |
| Q6 | LOGIC doc conflict: DUP-03 would score the worked example 100, not 93. Which is intended? | Show 93, apply hard-rule controls (D-01) |
| Q7 | Is a user switcher enough, or is real login needed? | Switcher |
| Q9 | Approval limit, bulk-approve limit, pass-through tolerance, FX rates, client legal entity names? | Values in D-33 |
| Q10 | Is min(2%, $500) the real tolerance policy? | Yes |
| Q11 | Are POs maintained here or imported from an ERP? | Maintained here |
| Q12 | Will you add 10–30 real or anonymised invoices to `evals/real/`? | Slice shows "no data" |
| Q14 | Should a PO rate be a ceiling only, so that under-billing passes? (D-38) | Answered 2026-12-07: the threshold, and ceiling-only, are set on each PO (D-48) |

Answered on 2026-12-07: deadline (Q1), Gmail deferred (Q4, Q5), JEV is the Jev model (Q8).
