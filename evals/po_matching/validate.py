#!/usr/bin/env python3
"""Check the PO matching eval cases for shape and internal consistency (stdlib only).

This is not an implementation of the matching logic: it checks that every case file is well
formed and that no expected answer contradicts itself or the case's own input.

Usage: python evals/po_matching/validate.py
"""

import json
import re
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASES_DIR = HERE / "cases"
CONTRACT = HERE.parents[1] / "docs" / "PO_MATCHING.md"

RULES = {
    "PO_AMBIGUOUS",
    "PO_NOT_FOUND",
    "PO_NUMBER_CONFLICT",
    "PO_NUMBER_NOT_OURS",
    "PO_NUMBER_UNSURE",
    "PO_CONFIRM_INFERRED",
    "BREAKDOWN_REQUIRED",
    "PO_ITEMS_MISMATCH",
    "PO_LINE_NOT_ON_PO",
    "PO_LINE_UNVERIFIED",
    "ACCESSORIAL_NOT_ON_PO",
    "ACCESSORIAL_UNSPECIFIED",
    "RATE_MISMATCH",
    "PO_QTY_EXCEEDED",
    "PO_LINE_CAP_EXCEEDED",
    "PO_VENDOR_MISMATCH",
    "PO_CLOSED",
    "PO_EXPIRED",
    "CURRENCY_MISMATCH",
    "TOL_EXCEEDED",
    "PO_INSUFFICIENT_FUNDS",
    "PO_CUMULATIVE_OVERRUN",
}
NOTES = {
    "BUNDLED_INVOICE",
    "LINE_CHECKS_NOT_APPLICABLE",
    "ACCESSORIAL_WITHIN_CAP",
    "RATE_NOT_VERIFIABLE",
    "QTY_NOT_VERIFIABLE",
    "WITHIN_TOLERANCE",
    "UNDER_BILLED",
    "CREDIT_APPLIED",
}
CHARGE_TYPES = {
    "tax",
    "discount",
    "fuel_surcharge",
    "detention",
    "layover",
    "lumper",
    "tonu",
    "liftgate",
    "inside_delivery",
    "hazmat",
    "tolls",
    "chassis",
    "demurrage",
    "drayage",
    "customs_duty",
    "documentation_fee",
    "terminal_fee",
    "storage",
    "handling",
    "labour",
    "parts",
    "fuel",
    "base_rate",
    "unspecified_accessorial",
    "other",
}
STATUSES = {"open", "partially_billed", "fully_billed", "closed", "cancelled", "expired"}
BASES = {"net", "gross"}
METHODS = {"exact", "normalised", "reference", "inferred", None}
OUTCOMES = {"pass", "pass_with_note", "exception"}
SUGGESTING = {"PO_ITEMS_MISMATCH", "PO_LINE_NOT_ON_PO", "PO_VENDOR_MISMATCH", "PO_NUMBER_CONFLICT"}
NO_MATCH = {"PO_AMBIGUOUS", "PO_NOT_FOUND"}
# Section 5: rules and notes that cannot appear when currencies differ.
SKIPPED_ON_CURRENCY = {
    "RATE_MISMATCH",
    "PO_QTY_EXCEEDED",
    "PO_LINE_CAP_EXCEEDED",
    "ACCESSORIAL_NOT_ON_PO",
    "ACCESSORIAL_UNSPECIFIED",
    "ACCESSORIAL_WITHIN_CAP",
    "TOL_EXCEEDED",
    "PO_INSUFFICIENT_FUNDS",
    "PO_CUMULATIVE_OVERRUN",
    "WITHIN_TOLERANCE",
    "RATE_NOT_VERIFIABLE",
    "QTY_NOT_VERIFIABLE",
    "UNDER_BILLED",
}

