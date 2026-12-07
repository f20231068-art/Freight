"""The two situations the product owner described, plus the judge's safety behaviour."""

from datetime import date
from decimal import Decimal as D

from app.rules.po_match import check_po
from app.rules.types import PO, Invoice, InvoiceLine, JudgeAnswer, POLine, Vendor

VENDOR = Vendor("V1", allow_po_inference=True)

LANE_PO = PO(
    po_no="PO-5521",
    vendor_id="V1",
    approved_amount=D("10000.00"),
    allowed_charge_types=("base_rate", "fuel_surcharge"),
    lines=(
        POLine(1, "base_rate", "Linehaul Chicago to Dallas", unit="load", unit_rate=D("9000.00")),
    ),
)
STORAGE_PO = PO(
    po_no="PO-7001",
    vendor_id="V1",
    approved_amount=D("20000.00"),
    lines=(POLine(1, "storage", "Pallet storage", unit="pallet", unit_rate=D("18.00")),),
)


def invoice(*lines, po_number=None, net=None):
    total = net or sum((line.amount for line in lines), D("0"))
    return Invoice(
        vendor_id="V1",
        net_amount=total,
        total=total,
        po_number=po_number,
        invoice_date=date(2026, 12, 1),
        lines=tuple(lines),
    )


def linehaul(description="Linehaul CHI-DAL", price="9000.00"):
    return InvoiceLine(description, D(price), qty=D("1"), unit="load", unit_price=D(price))


def test_no_po_number_the_items_pick_the_purchase_order():
    result = check_po(invoice(linehaul()), VENDOR, (STORAGE_PO, LANE_PO))
    assert (result.po_no, result.match_method, result.outcome) == ("PO-5521", "inferred", "pass")
    assert "PO-7001" in result.excluded


def test_inferred_po_needs_confirmation_unless_the_vendor_is_cleared():
    result = check_po(invoice(linehaul()), Vendor("V1"), (STORAGE_PO, LANE_PO))
    assert result.rules == {"PO_CONFIRM_INFERRED"}


def test_stated_po_with_items_from_another_po_is_flagged_and_not_switched():
    storage = InvoiceLine(
        "Pallet storage", D("1800.00"), qty=D("100"), unit="pallet", unit_price=D("18.00")
    )
    result = check_po(invoice(storage, po_number="PO-5521"), VENDOR, (STORAGE_PO, LANE_PO))
    assert result.po_no == "PO-5521"
    assert "PO_ITEMS_MISMATCH" in result.rules
    assert result.suggested_po == "PO-7001"


def test_rate_above_the_agreed_rate_is_an_exception():
    result = check_po(invoice(linehaul(price="9100.00"), po_number="PO-5521"), VENDOR, (LANE_PO,))
    assert result.rules == {"RATE_MISMATCH"}
    assert result.outcome == "exception"


class Judge:
    def __init__(self, answer=None, confidence=0.99, error=None):
        self.answer, self.confidence, self.error, self.asked = answer, confidence, error, 0

    def ask(self, *args):
        self.asked += 1
        if self.error:
            raise self.error
        return JudgeAnswer(self.answer, self.confidence)


def wrong_lane():
    return invoice(linehaul("Linehaul Chicago to Atlanta"), po_number="PO-5521")


def test_a_different_lane_never_passes_without_a_confident_answer():
    for judge in (None, Judge("unsure"), Judge(1, confidence=0.5), Judge(error=TimeoutError())):
        assert check_po(wrong_lane(), VENDOR, (LANE_PO,), judge).rules == {"PO_LINE_UNVERIFIED"}


def test_judge_saying_none_flags_the_item():
    result = check_po(wrong_lane(), VENDOR, (LANE_PO,), Judge("none"))
    assert result.rules == {"PO_ITEMS_MISMATCH"}


def test_judge_is_not_called_when_the_wording_already_matches():
    judge = Judge("none")
    result = check_po(invoice(linehaul(), po_number="PO-5521"), VENDOR, (LANE_PO,), judge)
    assert result.outcome == "pass"
    assert judge.asked == 0
