"""D-78: telling which vendor sent a bill when the name read is not one we know."""

import pytest
from sqlalchemy import select
from test_pipeline import world  # noqa: F401
from test_second_look import CLEAN, Jev, Reader, use

from app.db import read_session, write_session
from app.demo.invoice_pdf import render
from app.extraction.schema import Value
from app.models import Invoice, Vendor
from app.rules.vendor_facts import (
    PageFacts,
    VendorRecord,
    agreeing,
    differing,
    facts_in,
    learnable,
    resembles,
    shortlist,
)

LSD = "Lone Star Drayage"
PAGE = "LONESTAR\nRemit to: PO Box 7, Laredo TX\nMC# 123456  USDOT 7654321\nar@lonestardrayage.com"


class Sure(Jev):
    """Jev, as sure as a test says, choosing Lone Star Drayage when it is on the list."""

    def __init__(self, sure, **answers):
        super().__init__(vendor=lambda c: next((k for k, v in c.items() if v == LSD), "none"))
        self.sure = sure
        self.lists = []

    def choose(self, state, instructions, criteria):
        choice, _ = super().choose(state, instructions, criteria)
        if "Which of these companies" in instructions:
            self.lists.append([v for k, v in criteria.items() if k != "none"])
            return choice, self.sure
        return choice, 0.9


class Page(Reader):
    def __init__(self, change=None, text=PAGE):
        super().__init__(change)
        self.page = text

    def text(self, _path):
        return self.page


def short_name(found):
    found.fields["vendor_name"] = Value("LONESTAR", 0.98)
    return found


def no_name(found):
    found.fields.pop("vendor_name", None)
    return found


def set_vendor(world, **values):  # noqa: F811
    with write_session(world.engine) as session:
        vendor = session.scalars(select(Vendor).where(Vendor.name == LSD)).one()
        for key, value in values.items():
            setattr(vendor, key, value)


def ids(got):
    return {r["id"] for r in got["rules"]}


def test_jev_sure_and_a_fact_on_record_identifies_the_vendor(world):  # noqa: F811
    set_vendor(world, mc_number="MC-123456")
    use(world, Page(short_name), Sure(0.85))
    got = world.upload(render(world.sheet(CLEAN)))
    assert (got["status"], got["vendor"]) == ("approved", LSD)
    vendor_step = next(s for s in got["stages"] if s["name"] == "Vendor")
    assert "MC number" in vendor_step["found"]


def test_jev_sure_without_a_fact_is_a_suggestion_to_confirm(world):  # noqa: F811
    use(world, Page(short_name), Sure(0.85))
    got = world.upload(render(world.sheet(CLEAN)))
    assert got["status"] == "exception" and ids(got) == {"VENDOR_UNKNOWN"}
    assert got["vendorGuess"] == LSD
    assert "nothing else on the page confirms it" in got["suggested"]


def test_jev_half_sure_is_shown_as_possible(world):  # noqa: F811
    set_vendor(world, mc_number="123456")  # a fact does not lift a weak answer to automatic
    use(world, Page(short_name), Sure(0.6))
    got = world.upload(render(world.sheet(CLEAN)))
    assert got["status"] == "exception" and got["vendorGuess"] == LSD
    assert got["suggested"].startswith(f"Possibly {LSD}")


def test_jev_unsure_holds_the_bill_and_never_rejects_it(world):  # noqa: F811
    use(world, Page(short_name), Sure(0.3))
    got = world.upload(render(world.sheet(CLEAN)))
    assert got["status"] == "exception" and ids(got) == {"VENDOR_UNKNOWN"}
    assert got["vendorGuess"] is None
    assert got["suggested"].startswith("Add the vendor")


def test_a_fact_alone_is_offered_when_jev_cannot_say(world):  # noqa: F811
    set_vendor(world, usdot_number="7654321")
    use(world, Page(short_name), Sure(0.2))
    got = world.upload(render(world.sheet(CLEAN)))
    assert got["status"] == "exception" and got["vendorGuess"] == LSD
    assert "USDOT number" in got["suggested"]


def test_no_name_read_but_identified_from_the_page(world):  # noqa: F811
    set_vendor(world, web_domain="lonestardrayage.com")
    use(world, Page(no_name), Sure(0.9))
    got = world.upload(render(world.sheet(CLEAN)))
    assert (got["status"], got["vendor"]) == ("approved", LSD)


def test_no_name_read_and_unconfirmed_goes_to_data_review_with_the_guess(world):  # noqa: F811
    use(world, Page(no_name), Sure(0.9))
    got = world.upload(render(world.sheet(CLEAN)))
    assert got["status"] == "review" and "MISSING_VENDOR" in ids(got)
    assert got["vendorGuess"] == LSD


