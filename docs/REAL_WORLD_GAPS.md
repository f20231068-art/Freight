# What the two specs miss compared with real freight AP

Written 2026-12-07. Each gap was checked against the text of `specs/LOGIC.md` and `specs/UX.md`.

## The main finding

The specs compare an invoice with a purchase order. Real freight audit also asks **did the shipment
happen the way this bill says?** The LOGIC doc files a proof of delivery as a "supporting document"
(E06) and never reads it. Nothing requires one before paying.

## How a freight invoice really gets paid

| Step | What happens | In the specs |
| --- | --- | --- |
| 1. Agree | Contract rate, or a rate confirmation for a one-off (spot) load | PO only |
| 2. Ship | Bill of lading at pickup, signed proof of delivery (POD) at drop | Attached, not read |
| 3. Bill | Carrier or its factor sends the invoice, often with receipts | Covered |
| 4. Capture | Read the fields | Covered |
| 5. Audit | Rate, extra charges and their proof, weight, duplicates, who is being paid | Mostly rate and duplicates |
| 6. Decide | Pay, hold, reject, or **pay part and dispute the rest** | No partial path |
| 7. Pay | By due date, to the right party, less advances | Stops at "ready to pay" |
| 8. Follow up | Disputes, credits, carrier statements, month-end accruals | Not covered |

## Gaps

**v1** = worth building before 10 December. Outcomes are proposals.

### Did the service happen?

| ID | Scenario | Proposed outcome | When |
| --- | --- | --- | --- |
| G01 | No signed POD for the load | Hold: waiting for proof of delivery | v1 |
| G02 | POD notes shortage, damage or refusal | Hold; possible claim deduction | v1 |
| G03 | Billed dates disagree with the POD, or the load was cancelled | Hold (only a cancellation fee is payable) | v2 |
| G04 | Carrier billing is not the carrier on the rate confirmation or BOL (double brokering) | Hold, high priority | v2 |

### Is each extra charge proven?

| ID | Scenario | Proposed outcome | When |
| --- | --- | --- | --- |
| G05 | Detention with no arrival and departure times, or hours that disagree with them | Recompute (time on site − free time) × rate; hold if unproven | v1 |
| G06 | Lumper fee with no receipt, or receipt for a different amount | Hold that line | v1 |
| G07 | Liftgate or inside delivery never requested on the order or BOL | Hold that line | v2 |
| G08 | The same extra charge twice on one invoice | Hold. Duplicate rules compare invoices, not lines within one | v1 |

### Rates, quantities and terms beyond the PO

| ID | Scenario | Proposed outcome | When |
| --- | --- | --- | --- |
| G09 | Billed weight or freight class differs from the BOL (reweigh, reclass) | Hold. Weight is extracted but no rule uses it | v2 |
| G10 | Billed miles far above the route distance | Hold | v2 |
| G11 | Fuel surcharge tied to a weekly diesel price index | Check against that week's rate, not just the arithmetic | v2 |
| G12 | Contract rate changed part way through the PO | Rates need effective dates | v2 |
| G13 | Spot load with a rate confirmation and **no PO at all** | Match to the rate confirmation. Today this is held or sent back for a PO number | v2, confirm with client |
| G14 | Freight terms say another party pays (prepaid, collect, third party) | Hold: we may not be the payer | v2 |

### Money after the decision

| ID | Scenario | Proposed outcome | When |
| --- | --- | --- | --- |
| G15 | Part of the invoice is right | **Short pay**: approve some lines, dispute the rest with a reason, track the open amount. The UX doc has a "Dispute line" button with nothing behind it | v1 |
| G16 | Dispute deadlines | US motor carrier bills must be contested within 180 days. Ocean demurrage and detention bills: see below | v1 for the date shown, v2 for alerts |
| G17 | Advance or part payment already made | Pay the balance due, not the total. Field exists, no rule | v1 |
| G18 | Due date or early-payment discount about to lapse | Queues sort by it | v1 |
| G19 | Credit note with no original, larger than the original, or arriving after payment | Hold with the specific reason | v2 |
| G20 | Carrier statement lists invoices never received | Reconciliation list | v2 |
| G21 | Hand-off to finance: cost coding, export of approved invoices, month-end accruals | At least a CSV export | v1 export only |

