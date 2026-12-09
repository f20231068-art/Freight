# How an invoice goes from arrival to decision

Every invoice passes through the same 14 steps, in this order. A step either passes the invoice on,
**stops** it (rejected, held as a duplicate, or sent to Data review), or **adds a finding** that
holds it as an Exception at the end. Every step writes what it saw to the invoice's log (**Open
logs**). Nothing fails silently: if a step breaks, the invoice shows *Could not read this file* or *A
check failed*, with the reason, and **Try again**.

Who decides what:

- **Sarvam** reads the document: values, page text, which pages belong to which invoice, and where
  bank details are printed.
- **Gemini Decision 1** looks at page pictures: is there a signature or stamp, and which tax case
  applies under the tax rules.
- **Jev** answers narrow questions: is this a bill, is a missing number really missing, is this
  differently worded line the same as a PO line, which known vendor is this, and a second look before
  approval.
- **Code decides.** A model's answer can hold an invoice or stop a rejection. It can never approve an
  invoice that a code check failed.

The possible results:

| Result | Meaning | Where it appears |
| --- | --- | --- |
| Approved | Every check passed; the amount is billed to the PO | Approved |
| Exception | Held for a person: approve with a reason, reject, choose a PO, or fix and check again | Exceptions |
| Data review | A value was hard to read: a person compares it with the page and confirms | Data review |
| Duplicate (held) | Looks like another invoice: a person compares both side by side | Duplicates |
| Rejected | Cannot be paid as sent; a note for the vendor is prepared | Rejected |
| Superseded | A file that held several invoices, or the older of a replaced pair | Rejected, Superseded view |

## Step 0. The file arrives

There are two ways in.

**Uploaded.** Anyone drags one or more PDFs onto **Upload invoices** (up to 50 at once, 20 MB each).
They can be processed at once or left in the Inbox for **Process**.

**By email.** One Gmail inbox is read, read-only (the app cannot send, label or delete mail), when the
server starts and then every hour by default (5 minutes to 24 hours on Settings), or at once with
**Check now**.

- Only mail that arrives after the inbox was connected is imported, and each message only once.
- Mail from any sender is accepted. The sender is not verified, so use a dedicated inbox.
- Each message: up to 20 attachments. Word, Excel and zip files are left out as "not a PDF". Images
  are ignored (they are mostly signature logos). Files over 20 MB are left out and named.
- Each PDF is read by Sarvam first. If Sarvam says it is a quote, statement, credit note, reminder,
  rate confirmation, purchase order, bill of lading, proof of delivery, delivery receipt or packing
  list, or anything else with no amount due, **Jev is asked** whether it is in fact a bill. It is left
  out only if Jev is at least 70% sure it is not. Left-out files are named on the Inbox and in the
  audit log.
- A PDF that cannot be read is imported anyway, so the failure is visible.

Every arrival is written to the audit log: who uploaded it, or which email it came in.

## Step 1. File checks

| Problem | Result |
| --- | --- |
| Empty file | Rejected |
| Not a PDF | Rejected |
| Larger than 20 MB, or more than 20 pages | Rejected |
| Password-protected | Rejected |
| Cannot be opened | Rejected |

Each rejection prepares a note asking the vendor to resend. Otherwise the page count is recorded and
whether the PDF has text or is a scan.

## Step 2. Exact copy

If the very same file (same bytes, by SHA-256) was received before, the earlier reading is reused (no
second paid call) and the two are **held together as a certain duplicate** (rule DUP-01). A pair a
person has already said are not duplicates is never held again.

## Step 3. One invoice or several?

For a file of two pages or more, Sarvam says which pages belong to which invoice. If it finds two or
more different invoice numbers, the file is **split**: each invoice becomes its own entry and goes
through every step on its own, and the file itself is marked Superseded and never paid. Cover pages go
with the first invoice; backup pages go with the invoice before them.

If the split check cannot run, the invoice carries on and is held at the end: *Could not check whether
this file holds more than one invoice*.

## Step 4. Reading

**Sarvam extracts these values**, each with a confidence:

