# Invoice Processing Engine – Logic, Rules and Edge Cases

Dec 7, 2026 · @Shrihari Karthik

Every invoice that enters the system, by email or by analyst upload, passes the same deterministic pipeline and ends in one of four outcomes: **Approved**, **Exception (human decides)**, **Rejected (vendor asked to resend)** or **Duplicate**. No invoice reaches approval without passing the duplicate gate twice: once on its data and once again in the last second before approval.

## 1. Purpose and design principles

The engine replaces the manual AP step of opening each PDF, finding the PO in a spreadsheet, checking the numbers and deciding. Scope is two-way matching (invoice against PO) for a US freight and logistics client: carriers, fuel suppliers, maintenance shops, warehouses, ports and customs brokers.

| # | Principle | What it means in practice |
| --- | --- | --- |
| P1 | **Code decides, models read** | Parsers and models only extract values. Every approve, hold or reject comes from a named rule with an ID. |
| P2 | **Cheapest reliable tool first, LLM last** | Text layer, then Sarvam Extract, then JEV checks. The low-end LLM is called only for narrow tie-breaks and never decides. |
| P3 | **Nothing fails silently** | Every failure becomes a visible status with a reason code. A timeout is `EXTRACTION_FAILED`, not a missing row. |
| P4 | **Every step is replayable** | Each stage writes its input, output, rule version and timing. An analyst can see exactly why, and re-run from any stage. |
| P5 | **Money is reserved, not assumed** | A matched invoice reserves its amount on the PO, so two invoices can never pass against the same balance. |
| P6 | **Doubt goes to a human** | When evidence is weak (low confidence, near-duplicate, inferred PO), the invoice is held with the evidence, never auto-approved. |
| P7 | **Humans teach the system** | Analyst corrections update aliases, vendor profiles and schema hints. They never silently change past decisions. |
| P8 | **One click per decision** | Any manual action (send for processing, approve, supersede, re-run) is a single click with a reason code. |

## 2. Toolchain and when each tool runs

The pipeline escalates from free to paid and from deterministic to probabilistic, so most invoices never touch the LLM.

| Order | Tool | Job | Runs when | Never used for |
| --- | --- | --- | --- | --- |
| 1 | **Text-layer parser** (pdfplumber) | Read words with x/y positions from digital PDFs; alias + position + shape scoring for each field | Always first, if the PDF has a text layer (> 20 characters on page 1) | Scans; decisions |
| 2 | **Sarvam Parse** | Full text and tables as markdown | Only on demand: analyst clicks *View raw text*, or a field outside the schema is needed | Field extraction on every invoice (Extract already reads the page) |
| 3 | **Sarvam Extract** | Schema-driven fields with per-field confidence and page bounding boxes; missing fields return null | Scans, or Tier 1 missed a required field or scored it below 0.85 | Decisions |
| 4 | **JEV** (validation engine) | Deterministic checks on the extracted JSON: types, formats, arithmetic, cross-field rules, business rules | Always, on every extraction result | Reading the document |
| 5 | **Low-end LLM (via OpenRouter)** | Narrow, bounded questions with a fixed answer set (see below) | Only when steps 1–4 leave a specific ambiguity unresolved | Approving, rejecting, inventing values, calculating totals |

**Assumption to confirm:** JEV is treated here as the deterministic validation and rules layer that runs on extracted JSON. If it is something else, only this row and the rule engine section change.

### Where the low-end LLM is allowed

Each call has a fixed prompt, a closed answer set, and a deterministic fallback if the answer is invalid or confidence is low. Output is advisory: it adjusts a score or a label, then rules decide.

| Use | Question asked | Allowed answers | Fallback if unclear |
| --- | --- | --- | --- |
| Document type tie-break | Is this an invoice, credit note, statement, quote or remittance? | One enum value | Exception `DOC_TYPE_UNCLEAR` |
| Line-item equivalence | Do "Linehaul CHI-DAL" and "Line haul Chicago to Dallas" describe the same charge? | yes / no / unsure | Fuzzy string score only |
| Charge classification | Is this line a base rate, fuel surcharge, detention, lumper, accessorial, tax or other? | One enum value | `other`, flagged |
| Revision cue | Does the text say this replaces or corrects an earlier invoice? | yes + referenced number / no | Keyword match only |
| Vendor email draft | Write a polite request listing these exact missing fields | Text, reviewed by the analyst before sending | Fixed template |

### Extraction cost control

- Cache every extraction by file hash; the same bytes are never sent twice.
- Record tier and cost per invoice; show average cost per invoice on the Overview.
- Sarvam limits: one job per invoice (multiple files in a request merge into one result); rate limit 30 requests/min on pay-as-you-go; queue and retry with backoff.
- Offline fallback: Docling (local, open source) if Sarvam is unreachable, with confidence capped so the invoice goes to Data review.

### Intake: Gmail connection

Invoices arrive through a Gmail connection to the AP mailbox (for example `ap-invoices@client.com`); analyst uploads from the dashboard join the same pipeline.

| Item | Design |
| --- | --- |
| Connection | Gmail API with OAuth on the AP mailbox; scopes to read messages, change labels and create drafts (no permission to send) |
| New mail | Gmail push notifications, with a 1-minute poll as a backup if a notification is missed |
| What is pulled | Sender, subject, body, received time, message ID, thread ID, every attachment |
| No double processing | Gmail message ID + attachment hash stored; a message already seen is skipped |
| Labels written back | `AP/Received`, `AP/Approved`, `AP/Needs review`, `AP/Rejected`, `AP/Duplicate`, so the mailbox shows status too |
| Replies to vendors | Created as **Gmail draft replies in the vendor's original thread**; the analyst reviews and clicks send |
| Demo | A test Gmail inbox; send PDFs to it during the interview and watch them appear in the Inbox tab |

### Model access: OpenRouter

The low-end LLM is called through OpenRouter, so the model can be swapped from the Rules tab without code changes.

| Setting | Value |
| --- | --- |
| Model | One small, low-cost model chosen by the admin, plus one fallback model |
| Call style | Temperature 0, JSON answer against a fixed schema, 10 s timeout, small token limit |
| What is sent | Only the short text needed for the question (two line descriptions, a paragraph of the email); never the whole PDF or bank details |
| Invalid answer | Answer outside the allowed set, timeout or error → the deterministic fallback in the table above |
| Logging | Prompt, answer, model, tokens and cost stored on the run step, visible in the pipeline view |

## 3. Invoice lifecycle

Each invoice holds exactly one status at a time, and every status change is an event row with who, when and why.

&#91;embedded content: invoice status lifecycle · 9 states\]