CASE_KEYS = {
    "id",
    "title",
    "category",
    "today",
    "vendor",
    "purchase_orders",
    "invoice",
    "judge",
    "expected",
    "rationale",
}
VENDOR_KEYS = {"id", "allow_po_inference"}
PO_KEYS = {
    "po_no",
    "vendor_id",
    "status",
    "currency",
    "approved_amount",
    "billed",
    "reserved",
    "amount_basis",
    "valid_from",
    "valid_till",
    "tolerance_pct",
    "tolerance_cap",
    "allowed_charge_types",
    "lines",
    "base_rate",
    "requires_itemisation",
    "freight_refs",
    "single_shipment",
}
PO_OPTIONAL_KEYS = {"rate_tolerance_pct", "rate_ceiling_only"}  # omitted means 1%, both directions
PO_LINE_KEYS = {
    "line_no",
    "charge_type",
    "description",
    "unit",
    "unit_rate",
    "max_qty",
    "max_amount",
    "consumed_qty",
    "consumed_amount",
}
INVOICE_KEYS = {
    "po_number",
    "reference_fields",
    "currency",
    "net_amount",
    "total",
    "invoice_date",
    "service_date",
    "freight_refs",
    "lines",
}
INVOICE_LINE_KEYS = {"description", "charge_type", "qty", "unit", "unit_price", "amount"}
JUDGE_KEYS = {"line", "po_no", "answer", "confidence"}
EXPECTED_KEYS = {"po_no", "match_method", "outcome", "rules", "notes", "candidates", "suggested_po"}

MONEY = re.compile(r"^-?\d+(\.\d{1,2})?$")
NUMBER = re.compile(r"^\d+(\.\d+)?$")


class Checker:
    def __init__(self):
        self.errors = []
        self.where = ""

    def err(self, message):
        self.errors.append(f"{self.where}: {message}")

    def keys(self, obj, expected, label, optional=frozenset()):
        if not isinstance(obj, dict):
            self.err(f"{label} is not an object")
            return False
        if set(obj) - optional != expected:
            self.err(
                f"{label} keys: missing {sorted(expected - set(obj))}, "
                f"extra {sorted(set(obj) - expected)}"
            )
            return False
        return True

    def money(self, value, label, nullable=False, negative=False):
        if value is None and nullable:
            return
        if not isinstance(value, str) or not MONEY.match(value):
            self.err(f"{label} must be a money string with at most 2 decimals, got {value!r}")
        elif value.startswith("-") and not negative:
            self.err(f"{label} must not be negative")

    def number(self, value, label, nullable=True):
        if value is None and nullable:
            return
        if not isinstance(value, str) or not NUMBER.match(value):
            self.err(f"{label} must be a decimal string, got {value!r}")

    def day(self, value, label, nullable=False):
        if value is None and nullable:
            return
        try:
            date.fromisoformat(value)
        except (TypeError, ValueError):
            self.err(f"{label} is not an ISO date: {value!r}")

    def strings(self, value, label):
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            self.err(f"{label} must be a list of strings")
            return False
        if len(value) != len(set(value)):
            self.err(f"{label} has duplicates")
        return True


def is_tax(line):
    if line["charge_type"] is not None:
        return line["charge_type"] == "tax"
    return re.search(r"\b(tax|vat)(es|s)?\b", line["description"], re.IGNORECASE) is not None


def is_bundled(invoice):
    """Section 4, 'Bundled invoices'."""
    if not invoice["lines"]:
        return True
    rest = [line for line in invoice["lines"] if not is_tax(line)]
    if len(rest) != 1 or rest[0]["unit_price"] is not None:
        return False
    return Decimal(rest[0]["amount"]) in (Decimal(invoice["net_amount"]), Decimal(invoice["total"]))


def in_the_running(po, invoice):
    """Section 3, 'Company first': what M4 sets aside before scoring."""
    return po["status"] in ("open", "partially_billed") and po["currency"] == invoice["currency"]


