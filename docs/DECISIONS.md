# Decisions, conflicts and assumptions

Precedence: LOGIC doc > UX doc > build brief. Where precedence does not settle a conflict
(or a doc disagrees with itself), the safer reading is taken: the one that holds more for a human
and pays less automatically.

## Conflicts

| ID | Date | Conflict | Choice | Why |
| --- | --- | --- | --- | --- |
| D-01 | 2026-12-07 | LOGIC §5: rule DUP-03 (same vendor and number, different total) sets the score to 100. The worked example meets DUP-03 but scores 93, and E55 calls it "probable". | Keep two things: the signal score (93, shown, labelled Probable) and the hard rule that fired (DUP-03, recorded). DUP-03 always forms a group, skips the false-alarm guards, and needs a second approver for *Keep both*. DUP-01 and DUP-02 score 100. | Reproduces the worked example and is no looser than a score of 100 on any control. **Please confirm.** |
| D-02 | 2026-12-07 | LOGIC §5: "suffix or copy variant" earns 24, but the example gives `Invoice 1041 (2)` vs `INV-1041` the full 30. Normalisation drops copy markers. | Copy markers are dropped, so a copy earns 30. 24 is for suffix differences (`A`, `R`, `REV`, `-1`). | Matches the example; the higher score is safer. |
| D-03 | 2026-12-07 | LOGIC §5: the 61 example counts revision wording and channel as available, but "available" is defined as both invoices having the field. Uploads have no sender. | Revision wording is always available. Channel is available only when both invoices have a sender and attachment name. | Both examples still hold; excluding an impossible signal raises scores, which holds more. |
| D-04 | 2026-12-07 | LOGIC §4 S2 says a hash match stops with Duplicate; §5 says exact copies form a group an analyst must see. | Form a group (status Duplicate review), pre-set to *keep earliest*. | Nothing disappears unseen. |
| D-05 | 2026-12-07 | LOGIC §5: a kept member re-enters at S10, but a member pulled out during extraction or Data review never passed S6–S8. | Resume at the earliest stage not yet passed, or S10, whichever comes first. | S10 would skip completeness, arithmetic and vendor checks. |
| D-06 | 2026-12-07 | "One reservation equal to the largest member" does not cover members on different POs, or a member already billed. | One reservation per distinct PO. Where a member is already billed, reserve only the amount by which the largest member exceeds it. | The doc requires the PO to be "neither double-counted nor starved". |
| D-07 | 2026-12-07 | LOGIC §9: `files.file_hash` is unique and `files` has one `message_id`, but the same bytes can arrive twice. | One `files` row per distinct content; each invoice carries its own `message_id`. | Keeps both receipts without storing bytes twice. |
| D-08 | 2026-12-07 | S6 sends a missing required field to Data review; E26/E27 reject a missing number or date. | Missing number or date → Rejected, only after both tiers ran and returned null. If Tier 2 did not run or only the fallback did → Data review. Low confidence, missing total or vendor → Data review (E28, E29). | The specific cases beat the general row; an outage must not reject a vendor. |
| D-09 | 2026-12-07 | E49 expects `PO_INSUFFICIENT_FUNDS`; TOL-04 limits it to a zero balance, so TOL-03 would give `TOL_EXCEEDED`. | Raise `TOL_EXCEEDED` whenever over tolerance. Also raise `PO_INSUFFICIENT_FUNDS` (as headline) when the balance is zero, or when over tolerance and other invoices already consumed part of the PO. | Both specs' tests hold; both are exceptions anyway. |
| D-10 | 2026-12-07 | "min(2%, $500)" does not say 2% of what. | 2% of the available balance. For TOL-07, 2% of the approved amount (it is a whole-PO check). | The smallest base for the per-invoice check. |
| D-11 | 2026-12-07 | §4 says a stage "stops the run"; §8 says all exceptions are listed together. | Only file, document, extraction, data-trust and duplicate findings stop the run. Business exceptions accumulate through S12. | The analyst fixes everything in one pass. |
| D-12 | 2026-12-07 | Escalation to Sarvam is below 0.85, but invoice number and total need 0.90. | Escalate when below the field's own threshold, never lower than 0.85. | Otherwise a 0.87 total skips Tier 2 and lands on a human. |
| D-13 | 2026-12-07 | UX: only stages that depend on the edited value go stale. LOGIC §10: every later stage. | Every stage from the first one that consumes the value onward. | LOGIC wins. |
| D-14 | 2026-12-07 | LOGIC §10: unchanged input returns the stored result. S9, S11 and S13 depend on other invoices and the ledger. | Never reuse stored results for S9, S11, S13. | A stored result could approve against a stale balance. |
| D-15 | 2026-12-07 | An analyst approves an over-run, then the gate re-runs the balance check and would raise it again. | An approval override is stored with the rule ID and the amounts seen. The gate accepts it only if those are unchanged; otherwise it re-raises. | Honours the decision without approving something the analyst did not see. |
| D-16 | 2026-12-07 | "Score ≥ 60 forms a group" and "all statuses count" vs "a resent invoice starts fresh" after rejection. | If every match is a Rejected invoice, add a reference note and no group. Matches against Duplicate or Superseded still group. | A vendor's corrected resend must not be trapped. |
| D-17 | 2026-12-07 | UX: any decision reversible the same day. E64: an approved invoice can be reversed later. | Same day applies to quick Undo and to duplicate resolutions. Reversing an approved, unpaid invoice has no time limit. Paid invoices cannot be reversed. | LOGIC wins. |
| D-18 | 2026-12-07 | LOGIC and brief: Gmail scopes allow drafts but not sending. Google offers no such scope: `gmail.compose` and `gmail.modify` both permit sending ([scope list](https://developers.google.com/workspace/gmail/api/auth/scopes), read 2026-12-07). | Request `gmail.modify` only. The client class has no send method, and a test fails if any send endpoint appears. | The guarantee has to live in code. **Please confirm.** |
| D-19 | 2026-12-07 | LOGIC §10 says 3 attempts with 2/8/30 s; E25 and the brief say 3 retries. | One attempt plus 3 retries. | Only this uses all three delays. 4xx errors other than 429 are not retried. |
| D-20 | 2026-12-07 | LOGIC: the same bytes are never sent twice. Brief: a Live mode toggle bypasses the cache. | `EXTERNAL_CALLS=live` reads the cache first. A separate `EXTERNAL_CACHE_BYPASS` (off by default) is the demo toggle. Mail polling is never served from cache in live mode. | LOGIC is the default; the bypass is explicit. |
| D-21 | 2026-12-07 | PO status list: UX omits Cancelled. | Include it. | LOGIC wins. |
| D-22 | 2026-12-07 | The brief needs `STAGE_ERROR`; LOGIC has no such status, and has no field for Paid or payment hold. | Add status `stage_error` (failures after S4). Paid and payment hold are fields on an approved invoice. The finance system is a stub. | No silent failure; one status per invoice. |
| D-23 | 2026-12-07 | No outcome for a lone rate confirmation, BOL or POD; a reminder (E14) is "linked" but has no status. | Exception `DOC_NOT_INVOICE`, linked to the related invoice when found. Attached beside an invoice, they are supporting documents (E06). | Never auto-rejects something the analyst may want. |
| D-24 | 2026-12-07 | LOGIC §9 lists 16 tables; jobs, permissions and several rules need more. | Add tables `jobs` and `users`, and columns for mail IDs, group ledger rows, PO terms, vendor identifiers and factors, line-level PO, overrides, assignment and payment. | Required by E48, C1, C3, C5, §5 authorisation and the brief's job queue. |
| D-25 | 2026-12-07 | SQLite's numeric type goes through floats. | Money stored as integer cents; quantities and unit prices as decimal text. | "All money as Decimal; never floats." |
| D-26 | 2026-12-07 | T3 needs a "taxable vendor" flag that the vendor table lacks, and no test covers a taxable vendor showing no tax. | Add `taxable`. That case → Exception `TAX_UNSTATED`. | `MATH_TOTAL` would mislead. |
| D-27 | 2026-12-07 | S9 names `DUP_POSSIBLE_REVISION`; the thresholds table says "Possible duplicate". | Code `DUP_POSSIBLE_REVISION` for 60–84, shown as "Possible duplicate". | Same band, two names. |
| D-28 | 2026-12-07 | "Group total exceeds $25,000" is undefined. | Sum of all member totals. | Triggers a second approver more often. |
| D-29 | 2026-12-07 | Brief C2: a PRO used as invoice number must not count twice. | It scores as the invoice number only; the freight-reference signal for that same value is marked unavailable. | One identifier, one signal. |
| D-30 | 2026-12-07 | Brief: Sarvam page limits differ between pages (20 vs 500). | Extract 500 pages per request, Parse 20; 100 MiB per file; Extract 30 submissions per minute on pay-as-you-go; results kept 8 days ([limits](https://docs.sarvam.ai/api/api-guides-tutorials/document-intelligence/languages-formats-limits), [pricing](https://docs.sarvam.ai/api/pricing), read 2026-12-07). Our own E09 limit stays 20 pages. | The two numbers are for different products. |
| D-31 | 2026-12-07 | The brief expects `make`; this Windows machine does not have it. | `tasks.py` does the work; the Makefile is a thin wrapper. | `python tasks.py test` works everywhere. |
| D-32 | 2026-12-07 | "Never log full bank details" vs recording raw API responses. | Redact before caching, logging or returning a response: keep last 4 digits and a keyed fingerprint for the changed-bank check. | The cache and probe files are committed. |
| D-34 | 2026-12-07 | Product owner: a PO lists its approved items and rates, and invoices are checked against them. Neither spec gives a PO line items. | Add `po_lines` and the checks in [PO_MATCHING.md](PO_MATCHING.md). | Owner's request. |
| D-35 | 2026-12-07 | LOGIC M4 infers a PO from vendor, amount, dates, lanes and references, not items. | Items must also fit. Several fits → `PO_AMBIGUOUS`; rates rank candidates but never pick one. | Owner's request; it only narrows what is inferred. |
| D-36 | 2026-12-07 | LOGIC's M1→M4 chain would infer a PO even when the invoice prints a number that matches nothing. | `PO_NOT_FOUND`, with the likely POs as suggestions. | An unknown number is a warning sign, not a blank. |
| D-37 | 2026-12-07 | No rule exists for items missing from the PO, over quantity or over a line limit. | New exceptions `PO_ITEMS_MISMATCH`, `PO_LINE_NOT_ON_PO`, `PO_LINE_UNVERIFIED`, `PO_QTY_EXCEEDED`, `PO_LINE_CAP_EXCEEDED`, `PO_CONFIRM_INFERRED`. | Each needs its own reason for the analyst. |
| D-38 | 2026-12-07 | Owner speaks of a *maximum* rate per item; TOL-06 flags a rate that *differs* by over 1%. | Flag both directions (LOGIC). | An under-rate is also worth a look. **Change if you want ceilings only.** |
| D-39 | 2026-12-07 | TOL-05 cap "$250 or 5%": which one, per line or in total? | The lower of the two, on the total of uncovered charges. | Splitting a charge into small lines must not get past it. |
| D-40 | 2026-12-07 | LOGIC treats any single line equal to the total as bundled, which would skip the rate check on a one-load invoice. | A single line that states a unit price is itemised. | Checks more, never less. |
| D-41 | 2026-12-07 | Owner: a bad PO check should be "flagged or rejected". | Always an Exception; never an automatic rejection. | LOGIC severity order. |
| D-42 | 2026-12-07 | LOGIC calls "JEV" a validation engine, "to confirm". It is TypeSafe's Jev, a decision model on OpenRouter. | Rules and arithmetic stay in Python. Jev answers the closed questions the LOGIC doc gave to "a low-end LLM"; `openai/gpt-6-luna` does any free-text task. | Owner's choice of models; keeps "code decides, models read". |
| D-43 | 2026-12-07 | C11 asks for providers without data retention. OpenRouter's docs give no TypeSafe retention policy and do not say the Decisions endpoint honours `data_collection` or `zdr`. | Send only line descriptions. Treat production use as needing approval. | Cannot be verified, so it is not claimed. |
| D-44 | 2026-12-07 | Brief: Gmail intake and upload. | v1 is upload only; Gmail moves to v2. | Owner's decision for the deadline. |
| D-45 | 2026-12-07 | LOGIC chains M2 failure to M3, so an invoice printing an unknown PO number with a valid reference would auto-match. | With a printed number that matches nothing, a reference is only a suggestion. | Two numbers disagreeing is a case for a person. |
| D-46 | 2026-12-07 | Found by the eval author: dropping "to" made a reversed route identical, and an unrelated route blocked inference until a model ruled it out. | Routes between known cities are compared in order, in code. A differing route is a different charge. | Deterministic, and stricter. |
| D-47 | 2026-12-07 | TOL-07 can never fire without TOL-03 under the balance formula. | Keep it as an extra, clearer reason. | Harmless; E51 is still caught. |
| D-48 | 2026-12-07 | Owner: the rate threshold is decided in the PO. TOL-06 fixes 1%. | `rate_tolerance_pct` on the PO (default 1%) and `rate_ceiling_only` for POs where billing below is fine. | Owner's decision; supersedes D-38. |
| D-49 | 2026-12-07 | Owner: items are one criterion among company, dates and so on for allotting an invoice to a PO. This replaces D-35 and LOGIC's all-or-nothing M4. | Company is the gate; items, shipment reference, rates, dates and balance are scored (weights 40/30/15/15/15, minimum 60, lead 15). | Owner's decision. Weights are my proposal; **please sanity-check them.** |
| D-50 | 2026-12-07 | DUP-04 (same load and charge already billed, score 100) also matches the worked example, which LOGIC scores 93. | DUP-04 applies only when DUP-02 and DUP-03 do not: a different invoice number, or another company. | Its stated purpose is the carrier-and-factor case; the worked example stays true. |
| D-51 | 2026-12-07 | Scans and plain text give lower confidence than a value deserves when it is plainly right. | A vendor name or PO number that exactly matches our records is raised to 0.95. Numbers, dates and amounts never are. | Our own records are independent evidence for those two only. |
| D-52 | 2026-12-07 | LOGIC and UX expect live updates; the plan said SSE. | The screen polls: every 0.7 s while work is queued, every 5 s otherwise. | Same visible result with far less to go wrong in three days. |
| D-53 | 2026-12-07 | Duplicate groups may hold several invoices. | Groups are pairs. A third copy waits and is checked again once the pair is settled. | Every choice stays a clear two-way comparison; nothing is paid while waiting. |
| D-54 | 2026-12-07 | Roles and a second approver need identities; no sign-in was specified. | A user switcher (Priya, Sam, analysts; Asha, lead). Changes require the `X-User` header. Local only. | **Not authentication.** Real sign-in is needed before anyone else can reach it. |
| D-55 | 2026-12-07 | Which stages a re-check repeats. | From S5: values already read or confirmed by a person are kept. | Re-reading would overwrite corrections and pay for the same page again. |
| D-56 | 2026-12-07 | LOGIC says a matched invoice reserves its amount. | It reserves only if the PO can cover it within tolerance. The PO page says when nothing is reserved. | One oversized invoice must not lock the PO against good ones. |
| D-57 | 2026-12-07 | Who may approve an exception. | Any analyst up to $25,000, a lead above, with a reason; over-balance included (E49). Unknown or blocked vendor, wrong vendor for the PO and closed PO cannot be approved over. | E49 offers approving an over-run; the others mean the match itself is wrong. |
| D-58 | 2026-12-07 | The brief lists a Docling fallback. | Not built. If reading fails the invoice shows as failed with a retry. | A visible failure is safe; there was no time to measure a second reader. |
| D-59 | 2026-12-07 | Editing a PO after invoices were decided. | Past decisions stay. Each edit needs a reason and raises the revision; invoices are re-checked only on request. | Money already approved must not change silently. |
| D-60 | 2026-12-08 | LOGIC asks for Gmail access that can label mail and create drafts but not send. Google has no such scope: `gmail.modify` and `gmail.compose` both allow sending. | `gmail.readonly` only. No labels and no drafts; the vendor note is copied from the app. | "No permission to send" is the safety rule; the other two are conveniences. |
| D-61 | 2026-12-08 | Owner asked for email intake before submission (it was v2). LOGIC wants push notifications with a poll as backup. | Poll every 30 s, plus a Check mail button. Mail from before connecting is never imported. The body is not stored. | Push needs a public address. Old mail may be private. |
| D-62 | 2026-12-08 | LOGIC imports every attachment (E02 rejects non-PDFs, E06 attaches supporting documents). The owner wants only the invoice from each mail. | Attachments that are clearly not invoices are not imported; they are written to the audit log and named on the Inbox. Scans and unreadable PDFs are imported. Uploads are unchanged. | Owner's decision. No vendor note is produced for a Word or Excel invoice sent by mail. |
| D-63 | 2026-12-08 | LOGIC polls every minute as a backup to push; D-61 chose 30 s. | Owner: hourly by default, changeable on the Settings screen, with Check now for an immediate read. Replaces the interval in D-61. | Owner's decision. |

## Assumed values (not given by any source)

| ID | Date | Setting | Value |
| --- | --- | --- | --- |
| D-33 | 2026-12-07 | Approval limit: analyst / lead | $25,000 / unlimited |
| | | Bulk-approve limit per invoice | $2,500 |
| | | Pass-through (duties) tolerance | $1.00 against the supporting amount |
| | | FX rates | A seeded, dated table; no live feed |
| | | Client legal entities | Fictional names in the seed data |

All are editable on the Rules tab once it exists.

## Context changes from the brief (section 7)

Adopted as written; none contradicts the docs.

| ID | Change |
| --- | --- |
| C1 | MC and USDOT numbers extracted and used as a strong vendor key |
| C2 | PRO accepted as invoice number when no other exists (see D-29) |
| C3 | Factoring notice detection; approved factors on the vendor record |
| C4 | Fuel surcharge recomputation |
| C5 | Detention hours × rate and free-time check |
| C6 | Rate confirmation as supporting evidence, optionally used in TOL-06 |
| C7 | Customs pass-through charge types; entry number as a freight reference |
| C8 | Container, booking, per-day charges, non-USD with rate date |
| C9 | Wrong bill-to entity → Exception |
| C10 | `MailSource` interface; Gmail first, Microsoft Graph later |
| C11 | Production needs data-residency approval for Sarvam; OpenRouter restricted to no-retention providers, minimal text, never bank details |
| C12 | Sarvam called with `language="en-IN"` (its default is Indic OCR); accuracy on US layouts is measured, not assumed |
| C13 | EDI 210 out of scope; adapter stub only |
| D-64 | 2026-12-08 | The app has no sign-in, but the owner wants analysts unable to mark invoices paid without a password. | One shared payment password, checked by the server (`PAYMENT_PASSWORD`, demo default `zampcasestudy`). A wrong try is written to the audit log. It is a gate for the demo, not a sign-in: the default sits in the code. Real use needs sign-in and a payment role. | Owner's decision. |
| D-65 | 2026-12-08 | UX shows the route of checks beside each invoice. Owner does not want it there. | Removed from the invoice page. "Open logs" opens every step in a new tab: what it did, what it read, which rules it raised, and the timeline. Runs from before this change have no per-step rules. | Owner's decision. |
| D-66 | 2026-12-08 | Paid was shown like Approved. | Paid is its own status on screen, in blue, with its own Inbox tab. It is still `approved` with a paid time in the data (D-22). On purchase orders blue now means cleared and green means approved, not cleared. | Owner's decision. |
| D-67 | 2026-12-08 | One filter for all tabs. | Status, vendor, PO, received date and amount, kept while the browser tab is open, with Reset beside it. Lists obey it; sidebar counts and PO money figures do not. Purchase orders use vendor, PO and approved amount. | A filter must never change what is owed or waiting. |
| D-68 | 2026-12-08 | The Duplicates tab kept settled groups under "Decided". | Settled groups leave the tab. A group waiting for a second person's approval stays. The decision remains on the invoice and in its log. | Owner's decision. |
| D-69 | 2026-12-08 | Back buttons were fixed to one tab, so they often led somewhere you had not been. | Back returns to the page you came from and names it; a page opened in a new tab goes to its parent. List tabs are in the address, scroll position is restored, and the invoice arrows step through the list it was opened from. | Owner: return me to where I started. |
| D-70 | 2026-12-08 | UX lists nine sidebar destinations; three are not built, and unmarked links led to dead ends. | They stay in place, muted and marked "Later". Settings sits apart at the bottom. Rule codes are shown in the invoice's log, no longer on its decision card. | Honest about what exists, without changing the spec's layout. |
| D-71 | 2026-12-08 | D-64 let anyone with the password mark as paid. Owner: an analyst must never be able to. | Only the lead role may mark as paid, and still needs the password. Analysts see no button, and the server refuses and records the attempt. Without sign-in the name switcher can claim any role, so the password is what actually holds. | Owner's decision. |
| D-72 | 2026-12-08 | UX lists a Vendors screen. Owner: remove it. | Removed. A vendor record is created when a purchase order is saved for a new name. Blocking a vendor, aliases and bank details on file have no screen. Supersedes the Vendors part of D-70. | Owner's decision. |
| D-73 | 2026-12-08 | LOGIC section 2 and S3 read a digital PDF's own text first and call Sarvam only when that is not enough. The parser took the first line as the company name, which is often not one. Owner: Sarvam reads every PDF; nothing is read line by line. | The text-layer parser is removed. Sarvam reads every invoice and names its type, and decides which mail attachments to import. If it cannot read a file, the invoice shows *Could not process*; there is no fallback. Thresholds are unchanged. Tests, and seeding without a key, use a stand-in that answers from the data the sample pages were drawn from. Costs a paid call per new file, and the whole PDF leaves the machine. Supersedes D-12. | Owner's decision. |
