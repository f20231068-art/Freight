"""D-79: a printed PO number is checked against the charges, so a misread one is caught."""

from test_pipeline import world  # noqa: F401
from test_second_look import CLEAN, Reader, use

from app.demo.invoice_pdf import render
from app.extraction.schema import Value


def po_read(text, confidence):
    def change(found):
        found.fields["po_number"] = Value(text, confidence)
        return found

    return change


def ids(got):
    return {r["id"] for r in got["rules"]}


def test_a_po_number_read_with_low_confidence_is_not_sent_to_data_review(world):  # noqa: F811
    use(world, Reader(po_read("PO-5602", 0.55)), None)
    got = world.upload(render(world.sheet(CLEAN)))
    assert (got["status"], got["po"]) == ("approved", "PO-5602")


def test_a_misread_number_that_is_not_ours_uses_the_po_the_charges_fit(world):  # noqa: F811
    use(world, Reader(po_read("PO-5620", 0.97)), None)
    got = world.upload(render(world.sheet(CLEAN)))
    assert got["status"] == "exception"
    assert ids(got) == {"PO_NUMBER_NOT_OURS"}
    assert got["po"] == "PO-5602"


def test_an_unknown_number_with_nothing_fitting_is_not_found(world):  # noqa: F811
    def nothing_fits(found):
        found.fields["po_number"] = Value("PO-9999", 0.97)
        found.lines = [{"description": "Pallet storage", "amount": "1400.00"}]
        found.fields.pop("shipment_references", None)  # nothing names a PO either
        return found

    use(world, Reader(nothing_fits), None)
    got = world.upload(render(world.sheet(CLEAN)))
    assert (got["status"], got["po"], sorted(ids(got))) == ("exception", None, ["PO_NOT_FOUND"])
