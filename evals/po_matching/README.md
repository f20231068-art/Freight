# PO matching eval set

Test cases for [`docs/PO_MATCHING.md`](../../docs/PO_MATCHING.md). Every expected answer is derived
from that contract only. One file per category in `cases/`, each a JSON array.

```
python evals/po_matching/validate.py
```

The validator checks shape and internal consistency. It does not run the matching logic.

## How to read a case

Feed `today`, `vendor`, `purchase_orders`, `invoice` and `judge` to the matcher; compare the result
with `expected`. `title` and `rationale` are for people.

- **Compare as sets:** `rules`, `notes` and `candidates` must be exactly equal, in any order.
  Candidate ranking is not tested. `po_no`, `match_method`, `outcome` and `suggested_po` must be equal.
- **`purchase_orders`** holds every PO that exists for the case, other vendors' included. `reserved`
  is money held by other undecided invoices.
- **Money** is a string with at most 2 decimals. Quantities are decimal strings. `tolerance_pct` is a
  fraction (`"0.05"` is 5%). `consumed_qty` / `consumed_amount` of `null` mean nothing consumed.
- **`invoice.lines[].charge_type`** of `null` means the matcher types the line from its description.
- **`judge`** `null` means no judge is available. A list scripts the answers: `line` is the 0-based
  invoice line index, `po_no` the PO being asked about, `answer` a PO `line_no`, `"none"`, `"unsure"`
  or `"error"` (the call fails). A question with no entry is answered `"unsure"`. An entry the matcher
  has no reason to ask is harmless; some cases script one to prove the judge is not consulted.
- **Lanes:** routes between the contract's twelve known cities are decided by rule. Cases that need
  the judge use places outside that list (Toledo, Fresno, Boise) or reworded descriptions.
- **Rationales** cite sections of the contract.

## Coverage

| Category | ID prefix | Cases | What it covers |
| --- | --- | --- | --- |
| `matching` | PO-MAT | 33 | M1, M2, M3, OCR confusables, ambiguity |
| `not_found` | PO-NF | 15 | A number is stated but unknown; suggestions |
| `inference` | PO-INF | 45 | M4 conditions one by one; 0, 1 and several candidates; no notes without a match |
| `item_disambiguation` | PO-DIS | 27 | Items choosing between a vendor's open POs |
| `stated_mismatch` | PO-MIS | 33 | Stated PO with wrong items or wrong vendor; suggested_po |
| `line_matching` | PO-LIN | 54 | Descriptions, route rule, arrows, empty word sets, judge answers |
| `charge_types` | PO-CHG | 22 | Keyword order, whole words and plurals |
| `rates_units` | PO-RAT | 35 | 1% rate test, unit spellings, derived prices |
| `quantity_caps` | PO-QTY | 22 | max_qty and max_amount |
| `accessorials` | PO-ACC | 23 | The lower-of $250 / 5% cap |
| `bundled` | PO-BUN | 22 | Bundled detection and breakdown requests |
| `tolerance` | PO-TOL | 19 | Tolerance boundaries and overrides |
| `balance` | PO-BAL | 25 | Split billing, reserved, zero/negative, cumulative, under-billing |
| `status_dates` | PO-STA | 18 | PO status and validity window |
| `currency_basis_credits` | PO-CUR | 27 | Currency mismatch, gross/net, tax, credit lines and CREDIT_APPLIED |
| `header_only` | PO-HDR | 8 | POs with no lines or allowed types |
| `combinations` | PO-COM | 11 | Several rules and notes at once |
| **Total** | | **439** | |

## Rules

IDs are written without the leading `PO-`: `RAT 003` is `PO-RAT-003`.