The approval gate re-runs the duplicate and PO-balance checks at the moment of approval, because another invoice may have arrived or been approved while this one waited in a queue.

| Status | Meaning | Who acts next | Exit |
| --- | --- | --- | --- |
| Received | Email or upload stored; file hash computed | System | Extracting, or Duplicate review on hash match |
| Queued | Analyst upload waiting for *Send for processing* (optional hold) | Analyst, one click | Extracting |
| Extracting | Tier 1, then Sarvam Extract if needed | System | Validating, Data review, Extraction failed |
| Extraction failed | Parser or API error after retries | Analyst: retry or upload a better file | Extracting |
| Data review | A required field is missing or below threshold | Analyst fixes fields | Validating (re-run) or Rejected |
| Validating | JEV and business rules running | System | Approval gate, Exception, Duplicate review, Rejected |
| Exception | A business rule failed; evidence attached | Analyst decides | Approval gate, Rejected, Duplicate review |
| Duplicate review | Member of a duplicate group (score 60 or more); pulled out of processing together with every other member, earlier ones included; PO money frozen | Authorised analyst chooses which to keep | Kept: PO match (S10) with a fresh run; not kept: Duplicate or Superseded |
| Approval gate | Final duplicate and balance re-check, PO lock taken | System | Approved, Exception or Duplicate review |
| Approved | Reservation moves to billed; ready to pay | Finance system | Posted / Paid |
| Rejected | Vendor email drafted with exact reasons | Analyst sends | Closed; a resent invoice starts fresh |
| Duplicate | A copy the analyst chose not to keep; linked to the kept invoice; never paid | None | Closed (reopen allowed with reason) |
| Superseded | Replaced by a corrected invoice; reservation released | None | Closed |
| On hold (manual) | Analyst paused it (e.g. awaiting vendor reply) | Analyst | Any earlier stage |

Reservations follow status: created when the invoice is matched to a PO, frozen while in Duplicate review, released on Rejected, Duplicate or Superseded, converted to billed on Approved.

## 4. Pipeline stages

Fourteen stages (S0–S13) run in a fixed order; each writes one event row and can be re-run on its own from the dashboard. A stage either passes, adds a warning, or stops the run with a status and a rule ID.

| # | Stage | Tool | What it does | Stops with |
| --- | --- | --- | --- | --- |
| S0 | **Intake** | System | Store original file, sender, subject, received time, channel (email / analyst upload); one record per attachment | `INTAKE_UNSUPPORTED_FILE`, `INTAKE_EMPTY_FILE` |
| S1 | **File checks** | System | MIME type, size, page count, password, corruption, virus scan result; split ZIPs | `FILE_ENCRYPTED`, `FILE_CORRUPT`, `FILE_TOO_LARGE` |
| S2 | **Exact duplicate (hash)** | System | SHA-256 of bytes against all past files; a match puts both files in a duplicate group | `DUP_EXACT_FILE` → Duplicate |
| S3 | **Document triage** | Text layer + rules, LLM tie-break | Text layer present? Digital vs scan; page count; document type (invoice, credit note, statement, quote, remittance); multiple invoices in one file | `DOC_NOT_INVOICE`, `DOC_MULTI_INVOICE` (split, then each child restarts at S2) |
| S4 | **Extraction** | Tier 1 parser → Sarvam Extract → Docling fallback | Fields with value, confidence, source (page + bbox), extractor used, cost | `EXTRACTION_FAILED` |
| S5 | **Normalisation** | JEV | Dates to ISO, amounts to decimal, currency code, invoice and PO numbers to canonical form, vendor name cleaned, charge type per line | Warnings only |
| S6 | **Completeness and confidence** | JEV | Required fields present and above threshold | Data review: `MISSING_<FIELD>`, `LOW_CONF_<FIELD>` |
| S7 | **Arithmetic** | JEV | Lines sum to subtotal; subtotal + tax + fees = total; qty × rate = line amount; tax treatment (separate / embedded / none) | `MATH_LINES_SUBTOTAL`, `MATH_TOTAL`, `MATH_LINE` |
| S8 | **Vendor** | JEV + vendor master | Exact, alias or fuzzy match; active, not blocked; remit-to and bank details unchanged | `VENDOR_UNKNOWN`, `VENDOR_BLOCKED`, `VENDOR_BANK_CHANGED` |
| S9 | **Field duplicate and near-duplicate** | JEV scoring, LLM for line equivalence | Score against every earlier invoice from the vendor, all statuses (section 5) | `DUP_CERTAIN`, `DUP_PROBABLE`, `DUP_POSSIBLE_REVISION` |
| S10 | **PO match** | JEV + PO table | Explicit PO, normalised PO, or inferred from vendor, amount, lanes and dates | `PO_NOT_FOUND`, `PO_AMBIGUOUS`, `PO_CLOSED`, `PO_EXPIRED`, `PO_VENDOR_MISMATCH` |
| S11 | **Tolerance and balance** | JEV + PO ledger | Reserve amount; compare with available balance and tolerance (section 6) | `PO_INSUFFICIENT_FUNDS`, `TOL_EXCEEDED`, `ACCESSORIAL_NOT_ON_PO` |
| S12 | **Policy checks** | JEV | Invoice date sanity, currency, tax-exempt vendor charging tax, payment terms vs PO terms, amount above approval limit | `DATE_FUTURE`, `DATE_STALE`, `TAX_ON_EXEMPT`, `APPROVAL_LIMIT` |
| S13 | **Approval gate** | System, PO row lock | Re-run S9 and S11 against the latest data; take the PO lock; commit decision | Exception, or Duplicate review if a new match appeared |

Required fields (missing or low confidence sends the invoice to Data review): vendor name, invoice number, invoice date, total amount, currency. PO number is *strongly expected*: when missing, S10 tries inference before raising `PO_NOT_FOUND`.

Confidence thresholds per field (tunable on the Rules tab): invoice number 0.90, total 0.90, invoice date 0.85, vendor 0.85, PO number 0.85, line items 0.80. A Tier 1 value that passes its shape check *and* reconciles arithmetically is raised to 0.95.

### Fields extracted from every invoice

The same schema drives the text-layer parser and the Sarvam Extract call; each field comes back with value, confidence and source location. **R** = required (missing or low confidence sends the invoice to Data review), **E** = expected (missing adds a warning or triggers inference), **O** = optional.

**Document and header**