| Header | Each charge line |
| --- | --- |
| Document type, vendor name, invoice number, invoice date, PO number, currency, subtotal, tax total, total due, payment terms, bill-to name, shipment references (PRO, BOL, load, container), wording saying it replaces an earlier invoice, bank account number | Description, quantity, unit, unit price, amount |

- **Bank details** are never stored in full: only the last four digits, and a keyed fingerprint to
  notice a change of bank. They are masked in everything sent to Jev and blacked out of every picture
  sent to Gemini.
- **Receipt and backup pages.** If the charges do not add up to the total but page 1's alone do, for
  the same invoice number and total, page 1's charges are used. Receipts attached behind an invoice
  are not counted twice.
- **Before anything is rejected for being missing,** Jev reads the page text: if the document type is
  not "invoice", Jev is asked what it really is; if the invoice number or date was not read, Jev is
  asked whether one is printed.

**Then Gemini looks for a signature or stamp**, page by page, as pictures:

- A pen signature, initials, an inked company or approval stamp, or a typed sign-off naming a
  person or authority counts. Empty signature lines or labels with no name, logos, letterheads,
  contact names and handwritten notes do not.
- Any one page scoring 0.50 or more is enough.
- Every page at 0.25 or less: the invoice will be **rejected** at step 6, with a note asking for a
  signed, stamped or named copy.
- In between: *could not tell*, held for a person. If the check cannot run, or the bank details
  cannot be located to black them out (then nothing is sent), it is held too.
- `REQUIRE_SIGNATURE=false` turns this off.

If Sarvam cannot read the file at all, the invoice shows *Could not read this file* and **Try again**.

## Step 5. Tidying values and document type

Amounts become exact decimals (never floating point), dates are parsed, and the charge lines are
saved. Then the document type decides:

| Sarvam says | Jev says | Result |
| --- | --- | --- |
| Quote, estimate or pro forma | Quote, or not sure | **Rejected**: not an invoice |
| Quote, statement, credit note or reminder | A bill, at least 70% sure | Carries on, held at the end: *titled like a quote but Jev reads it as a bill* |
| Statement, credit note or reminder | Agrees, or not sure | Exception: not entered for payment |

## Step 6. Completeness

| Check | Result |
| --- | --- |
| No signature or stamp on any page (step 4) | **Rejected**, unless a person reopened it with "I can see the signature or stamp" |
| Signature unclear or not checked | Held at the end |
| No invoice number, and Jev is at least 70% sure none is printed | **Rejected** |
| No invoice date, and Jev is at least 70% sure none is printed | **Rejected** |
| Number or date missing, but Jev sees one, or is unsure | Data review: type it in |
| No vendor name read, and step 8's rules cannot identify the vendor from the page | Data review, showing Jev's suggestion if it has one |
| No total read | Data review |
| Vendor name below 70% confidence | Data review |
| Invoice number below 70% | Data review |
| Invoice date below 70% | Data review |
| Total below 70% | Data review |
| Charge lines below 70% | Data review |
| Date that cannot be understood | Data review |
| Invoice number equal to the PO number | Data review |

Step 8's vendor question is asked here, before completeness, so that a bill with only a logo can
still be identified. A vendor name or PO number that matches our own records exactly counts as certain, whatever
Sarvam's confidence. In Data review the person corrects or confirms the values; what they confirm is
treated as certain and the invoice is checked again from step 5.

## Step 7. Arithmetic and tax

**Arithmetic, within $1:**

- Each line: quantity × unit price must equal the line amount.
- Lines must add up to the subtotal, if one is printed.
- Lines + tax = total → tax **added on top** (or no tax). Amount before tax = total − tax.
- Lines = total and a tax amount is stated → tax **inside the prices**. Amount before tax = total −
  tax, and each item price is reduced in the same proportion before it is compared with a PO rate.
- Anything else → Exception: *Lines plus tax do not make the total*.

**Tax, against the [tax rules](TAX_RULES.md).** Gemini reads the current rules, the values Sarvam
read and every page (bank details blacked out), and answers three things: which of five cases applies,
whether a sales tax amount is shown, and whether the page says prices include tax.

