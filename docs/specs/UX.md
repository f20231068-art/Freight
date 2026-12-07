# AP Analyst Dashboard – UX Specification

Dec 7, 2026 · @Shrihari Karthik

The dashboard is built around one question an AP analyst asks all day: *what needs me next, and why?* Every screen answers it with a queue, every invoice opens into one workspace that shows its whole pipeline beside the PDF, and every action (send for processing, fix a value, re-run, decide) is one click with a reason.

## 1. Users and design principles

| User | Goal | Main screens |
| --- | --- | --- |
| **AP analyst** (primary, non-technical) | Clear the queues correctly and fast | Inbox, Data review, Exceptions, Invoice workspace |
| **AP lead / controller** | Watch throughput, risk and rule settings | Overview, Rules, Audit log |
| **Procurement / admin** | Keep POs and vendors accurate | Purchase orders, Vendors |

| # | Principle | In practice |
| --- | --- | --- |
| U1 | **Plain language first** | "Possible duplicate of INV-1041" before any rule code; codes shown small for audit |
| U2 | **Show the evidence next to the claim** | Click any value or reason and the PDF jumps to where it came from, highlighted |
| U3 | **Every pipeline is visible** | Each invoice shows its 14 stages as a vertical timeline; nothing happens off-screen |
| U4 | **Change it and re-run it** | Any extracted value, PO choice or vendor match can be edited in place; *Re-run from here* re-processes only what depends on it |
| U5 | **One click, one reason** | Approve, reject, supersede, send for processing: one button plus a reason picker, never a form |
| U6 | **Colour means status, nothing else** | Green approved, amber needs you, red rejected or duplicate, grey running; always with a word, never colour alone |
| U7 | **Never lose work** | Edits auto-save as drafts; leaving mid-review keeps the invoice assigned to you |
| U8 | **Undo where safe** | Any decision can be reversed within the same day from the toast or the audit log, with a reason |

## 2. Navigation

A left sidebar holds nine destinations in three groups, each work queue showing a live count badge; the top bar holds global search and the upload button, reachable from every screen.

| Group | Tab | What it holds | Badge |
| --- | --- | --- | --- |
| Work | **Inbox** | Every email and upload, newest first, with its current status | New today |
| Work | **Data review** | Invoices whose values the system could not trust | Waiting count |
| Work | **Exceptions** | Invoices that failed a business rule, grouped by reason | Waiting count, red if any > 2 days old |
| Work | **Duplicates** | Duplicate groups: every look-alike copy, earlier ones included, held together until an analyst chooses which to keep | Waiting count |
| Records | **All invoices** | Searchable history: approved, rejected, duplicate, superseded | — |
| Records | **Purchase orders** | PO ledger: approved, reserved, billed, available | POs near limit |
| Records | **Vendors** | Vendor master, aliases, flags | Pending alias suggestions |
| Insight | **Overview** | KPIs, trends, top exception codes | — |
| Insight | **Rules & audit** | Thresholds, tolerances, versions; every human action | Pending rule suggestions |

**Top bar:** search by invoice no., vendor, PO, amount or PRO number (one box, results grouped) · **Upload invoices** button · *Processing now* indicator showing how many invoices are running · user menu.

**Saved filters** on every list ("My assigned", "Over $10k", "Acme Trucking", "Older than 2 days") so an analyst sets up their day once.

## 3. Inbox and upload

Invoices emailed to the AP Gmail mailbox start processing automatically; analyst uploads land in the Inbox as *Ready to process* and go with one click, singly or in bulk. Both paths pass the same duplicate checks, so an uploaded copy of an emailed invoice is caught.

### Upload

1. Click **Upload invoices** (or drag PDFs anywhere on the Inbox).
2. A panel lists each file with an instant check: file type, pages, *Already received on 5 Dec* if the hash matches.
3. Optional per file: link to a PO or vendor the analyst already knows (pre-fills, still verified).
4. Two buttons: **Process now** (default) or **Add to Inbox** (park for later).

### Inbox list

| Column | Example |
| --- | --- |
| Checkbox | For bulk actions |
| Received | 7 Dec, 09:02 |
| Source | ✉ billing@acmetrucking.com · or ↑ Uploaded by Priya |
| Vendor | Acme Trucking (or "Unrecognised") |
| Invoice no. | INV-1041 |
| Amount | $9,870.00 |
| PO | PO-5521 (or *inferred* PO-5521) |
| Status | Pill: Ready to process · Processing (stage 6 of 14) · Approved · Needs review · Exception · Rejected · Duplicate |
| Reason | One line: "Over PO by $600 (6%)" |
| Action | Context button: **Process** · **Review** · **Open** |