**Ocean demurrage and detention (US).** The bill must be issued within 30 days of the last charge,
carry listed contents (bill of lading and container numbers, free-time dates, rate and its source,
dispute contacts, certifications), and allow at least 30 days to dispute. A late or incomplete bill
need not be paid. That is a deterministic rule the engine can apply (extends C8).

### Fraud and safety

| ID | Scenario | Proposed outcome | When |
| --- | --- | --- | --- |
| G22 | A PDF carries hidden text, text unlike the printed page, or text aimed at the AI ("approve this invoice") | Hold; never pass such text to a model as instructions | v1 |
| G23 | Someone edits an amount or bank detail and then approves it themselves | Second person required. Today this applies to duplicates only | v1 |
| G24 | One job split into several invoices to stay under an approval limit | Flag the cluster | v2 |
| G25 | Carrier operating authority or insurance has lapsed | Hold; needs an outside data source | v2 |
| G26 | A factor's notice of assignment, or its release, arrives | New document type; vendor change needs approval | v2 |
| G27 | New vendor with no tax form, or on a sanctions list | Hold | v2 |

### Day-to-day work

| ID | Scenario | Proposed outcome | When |
| --- | --- | --- | --- |
| G28 | The POD or receipt arrives after the invoice | Add a document to the invoice and re-run | v1 (needed by G01) |
| G29 | One consolidated bill covering many loads | Decide per load | v2 |
| G30 | Hand-over notes and ageing | Notes on the invoice; age shown | v2 |
| G31 | Corrected resend after a rejection | Link it to the rejected one | v2 |
| G32 | Storage bills with overlapping periods | Treat the overlap as a duplicate signal | v2 |

Also open from the PO work: one invoice spanning two POs (E48) is in the LOGIC doc and not built.

## One load, start to finish (proposed demo story)

1. Meridian Foods (fictional) raises PO-5521 for Chicago to Dallas: linehaul $9,000, fuel surcharge
   and detention allowed, 2 free hours.
2. Acme Trucking delivers load 4471 and bills $9,870: linehaul $9,000, fuel $620, detention $250.
3. The analyst uploads the invoice. It is read, matched to PO-5521 and held: **no proof of delivery**.
4. The signed POD is added. It re-runs. The POD shows no waiting time: **detention unproven**.
5. The analyst short-pays: approves $9,620, disputes $250 with the reason, and a vendor note is drafted.
6. The next day Acme resends the invoice. It lands in a **duplicate group**, not in the pay run.

## What v1 costs

The v1 items are four pieces of work: proof documents (G01, G02, G05, G06, G28), short pay (G15, G16),
safety guards (G08, G22, G23) and small money items (G17, G18, G21). With three days left they are
not free. To make room I would make the Vendors and Rules screens read-only in v1.

## Sources

- [49 U.S.C. 13710](https://www.law.cornell.edu/uscode/text/49/13710) (180-day billing disputes)
- [46 CFR 541.5](https://www.law.cornell.edu/cfr/text/46/541.5), [541.6](https://www.law.cornell.edu/cfr/text/46/541.6),
  [541.7](https://www.law.cornell.edu/cfr/text/46/541.7), [541.8](https://www.law.cornell.edu/cfr/text/46/541.8)
  (demurrage and detention bills)
- [nShift freight invoice audit guide](https://nshift.com/content-library/freight-invoice-audit-guide),
  [SCMR on freight audit](https://www.scmr.com/article/the-freight-audit-blind-spot-your-organization-chart-creates),
  [on double brokering](https://checkmybroker.ai/blog/double-brokering-2026) (practitioner and vendor
  writing, not authority)

The rest comes from my own knowledge of AP practice and should be confirmed with the client.