def check_input(c, case):
    ok = c.keys(case["vendor"], VENDOR_KEYS, "vendor")
    if ok and not isinstance(case["vendor"]["allow_po_inference"], bool):
        c.err("vendor.allow_po_inference must be a boolean")
    c.day(case["today"], "today")

    numbers = []
    for po in case["purchase_orders"]:
        if not c.keys(po, PO_KEYS, "purchase order", optional=PO_OPTIONAL_KEYS):
            continue
        label = po["po_no"]
        numbers.append(label)
        if po["status"] not in STATUSES:
            c.err(f"{label}: unknown status {po['status']!r}")
        if po["amount_basis"] not in BASES:
            c.err(f"{label}: unknown amount_basis {po['amount_basis']!r}")
        for key in ("approved_amount", "billed", "reserved"):
            c.money(po[key], f"{label}.{key}")
        c.money(po["tolerance_cap"], f"{label}.tolerance_cap", nullable=True)
        c.money(po["base_rate"], f"{label}.base_rate", nullable=True)
        c.number(po["tolerance_pct"], f"{label}.tolerance_pct")
        if po["tolerance_pct"] is not None and NUMBER.match(po["tolerance_pct"]):
            if Decimal(po["tolerance_pct"]) >= 1:
                c.err(f"{label}.tolerance_pct must be a fraction such as '0.02'")
        rate_pct = po.get("rate_tolerance_pct")
        c.number(rate_pct, f"{label}.rate_tolerance_pct")
        if isinstance(rate_pct, str) and NUMBER.match(rate_pct) and Decimal(rate_pct) >= 1:
            c.err(f"{label}.rate_tolerance_pct must be a fraction such as '0.02'")
        if not isinstance(po.get("rate_ceiling_only", False), bool):
            c.err(f"{label}.rate_ceiling_only must be a boolean")
        c.day(po["valid_from"], f"{label}.valid_from", nullable=True)
        c.day(po["valid_till"], f"{label}.valid_till", nullable=True)
        for key in ("requires_itemisation", "single_shipment"):
            if not isinstance(po[key], bool):
                c.err(f"{label}.{key} must be a boolean")
        if c.strings(po["allowed_charge_types"], f"{label}.allowed_charge_types"):
            for t in po["allowed_charge_types"]:
                if t not in CHARGE_TYPES:
                    c.err(f"{label}: unknown charge type {t!r}")
        c.strings(po["freight_refs"], f"{label}.freight_refs")
        line_nos = []
        for line in po["lines"]:
            if not c.keys(line, PO_LINE_KEYS, f"{label} line"):
                continue
            line_nos.append(line["line_no"])
            if line["charge_type"] not in CHARGE_TYPES:
                c.err(f"{label}: unknown charge type {line['charge_type']!r}")
            for key in ("unit_rate", "max_amount", "consumed_amount"):
                c.money(line[key], f"{label} line.{key}", nullable=True)
            for key in ("max_qty", "consumed_qty"):
                c.number(line[key], f"{label} line.{key}")
        if len(line_nos) != len(set(line_nos)):
            c.err(f"{label}: duplicate line_no")
    if len(numbers) != len(set(numbers)):
        c.err("duplicate po_no within the case")

    invoice = case["invoice"]
    if not c.keys(invoice, INVOICE_KEYS, "invoice", optional=frozenset({"po_number_confidence"})):
        return
    if invoice["po_number"] is not None and not isinstance(invoice["po_number"], str):
        c.err("invoice.po_number must be a string or null")
    c.strings(invoice["reference_fields"], "invoice.reference_fields")
    c.strings(invoice["freight_refs"], "invoice.freight_refs")
    c.money(invoice["net_amount"], "invoice.net_amount")
    c.money(invoice["total"], "invoice.total")
    c.day(invoice["invoice_date"], "invoice.invoice_date")
    c.day(invoice["service_date"], "invoice.service_date", nullable=True)
    for index, line in enumerate(invoice["lines"]):
        if not c.keys(line, INVOICE_LINE_KEYS, f"invoice line {index}"):
            return
        if line["charge_type"] is not None and line["charge_type"] not in CHARGE_TYPES:
            c.err(f"invoice line {index}: unknown charge type {line['charge_type']!r}")
        c.money(line["amount"], f"invoice line {index}.amount", negative=True)
        c.money(line["unit_price"], f"invoice line {index}.unit_price", nullable=True)
        c.number(line["qty"], f"invoice line {index}.qty")


def check_arithmetic(c, invoice):
    """Inputs must add up, so that no case also trips an arithmetic check by accident."""
    lines = invoice["lines"]
    net, total = Decimal(invoice["net_amount"]), Decimal(invoice["total"])
    for index, line in enumerate(lines):
        if line["qty"] is not None and line["unit_price"] is not None:
            if Decimal(line["qty"]) * Decimal(line["unit_price"]) != Decimal(line["amount"]):
                c.err(f"invoice line {index}: qty x unit_price != amount")
    if not lines:
        return
    charges = sum((Decimal(x["amount"]) for x in lines if not is_tax(x)), Decimal(0))
    taxes = sum((Decimal(x["amount"]) for x in lines if is_tax(x)), Decimal(0))
    embedded = taxes == 0 and charges == total and net <= total
    if charges != net and not embedded:
        c.err(f"non-tax lines add to {charges}, net_amount is {net}")
    if taxes and net + taxes != total:
        c.err(f"net {net} + tax {taxes} != total {total}")