Rows update live as stages finish; a running invoice shows a thin progress bar under its status pill.

### One-click actions

| Action | Where | What happens |
| --- | --- | --- |
| **Process** | Row button | Starts the pipeline for one invoice |
| **Process selected (n)** | Bulk bar after ticking rows | Starts all; a toast confirms "12 invoices sent for processing" with a link to watch |
| **Process all ready** | Inbox header | Every *Ready to process* invoice, after a one-line confirm with the count |
| **Retry failed** | Bulk bar | Re-runs extraction on invoices in *Extraction failed* |
| **Assign to me** | Row menu / bulk | Puts invoices in the analyst's own queue |

The Inbox also shows the email itself (sender, subject, body, other attachments) in a side panel, because a vendor's covering note often explains a revision ("please disregard the earlier invoice").

## 4. Invoice workspace

Every invoice opens into the same three-pane workspace: its pipeline on the left, the original PDF in the middle, and the extracted fields with the decision on the right. Anything the analyst changes here can be re-run in place.

&#91;embedded content: invoice workspace · pipeline, PDF, fields\]

Clicking any field, reason or pipeline step highlights its source on the PDF; the amber line on the page is the charge that made this invoice differ from the original.

### Pipeline pane (left)

| Element | Behaviour |
| --- | --- |
| Stage row | Name, status dot plus word (done, warning, flagged, failed, waiting, stale), duration |
| Click a stage | Expands a plain-English card: *what was checked*, *what was found*, *rule and version*, *what it used as input*; raw JSON behind a "Technical details" link |
| Live run | Stages tick in as they finish (streamed); the current stage pulses; a failed stage shows the error and a **Retry** button |
| Stale stages | After an edit, every stage that depends on the changed value turns grey-striped with "needs re-run" |
| **Re-run from here** | On any stage: re-processes that stage and everything after it, keeping earlier results |
| Run history | Dropdown at the top: Run 1 (auto, 7 Dec 09:02), Run 2 (re-run from Vendor by Priya, 09:40); pick one to see exactly what it decided and compare two runs |

### PDF pane (middle)

- Zoom, page thumbnails, rotate; highlights drawn from the bounding boxes Sarvam returns or the text-layer positions.
- Hover a highlight to see the field name and confidence.
- **Pick from PDF:** click a field, then drag a box on the page; the text inside becomes the value (fixes a misread in two clicks).
- **View raw text** runs Sarvam Parse on demand for the full text and tables.

### Fields pane (right)

| Element | Behaviour |
| --- | --- |
| Field row | Label, value, confidence %, source (text layer / Sarvam / analyst), pencil to edit |
| Low confidence | Amber outline and "check this" until confirmed |
| Edit a value | Inline; on save, dependent stages go stale and a bar appears: **Re-run with changes** |
| Line items | Table with charge type chips; edit qty, rate, amount, type; totals recompute live with the arithmetic check shown |
| Vendor and PO | Dropdowns with search; the system's choice is pre-selected and labelled *matched* or *inferred*; picking another re-runs from that stage |
| PO snapshot | Approved, billed, reserved, available, and what this invoice does to it ("leaves $280 available") |
| Decision card | Headline, why, rules fired, suggested action; buttons change with the case (Approve, Reject, Supersede, Pay difference, Confirm duplicate, Not a duplicate) |

### Change-and-redo flow

1. Analyst edits a value (e.g. total misread as $1,032.00 → $10,320.00).
2. Affected stages turn stale; the decision card greys out with "Decision pending re-run".
3. One click **Re-run with changes**; stages re-tick live.
4. New decision appears with a "Changed since last run" diff (what values and outcomes differ).
5. Audit log records the edit with before, after and reason; the correction also feeds the learning loop.

Decisions are never taken on stale data: the Approve button stays disabled until a re-run finishes.

## 5. Review queues

Three queues split the human work by the kind of fix needed: *Data review* when the system cannot read a value, *Exceptions* when a business rule failed, and *Duplicates* when two invoices look alike. Each opens straight into the workspace with the problem already highlighted, and **Next** moves to the following item without returning to the list.

### Data review

| Column | Example |
| --- | --- |
| Invoice / vendor | Scan\_0412.pdf · Acme Trucking |
| Fields to check | Invoice no. (61%), Total (missing) |
| Waiting since | 2 h |
| Action | **Review** |