| Field | Level | Used by |
| --- | --- | --- |
| Document type (invoice, credit note, statement, quote, reminder) | R | Triage |
| Invoice number | R | Duplicates, matching, audit |
| Invoice date | R | Duplicates, policy, due date |
| Currency | R (default USD if a US vendor shows `$`) | Tolerance, policy |
| Total amount due | R | Arithmetic, tolerance, duplicates |
| Due date and payment terms (Net 30, 2/10 Net 30) | E | Payment scheduling |
| Revision wording ("revised", "replaces INV-…") and referenced invoice no. | O | Duplicates |
| Credit note: referenced original invoice no. | R for credit notes | Credit matching |

**Parties**

| Field | Level | Used by |
| --- | --- | --- |
| Vendor name | R | Vendor match |
| Vendor address, phone, email | E | Vendor match (fallback) |
| Vendor tax ID (EIN) | O | Vendor match |
| Remit-to name and address | E | Fraud check, factoring |
| Bank details on invoice (stored masked, last 4 digits only) | O | `VENDOR_BANK_CHANGED` |
| Bill-to entity and address | E | Wrong-entity check |
| Customer account or reference no. | O | PO inference |

**Purchase order and shipment**

| Field | Level | Used by |
| --- | --- | --- |
| PO number | E (inferred if missing) | PO match |
| PRO, BOL, load, shipment, container, booking numbers | E | Duplicates (DUP-04), PO inference |
| Service dates (pickup, delivery, period billed) | E | PO validity, recurring billing |
| Origin and destination (lane) | O | PO inference |
| Mode and equipment (truck, rail, air, ocean; trailer type) | O | Reporting |
| Weight, pieces, miles | O | Rate checks |

**Line items (array)**

| Field | Level | Used by |
| --- | --- | --- |
| Description | E | Charge type, duplicates |
| Quantity and unit (load, mile, hour, gallon, cwt) | O | Rate check |
| Unit price | O | Rate check |
| Line amount | E | Arithmetic, tolerance |
| Line tax rate and tax amount | O | Tax treatment |
| Freight reference and service date on the line | O | Duplicates, split billing |

**Totals**

| Field | Level | Used by |
| --- | --- | --- |
| Subtotal | E | Arithmetic |
| Discounts and credits applied | O | Arithmetic |
| Each tax line: type (sales, excise, other), rate, amount | O | Tax treatment |
| "Tax included" statement | O | Tax treatment (supporting evidence) |
| Amount already paid, balance due | O | Arithmetic, payable amount |

Derived by the system, not read from the PDF: charge type per line, tax treatment, net amount, normalised invoice and PO numbers, and the vendor ID.

### Itemised vs bundled lines

Example first: invoice A lists *Linehaul $9,000 · Fuel surcharge $620 · Detention $250*; invoice B shows one line, *Freight services per PO-5521, $9,870*; invoice C lists *Linehaul $9,000* plus *Accessorials $870* with no breakdown. All three total $9,870 and each takes a different path.

| Pattern | How it is detected | What the pipeline does |
| --- | --- | --- |
| **Itemised** (A) | Two or more lines with amounts, and lines sum to the subtotal (or total) within $1 | Full line checks: charge type per line, rate vs PO, accessorial caps (TOL-05, TOL-06), line overlap for duplicates |
| **Bundled** (B) | No line table, or a single line equal to the total | Treated as one line of type *bundled*; header-level tolerance only (TOL-01 to TOL-04); line checks marked *not applicable* with a note `BUNDLED_INVOICE`; duplicate score rescaled without line overlap |
| **Partly itemised** (C) | Some lines named, one lump line with a generic label ("accessorials", "misc", "other charges") | Named lines checked normally; the lump becomes type *unspecified accessorial* and goes through the accessorial cap; above the cap → Exception `ACCESSORIAL_UNSPECIFIED`, asking for a breakdown |
| **Rows that aren't charges** | Sub-headings, notes or shipment lines with no amount | Dropped before arithmetic and kept as notes |
| **Table spans pages** | Lines continue on page 2; subtotal on the last page | Merged in page order before the arithmetic check |

A bundled invoice is still auto-approvable when it is within the PO balance and every other rule passes. Two exceptions apply: when the PO has `requires_itemisation` set, or when the amount exceeds the PO's base rate (accessorials must be hidden inside), the invoice goes to Exception `BREAKDOWN_REQUIRED` with a drafted request to the vendor.

**Charge type per line** is assigned in this order: (1) a keyword dictionary maintained on the Rules tab ("fuel", "FSC" → fuel surcharge; "detention", "layover", "TONU", "lumper", "demurrage", "chassis" → accessorial types); (2) the vendor's past confirmed lines; (3) only if still unknown, the low-end LLM picks from the fixed list; (4) otherwise *other*, flagged.

### Embedded vs separate tax

Example first: invoice D shows lines $1,000 + Sales tax $80 = $1,080; invoice E shows lines totalling $1,080 and "includes $80 tax"; invoice F shows $1,080 and no tax at all.

The arithmetic decides; words like "tax included" only support it. Tests run in order, first at invoice level, then per line where a tax column exists:

| # | Test | Treatment | Net used for PO matching |
| --- | --- | --- | --- |
| T1 | Lines + tax lines = total | Separate (D) | Sum of lines |
| T2 | Lines = total, and a tax amount is stated | Embedded (E) | Total − tax |
| T3 | Lines = total, no tax stated, vendor not flagged as taxable | None (F) | Total |
| T4 | Per line: qty × unit price = amount | Line excludes tax | Line amount |
| T5 | Per line: qty × unit price × (1 + rate) = amount | Line includes tax | Line amount ÷ (1 + rate) |
| T6 | Tax amount ≠ net × stated rate (beyond $1) | — | Exception `TAX_RATE_MISMATCH` |
| T7 | "Tax included" stated but no amount or rate | Unknown | Data review: analyst enters the tax, or Exception if the vendor's usual rate is unknown |
| T8 | None of the above reconcile | — | Exception `MATH_TOTAL` |

The run view shows which test passed ("Tax: embedded, proven by T2: lines $1,080 = total, tax $80 stated"). The invoice is then compared with the PO on the same basis: net to net, or gross to gross when the PO's `amount_basis` is gross. Tax charged by a vendor flagged tax-exempt raises `TAX_ON_EXEMPT`. Duties and other pass-through government charges (common on customs broker invoices) are a separate charge type, not tax, and are checked against the PO's allowed charge types.

## 5. Duplicate groups and detection

When a new invoice scores 60 or more against any earlier invoice, the system does not choose between them: it pulls **every** invoice in the match out of processing into one *duplicate group*, freezes their PO money, and waits for an authorised analyst to decide which one continues. The earlier invoice is pulled out too, because the newer copy is often the correct one.

### Worked example

