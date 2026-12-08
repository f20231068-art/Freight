# PO matching and PO checks: the contract

How an invoice is matched to a purchase order and checked against it. This is the contract for both
the code (`app/rules/`) and the eval set (`evals/po_matching/`).
Base: LOGIC doc sections 4 and 6. Items marked **new** are additions the LOGIC doc does not have
(DECISIONS.md D-34 onwards).

## 1. What a PO holds

| Field | Meaning |
| --- | --- |
| `po_no`, `vendor_id` | Identity |
| `status` | `open`, `partially_billed`, `fully_billed`, `closed`, `cancelled`, `expired` |
| `currency` | Default `USD` |
| `approved_amount` | Maximum the PO allows |
| `billed`, `reserved` | Already consumed. `reserved` = held by *other* undecided invoices |
| `amount_basis` | `net` (compare invoice net) or `gross` (compare invoice total) |
| `valid_from`, `valid_till` | Service-date window, both inclusive, either may be null |
| `tolerance_pct`, `tolerance_cap` | Optional override of 0.02 and 500.00 |
| `allowed_charge_types` | Charge types the PO permits |
| `lines` **new** | Approved items: `line_no`, `charge_type`, `description`, `unit`, `unit_rate`, `max_qty`, `max_amount`, `consumed_qty`, `consumed_amount` (all but the first three optional) |
| `base_rate`, `requires_itemisation` | For bundled invoices |
| `rate_tolerance_pct`, `rate_ceiling_only` **new** | How far a billed rate may vary (default 0.01), and whether billing below the rate is fine |
| `freight_refs` | PRO / BOL / load numbers the PO was raised for (optional) |
| `single_shipment` | Enables the under-billing note |

All money is decimal. `available = approved_amount − billed − reserved`.

## 2. Charge types

A line's type is taken from the invoice if given, otherwise from the first matching keyword group,
tested **in this order**, on whole words, case-insensitive, a trailing `s` or `es` allowed
("Fuel surcharges" is `fuel_surcharge`):

| Order | Type | Keywords |
| --- | --- | --- |
| 1 | `tax` | tax, vat |
| 2 | `discount` | discount, credit |
| 3 | `fuel_surcharge` | fuel surcharge, fsc |
| 4 | `detention` | detention, det |
| 5 | `layover` | layover |
| 6 | `lumper` | lumper, unloading |
| 7 | `tonu` | tonu, truck ordered not used |
| 8 | `liftgate` | liftgate, lift gate |
| 9 | `inside_delivery` | inside delivery |
| 10 | `hazmat` | hazmat, hazardous |
| 11 | `tolls` | toll, tolls |
| 12 | `chassis` | chassis |
| 13 | `demurrage` | demurrage |
| 14 | `drayage` | drayage |
| 15 | `customs_duty` | duty, duties, tariff |
| 16 | `documentation_fee` | documentation, doc fee |
| 17 | `terminal_fee` | terminal, port fee, wharfage |
| 18 | `storage` | storage, warehousing |
| 19 | `handling` | handling, pick and pack |
| 20 | `labour` | labor, labour, technician |
| 21 | `parts` | parts, filter, filters, tire, tires, brake, brakes |
| 22 | `fuel` | diesel, fuel, def fluid |
| 23 | `base_rate` | linehaul, line haul, lh, freight, transportation, base rate |
| 24 | `unspecified_accessorial` | accessorial, accessorials, misc, miscellaneous, other charges, surcharges |
| — | `other` | anything else |

- **Primary** types (the service being bought): `base_rate`, `drayage`, `fuel`, `storage`, `handling`, `labour`, `parts`.
- **Not checked against the PO:** `tax`, `discount`, and any line with a negative amount.
- **Ancillary:** every other type.

## 3. Finding the PO

PO number normalisation: uppercase; remove spaces and punctuation; remove a leading `PO` (or the
OCR form `P0`); remove leading zeros. The confusables key additionally maps `O→0`, `I→1`, `L→1`,
`S→5`, `B→8`, `Z→2`, then removes leading zeros again. Confusables apply to M2 only, not M3.

| Step | `match_method` | Rule |
| --- | --- | --- |
| M1 | `exact` | The stated number equals a `po_no`, ignoring case and outer spaces. Searched across all vendors. |
| M2 | `normalised` | Normalised numbers are equal; failing that, confusables keys are equal. All vendors. |
| M3 | `reference` | **Only when no PO number is printed:** a token in `reference_fields` normalises to a PO number **of the same vendor**. |
| M4 | `inferred` | No PO number stated: inferred as below. |