Inside: only the flagged fields are expanded, each with its PDF highlight. The analyst types or picks the value from the PDF, then **Confirm and re-run**. If the value truly isn't on the document: **Request from vendor**, which creates the templated reason as a Gmail draft reply in the vendor's original thread, ready to review and send.

### Exceptions

Grouped by reason with counts, so an analyst can clear one kind at a time:

| Group | Typical fix | Quick actions on the row |
| --- | --- | --- |
| Over PO / insufficient funds | Approve over-run, pay partial, reject | Approve with reason · Reject |
| Accessorial not on PO | Check contract, approve the charge | Approve charge · Dispute line |
| PO not found / ambiguous | Pick the PO | PO picker inline |
| Unknown or changed vendor | Verify, add alias or block | Add alias · Send to vendor master |
| Math mismatch | Fix extraction or reject | Open workspace |
| Policy (dates, currency, tax, limit) | Approve with reason or route | Approve · Route to lead |

Each row shows the one-line reason and the money at stake ("$600 over PO-5521"). Bulk approve is allowed only within one group and below a set amount.

### Duplicate compare

Each duplicate group opens a side-by-side view of all its members, two or more. The earlier invoice sits in the same group even if it was in another queue or already approved and awaiting payment:

| Area | Shows |
| --- | --- |
| Header | Similarity score with a bar (93 / 100) and the label *Probable duplicate* |
| Signal checklist | Each signal with points: same invoice no. ✔ 30, same PRO ✔ 20, lines 3 of 4 ✔ 18, … missing signals marked "not available" |
| Two PDFs | Synced scrolling; matching fields highlighted in the same colour on both |
| Line diff | Rows marked same / changed / added / removed, with amounts; the total difference reconciled to the changed lines |
| Original's status | "Paid 3 Dec, $9,870.00" or "In Exception" |

Each **member card** shows received date, source, where it was before the group formed ("was in Exceptions", "approved, payment held", "paid, locked"), amount, extraction confidence and a **Keep** toggle. The system's suggestion appears as a recommendation with its reason ("Keep newer: says *revised*, adds one line"); it is never pre-applied.

Resolution buttons: **Keep newer** · **Keep older** · **Keep selected** · **Pay difference only** · **Keep both (not duplicates)** · **Discard all, request one clean invoice**. Each asks for a reason chip and previews its effect before it commits ("INV-1041 becomes Superseded; INV 1041 (2) re-runs from PO match; PO-5521 holds $10,320"). When a second approver is needed (group over $25,000, a paid member, or *Keep both* on a score of 85 or more), the button reads **Send for approval** and the group moves to the lead's queue.

Groups of three or more list every member. A new arrival that matches any member joins the open group with a *new member* badge, and the group's suggestion is recalculated. While a group is open, its members show a *Held in duplicate group DG-0042* banner everywhere else in the app, with approve buttons disabled.

## 6. Purchase orders, vendors and rules

The reference data the pipeline checks against is editable in the same app, and every edit is versioned and audited. An edit can re-check affected invoices with one click.

### Purchase orders

| Column | Example |
| --- | --- |
| PO no. | PO-5521 |
| Vendor | Acme Trucking |
| Approved | $10,000.00 |
| Billed | $6,500.00 |
| Reserved (in queue) | $3,220.00 |
| Available | $280.00, with a usage bar (green < 80%, amber 80–100%, red over) |
| Valid till | 31 Dec 2026 |
| Status | Open · Partially billed · Fully billed · Closed · Expired |

**PO detail page:** header fields (editable), a list of every invoice against it with status and amount, and the ledger history (reserve, release, bill, reverse) as a dated list.

**Actions:** Add PO · Import CSV (with a preview that flags duplicates and bad rows before saving) · Edit amount or dates · Close PO · Set tolerance override · Edit allowed charge types. After an edit that affects queued invoices: **Re-check 3 affected invoices**.

### Vendors

| Column | Example |
| --- | --- |
| Vendor | Acme Trucking |
| Status | Active / Blocked / Inactive |
| Flags | Tax exempt · Recurring billing · Allow PO inference |
| Aliases | Acme Truck Lines, ACME TRUCKING LLC (+2) |
| Invoices (90 days) | 42, of which 4 exceptions |
| Extraction accuracy | 96% fields unedited |

Vendor detail shows aliases (add, remove, approve suggested ones), learned field positions, recent invoices, and bank/remit-to details with a change history; changing bank details needs a second person's approval.

### Rules