Monday: Acme sends `INV-1041`, 3 lines, $9,870, PO-5521, PRO 778812; it is sitting in Exceptions. Tuesday: a messier PDF, `Invoice 1041 (2)`, the same 3 lines plus a $450 detention line, total $10,320.

| Signal | Monday vs Tuesday | Points |
| --- | --- | --- |
| Invoice number (normalised) | 1041 = 1041 | 30 |
| Freight reference (PRO / BOL / load no.) | 778812 = 778812 | 20 |
| Line-item overlap | 3 of 4 lines match (75%) | 18 |
| Amount relation | Difference ($450) equals the added line | 10 |
| PO number | PO-5521 = PO-5521 | 10 |
| Invoice date | 1 day apart | 5 |
| **Score** |  | **93 → Probable duplicate** |

Result: both invoices leave their queues and appear together as group **DG-0042** in the Duplicates tab. Neither can be approved anywhere else until an analyst resolves the group.

### What happens when a match is found

1. The new invoice is scored against earlier invoices (S2 on arrival, S9 after extraction, S13 at the approval gate).
2. A score of 60 or more, or a hard rule, creates a duplicate group, or adds the new invoice to the group its match already belongs to.
3. Every member is pulled out of processing, whatever stage it is at, and its status becomes **Duplicate review**. Its run is marked *paused for duplicate review*, not failed.
4. PO money: the group holds **one** reservation equal to its largest member's amount; the other members' reservations are frozen. The PO is neither double-counted nor starved.
5. The group appears in the Duplicates tab with all members side by side; approve buttons for its members are disabled on every other screen.
6. The analyst resolves the group. Each kept invoice re-enters at S10 (PO match) with a fresh run; each discarded one closes, linked to the kept one.

### Effect on the earlier invoice, by its status

| Earlier invoice is… | Effect when the group forms |
| --- | --- |
| Received, extracting or validating | Run stopped at its current stage; resumes from S10 if kept |
| In Data review or Exception | Moved into the group; its open issue stays attached and is shown in the group |
| Approved, not yet paid | Approval suspended and a payment hold sent to the finance system; analyst sees a red "payment held" banner |
| Paid | Cannot be pulled back; joins the group as a **locked** member so the analyst can compare and choose *pay difference* or *discard new* |
| Rejected, Duplicate or Superseded | Shown as reference only; not reopened unless the analyst chooses to |

### Analyst authority: resolution options

The system shows a suggestion with its reason ("Keep newer: it says *revised* and adds one line") but never applies it on its own.

| Option | Effect | Typical when |
| --- | --- | --- |
| **Keep newer** | Newer continues from S10; older → Superseded, reservation released | Vendor corrected a mistake |
| **Keep older** | Older continues from S10; newer → Duplicate | Newer is a resend or a worse copy |
| **Keep newer, pay difference only** | Older stays paid; newer approved for the delta only ($450), linked | Older already paid |
| **Keep both (not duplicates)** | Both continue from S10; the pair is remembered and never grouped again | Two genuine invoices that look alike |
| **Discard all, request one clean invoice** | All → Rejected; one vendor email listing the conflict | Vendor sent conflicting versions |
| **Keep selected** (groups of 3+) | Analyst ticks which members continue | Several resends and a revision |

### Authorisation rules

| Rule | Detail |
| --- | --- |
| Who may resolve | Users with the *Duplicate resolver* permission (AP analysts and leads by default) |
| Reason required | Every resolution needs a reason code (vendor confirmed revision, identical resend, separate shipments, …) plus optional note |
| Second approver | Required when the group total exceeds $25,000, when a paid member is involved, or when *Keep both* is chosen on a score of 85 or more |
| Segregation of duties | The person who uploaded a member cannot be its only resolver |
| Reversal | An AP lead can reverse a resolution the same day; the group re-forms and reservations are restored |
| Audit | Resolution, chosen member, discarded members, reason, approver and time are logged |

**Exact copies** (same file hash) also form a group, so nothing disappears without an analyst seeing it; the group is pre-set to *keep earliest* and needs one click. An admin can switch on auto-collapse for exact copies on the Rules tab (off by default).

### How the score is calculated

**Step 1: normalise both invoices**

| Field | Normalisation |
| --- | --- |
| Invoice number | Uppercase; strip spaces, `- / . # _`; strip prefixes `INV`, `INVOICE`, `NO`, `BILL`; strip leading zeros; drop copy markers `(2)`, `COPY`, `DUP`, `REPRINT`; keep a separate *suffix* (`A`, `R`, `REV`, `-1`) |
| Confusables key | A second key with `O→0`, `I/L→1`, `S→5`, `B→8`, `Z→2` for OCR misreads |
| Amounts | Decimal, 2 places; net and gross both kept |
| Line descriptions | Lowercase, strip punctuation and stop words, expand abbreviations (`lh`→linehaul, `fsc`→fuel surcharge, `det`→detention) |
| Freight references | PRO, BOL, load, shipment, container and booking numbers pulled into their own normalised set |
| Vendor | Resolved vendor ID; for unknown vendors, cleaned name + remit-to address |

**Step 2: pick the candidates to compare against**

An earlier invoice is a candidate if it has the same vendor ID, **or** shares a freight reference, **or** (for unknown vendors) the same remit-to address. All statuses count, including paid. Look-back is 18 months.

**Step 3: hard rules (score set to 100)**

| Rule | Condition |
| --- | --- |
| DUP-01 | Same file hash |
| DUP-02 | Same vendor + same normalised invoice number + same total + same suffix |
| DUP-03 | Same vendor + same normalised invoice number, different total, lines or suffix (likely revision) |
| DUP-04 | Same freight reference already billed for the same charge type, by any vendor (carrier and factoring company both billing) |

**Step 4: score each signal**

| Signal | How it is measured | Points |
| --- | --- | --- |
| Invoice number | Edit distance between normalised numbers; suffix and confusables checked separately | Exact 30 · suffix or copy variant 24 · 1 edit or confusable 20 · 2 edits 10 · else 0 |
| Freight reference | Any shared normalised PRO / BOL / load / container no. | 20 |
| Line-item overlap | Lines paired when description similarity ≥ 0.85, quantity equal and unit price within 1%; similarity 0.60–0.85 goes to the low-end LLM (yes = match, unsure = half). Overlap = matched pairs ÷ the larger line count | ≥ 90%: 25 · 70–89%: 18 · 50–69%: 10 |
| Amount relation | Gap = \|A − B\| ÷ larger total; also whether the gap equals the sum of unmatched lines (± $1) | Equal 15 · gap ≤ 2%: 10 · gap = unmatched lines: 10 (higher of the two) |
| PO number | Same normalised PO | 10 |
| Invoice date | Days apart | Same day 8 · ≤ 7 days 5 · ≤ 30 days 2 |
| Revision wording | "revised", "corrected", "amended", "replaces", "supersedes", "credit and rebill" on either document | 5 |
| Channel | Same sender address and attachment name stem | 3 |