- Within one step, if any hit belongs to the invoice's vendor, other vendors' hits are ignored.
- Two or more of the vendor's POs matching at the same step → `PO_AMBIGUOUS`.
- Two or more hits, all other vendors' → treated as no match, and no later step is tried. A single other-vendor hit stands
  (and raises `PO_VENDOR_MISMATCH`).
### Cross-checking a printed number (D-79, **new**)

A printed number can be misread, so it is always checked against the rest of the invoice. The
**evidence** is the vendor's one PO named in reference fields, if exactly one is; otherwise the PO that
M4 would allot (section below), if any, and only if `items` or `reference` earned it points: dates
and balance alone say nothing about which PO a bill is for. A person's chosen PO is never
cross-checked.

| Printed number | Evidence | Result |
| --- | --- | --- |
| Matches one of the vendor's POs (M1–M2) | Points to the same PO, or names it in a reference field | Matched |
| Matches one of the vendor's POs | Points to another PO, or reference fields name only other POs | The printed PO is kept and checked, and `PO_NUMBER_CONFLICT` is raised with the other PO as `suggested_po`. Not raised when `PO_ITEMS_MISMATCH`, `PO_LINE_NOT_ON_PO` or `PO_VENDOR_MISMATCH` already says the PO is wrong; the suggestion still is |
| Matches one of the vendor's POs, read with less than 85% confidence | Points nowhere (no single PO) | Matched, with `PO_NUMBER_UNSURE` |
| Matches none of our POs (M1–M2 fail) | Points to one PO | That PO is used (`inferred`), with `PO_NUMBER_NOT_OURS` instead of `PO_CONFIRM_INFERRED`; the references and M4 contenders stay listed as candidates |
| Matches none of our POs | Points nowhere | `PO_NOT_FOUND`, with the references and M4 contenders as candidates |

Nothing switches a printed PO to another: a conflict keeps the printed PO and asks a person, and a PO
used instead of an unknown number is always held for a person to confirm.
"Candidates" means the POs left after M4 steps 1 and 2, the same list `PO_AMBIGUOUS` would show. Only
the invoice vendor's POs are ever suggested from reference fields.

### M4: allotting by criteria

M3 and M4 match on their own only when no PO number is printed; with one, they are the evidence above.

**Company first.** Only POs of the invoice's vendor are in the running (which vendor that is comes
from section 7). Of those, a PO is set aside if its status is not `open` or `partially_billed`, or
its currency differs.

**Then each remaining PO is scored** on whatever can be measured:

| Criterion | Points | Measured when | Earned |
| --- | --- | --- | --- |
| `items` | 40 | PO has lines or allowed types, invoice not bundled, and has checkable lines | 40 × share of the line money that is covered; unverified lines count half. By line count if all amounts are zero |
| `reference` | 30 | Both list freight references | 30 if any is shared, else 0 |
| `rates` | 15 | At least one matched line can be compared with a PO `unit_rate` | 15 × share, by line count, of those within the PO's rate threshold (unit differences count as outside) |
| `dates` | 15 | PO has a validity date and the invoice a service or invoice date | 15 if inside the window, else 0 |
| `balance` | 15 | Always | 15 if amount ≤ available + tolerance, else 0 |

`score` = 100 × earned ÷ points measurable, rounded half up.

A PO **cannot be allotted automatically** if `items` was measured and earned 0, or `reference` was
measured and earned 0, or its score is below 60. The rest are **contenders**.

1. Among contenders whose `items` could be measured, keep only those missing the fewest *primary*
   invoice lines (an unverified line is not missing). A contender whose `items` could not be
   measured is neither kept nor dropped by this step.
2. Order by points earned. Keep those within less than 15 points of the best.
3. One left → allotted (`inferred`). Several → `PO_AMBIGUOUS`, those are the candidates.
   No contenders → `PO_NOT_FOUND`, with every PO's score and why it was set aside.

**Allotment is not approval.** All checks below run on the chosen PO, so a PO that clearly fits but
is outside its validity dates (status still open) or short of money is allotted and then flagged (`PO_EXPIRED`, `TOL_EXCEEDED`).

An inferred match for a vendor with `allow_po_inference = false` also raises the exception
`PO_CONFIRM_INFERRED`.