def check_judge(c, case):
    judge = case["judge"]
    if judge is None:
        return
    if not isinstance(judge, list):
        c.err("judge must be null or a list")
        return
    pos = {po["po_no"]: po for po in case["purchase_orders"]}
    seen = set()
    for entry in judge:
        if not c.keys(entry, JUDGE_KEYS, "judge entry"):
            continue
        index, po_no, answer = entry["line"], entry["po_no"], entry["answer"]
        if not isinstance(index, int) or not 0 <= index < len(case["invoice"]["lines"]):
            c.err(f"judge refers to invoice line {index!r}, which does not exist")
        if po_no not in pos:
            c.err(f"judge refers to unknown PO {po_no!r}")
        elif answer not in ("none", "unsure", "error"):
            if answer not in [line["line_no"] for line in pos[po_no]["lines"]]:
                c.err(f"judge answers line_no {answer!r}, not a line of {po_no}")
        conf = entry["confidence"]
        if not isinstance(conf, (int, float)) or not 0 <= conf <= 1:
            c.err("judge confidence must be a number from 0 to 1")
        if (index, po_no) in seen:
            c.err(f"judge has two answers for line {index} of {po_no}")
        seen.add((index, po_no))


def check_expected(c, case):
    exp = case["expected"]
    if not c.keys(exp, EXPECTED_KEYS, "expected"):
        return
    for key in ("rules", "notes", "candidates"):
        if not c.strings(exp[key], f"expected.{key}"):
            return
    rules, notes, cands = set(exp["rules"]), set(exp["notes"]), set(exp["candidates"])
    if rules - RULES:
        c.err(f"unknown rule IDs {sorted(rules - RULES)}")
    if notes - NOTES:
        c.err(f"unknown note IDs {sorted(notes - NOTES)}")
    if exp["match_method"] not in METHODS:
        c.err(f"unknown match_method {exp['match_method']!r}")
    if exp["outcome"] not in OUTCOMES:
        c.err(f"unknown outcome {exp['outcome']!r}")
    outcome = "exception" if rules else "pass_with_note" if notes else "pass"
    if exp["outcome"] != outcome:
        c.err(f"outcome {exp['outcome']!r} should be {outcome!r} given rules and notes")

    pos = {po["po_no"]: po for po in case["purchase_orders"]}
    vendor = case["vendor"]
    invoice = case["invoice"]
    po_no, method, suggested = exp["po_no"], exp["match_method"], exp["suggested_po"]
    if cands - set(pos):
        c.err(f"candidates not among the case's POs: {sorted(cands - set(pos))}")
    if (po_no is None) != (method is None):
        c.err("po_no and match_method must both be null or both be set")

    if po_no is None:
        if len(rules & NO_MATCH) != 1 or rules - NO_MATCH:
            c.err("with no PO the rules must be exactly PO_AMBIGUOUS or PO_NOT_FOUND")
        if notes or suggested is not None:
            c.err("with no PO there must be no notes and no suggested_po")
        if "PO_AMBIGUOUS" in rules and len(cands) < 2:
            c.err("PO_AMBIGUOUS needs at least two candidates")
        if "PO_AMBIGUOUS" in rules and any(
            pos[x]["vendor_id"] != vendor["id"] for x in cands & set(pos)
        ):
            c.err("only the vendor's own POs can be ambiguous (section 3)")
        if "PO_NOT_FOUND" in rules and invoice["po_number"] is None and cands:
            c.err("PO_NOT_FOUND without a stated number offers no candidates")
        return

    if po_no not in pos:
        c.err(f"expected po_no {po_no!r} is not among the case's POs")
        return
    po = pos[po_no]
    not_ours = "PO_NUMBER_NOT_OURS" in rules  # D-79: a printed number that is none of ours
    if rules & NO_MATCH:
        c.err("a matched PO cannot carry PO_AMBIGUOUS or PO_NOT_FOUND")
    if cands and not not_ours:
        c.err("candidates must be empty when a PO is matched, unless the number is not ours")
    if not_ours and (method != "inferred" or invoice["po_number"] is None):
        c.err("PO_NUMBER_NOT_OURS needs a printed number and a PO found from the rest")
    if method in ("inferred", "reference") and invoice["po_number"] is not None and not not_ours:
        c.err("M3 and M4 apply only when no PO number is printed, or it is not ours")
    if rules & {"PO_NUMBER_CONFLICT", "PO_NUMBER_UNSURE"} and method not in ("exact", "normalised"):
        c.err("PO_NUMBER_CONFLICT and PO_NUMBER_UNSURE are about a printed PO that was found")
    if method in ("exact", "normalised") and invoice["po_number"] is None:
        c.err(f"match_method {method} needs a stated PO number")
    if method == "exact" and invoice["po_number"] is not None:
        if invoice["po_number"].strip().upper() != po_no.strip().upper():
            c.err("match_method exact but the stated number differs from po_no")
    confirm = method == "inferred" and not vendor["allow_po_inference"] and not not_ours
    if ("PO_CONFIRM_INFERRED" in rules) != confirm:
        c.err("PO_CONFIRM_INFERRED must appear exactly for an inferred, uncleared match")
    if suggested is not None:
        if suggested not in pos or suggested == po_no:
            c.err(f"suggested_po {suggested!r} must be another PO of the case")
        elif pos[suggested]["vendor_id"] != vendor["id"]:
            c.err("suggested_po belongs to another vendor")
        if not rules & SUGGESTING:
            c.err("suggested_po is set without a rule that allows it")
        if method == "inferred":
            c.err("suggested_po applies only to a PO matched by M1 to M3")
        if suggested in pos and not in_the_running(pos[suggested], invoice):
            c.err("M4 sets this suggested_po aside (status or currency)")

    foreign = po["vendor_id"] != vendor["id"]
    if method == "inferred":
        digits = re.sub(r"\D", "", po_no)
        named = bool(digits) and any(digits in ref for ref in invoice["reference_fields"])
        if foreign or not (in_the_running(po, invoice) or (not_ours and named)):
            c.err("M4 cannot allot another vendor's, a set-aside status or another currency's PO")
        if "PO_ITEMS_MISMATCH" in rules:
            c.err(
                "M4 blocks a PO that earns nothing for items, so it cannot carry PO_ITEMS_MISMATCH"
            )
    if ("PO_VENDOR_MISMATCH" in rules) != foreign:
        c.err("PO_VENDOR_MISMATCH must appear exactly when the PO is another vendor's")
    if foreign:
        if rules != {"PO_VENDOR_MISMATCH"} or notes:
            c.err("PO_VENDOR_MISMATCH stops all other checks")
        return

    closed = po["status"] in ("closed", "cancelled")
    if ("PO_CLOSED" in rules) != closed:
        c.err("PO_CLOSED does not agree with the PO status")
    when = invoice["service_date"] or invoice["invoice_date"]
    outside = bool(
        (po["valid_from"] and when < po["valid_from"])
        or (po["valid_till"] and when > po["valid_till"])
    )
    if ("PO_EXPIRED" in rules) != (po["status"] == "expired" or outside):
        c.err("PO_EXPIRED does not agree with the status and validity window")
    mismatch = po["currency"] != invoice["currency"]
    if ("CURRENCY_MISMATCH" in rules) != mismatch:
        c.err("CURRENCY_MISMATCH does not agree with the currencies")
    if mismatch and (rules | notes) & SKIPPED_ON_CURRENCY:
        c.err(f"skipped on currency mismatch: {sorted((rules | notes) & SKIPPED_ON_CURRENCY)}")

    bundled = is_bundled(invoice)
    header_only = not po["lines"] and not po["allowed_charge_types"]
    if ("BUNDLED_INVOICE" in notes) != bundled:
        c.err(
            f"BUNDLED_INVOICE expected={'BUNDLED_INVOICE' in notes} but invoice bundled={bundled}"
        )
    if ("LINE_CHECKS_NOT_APPLICABLE" in notes) != (header_only and not bundled):
        c.err("LINE_CHECKS_NOT_APPLICABLE does not agree with the PO having no lines or types")
    if "BREAKDOWN_REQUIRED" in rules and not (
        bundled and (po["requires_itemisation"] or po["base_rate"])
    ):
        c.err("BREAKDOWN_REQUIRED needs a bundled invoice and itemisation or base_rate")
    line_level = {
        "PO_ITEMS_MISMATCH",
        "PO_LINE_NOT_ON_PO",
        "PO_LINE_UNVERIFIED",
        "RATE_MISMATCH",
        "PO_QTY_EXCEEDED",
        "PO_LINE_CAP_EXCEEDED",
        "ACCESSORIAL_NOT_ON_PO",
        "ACCESSORIAL_UNSPECIFIED",
        "ACCESSORIAL_WITHIN_CAP",
        "RATE_NOT_VERIFIABLE",
        "QTY_NOT_VERIFIABLE",
    }
    if (bundled or header_only) and (rules | notes) & line_level:
        c.err("line-level results on an invoice or PO that gets no line checks")
    if {"PO_ITEMS_MISMATCH", "PO_LINE_NOT_ON_PO"} <= rules:
        c.err("PO_ITEMS_MISMATCH and PO_LINE_NOT_ON_PO are exclusive")
    if "TOL_EXCEEDED" in rules and "WITHIN_TOLERANCE" in notes:
        c.err("TOL_EXCEEDED and WITHIN_TOLERANCE are exclusive")
    if "PO_CUMULATIVE_OVERRUN" in rules:
        if Decimal(po["billed"]) <= 0:
            c.err("PO_CUMULATIVE_OVERRUN needs billed > 0")
        # Follows from section 5: it cannot be exceeded on approved without being so on available.
        if not {"TOL_EXCEEDED", "PO_INSUFFICIENT_FUNDS"} <= rules:
            c.err("PO_CUMULATIVE_OVERRUN implies TOL_EXCEEDED and PO_INSUFFICIENT_FUNDS")
    if "UNDER_BILLED" in notes and not po["single_shipment"]:
        c.err("UNDER_BILLED needs a single_shipment PO")
    credit = any(Decimal(line["amount"]) < 0 for line in invoice["lines"])
    if ("CREDIT_APPLIED" in notes) != credit:
        c.err("CREDIT_APPLIED must appear exactly when the invoice has a negative line")
    for results, field in (
        (("PO_QTY_EXCEEDED", "QTY_NOT_VERIFIABLE"), "max_qty"),
        (("RATE_NOT_VERIFIABLE", "RATE_MISMATCH"), "unit_rate"),
        (("PO_LINE_CAP_EXCEEDED",), "max_amount"),
    ):
        if (rules | notes) & set(results) and not any(x[field] is not None for x in po["lines"]):
            c.err(f"{'/'.join(results)} needs a PO line with {field}")