A signal is *available* only when both invoices have that field above its confidence threshold.

**Step 5: combine**

```latex
\text{score} = \min\left(100,\; \frac{\sum \text{points earned}}{\min(100,\ \sum \text{max points of available signals})} \times 100\right)
```

With every signal available the maximum is 116 points, so the score is simply the points earned, capped at 100. When signals are missing, the score is scaled up to what could be measured. Example: no invoice number and no freight reference leaves 66 available points; 40 earned gives a score of 61.

**Step 6: guards against false alarms**

- At least two signals must earn points, and at least one must be an identity signal (invoice number, freight reference, or line overlap ≥ 70%). Otherwise the label is at most *Similar*.
- Vendors flagged *recurring billing* (weekly rent, dedicated fleet) score 0 on amount and date unless the billing period also matches.
- Credit notes are compared only with the invoice they reference.
- Pairs an analyst marked *Keep both* are never grouped again.

**Step 7: thresholds**

| Score | Label | Outcome |
| --- | --- | --- |
| 100 (hard rule) | Certain | Group formed; exact copies pre-set to *keep earliest* |
| 85–99 | Probable duplicate | Group formed; all members pulled out |
| 60–84 | Possible duplicate | Group formed; all members pulled out |
| 40–59 | Similar | Note on the invoice; no group; processing continues |
| < 40 | None | Nothing shown |

Thresholds, weights and the second-approver amount are edited on the Rules tab and versioned; each group records the versions that formed it.

### Legitimate look-alikes the score must not punish

| Case | Guard |
| --- | --- |
| Weekly or monthly fixed charges | *Recurring billing* vendor flag (step 6) |
| Split billing on one PO (3 invoices, different lines) | Low line overlap and different freight references keep the score under 60 |
| Fuel surcharge invoices billed separately per load | Different PRO numbers; line overlap scored per load |
| Credit notes | Compared only with the referenced invoice |

## 6. PO matching, ledger and tolerance

An invoice is checked against the PO's **available** balance (approved minus billed minus reserved), not its face value, and passes only within tolerance: by default the lower of 2% and $500 over the available amount.

### PO matching order

| Step | Method | Confidence | If it fails |
| --- | --- | --- | --- |
| M1 | PO number on the invoice, exact | High | M2 |
| M2 | PO number normalised (strip `PO`, spaces, leading zeros; OCR confusables) | High | M3 |
| M3 | PO number appears in a reference field ("Ref", "Customer ref", "Order") | Medium | M4 |
| M4 | Inferred: one open PO for this vendor whose available balance covers the amount and whose dates cover the service dates; lanes or freight references match where stored | Medium; shown as *inferred* | `PO_NOT_FOUND` |
| — | Several POs fit M4 | — | `PO_AMBIGUOUS`: analyst picks; candidates ranked |

An inferred PO can never be auto-approved on the first invoice from that vendor; after an analyst confirms, the vendor profile can allow it.

### PO ledger

| Column | Meaning |
| --- | --- |
| Approved amount | PO value, net or gross per `amount_basis` |
| Reserved | Sum of invoices matched but not yet decided |
| Billed | Sum of approved invoices |
| Available | Approved − billed − reserved (computed, never stored) |
| Status | Open, Partially billed, Fully billed, Closed, Cancelled, Expired |
| Valid from / till | Service-date window |
| Tolerance override | Optional per-PO % and $ cap |
| Allowed charge types | Base rate, fuel surcharge, detention, lumper, etc.; anything else is an accessorial not on the PO |

Every ledger movement is a row (reserve, release, bill, reverse) with invoice ID, amount and actor, so the balance can be rebuilt and audited.

### Tolerance rules

| Rule | Check | Outcome |
| --- | --- | --- |
| TOL-01 | Invoice net ≤ available | Pass |
| TOL-02 | Over available by ≤ tolerance (default min(2%, $500)) | Pass with note `WITHIN_TOLERANCE` |
| TOL-03 | Over available by more than tolerance | Exception `TOL_EXCEEDED`, line-level diff shows which charges caused it |
| TOL-04 | Available is zero or PO fully billed | Exception `PO_INSUFFICIENT_FUNDS` |
| TOL-05 | Line charge type not on the PO's allowed list | Exception `ACCESSORIAL_NOT_ON_PO` if it exceeds its own cap (default $250 or 5% of the invoice), otherwise note |
| TOL-06 | Unit rate differs from the PO rate | Exception `RATE_MISMATCH` beyond 1% |
| TOL-07 | Cumulative tolerance: total billed on the PO exceeds approved by more than the tolerance, even if each invoice passed | Exception `PO_CUMULATIVE_OVERRUN` |

TOL-07 closes a common gap: a vendor billing 1.9% over on each of five invoices would otherwise pass every single check.

### Tax normalisation (before tolerance)

Tax is normalised before this check (section 4, *Embedded vs separate tax*), so the invoice is compared net to net, or gross to gross when the PO's `amount_basis` is gross.

## 7. Edge case catalogue

The catalogue holds 64 cases across 11 groups; each maps to one rule ID, one outcome and one analyst action, and none ends without a visible status. The four marked ★ are the showcase cases for the interview demo.

Outcome key: **A** approve · **A+n** approve with note · **DR** Data review · **EX** Exception · **RJ** Reject and request a corrected invoice · **DU** Duplicate (copy not kept) · DG duplicate group: every copy held for an analyst to choose · **F** Failed, retry.

### 7.1 File and intake

| ID | Scenario | Detection | Outcome | Analyst action |
| --- | --- | --- | --- | --- |
| E01 | Email with no attachment, invoice in the email body | No file; body has amount words | EX `NO_ATTACHMENT` | Ask for PDF, or convert body to PDF and reprocess |
| E02 | Attachment is Word, Excel or HTML | MIME check | RJ `INTAKE_UNSUPPORTED_FILE` | Vendor resends as PDF |
| E03 | Password-protected PDF | Open fails with encryption flag | RJ `FILE_ENCRYPTED` | Vendor resends unlocked |
| E04 | Corrupt or zero-byte file | Parse fails / size 0 | RJ `FILE_CORRUPT` | Vendor resends |
| E05 | One email, several invoice PDFs | Several attachments | Each becomes its own invoice | — |
| E06 | Email also carries POD, BOL or rate confirmation | Triage classifies each file | Supporting docs attached to the invoice, not processed as invoices | — |
| E07 | ZIP attachment | Extension + MIME | Unzipped; each file restarts at S1 | — |
| E08 | Same invoice forwarded internally by an employee | Sender domain internal + hash or DUP-02 match | DG with the original | — |
| E09 | Very large file (> 20 pages) | Page count | EX `FILE_TOO_LARGE` or split via Sarvam Split | Confirm split |
| E10 | Analyst uploads a file already received by email | Hash / DUP-02 | DG with the email copy; analyst keeps one | — |