| Rule group | Editable settings |
| --- | --- |
| Confidence | Threshold per field |
| Duplicates | Probable and possible thresholds (85 / 60), signal weights, look-back months |
| Tolerance | Default % and $ cap, accessorial cap, rate mismatch % |
| Policy | Stale-invoice days, approval limits by role, rounding allowance |
| Aliases | Field label synonyms feeding the parser and the Sarvam schema |

Every save creates a new version with who, when and a reason. A **Preview impact** button runs the new settings against the last 30 days of invoices and reports what would change ("7 invoices would move from Approved to Exception") before the change goes live.

## 7. Overview and audit log

The Overview answers "is AP healthy today?" in one screen, and every number on it is clickable down to the invoices behind it. The audit log answers "who did what and why" for any invoice, PO, vendor or rule.

### Overview layout (top to bottom)

| Block | Content |
| --- | --- |
| KPI tiles (6) | Processed today · Touchless rate · Waiting on analysts (with oldest age) · Duplicates caught ($ prevented) · Median cycle time · Cost per invoice |
| Pipeline now | Count of invoices at each status, as a horizontal funnel from Received to Approved, so a jam is visible |
| Trend | Daily processed vs touchless vs exceptions, last 30 days |
| Top exception reasons | Table: reason, count, $ at stake, top vendor; click opens the filtered queue |
| Vendor scorecard | Table: vendor, invoices, exception rate, duplicate rate, extraction accuracy; sorted worst first |
| PO watchlist | POs above 80% used or expiring within 14 days |

A date-range picker and a vendor filter apply to the whole page.

### Audit log

| Column | Example |
| --- | --- |
| When | 7 Dec, 09:41 |
| Who | Priya S. (or *System*) |
| Action | Edited field · Re-ran from Vendor · Approved · Superseded · Changed rule |
| Object | INV 1041 (2) · PO-5521 · Duplicates v3 |
| Before → after | Total $1,032.00 → $10,320.00 |
| Reason | Extraction error corrected |

Filterable by person, action, object and date; exportable to CSV. Each invoice's workspace shows its own slice of the log in the activity strip.

## 8. States, shortcuts, accessibility and demo flow

Every screen has a designed empty, loading and error state, and the whole product can be driven from the keyboard.

### Screen states

| State | Design |
| --- | --- |
| Empty queue | "Nothing waiting. 38 invoices approved today without you." plus a link to Overview |
| First run (no data) | Upload prompt with a *Load sample invoices* button for demos |
| Loading | Skeleton rows; running invoices show live stage progress, never a blank spinner |
| Processing error | Red banner on the stage: plain cause ("Sarvam did not respond in 60 s"), what was tried, **Retry** |
| Stale data | Grey stripes and "needs re-run"; decision buttons disabled |
| Conflict | Another analyst opened the same invoice: "Priya is reviewing this" with read-only view |
| Success | Toast with the outcome and **Undo** for 10 s ("Approved INV-1041. PO-5521 now $280 available.") |

### Bulk actions

Available on Inbox, queues and All invoices after ticking rows: Process · Retry · Assign · Approve (same exception group, under the bulk limit) · Reject with one reason · Export CSV. A confirm line always states count and total amount.

### Keyboard shortcuts

| Key | Action |
| --- | --- |
| `U` | Upload |
| `J` / `K` | Next / previous invoice in the queue |
| `A` | Approve (asks for reason if required) |
| `R` | Reject |
| `E` | Edit focused field |
| `Shift + Enter` | Re-run with changes |
| `/` | Search |

### Accessibility

- Status always shown as colour **and** word; contrast meets WCAG AA.
- Every action reachable by keyboard; focus order follows the reading order of each pane.
- PDF highlights also listed as text ("Invoice no. found on page 1, top left") for screen readers.
- Times shown in the analyst's time zone; amounts always with currency code when not USD.

### Demo flow (5 minutes)

1. **Upload 5 PDFs** at once; the Inbox shows them running stage by stage.
2. **Clean invoice** approves touchless; open it to show the green pipeline and the PO ledger update.
3. **Scanned invoice** lands in Data review; pick the total from the PDF, re-run, approved.
4. **No invoice number** is rejected; show the drafted vendor email.
5. **Split invoice 3 of 3** raises *Over PO*; show available balance and approve the over-run with a reason.
6. **Revised invoice** appears in Duplicates; open the compare view, click **Pay difference**.
7. **Rules tab:** change tolerance from 2% to 5%, preview impact, re-check one invoice and watch its decision flip.
8. **Overview:** touchless rate, duplicates caught ($ prevented), cost per invoice, audit log of everything just done.