| Case | When | Result |
| --- | --- | --- |
| 1. Tax charged, expected | A tax amount is shown and at least one charge is taxable (or "either") | Passes |
| 2. Tax charged, not expected | A tax amount is shown and every charge is set to "no tax", such as a carrier's haul | Held |
| 3. No tax, expected | No tax shown, nothing says it is included, and a charge is taxable, such as parts | Held: it may be inside the prices, or use tax may be owed |
| 4. No tax, not expected | No tax shown and no charge requires it | Passes |
| 5. Tax likely included | No tax amount, but the page says prices include tax | Held: the person enters the amount before tax |

Whether tax is expected comes from the rules: by charge (linehaul, drayage, fuel surcharge, detention
and other accessorials; customs broker fees; port and terminal; storage and handling; parts and labour;
fuel), by state, and by vendor overrides. Customs duties, fuel excise taxes, tolls and permits are
not sales tax.

**Code also holds the invoice, whatever Gemini says, when:**

- Gemini is less than 70% sure of the case.
- Gemini and Sarvam disagree on whether a tax amount is shown.
- A tax amount is shown but not added to the total, and no words say the prices include it.
- Tax is more than 12% of the amount before tax, or 15% on a fuel bill.
- The tax check could not run.

**A person** on a held invoice can set the amount before tax that is compared with the PO, accept the
tax as shown, or reject for a tax reason (tax we do not owe, tax missing, wrong rate, tax included but
not stated). The AP lead can change the rules on the **Tax rules** screen and check every held invoice
again. `CHECK_TAX=false` turns this off.

## Step 8. Vendor

**1. By name, in code.** The name read is matched with the vendors on file: exact name (ignoring
punctuation and endings such as LLC, Inc, Corporation), then a known alias, then a name at least 90%
similar. Two companies matching equally is no match: it never guesses.

So "Starbucks Inc.", "STARBUCKS, INC" and "Starbucks Corporation" all match a vendor stored as
"Starbucks". "Starbucks Coffee Company" is only 72% similar, so it goes to the next part.

**2. When the name matches no vendor, or no name was read** (a logo, a short or trading name).
The page text is searched for facts that identify a company: MC number, USDOT number, tax ID (EIN)
and email or web domain; the bank details come from the reading. Jev is then shown the page and the
20 vendors most likely to have sent it (those whose facts or name are on the page first, then the
closest names) and asked which one issued it, and how sure it is. Code decides:

| Jev's answer | Result |
| --- | --- |
| At least 70% sure, **and** a fact on the page matches that vendor's earlier bills | Identified: checking continues, and the log says what matched |
| At least 70% sure, nothing else confirms it | Held: "This looks like X", a person confirms |
| 50% to 70% sure | Held: "Possibly X", a person checks and confirms |
| Under 50%, or none | Held, never rejected: it may be a new vendor to add. If one vendor's fact is on the page, it is offered |

A fact that two of our vendors share (a factoring company's bank, a broker's MC number, our own
domain) proves nothing and is not used. When a person confirms with **Same company as**, the name read
is saved as an alias and matches by name from then on.

**Where the facts come from.** The AP lead can enter them on the **Vendors** screen, with a reason
(audited; a bank number is kept only as a fingerprint and its last 4). Otherwise each vendor's facts are
learned from its approved bills (automatic or by a person), and only fill what is empty: never
overwritten. A number is learned only when the page shows one value for it; a domain only when it looks
like the vendor's name, so ours beside it is not taken. A vendor with no facts yet, entered or learned,
has Jev's guess always confirmed by a person.
When a person approves a bill held because the bank details or registration numbers changed (after
verifying it by phone), the vendor's record takes the new values, recorded in the audit log, so later
bills are not held for the same change.

| Finding on a known vendor | Result |
| --- | --- |
| Vendor blocked or inactive | Held |
| Bank details differ from the vendor's record | Held: verify by phone |
| MC, USDOT or tax ID on the page differs from the vendor's earlier bills | Held: verify the vendor |
| The page shows another of our vendors' MC, USDOT, tax ID or bank | Held: check which company sent it |
| Not on file | Without a vendor, the PO is not matched, and approval is not allowed until it is fixed |

## Step 9. Look-alike check: duplicates