### 7.2 Document type

| ID | Scenario | Detection | Outcome | Analyst action |
| --- | --- | --- | --- | --- |
| E11 | Vendor statement (list of open invoices) | Doc type; many invoice numbers, "balance forward" | EX `DOC_NOT_INVOICE` | Archive; optionally reconcile |
| E12 | Quote or pro-forma | Doc type; "quote", "estimate", "pro forma" | RJ `DOC_NOT_INVOICE` | — |
| E13 | Credit note | Doc type; negative total; "credit memo" | Separate path: linked to the original invoice; reduces billed amount | Confirm link |
| E14 | Payment reminder / dunning letter | "Past due", "reminder"; references an invoice number | Not a new invoice; linked to the original | Check status of original |
| E15 | Several invoices in one PDF | Several invoice numbers or page-level totals | Split into children; each restarts at S2 | Confirm split |
| E16 | Invoice + statement in one PDF | Triage per page | Invoice pages processed, rest attached | — |

### 7.3 Extraction quality

| ID | Scenario | Detection | Outcome | Analyst action |
| --- | --- | --- | --- | --- |
| E17 | Scanned PDF, no text layer | < 20 characters on page 1 | Sarvam Extract (tier 2) | — |
| E18 | Scan with a bad embedded OCR layer | Tier 1 values fail shape checks | Escalate to Sarvam | — |
| E19 | Blurry, skewed or faxed scan | Field confidence below threshold | DR `LOW_CONF_<FIELD>` | Read from PDF, type value, re-run |
| E20 | Handwritten amendments over printed total | Two totals found, disagreeing | DR `CONFLICT_TOTAL` | Pick the valid total |
| E21 | Two candidate invoice numbers (header and footer differ) | Two high-scoring candidates | DR `AMBIGUOUS_INVOICE_NO` | Pick one |
| E22 | Line items in a table spanning pages | Lines on several pages; subtotal on last | Merged before arithmetic | — |
| E23 | Bundled charges, no line items | Total only | A+n if total ≤ PO available; line checks skipped and noted | — |
| E24 | Rotated or landscape pages | Text direction | Normalised before extraction | — |
| E25 | Sarvam timeout or rate limit | API error | Retry 3× with backoff → Docling fallback → F `EXTRACTION_FAILED` | Retry |

### 7.4 Missing or invalid data

| ID | Scenario | Detection | Outcome | Analyst action |
| --- | --- | --- | --- | --- |
| E26 ★ | No invoice number | Null after tier 1 and 2 | RJ `MISSING_INVOICE_NO`; vendor email drafted listing missing fields | Send email |
| E27 | No invoice date | Null | RJ `MISSING_INVOICE_DATE` | Send email |
| E28 | No total, only line items | Total null, lines present | DR: computed total proposed, never auto-filled | Confirm |
| E29 | No vendor name, logo only | Vendor null; remit-to or sender domain matches vendor master | DR with suggested vendor | Confirm |
| E30 | Invoice number equals PO number | Shape rule | DR `INVOICE_NO_IS_PO` | Correct |
| E31 | Ambiguous date format (03/04/2026) | US vendor → MM/DD; checked against due date and terms | Note; DR if still ambiguous | Confirm |

### 7.5 Arithmetic and tax

| ID | Scenario | Detection | Outcome | Analyst action |
| --- | --- | --- | --- | --- |
| E32 | Lines don't sum to subtotal | JEV | EX `MATH_LINES_SUBTOTAL` | Correct extraction or reject |
| E33 | Rounding gap ≤ $1.00 | JEV | A+n `ROUNDING` | — |
| E34 | Tax embedded in amounts | Section 6 tests | Normalised to net | — |
| E35 | Tax-exempt vendor charges tax | Vendor flag + tax > 0 | EX `TAX_ON_EXEMPT` | Reject or accept |
| E36 | Discount or early-pay terms (2/10 net 30) | Terms parsed | Due date and discount date stored; note | — |
| E37 | Negative line inside a positive invoice (credit applied) | Line amount < 0 | A+n; credit line shown in diff | — |

### 7.6 Vendor

| ID | Scenario | Detection | Outcome | Analyst action |
| --- | --- | --- | --- | --- |
| E38 | Unknown vendor | No match | EX `VENDOR_UNKNOWN` | Add to master (separate approval) or reject |
| E39 | Name variant ("Acme Trucking LLC" vs "ACME Truck Lines") | Alias / fuzzy ≥ 0.90 | Pass, alias suggested | Confirm alias once |
| E40 | Blocked or inactive vendor | Vendor status | EX `VENDOR_BLOCKED` | — |
| E41 | Remit-to bank details differ from master | Compare bank / address | EX `VENDOR_BANK_CHANGED` (fraud control) | Verify with vendor by phone |
| E42 | Factoring company bills on the carrier's behalf | Notice of assignment; remit-to = factor | Pass if factor is on the carrier's record, else EX | Attach notice |

### 7.7 Purchase order

| ID | Scenario | Detection | Outcome | Analyst action |
| --- | --- | --- | --- | --- |
| E43 | PO number missing | Null | M4 inference; EX `PO_NOT_FOUND` if none | Pick PO |
| E44 | Several POs could fit | M4 > 1 | EX `PO_AMBIGUOUS` | Pick PO |
| E45 | PO belongs to another vendor | PO vendor ≠ invoice vendor | EX `PO_VENDOR_MISMATCH` | — |
| E46 | PO closed or cancelled | Status | EX `PO_CLOSED` | Reopen PO or reject |
| E47 | Service date after PO valid-till | Dates | EX `PO_EXPIRED` | Extend PO or reject |
| E48 | Invoice covers two POs | Two PO numbers on lines | Split allocation by line | Confirm split |

### 7.8 Amounts and tolerance

