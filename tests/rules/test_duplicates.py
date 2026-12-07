"""LOGIC doc section 5, with DECISIONS D-01 to D-03 and D-50."""

from dataclasses import replace
from datetime import date
from decimal import Decimal as D

import pytest

from app.rules.duplicate_resolution import describe, explain, options, suggest
from app.rules.duplicates import DupDoc, compare, line_diff, normalise_invoice_no
from app.rules.types import InvoiceLine


def line(description, amount, qty=None, price=None):
    return InvoiceLine(
        description,
        D(amount),
        qty=None if qty is None else D(qty),
        unit_price=None if price is None else D(price),
    )


LINES = (
    line("Linehaul Chicago to Dallas", "9000.00", "1", "9000.00"),
    line("Fuel surcharge", "620.00"),
    line("Detention at delivery", "250.00", "5", "50.00"),
)

MONDAY = DupDoc(
    id="a",
    vendor_id="acme",
    number="INV-1041",
    total=D("9870.00"),
    invoice_date=date(2026, 12, 7),
    po_number="PO-5521",
    freight_refs=("PRO 778812",),
    lines=LINES,
    file_hash="aaa",
)
TUESDAY = replace(
    MONDAY,
    id="b",
    number="Invoice 1041 (2)",
    total=D("10320.00"),
    invoice_date=date(2026, 12, 8),
    lines=(*LINES, line("Detention at pickup", "450.00", "9", "50.00")),
    file_hash="bbb",
)


def points(match):
    return {s.key: s.earned for s in match.signals if s.available and s.earned}


def test_the_worked_example_scores_93():
    match = compare(MONDAY, TUESDAY)
    assert points(match) == {
        "number": 30,
        "reference": 20,
        "lines": 18,
        "amount": 10,
        "po": 10,
        "date": 5,
    }
    assert (match.score, match.label, match.hard_rules, match.forms_group) == (
        93,
        "probable",
        ("DUP-03",),
        True,
    )


@pytest.mark.parametrize(
    "raw,core,suffix",
    [
        ("INV-1041", "1041", ""),
        ("Invoice 1041 (2)", "1041", ""),
        ("inv 0001041", "1041", ""),
        ("INVOICE NO. 1041 COPY", "1041", ""),
        ("1041-A", "1041", "A"),
        ("1041 REV", "1041", "REV"),
        ("1041-1", "1041", "1"),
        ("GL-0093", "GL0093", ""),
        ("NOVA-12", "NOVA12", ""),
    ],
)
def test_invoice_numbers_are_normalised(raw, core, suffix):
    assert normalise_invoice_no(raw) == (core, suffix)


@pytest.mark.parametrize(
    "number,earned",
    [("1041", 30), ("1041-A", 24), ("1O41", 20), ("1042", 20), ("1052", 10), ("7788", 0)],
)
def test_number_points(number, earned):
    signal = next(s for s in compare(MONDAY, replace(TUESDAY, number=number)).signals)
    assert (signal.key, signal.earned) == ("number", earned)


def test_same_file_is_certain():
    match = compare(MONDAY, replace(MONDAY, id="b"))
    assert (match.score, match.label, match.hard_rules[0]) == (100, "certain", "DUP-01")


def test_same_number_total_and_suffix_is_certain():
    resend = replace(MONDAY, id="b", number="INV 1041", file_hash="zzz")
    match = compare(MONDAY, resend)
    assert (match.score, match.hard_rules) == (100, ("DUP-02",))


def test_a_revision_forms_a_group_even_when_little_else_agrees():
    bare = replace(
        TUESDAY, freight_refs=(), po_number=None, lines=(), total=D("50.00"), invoice_date=None
    )
    match = compare(MONDAY, bare)
    assert match.hard_rules == ("DUP-03",)
    assert match.forms_group


def test_same_load_and_charge_billed_by_another_company_is_certain():
    factor = replace(MONDAY, id="b", vendor_id="factorco", number="F-9", file_hash="zzz")
    match = compare(MONDAY, factor)
    assert (match.score, match.label, match.hard_rules) == (100, "certain", ("DUP-04",))


def test_same_load_different_charge_is_not_dup_04():
    later = replace(
        MONDAY,
        id="b",
        number="INV-2000",
        total=D("125.00"),
        lines=(line("Lumper", "125.00"),),
        file_hash="zzz",
        invoice_date=date(2027, 3, 1),
        po_number="PO-9",
    )
    match = compare(MONDAY, later)
    assert match.hard_rules == ()
    assert not match.forms_group