## 4. Checking invoice lines against PO lines (**new**, except the two LOGIC rules noted)

### Bundled invoices

Bundled = no lines, or exactly one non-tax line equal to the net or total **and with no unit price**.
(A single line that states a unit price is an itemised one-charge invoice and is checked.)
Bundled → note `BUNDLED_INVOICE`, no line checks, and `BREAKDOWN_REQUIRED` if the PO has
`requires_itemisation`, or has `base_rate` and the invoice net exceeds it (LOGIC).

### When line checks apply

The PO has `lines` or `allowed_charge_types`. If neither → note `LINE_CHECKS_NOT_APPLICABLE`.
If `allowed_charge_types` is empty, the allowed types are those of the PO lines.

### Matching one invoice line

Descriptions become word sets: lowercase; `line haul`→`linehaul`, `lh`→`linehaul`,
`fsc`→`fuel surcharge`, `det`→`detention`, `lift gate`→`liftgate`, `labor`→`labour`; city codes
expanded (`chi` chicago, `dal` dallas, `atl` atlanta, `hou` houston, `lax` los angeles, `mem` memphis,
`den` denver, `sea` seattle, `phx` phoenix, `ewr` newark, `sav` savannah, `lgb` long beach);
words containing digits are dropped, as are `to from the a of for per and charge charges fee
service services load flat`. Two words are the same if equal or at least 85% similar
(Python `difflib` ratio). `->` and `→` read as `to`.

**Routes.** The known cities are the twelve above. If both descriptions name two or more of them and
the (first, last) pair differs, **including the same pair reversed**, that PO line is not a candidate:
no judge is asked. "to B from A" reads as A to B. `sea` before freight, cargo, shipment, waybill or
container is the ocean, not Seattle. A misspelt city is not a known city.
For other places, "X to Y" or "X-Y" against its mirror image is never matched by wording (step 3 or
4); that PO line is set aside and any other candidates are still matched, else it goes to the judge.
A description (invoice or PO line) with no words left after filtering matches nothing by wording.

1. Candidates = PO lines with the same charge type (an `other` invoice line: all PO lines).
2. No candidates → the line is **unmatched**.
3. Exactly one candidate has the identical word set → **matched**.
4. Otherwise, if exactly one candidate is *compatible* (one word set contains the other) → **matched**.
   `other` lines skip this step.
5. Otherwise ask the judge (Jev) which candidate it is, or none. An answer with confidence ≥ 0.80
   gives **matched** or **unmatched**. No judge, an unsure or low-confidence answer, or a failure
   → **unverified**.

So "Linehaul" matches a single PO line "Linehaul Chicago to Dallas"; "Linehaul Chicago to Atlanta"
and "Linehaul Dallas to Chicago" do not match it, judge or no judge.

A line is **covered** if it is matched, or if the PO has no line of that type and the type is in the
allowed list. It is **uncovered** if neither, and not unverified.
`unspecified_accessorial` lines are always uncovered.

### Rules

| Rule | Fires when | Result |
| --- | --- | --- |
| `PO_ITEMS_MISMATCH` | No line is covered or unverified, and at least one uncovered line is primary or `other` | Exception |
| `PO_LINE_NOT_ON_PO` | A primary line is uncovered, and `PO_ITEMS_MISMATCH` did not fire | Exception |
| `PO_LINE_UNVERIFIED` | Any line is unverified | Exception |
| `ACCESSORIAL_NOT_ON_PO` (TOL-05) | Uncovered ancillary lines, excluding unspecified, total more than the cap | Exception; within the cap → note `ACCESSORIAL_WITHIN_CAP` |
| `ACCESSORIAL_UNSPECIFIED` | Unspecified lines total more than the cap | Exception; within → same note |
| `RATE_MISMATCH` (TOL-06) | A matched line's unit price differs from the PO `unit_rate` by more than the PO's rate threshold (in either direction, or only upwards if `rate_ceiling_only`), or both state units and they differ | Exception |
| `PO_QTY_EXCEEDED` | `consumed_qty` + quantity billed against a PO line > `max_qty` | Exception |
| `PO_LINE_CAP_EXCEEDED` | `consumed_amount` + amount billed against a PO line > `max_amount` | Exception |

- Cap = the **lower** of 250.00 and 5% of the invoice net.
- Unit price: as stated; else amount ÷ quantity; else the amount itself if the PO unit is `load` or
  unset. If none applies → note `RATE_NOT_VERIFIABLE`.