def test_approval_teaches_the_vendors_facts_once(world):  # noqa: F811
    use(world, Page(), Sure(0.9))
    got = world.upload(render(world.sheet(CLEAN)))
    assert got["status"] == "approved"
    with read_session(world.engine) as session:
        vendor = session.scalars(select(Vendor).where(Vendor.name == LSD)).one()
        assert (vendor.mc_number, vendor.usdot_number, vendor.web_domain) == (
            "123456",
            "7654321",
            "lonestardrayage.com",
        )


def test_a_different_mc_number_holds_the_bill(world):  # noqa: F811
    set_vendor(world, mc_number="999999")
    use(world, Page(), Sure(0.9))
    got = world.upload(render(world.sheet(CLEAN)))
    assert got["status"] == "exception" and "VENDOR_ID_CHANGED" in ids(got)


def test_another_vendors_number_holds_the_bill(world):  # noqa: F811
    with write_session(world.engine) as session:
        session.add(Vendor(name="Gulf Coast Haulers", mc_number="123456"))
    use(world, Page(), Sure(0.9))
    got = world.upload(render(world.sheet(CLEAN)))
    assert got["status"] == "exception" and "VENDOR_FACTS_OTHER" in ids(got)


def test_jev_sees_the_twenty_likeliest_vendors(world):  # noqa: F811
    with write_session(world.engine) as session:
        for i in range(40):
            session.add(Vendor(name=f"Aardvark Freight {i:02}"))
    jev = Sure(0.85)
    use(world, Page(short_name), jev)
    world.upload(render(world.sheet(CLEAN)))
    assert len(jev.lists[0]) == 20 and jev.lists[0][0] == LSD


def test_approving_over_a_verified_change_updates_the_record(world):  # noqa: F811
    set_vendor(world, mc_number="999999")
    use(world, Page(), Sure(0.9))
    got = world.upload(render(world.sheet(CLEAN)))
    assert "VENDOR_ID_CHANGED" in ids(got)
    world.post(f"/api/invoices/{got['id']}/approve", reason="Verified with the vendor by phone")
    with read_session(world.engine) as session:
        vendor = session.scalars(select(Vendor).where(Vendor.name == LSD)).one()
        assert vendor.mc_number == "123456"
    again = world.upload(render(world.sheet(CLEAN)))  # the next bill is not held for it
    assert "VENDOR_ID_CHANGED" not in ids(again)


# --- the rules on their own ----------------------------------------------------------------------


def test_facts_are_read_from_page_text():
    page = facts_in(
        "MC # 123456 | US DOT No. 7654321 | EIN: 12-3456789 | billing@acme-freight.com "
        "www.acmefreight.com | sent from someone@gmail.com"
    )
    assert page.mc == {"123456"} and page.usdot == {"7654321"} and page.ein == {"123456789"}
    assert page.domains == {"acme-freight.com", "acmefreight.com"}


def test_a_shared_fact_proves_nothing():
    page = PageFacts(mc=frozenset({"123456"}))
    one = VendorRecord(1, "A", mc="123456")
    two = VendorRecord(2, "B", mc="123456")
    assert agreeing(one, page, None, [one]) == ["MC number"]
    assert agreeing(one, page, None, [one, two]) == []


def test_only_numbers_shown_with_another_value_differ():
    record = VendorRecord(1, "A", mc="123456", domain="a.com")
    assert differing(record, PageFacts(mc=frozenset({"999"}))) == ["MC number"]
    assert differing(record, PageFacts()) == []
    assert differing(record, PageFacts(domains=frozenset({"b.com"}))) == []


@pytest.mark.parametrize(
    ("domain", "name", "same"),
    [
        ("lonestardrayage.com", LSD, True),
        ("lsd.com", LSD, True),
        ("ar.lonestar.us", LSD, True),
        ("ourcompany.com", LSD, False),
    ],
)
def test_a_domain_is_learned_only_if_it_looks_like_the_vendor(domain, name, same):
    assert resembles(domain, name) is same


def test_two_numbers_on_a_page_teach_nothing():
    page = PageFacts(mc=frozenset({"1", "2"}), usdot=frozenset({"7"}))
    assert learnable(page, "fp", "A") == {"bank": "fp", "usdot": "7"}


def test_shortlist_puts_backed_and_printed_names_first():
    records = [VendorRecord(i, f"Zed {i}") for i in range(5)]
    records += [VendorRecord(9, "Acme Freight", mc="555"), VendorRecord(8, "Blue Line")]
    got = shortlist(records, None, "Blue Line Inc  MC 555", PageFacts(mc=frozenset({"555"})), None)
    assert [r.name for r in got[:2]] == ["Acme Freight", "Blue Line"]


def test_the_invoice_keeps_the_page_facts(world):  # noqa: F811
    use(world, Page(), Sure(0.9))
    got = world.upload(render(world.sheet(CLEAN)))
    with read_session(world.engine) as session:
        from app.pipeline import data

        assert data.page_facts(session, int(got["id"])).mc == {"123456"}
        assert session.get(Invoice, int(got["id"])) is not None