| ID | Scenario | Detection | Outcome | Analyst action |
| --- | --- | --- | --- | --- |
| E49 ★ | Split billing: invoice 3 of 3 tips the PO over | Available + tolerance | EX `PO_INSUFFICIENT_FUNDS` | Approve over-run, partial pay, or reject |
| E50 ★ | Accessorials (fuel, detention, lumper) beyond PO | TOL-05 | A+n within cap; EX above | Approve with reason |
| E51 | Five invoices each 1.9% over | TOL-07 | EX `PO_CUMULATIVE_OVERRUN` | — |
| E52 | Under-billing (invoice far below PO) | < 50% of available on a single-shipment PO | A+n `UNDER_BILLED` (possible partial or missing lines) | — |
| E53 | Amount above approval authority | Policy limit | EX `APPROVAL_LIMIT`, routed to a senior approver | Approve |

### 7.9 Duplicates (section 5)

| ID | Scenario | Detection | Outcome | Analyst action |
| --- | --- | --- | --- | --- |
| E54 | Identical PDF resent | DUP-01 | DG, pre-set to keep earliest | Confirm with one click |
| E55 ★ | Revised invoice: missed line or calc fix, messier layout | Score ≥ 85 | DG `DUP_PROBABLE`: both pulled out, side-by-side diff | Keep newer, keep older, or pay difference |
| E56 | Same shipment billed by carrier and factor | DUP-04 | DG via DUP-04 | Confirm which to pay |
| E57 | Copy arrives while original is still in Exception | Re-scan on approval + approval gate | DG: the later copy joins the earlier one's group and both leave Exceptions | Choose which to keep |

### 7.10 Dates and currency

| ID | Scenario | Detection | Outcome | Analyst action |
| --- | --- | --- | --- | --- |
| E58 | Invoice dated in the future | Date > today + 1 | EX `DATE_FUTURE` | — |
| E59 | Invoice older than 180 days | Date | EX `DATE_STALE` (late billing, check accruals) | — |
| E60 | Non-USD invoice (CAD, MXN) on a USD PO | Currency code | EX `CURRENCY_MISMATCH`; converted amount shown with rate date | Approve at rate |

### 7.11 Process and system

| ID | Scenario | Detection | Outcome | Analyst action |
| --- | --- | --- | --- | --- |
| E61 | Two invoices for one PO processed at the same moment | PO row lock at S11 and S13 | Second waits, then sees updated available | — |
| E62 | Analyst edits a field after a decision | Field change | Downstream stages invalidated; re-run required before any new decision | Re-run |
| E63 | Rule or threshold changed while invoices are queued | Rule version | Queued invoices use the new version; decided ones keep theirs | — |
| E64 | Approved invoice later found to be wrong | Analyst *Reverse* | Billed amount reversed in ledger; audit entry | Reason required |

## 8. Decision logic and explanations

The final outcome is the most severe outcome raised by any stage, and an invoice is auto-approved only when every condition in the checklist below holds at the approval gate.

### Severity order (highest wins)

1. **Duplicate** review (any match scoring 60 or more: every copy is held in a duplicate group until an analyst chooses)
2. **Rejected** (missing required data that only the vendor can supply, wrong document, unreadable file)
3. **Data review** (the system cannot trust a value it read)
4. **Exception** (data is trusted, a business rule failed)
5. **Approved with note** (passed, with warnings such as within tolerance or rounding)
6. **Approved**

Several exceptions on one invoice are all listed, ordered by severity, so the analyst fixes everything in one pass.

### Auto-approval checklist (all must hold)

- [ ] Every required field present and above its confidence threshold
- [ ] Arithmetic reconciles (or rounding gap ≤ $1.00)
- [ ] Vendor approved, active, bank details unchanged
- [ ] Duplicate score < 60 against all earlier invoices, re-checked at the gate
- [ ] PO matched by M1–M3, or by M4 for a vendor the analyst has cleared for inference
- [ ] Net amount ≤ available + tolerance; cumulative check passes
- [ ] No policy exception (dates, currency, approval limit, tax)

### Explanation format

Every decision carries a one-line headline, the rules that fired, and the evidence behind each, so a non-technical reader understands it without opening the run log.

| Part | Example |
| --- | --- |
| Headline | **Held: possible revision of INV-1041 (paid 3 Dec).** |
| Why | Same invoice number and PRO number; 3 of 4 lines identical; total differs by $450, exactly the new detention line. Score 93 / 100 (threshold 85). |
| Rules | `DUP_PROBABLE` (DUP v3), `ACCESSORIAL_NOT_ON_PO` (TOL-05 v2) |
| Evidence | Links to both PDFs with the matching fields highlighted; side-by-side line diff |
| Suggested action | Pay the $450 difference, or confirm as duplicate |
| Data quality | Invoice number read by Sarvam Extract, confidence 0.94; date by text layer, 0.97 |

### Vendor request (Rejected)

Generated from a fixed template; the low-end LLM may only smooth the wording, and the analyst sees it before sending.

> Subject: Invoice from Acme Trucking received 7 Dec – corrected copy needed
>
> We received your invoice dated 5 Dec 2026 for $9,870.00 but cannot process it because it has no invoice number. Please send a corrected invoice that includes an invoice number and our PO number (PO-5521). Reference: AP-2026-004812.

### Rejection and hold reasons: deterministic first

Every reason sentence is produced from a fixed template per rule, filled with values from the invoice, so the exact reason never depends on a model. The low-end LLM (via OpenRouter) is used only to join several reasons into one polite email; a check confirms every template sentence, amount and reference survived, otherwise the plain template email is used.

| Rule | Reason text (template) | Sent to |
| --- | --- | --- |
| `MISSING_INVOICE_NO` | "Your invoice dated {date} for {total} has no invoice number. Please resend it with an invoice number." | Vendor |
| `MISSING_INVOICE_DATE` | "Invoice {no} for {total} has no invoice date. Please resend it with the date of issue." | Vendor |
| `MISSING_TOTAL` | "We could not find a total amount due on invoice {no}. Please resend it with the total clearly shown." | Vendor |
| `INTAKE_UNSUPPORTED_FILE` | "The attachment {filename} is a {type} file. Please resend the invoice as a PDF." | Vendor |
| `FILE_ENCRYPTED` | "Invoice {filename} is password-protected. Please resend an unlocked PDF." | Vendor |
| `DOC_NOT_INVOICE` | "The document {filename} appears to be a {doc\_type}, not an invoice, so it has not been entered for payment." | Vendor |
| `PO_NOT_FOUND` | "Invoice {no} does not show a purchase order number and we could not match it to an open PO. Please resend it with our PO number." | Vendor |
| `BREAKDOWN_REQUIRED` | "Invoice {no} bills {total} as a single charge against PO {po} ({po\_base}). Please send an itemised invoice showing each charge." | Vendor |
| `MATH_TOTAL` | "On invoice {no} the lines add up to {lines\_sum} and tax to {tax}, but the total shown is {total}. Please send a corrected invoice." | Vendor |
| `TOL_EXCEEDED` | "Invoice {no} is {over\_amount} ({over\_pct}) above the remaining balance on PO {po}. Held for review." | Analyst |
| `PO_INSUFFICIENT_FUNDS` | "PO {po} has {available} left; invoice {no} is for {net}. Held for review." | Analyst |
| `DUP_PROBABLE` | "Invoice {no} matches {other\_no} ({other\_status}) with score {score}: {signals}. Both held in group {group}." | Analyst |
| `VENDOR_BANK_CHANGED` | "Remit-to bank details on invoice {no} differ from the vendor record. Verify by phone before approval." | Analyst |