Every new invoice is compared with earlier invoices from the same vendor, or that share a shipment
reference, except those not worth holding for (rejected, duplicate, superseded, never read). Pairs a
person already kept apart are skipped.

**Certain, held at once:**

| Rule | When |
| --- | --- |
| DUP-01 | The same file (step 2) |
| DUP-02 | Same vendor, same invoice number (ignoring punctuation, "INV", "No.", "(2)", "COPY"), same total |
| DUP-04 | The same shipment reference with the same kinds of charge, under another number or from another company |

**Same vendor and number but a different total or suffix** (DUP-03) is always held, as probable or
possible.

**Otherwise it is scored out of 100**, counting only what both invoices have:

| Signal | Points |
| --- | --- |
| Invoice number: same 30, differs only by a suffix 24, one character (or a look-alike such as O and 0) 20, two characters 10 | 30 |
| Shared shipment reference | 20 |
| Charge lines: 90% match 25, 70% 18, 50% 10 (same quantity, price within 1%, wording 85% alike; 60% counts half) | 25 |
| Amount: equal 15; within 2%, or the difference is exactly the lines that differ, 10 | 15 |
| Same PO number | 10 |
| Invoice date: same day 8, within 7 days 5, within 30 days 2 | 8 |
| Says "revised", "corrected", "replaces" and the like | 5 |
| Same sender and file name | 3 |

- 85 or more: **probable**. 60 to 84: **possible**. Either is held, but only if the number, the
  shipment reference or 70% of the lines agree, and at least two signals scored.
- 40 to 59: noted as *similar* in the log, not held.
- For a vendor that bills the same charge every month, equal amounts and nearby dates do not count,
  unless it is the same billing period.

**When held,** both invoices go to the Duplicates screen, side by side, with the reason for every
point and a line-by-line difference. The PO keeps one reservation (the larger amount) until it is
settled. If the earlier one was approved, its payment is held too. A suggestion is shown, never
applied:

| Situation | Choices |
| --- | --- |
| Earlier one already paid | Keep the paid one (new one is a duplicate); pay only the difference, if the new one asks for more; keep both |
| Neither paid | Keep the newer (older superseded); keep the older (newer is a duplicate); keep both; reject both |

A second person must approve when the group is over $25,000, one of them is already paid, the person
deciding uploaded one of them, or both are kept on a strong match. **Keep both** means that pair is
never held again.

## Step 10. PO match

Skipped when the vendor is not known.

There are three ways to find the PO, and **a printed number is always checked against the other
two**, however clearly it was read, so that a misread number cannot book the bill to the wrong PO.

1. **The printed number:** exact match, then ignoring spaces, punctuation, "PO" and leading zeros,
   then allowing look-alike characters (O/0, I/1, S/5, B/8, Z/2).
2. **A shipment reference** that is one of this vendor's PO numbers.
3. **Scoring.** Only this vendor's open POs in the same currency are scored, on what can be measured:
   charge lines covered (40), shared shipment reference (30), rates within the PO's threshold (15),
   dates inside the PO's validity (15), enough money left (15). A PO scoring under 60, or covering
   none of the lines, or sharing no reference when both have one, is set aside. One clear winner (15
   points ahead) is the answer; otherwise there is none. A winner on dates and money alone, with no
   charge or reference matching, does not count as evidence against a printed number.

| Printed number | What the references and scoring say | Result |
| --- | --- | --- |
| One of this vendor's POs | The same PO | Matched |
| One of this vendor's POs | Another PO | Held: *X is printed, but the charges and references point to Y*, Y suggested. The printed PO is never swapped by itself |
| One of this vendor's POs, read below 85% | Nothing either way | Held: *read with N% confidence and nothing else confirms it* |
| None of our POs (a misread or another company's number) | One PO | That PO is used and held: *X is printed but is not one of our POs; the charges fit Y: confirm it* |
| None of our POs | Nothing | Held: *No purchase order matches*, with the choices |
| Not printed | A reference, or a clear scoring winner | Used; held for a person to confirm the first time for each vendor |
| Not printed | Nothing, or a tie | Held: *No purchase order matches* or *More than one PO fits*, with the choices |

A PO number read with low confidence no longer stops at Data review: this check decides. A person can
always choose the PO, with a reason, and the invoice is checked again; their choice is not
second-guessed.

## Step 11. Lines, tolerance and balance

**Every charge line against the PO's lines.** Lines are first sorted into charge types (linehaul,
drayage, fuel surcharge, detention, chassis, storage, parts, labour and others). A line matches a PO
line of the same type when the words are the same or one contains the other; different cities, or the
same cities reversed, never match. Otherwise **Jev** is asked which PO line it is; 80% sure is needed.

