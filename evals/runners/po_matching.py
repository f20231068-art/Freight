"""Run the PO matching eval set against the rule engine.

uv run python -m evals.runners.po_matching
"""

import json
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

from app.rules.po_match import check_po
from app.rules.types import PO, Invoice, InvoiceLine, JudgeAnswer, POLine, Vendor

CASES = Path(__file__).resolve().parent.parent / "po_matching" / "cases"


def load_cases() -> list[dict]:
    return [
        case
        for path in sorted(CASES.glob("*.json"))
        for case in json.loads(path.read_text(encoding="utf-8"))
    ]


def _dec(value):
    return None if value is None else Decimal(str(value))


def _date(value):
    return None if value is None else date.fromisoformat(value)


def _po(data: dict) -> PO:
    lines = tuple(
        POLine(
            line_no=line["line_no"],
            charge_type=line["charge_type"],
            description=line["description"],
            unit=line.get("unit"),
            **{
                key: _dec(line.get(key))
                for key in (
                    "unit_rate",
                    "max_qty",
                    "max_amount",
                    "consumed_qty",
                    "consumed_amount",
                )
            },
        )
        for line in data["lines"]
    )
    return PO(
        po_no=data["po_no"],
        vendor_id=data["vendor_id"],
        approved_amount=_dec(data["approved_amount"]),
        status=data["status"],
        currency=data["currency"],
        billed=_dec(data["billed"]),
        reserved=_dec(data["reserved"]),
        amount_basis=data["amount_basis"],
        valid_from=_date(data.get("valid_from")),
        valid_till=_date(data.get("valid_till")),
        tolerance_pct=_dec(data.get("tolerance_pct")),
        tolerance_cap=_dec(data.get("tolerance_cap")),
        allowed_charge_types=tuple(data["allowed_charge_types"]),
        lines=lines,
        base_rate=_dec(data.get("base_rate")),
        requires_itemisation=data["requires_itemisation"],
        freight_refs=tuple(data["freight_refs"]),
        single_shipment=data["single_shipment"],
        rate_tolerance_pct=_dec(data.get("rate_tolerance_pct")),
        rate_ceiling_only=data.get("rate_ceiling_only", False),
    )


def _invoice(data: dict, vendor_id: str) -> Invoice:
    return Invoice(
        vendor_id=vendor_id,
        net_amount=_dec(data["net_amount"]),
        total=_dec(data["total"]),
        currency=data["currency"],
        po_number=data.get("po_number"),
        po_number_confidence=float(data.get("po_number_confidence", 1.0)),
        reference_fields=tuple(data["reference_fields"]),
        invoice_date=_date(data.get("invoice_date")),
        service_date=_date(data.get("service_date")),
        freight_refs=tuple(data["freight_refs"]),
        lines=tuple(
            InvoiceLine(
                description=line["description"],
                amount=_dec(line.get("amount")),
                charge_type=line.get("charge_type"),
                qty=_dec(line.get("qty")),
                unit=line.get("unit"),
                unit_price=_dec(line.get("unit_price")),
            )
            for line in data["lines"]
        ),
    )


class ScriptedJudge:
    """Replays the answers written in a case, so results never depend on a model."""

    def __init__(self, entries: list[dict]):
        self._answers = {(e["line"], e["po_no"]): e for e in entries}

    def ask(self, line_index, line, po, candidates) -> JudgeAnswer:
        entry = self._answers.get((line_index, po.po_no))
        if entry is None:
            return JudgeAnswer("unsure")
        if entry["answer"] == "error":
            raise TimeoutError("scripted judge failure")
        return JudgeAnswer(entry["answer"], float(entry.get("confidence", 0.95)))


def run_case(case: dict) -> dict:
    vendor = Vendor(case["vendor"]["id"], case["vendor"]["allow_po_inference"])
    judge = None if case.get("judge") is None else ScriptedJudge(case["judge"])
    result = check_po(
        _invoice(case["invoice"], vendor.id),
        vendor,
        tuple(_po(p) for p in case["purchase_orders"]),
        judge,
    )
    return {
        "po_no": result.po_no,
        "match_method": result.match_method,
        "outcome": result.outcome,
        "rules": sorted(result.rules),
        "notes": sorted(result.notes),
        "candidates": sorted(result.candidates),
        "suggested_po": result.suggested_po,
    }


def differences(case: dict, actual: dict) -> dict:
    """field -> (expected, actual) for everything that does not match."""
    found = {}
    for key, value in actual.items():
        expected = case["expected"][key]
        if isinstance(expected, list):
            expected = sorted(expected)
        if expected != value:
            found[key] = (expected, value)
    return found


def main() -> int:
    cases = load_cases()
    failures = []
    for case in cases:
        try:
            diff = differences(case, run_case(case))
        except Exception as error:  # a crash is a failure, not the end of the run
            diff = {"error": ("a result", f"{type(error).__name__}: {error}")}
        if diff:
            failures.append((case, diff))

    for case, diff in failures:
        print(f"FAIL {case['id']}  {case['title']}")
        for key, (expected, actual) in diff.items():
            print(f"     {key}: expected {expected!r}, got {actual!r}")
    print(f"\n{len(cases) - len(failures)}/{len(cases)} cases pass")
    return 1 if failures or not cases else 0


if __name__ == "__main__":
    sys.exit(main())