Several reasons on one invoice are listed in severity order in a single email. Vendor emails are created as Gmail draft replies in the original thread; nothing is sent until an analyst clicks send, and the sent text is stored on the invoice.

## 9. Data model

Sixteen tables hold everything; current values live on the invoice, while every change lives in append-only event, ledger and audit tables so any decision can be rebuilt.

| Table | Key columns | Purpose |
| --- | --- | --- |
| `messages` | id, channel (email / upload), sender, subject, received\_at, uploaded\_by | One row per email or analyst upload |
| `files` | id, message\_id, file\_hash (unique), storage\_path, mime, pages, has\_text\_layer | Original file, kept forever |
| `invoices` | id, file\_id, parent\_invoice\_id (split), status, vendor\_id, invoice\_no, invoice\_no\_norm, invoice\_suffix, invoice\_date, currency, subtotal, tax, total, net\_amount, tax\_treatment, po\_id, po\_match\_method, decision, decision\_reason, rule\_version\_set | Current state of each invoice |
| `invoice_fields` | invoice\_id, field, value, confidence, source\_page, bbox, extractor, edited\_by, edited\_at | Field values with provenance; edits create a new row, old one kept |
| `line_items` | invoice\_id, line\_no, description, description\_norm, charge\_type, qty, unit\_price, amount, freight\_ref | Lines for arithmetic, tolerance and duplicate overlap |
| `freight_refs` | invoice\_id, ref\_type (PRO, BOL, load, container), ref\_norm | Strong duplicate signal across vendors |
| `runs` | id, invoice\_id, trigger (auto, send-for-processing, re-run from Sn), started\_by, started\_at, ended\_at | One row per pipeline execution |
| `run_steps` | run\_id, stage, status, input\_json, output\_json, rule\_ids, rule\_versions, duration\_ms, cost | What each stage saw and did |
| `duplicate_matches` | invoice\_id, matched\_invoice\_id, score, signals\_json, resolution, resolved\_by | Every pair scored ≥ 40 and how it was settled |
| `vendors` | id, name, status, tax\_exempt, recurring\_billing, allow\_po\_inference, bank\_hash, remit\_to | Vendor master |
| `vendor_aliases` | vendor\_id, alias, source (analyst, import) | Name variants learned from corrections |
| `purchase_orders` | id, po\_no, po\_no\_norm, vendor\_id, approved\_amount, amount\_basis, valid\_from, valid\_till, status, tolerance\_pct, tolerance\_cap, allowed\_charge\_types | PO header |
| `po_ledger` | po\_id, invoice\_id, movement (reserve, release, bill, reverse), amount, actor, at | Source of truth for reserved, billed and available |
| `rules` | rule\_id, version, params\_json, active\_from, changed\_by | Thresholds and tolerances, versioned |
| `audit_log` | actor, action, object, before\_json, after\_json, reason\_code, at | Every human action |
| `duplicate_groups` | id, status (open, resolved, reversed), members, max\_score, held\_reservation, suggestion, resolution, kept\_invoice\_ids, resolved\_by, second\_approver, reason\_code, rule\_versions | One row per group of look-alike invoices and the analyst's choice |

Unique index on `(vendor_id, invoice_no_norm, invoice_suffix)` is deliberately *not* enforced, because revisions and look-alikes must be stored and scored, not blocked by the database.

## 10. Reliability, audit, metrics and open questions

The pipeline is built so that a crash, a retry or two simultaneous invoices can never pay twice or lose an invoice, and every number on the dashboard can be traced to rows.

### Reliability

| Practice | How |
| --- | --- |
| Idempotent stages | A stage keyed by (invoice, stage, input hash) returns its stored result if re-run with unchanged input |
| Durable queue | Each invoice is a job; a worker crash returns the job to the queue, never drops it |
| Retries with backoff | Sarvam and storage calls: 3 attempts, 2 s / 8 s / 30 s, then *Extraction failed* with the error shown |
| PO locking | Reserve and approve take a row lock on the PO, so two invoices can't spend the same balance |
| Gate re-check | Duplicate and balance checks repeat inside the approval transaction |
| Invalidation on edit | Changing a field marks every later stage stale; no decision until re-run |
| Versioned rules | Each run records the rule versions it used; changing a rule never rewrites past decisions |
| Cache by hash | Extraction results stored by file hash; demo and re-runs cost nothing |
| Original file immutable | Stored once by hash; edits change data, never the file |

### Audit trail

Every human action (send for processing, field edit, re-run, approve, reject, supersede, override, rule change) writes who, when, before, after and a required reason code. Reason codes are a fixed list (e.g. *vendor confirmed by phone*, *contract allows surcharge*, *extraction error corrected*) plus optional free text.

### Metrics (Overview tab)

| Metric | Definition |
| --- | --- |
| Touchless rate | Approved with no human action ÷ all decided |
| Exception rate | Invoices that entered Data review or Exception ÷ all decided |
| Duplicate catch | Invoices flagged DU or DUP\_PROBABLE and confirmed, with $ value prevented |
| Cycle time | Received → final decision, median and 90th percentile |
| Cost per invoice | Extraction cost by tier |
| Top exception codes and vendors | Where to fix things upstream |
| Extraction accuracy | Fields edited by analysts ÷ fields extracted, per vendor and per extractor |

### Learning loop

- An analyst correction to a field adds the label and position to the vendor profile and, if new, to the alias table that feeds both the Tier 1 parser and the Sarvam schema descriptions.
- A *Not a duplicate* resolution stores the pair; a *recurring billing* confirmation sets the vendor flag.
- Learned items are proposals shown on the Rules tab until an admin accepts them.

### Open questions

- What exactly is JEV in your stack? This doc assumes a deterministic JSON validation and rules layer.
- Tolerance policy: is min(2%, $500) acceptable, or does the client define per-category limits?
- Is the PO list maintained in this tool or imported from the client's ERP or a spreadsheet?
- Approval authority limits per analyst role.
- Retention period for original files (audit requirement, often 7 years).