def main():
    c = Checker()
    contract = CONTRACT.read_text(encoding="utf-8") if CONTRACT.exists() else None
    if contract is None:
        c.errors.append(f"contract not found: {CONTRACT}")
    else:
        for rule_id in sorted(RULES | NOTES):
            if f"`{rule_id}`" not in contract:
                c.errors.append(f"{rule_id} is not named in the contract")

    files = sorted(CASES_DIR.glob("*.json"))
    if not files:
        c.errors.append(f"no case files in {CASES_DIR}")
    ids, counts, used = {}, {}, set()
    for path in files:
        c.where = path.name
        try:
            cases = json.loads(path.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            c.err(f"invalid JSON: {error}")
            continue
        if not isinstance(cases, list):
            c.err("top level must be an array")
            continue
        counts[path.stem] = len(cases)
        for position, case in enumerate(cases):
            c.where = f"{path.name}[{position}]"
            if not c.keys(case, CASE_KEYS, "case"):
                continue
            c.where = f"{path.name} {case['id']}"
            if not re.match(r"^PO-[A-Z]+-\d{3}$", case["id"]):
                c.err("id must look like PO-XXX-001")
            if case["id"] in ids:
                c.err(f"duplicate id, also in {ids[case['id']]}")
            ids[case["id"]] = path.name
            if case["category"] != path.stem:
                c.err(f"category {case['category']!r} does not match the file name")
            for key in ("title", "rationale"):
                if not isinstance(case[key], str) or not case[key].strip():
                    c.err(f"{key} must be a non-empty string")
            before = len(c.errors)
            check_input(c, case)
            if len(c.errors) > before:
                continue
            check_arithmetic(c, case["invoice"])
            check_judge(c, case)
            check_expected(c, case)
            if isinstance(case["expected"], dict):
                used |= set(case["expected"].get("rules", []))
                used |= set(case["expected"].get("notes", []))

    c.where = "coverage"
    for rule_id in sorted((RULES | NOTES) - used):
        c.err(f"no case expects {rule_id}")

    for name, count in sorted(counts.items()):
        print(f"  {name:24s} {count:4d}")
    print(f"  {'total':24s} {sum(counts.values()):4d}")
    if c.errors:
        print(f"\nFAILED with {len(c.errors)} error(s):")
        for message in c.errors:
            print(f"  - {message}")
        return 1
    print("\nOK: all cases are well formed and consistent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