| ID | Fires in | Near-miss (must not fire) |
| --- | --- | --- |
| `PO_AMBIGUOUS` | INF 034-037, 043-044; DIS 002-004, 006, 009-012, 021; MAT 016-017, 023, 032 | MAT 014-015; DIS 001; INF 024 |
| `PO_NOT_FOUND` | INF 003-004, 006-009, 011-013, 016, 022-023, 025, 027-028, 030, 039; DIS 015-016, 027; NF 001-015 | MAT 005, 029; INF 014, 021 |
| `PO_CONFIRM_INFERRED` | BUN 019; COM 005-006; INF 002; DIS 023 | MAT 024, 026; NF 004; INF 037 |
| `BREAKDOWN_REQUIRED` | BUN 007, 009, 011, 014, 022; CUR 008 | BUN 008, 010, 013; CUR 009 |
| `PO_ITEMS_MISMATCH` | BUN 003; COM 004; CUR 005, 022; LIN 012, 027-028, 042-043; MAT 027, 033; MIS 001-007, 016-020, 031-032; STA 015 | LIN 044; MIS 012-014 |
| `PO_LINE_NOT_ON_PO` | CHG 014; COM 008; CUR 006; MIS 009-013, 030, 033 | MIS 001, 014; CUR 019 |
| `PO_LINE_UNVERIFIED` | COM 003; CUR 007; INF 041; LIN 009-010, 014-018, 022, 029, 034-035, 047, 049-050, 052, 054; QTY 018; MIS 008, 012 | LIN 004, 008, 013, 019, 042 |
| `ACCESSORIAL_NOT_ON_PO` | ACC 002, 004-005, 009, 016-017, 019, 023; CHG 002, 004, 006, 011, 020; COM 003, 008; CUR 020; HDR 007; LIN 033, 036; MIS 014-016 | ACC 001, 003, 015, 022; LIN 035 |
| `ACCESSORIAL_UNSPECIFIED` | ACC 011, 013-014, 017-018; CHG 013; COM 003 | ACC 010, 012; BUN 016 |
| `RATE_MISMATCH` | COM 001-002, 005, 008-009, 011; CUR 021; INF 040; LIN 024, 026, 032; RAT 003, 005-007, 013, 017, 019, 023-024; MIS 022; STA 014 | RAT 002, 004, 014, 022 |
| `PO_QTY_EXCEEDED` | COM 002; QTY 002, 004-005, 007, 014, 017, 021 | QTY 001, 003, 008, 020 |
| `PO_LINE_CAP_EXCEEDED` | COM 002; QTY 011-014, 022 | QTY 010, 015 |
| `PO_VENDOR_MISMATCH` | BUN 020; MIS 024-029 | NF 014; MIS 023; MAT 021 |
| `PO_CLOSED` | COM 001; CUR 010; HDR 004; MAT 025; STA 001-002, 012-013, 015-016 | STA 003, 011 |
| `PO_EXPIRED` | COM 001, 010; STA 003-005, 010, 012, 014, 017 | STA 006-008, 018 |
| `CURRENCY_MISMATCH` | CUR 001-010, 023-024 | CUR 011 |
| `TOL_EXCEEDED` | BAL 003-006, 009-013, 015-018, 024-025; BUN 015; COM 001, 003-004, 010; CUR 012, 017; HDR 003; MIS 021; STA 013; TOL 004, 006, 008, 010-011, 013-014, 016-017, 019 | TOL 003, 005, 007 |
| `PO_INSUFFICIENT_FUNDS` | BAL 003-005, 009-018, 024-025; COM 004, 010; CUR 017; MIS 021; TOL 019 | BAL 001, 006, 008 |
| `PO_CUMULATIVE_OVERRUN` | BAL 005, 013, 016, 018, 025; COM 004, 010; CUR 017; MIS 021 | BAL 004, 006, 012, 024 |

## Notes

| ID | Fires in | Near-miss (must not fire) |
| --- | --- | --- |
| `BUNDLED_INVOICE` | BUN 001-002, 004-005, 007, 009-011, 013-019, 021-022; CUR 008-009 | NF 015; BUN 003, 006 |
| `LINE_CHECKS_NOT_APPLICABLE` | HDR 001-005, 008; DIS 013-014 | BUN 021; HDR 006-007 |
| `ACCESSORIAL_WITHIN_CAP` | ACC 001, 003, 006-007, 010, 012, 015-016, 021-022; CHG 018; COM 006-007; DIS 018; LIN 037 | ACC 002, 008 |
| `RATE_NOT_VERIFIABLE` | RAT 020, 028 | RAT 018, 021, 034 |
| `QTY_NOT_VERIFIABLE` | QTY 009, 020; RAT 020, 028, 034 | QTY 008, 019; RAT 021 |
| `WITHIN_TOLERANCE` | BAL 002, 008; COM 006-007, 011; CUR 013, 027; INF 021, 026; TOL 002-003, 005, 007, 009, 012, 015, 018 | TOL 001, 004 |
| `UNDER_BILLED` | BAL 019, 023; COM 009; CUR 016; HDR 005; INF 042 | CUR 023; BAL 020-022 |
| `CREDIT_APPLIED` | BUN 006; CUR 018-022, 024, 026-027; HDR 008; INF 045; QTY 022 | CUR 025; INF 044 |

## Deliberately not tested

Where the contract is silent or can be read two ways, there is no case:

- Route written "to Y from X", and place names with a typo, under the route rule.
- Reversed places joined by a hyphen or slash instead of "to" or an arrow; a PO that carries both
  directions between places outside the known cities.
- Whether a PO named in a reference field is suggested when it belongs to another vendor.
- Two or more other-vendor hits on the normalised number while the confusables key also hits an own PO.
- Unit differences on a PO line with no `unit_rate`; quantity caps when the units differ.
- `CREDIT_APPLIED` together with `PO_VENDOR_MISMATCH`.

Two groups rest on a reading worth confirming:

- `PO_CONFIRM_INFERRED` is an exception, not a note (INF 002, DIS 023, BUN 019, COM 005, COM 006).
- An `other` line counts as ancillary for the accessorial cap (section 2, "every other type"):
  CHG 002, LIN 033.