| Rule | Held when |
| --- | --- |
| Main charges not on the PO | None of the main charges is covered |
| Charge not on the PO | A main charge (linehaul, drayage, fuel, storage, handling, labour, parts) is not on it |
| Could not confirm | Jev was unsure; the message names the PO line it looks like, if Jev is at least 40% sure |
| Extra charges over the cap | Extra charges not on the PO total more than $250 or 5% of the amount, whichever is lower |
| Unexplained charges | "Misc" or "other charges" over the same cap |
| Rate | A matched line's price differs from the PO rate by more than the PO's threshold (1% by default; only upwards if the PO says so), or the units differ |
| Quantity or line limit | More than the PO line allows, counting earlier invoices |
| Itemisation | The PO requires an itemised invoice and this one has one lump sum |

**The money**, on the amount before tax (or with tax, if the PO says so):

| Rule | Held when |
| --- | --- |
| PO belongs to another vendor | Always; nothing else is checked |
| PO closed or cancelled | Always |
| Outside the PO's dates | Service date outside the validity |
| Currency differs | Always |
| Over what is left | More than what is left plus the tolerance (by default 2% of what is left, at most $500) |
| No money left | Nothing left, or fully billed |
| Whole PO overrun | All billing would pass the approved amount plus tolerance |

The amount is reserved on the PO while the invoice waits, so two invoices cannot spend the same money.
Steps 9 to 13 run as one locked transaction for the same reason.

## Step 12. Policy

| Rule | Held when |
| --- | --- |
| Future date | Dated more than one day ahead |
| Stale | Dated more than 180 days ago |
| Tax-exempt vendor | A vendor marked exempt has charged tax |
| Approval limit | The total is over $25,000: only the AP lead can approve it |

## Step 13. Decision

- **Any finding** → Exception, with every reason listed and a suggested next step.
- **No findings and a PO** → before approving, **Jev takes a second look** at the page, the values
  read and the PO. If Jev says a person must look, or that the page does not ask for payment, at least
  50% sure, it is held instead. Otherwise it is **approved automatically** and billed to the PO.

## After the decision

| Action | Who | What happens |
| --- | --- | --- |
| Approve an Exception | Analyst or lead, with a reason | Not allowed with an unknown or blocked vendor, a PO of another vendor, or a closed PO. The duplicate check runs again first. Over $25,000 needs the lead |
| Reject | Anyone, with a reason | A note for the vendor is prepared |
| Reopen a rejected invoice | Anyone, with a reason | Read again from the start |
| Confirm values, choose a PO, same company, set the amount before tax, accept the tax, check again | Anyone, with a reason | Checked again from step 5; what was read is kept |
| Reverse an approval | Anyone, with a reason | Only before payment; the money goes back on the PO |
| Mark as paid | AP lead only, with the payment password | A wrong try is recorded |
| Change the tax rules | AP lead only, with a reason | A new version; held invoices can be checked again |

Every one of these is written to the audit log, with who, when and why. The money on each PO is an
append-only ledger: reserved, billed, released.

## Failures

Every outside call (Sarvam, Jev, Gemini, Gmail) has a time limit and three retries, after 2, 8 and
30 seconds. Then:

| What failed | Result |
| --- | --- |
| Sarvam cannot read the file | *Could not read this file*, Try again |
| A check breaks | *A check failed*, Try again |
| Signature check | Held: look for a signature or stamp |
| Tax check | Held: check the tax on the page |
| Jev on a line | That line is *could not confirm*, held |
| Jev's second look | Noted in the log; the code decision stands |
| Splitting a file | Held: could not check for several invoices |
| Gmail | The error is shown beside the title and on Settings |
