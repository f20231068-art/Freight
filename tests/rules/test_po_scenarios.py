"""The two situations the product owner described, plus the judge's safety behaviour."""

from dataclasses import replace
from datetime import date
from decimal import Decimal as D

import pytest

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


@pytest.mark.parametrize(
    "description", ["Linehaul Chicago to Atlanta", "Linehaul Dallas to Chicago", "LH DAL-CHI"]
)
def test_a_different_or_reversed_route_is_flagged_without_asking_a_model(description):
    judge = Judge(1)  # would say "same" if asked
    bill = invoice(linehaul(description), po_number="PO-5521")
    assert check_po(bill, VENDOR, (LANE_PO,), judge).rules == {"PO_ITEMS_MISMATCH"}
    assert judge.asked == 0


def unclear():
    return invoice(
        InvoiceLine("Dedicated freight Joliet run", D("9000.00"), unit_price=D("9000.00")),
        po_number="PO-5521",
    )


def test_unclear_wording_never_passes_without_a_confident_answer():
    for judge in (None, Judge("unsure"), Judge(1, confidence=0.5), Judge(error=TimeoutError())):
        assert check_po(unclear(), VENDOR, (LANE_PO,), judge).rules == {"PO_LINE_UNVERIFIED"}


def test_judge_decides_whether_unclear_wording_is_the_po_item():
    assert check_po(unclear(), VENDOR, (LANE_PO,), Judge(1)).outcome == "pass"
    assert check_po(unclear(), VENDOR, (LANE_PO,), Judge("none")).rules == {"PO_ITEMS_MISMATCH"}


def test_route_alone_picks_the_po_without_a_model():
    atlanta = replace(
        LANE_PO,
        po_no="PO-5600",
        lines=(POLine(1, "base_rate", "Linehaul Chicago to Atlanta", unit_rate=D("9000.00")),),
    )
    result = check_po(invoice(linehaul()), VENDOR, (atlanta, LANE_PO))
    assert (result.po_no, result.match_method) == ("PO-5521", "inferred")


def priced(po_no, rate, **changes):
    line = POLine(1, "base_rate", "Linehaul Chicago to Dallas", unit_rate=D(rate))
    return replace(LANE_PO, po_no=po_no, lines=(line,), **changes)


def test_the_po_whose_rate_agrees_wins_and_the_reasons_are_recorded():
    result = check_po(invoice(linehaul()), VENDOR, (priced("PO-1000", "8000.00"), LANE_PO))
    assert (result.po_no, result.outcome) == ("PO-5521", "pass")
    winner, loser = result.allocation
    assert (winner.po_no, winner.score) == ("PO-5521", 100)
    assert loser.score < winner.score
    assert {c.key for c in winner.criteria} == {"items", "rates", "balance"}


def test_two_equally_good_pos_are_left_to_a_person():
    result = check_po(invoice(linehaul()), VENDOR, (priced("PO-1000", "9000.00"), LANE_PO))
    assert result.rules == {"PO_AMBIGUOUS"}
    assert result.candidates == ("PO-1000", "PO-5521")


def test_an_expired_po_that_fits_is_allotted_and_flagged_rather_than_lost():
    expired = replace(LANE_PO, valid_till=date(2026, 11, 1))
    result = check_po(invoice(linehaul()), VENDOR, (expired,))
    assert (result.po_no, result.rules) == ("PO-5521", {"PO_EXPIRED"})


def test_a_current_po_beats_an_expired_one_with_the_same_items():
    expired = priced("PO-1000", "9000.00", valid_till=date(2026, 11, 1))
    current = priced("PO-2000", "9000.00", valid_till=date(2026, 12, 31))
    assert check_po(invoice(linehaul()), VENDOR, (expired, current)).po_no == "PO-2000"


@pytest.mark.parametrize(
    "price,ceiling_only,threshold,flagged",
    [
        ("9090.00", False, None, False),  # exactly 1% over
        ("9100.00", False, None, True),
        ("9100.00", False, "0.02", False),  # the PO allows 2%
        ("8000.00", False, None, True),
        ("8000.00", True, None, False),  # the PO only caps the rate
        ("9100.00", True, None, True),
    ],
)
def test_rate_threshold_comes_from_the_po(price, ceiling_only, threshold, flagged):
    po = replace(
        LANE_PO,
        rate_ceiling_only=ceiling_only,
        rate_tolerance_pct=None if threshold is None else D(threshold),
    )
    result = check_po(invoice(linehaul(price=price), po_number="PO-5521"), VENDOR, (po,))
    assert ("RATE_MISMATCH" in result.rules) is flagged


def test_judge_is_not_called_when_the_wording_already_matches():
    judge = Judge("none")
    result = check_po(invoice(linehaul(), po_number="PO-5521"), VENDOR, (LANE_PO,), judge)
    assert result.outcome == "pass"
    assert judge.asked == 0


def test_a_po_with_no_item_details_does_not_beat_one_that_covers_most_of_the_invoice():
    typed = replace(LANE_PO, po_no="PO-TYPED", lines=(), allowed_charge_types=("base_rate",))
    bare = replace(LANE_PO, po_no="PO-BARE", lines=(), allowed_charge_types=())
    storage = InvoiceLine("Warehousing", D("100.00"))
    result = check_po(invoice(linehaul(), storage), VENDOR, (bare, typed))
    assert (result.po_no, result.rules) == ("PO-TYPED", {"PO_LINE_NOT_ON_PO"})