def test_missing_signals_are_left_out_and_the_score_is_rescaled():
    older = replace(MONDAY, number=None, freight_refs=())
    newer = replace(older, id="b", file_hash="zzz", invoice_date=date(2026, 12, 20))
    match = compare(older, newer)
    # lines 25 + amount 15 + PO 10 + date 2, of 25 + 15 + 10 + 8 + 5 available
    assert match.score == 83
    assert not next(s for s in match.signals if s.key == "number").available


def test_one_signal_alone_is_never_more_than_similar():
    older = replace(MONDAY, number=None, freight_refs=(), lines=(), po_number=None)
    newer = replace(older, id="b", file_hash="zzz", invoice_date=None)
    match = compare(older, newer)
    assert match.score >= 60
    assert (match.label, match.forms_group) == ("similar", False)


def test_recurring_billing_does_not_count_the_same_amount_and_date():
    rent = replace(
        MONDAY, number="R-100", freight_refs=(), recurring_vendor=True, billing_period="2026-11"
    )
    next_month = replace(
        rent, id="b", number="R-207", file_hash="zzz", billing_period="2026-12"
    )
    assert "amount" not in points(compare(rent, next_month))
    assert "date" not in points(compare(rent, next_month))


def test_line_difference_explains_the_gap():
    rows = line_diff(MONDAY, TUESDAY)
    assert [r.status for r in rows] == ["same", "same", "same", "added"]
    assert (rows[-1].description, rows[-1].newer) == ("Detention at pickup", D("450.00"))


def test_a_revision_suggests_keeping_the_newer_one():
    action, why = suggest(MONDAY, TUESDAY, compare(MONDAY, TUESDAY), older_paid=False)
    assert action == "keep_newer"
    assert "one charge" in why


def test_an_identical_resend_suggests_keeping_the_earlier_one():
    resend = replace(MONDAY, id="b", file_hash="aaa")
    action, _ = suggest(MONDAY, resend, compare(MONDAY, resend), older_paid=False)
    assert action == "keep_older"


def actions(**changes):
    settings = {"older_paid": False, "uploaders": ("sam", "sam"), "resolver": "priya"}
    newer = changes.pop("newer", TUESDAY)
    settings.update(changes)
    return {o.action: o for o in options(MONDAY, newer, compare(MONDAY, newer), **settings)}


def test_choices_for_two_unpaid_invoices():
    found = actions()
    assert set(found) == {"keep_newer", "keep_older", "keep_both", "discard_all"}
    assert found["keep_newer"].second_approver == ()
    assert found["keep_newer"].fate == {"a": "superseded", "b": "rerun"}
    assert found["keep_older"].fate == {"a": "rerun", "b": "duplicate"}
    # D-01: keeping both on a hard rule needs a second person.
    assert found["keep_both"].second_approver


def test_a_paid_invoice_cannot_be_removed_and_every_choice_needs_a_second_person():
    found = actions(older_paid=True)
    assert set(found) == {"keep_older", "pay_difference", "keep_both"}
    assert all(o.second_approver for o in found.values())
    assert found["pay_difference"].fate == {"a": "paid", "b": "difference"}


def test_nothing_to_pay_when_the_new_one_is_not_higher():
    resend = replace(MONDAY, id="b", file_hash="zzz")
    assert "pay_difference" not in actions(older_paid=True, newer=resend)


def test_whoever_uploaded_a_member_cannot_decide_alone():
    assert actions(uploaders=("sam", "priya"))["keep_newer"].second_approver


def test_a_large_group_needs_a_second_person():
    big = replace(TUESDAY, total=D("16000.00"))
    assert actions(newer=big)["keep_newer"].second_approver


def test_the_note_says_what_matched_and_what_is_new():
    note = explain(MONDAY, TUESDAY, compare(MONDAY, TUESDAY))
    assert note == (
        "This has the same invoice number, shipment and PO number as INV-1041. "
        "New on the newer one: Detention at pickup ($450.00). It asks for $450.00 more."
    )


def test_each_choice_says_what_it_will_do():
    said = describe(actions()["keep_newer"], MONDAY, TUESDAY)
    assert said == [
        "INV-1041 is marked superseded and will not be paid.",
        "Invoice 1041 (2) continues and is checked again from PO match.",
    ]