- Units: `mi/mile/miles`→mile, `hr/hour/hours`→hour, `gal/gallon/gallons`→gallon,
  `load/loads/flat/trip/trips`→load, `day/days`→day, `pallet/pallets`→pallet, `ea/each`→each,
  also `hrs`→hour and `gals`→gallon; case and a trailing full stop are ignored.
- Quantity checks run only where the PO line has `max_qty`; rate checks only where it has `unit_rate`.
- Quantity missing: counts as 1 when the PO unit is `load`; otherwise (including no PO unit) note
  `QTY_NOT_VERIFIABLE`.
- A unit difference raises `RATE_MISMATCH` only where the PO line has a `unit_rate`. For `max_qty`,
  a quantity in a different unit cannot be counted: note `QTY_NOT_VERIFIABLE`.
- `other` lines are ancillary, so they count towards the accessorial cap.
- A negative line is never netted against a line cap or an accessorial total.
- The 5% cap is compared exactly, without rounding.
- Several invoice lines matched to one PO line are added together for quantity and amount.

## 5. Header checks and money

Run in this order once a PO is matched. Exceptions accumulate. Wherever a service date is needed
and missing, the invoice date is used. No notes are produced when no PO is matched.
A bundled invoice gets `BUNDLED_INVOICE` and never `LINE_CHECKS_NOT_APPLICABLE`.
Any negative line → note `CREDIT_APPLIED` (E37).

| Rule | Fires when | Effect on later checks |
| --- | --- | --- |
| `PO_VENDOR_MISMATCH` | The PO belongs to another vendor | **Stop.** No other checks or notes |
| `PO_CLOSED` | Status `closed` or `cancelled` | Continue |
| `PO_EXPIRED` | Status `expired`, or service date outside the window | Continue |
| `CURRENCY_MISMATCH` | Currencies differ | Coverage rules still run; skip rate, quantity, line cap, accessorial cap, breakdown amount test and all balance rules and notes (`UNDER_BILLED` too) |
| `TOL_EXCEEDED` (TOL-03) | amount > available + tolerance | |
| `PO_INSUFFICIENT_FUNDS` (TOL-04) | available ≤ 0, or status `fully_billed`, or `TOL_EXCEEDED` fired while `billed + reserved > 0` | |
| note `WITHIN_TOLERANCE` (TOL-02) | available < amount ≤ available + tolerance | |
| `PO_CUMULATIVE_OVERRUN` (TOL-07) | `billed > 0` and `billed + amount > approved + tolerance on approved` | |
| note `UNDER_BILLED` | `single_shipment` and amount < 50% of available | |

Tolerance = the lower of `pct × base` (rounded down to the cent) and `cap`; base is **available** for
TOL-02/03 and **approved** for TOL-07. If available is zero or negative, the TOL-02/03 tolerance is 0
(TOL-07's is unaffected). Because available can never exceed approved − billed,
`PO_CUMULATIVE_OVERRUN` always arrives together with `TOL_EXCEEDED`; it adds the whole-PO reason.

## 6. Result

| Field | Value |
| --- | --- |
| `po_no` | Matched PO, or null |
| `match_method` | `exact`, `normalised`, `reference`, `inferred`, or null |
| `outcome` | `exception` if any exception rule fired; else `pass_with_note` if any note; else `pass` |
| `rules` | The set of exception rule IDs |
| `notes` | The set of note IDs |
| `candidates` | PO numbers offered when ambiguous, or suggested when nothing was auto-matched |
| `suggested_po` | The PO the evidence points to when it conflicts with the printed one; else, when a PO matched by M1–M3 raises `PO_ITEMS_MISMATCH`, `PO_LINE_NOT_ON_PO` or `PO_VENDOR_MISMATCH`, the PO that M4 would allot from the others, if any |

Nothing here rejects an invoice. A failed PO check is an **Exception** for a person to decide
(LOGIC severity order). Nothing ever switches a stated PO to another one.
`candidates` may also be set beside a matched PO when the printed number was not ours.

## 7. Which company is it? (LOGIC S8)

In order: MC number, USDOT number, exact name (ignoring punctuation and suffixes such as LLC),
alias, then a name at least 90% similar, which passes and suggests the alias. Two companies matching
at the same step is no match. Code: `app/rules/vendor.py`.
