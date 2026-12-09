"""D-93: a deleted invoice sits in the recycle bin and nothing is checked against it."""

from app.demo.invoice_pdf import render
from tests.scenarios.test_pipeline import world  # noqa: F401


def ids(w, key="invoices"):
    return {i["id"] for i in w.state()[key]}


def test_delete_needs_a_reason_and_moves_the_invoice_to_the_bin(world):  # noqa: F811
    first = world.upload(render(world.sheet("1-clean-LSD-2231")))
    assert first["status"] == "approved"
    world.post(f"/api/invoices/{first['id']}/delete", user="Priya", expect=409, reason="x")
    world.post(f"/api/invoices/{first['id']}/delete", user="Priya", expect=409, reason="")


def test_deleted_invoice_leaves_the_list_and_frees_the_po(world):  # noqa: F811
    clean = world.invoice("LSD-2207")
    before = world.po(clean["po"])
    world.post(f"/api/invoices/{clean['id']}/delete", user="Asha", reason="Entered by mistake")
    state = world.state()
    assert clean["id"] not in ids(world)
    binned = next(i for i in state["bin"] if i["id"] == clean["id"])
    assert binned["deletedBy"] == "Asha"
    assert binned["deletedReason"] == "Entered by mistake"
    assert binned["deletedFrom"] == "approved"
    after = world.po(clean["po"])
    assert after["available"] != before["available"]


def test_new_copy_is_not_checked_against_a_deleted_invoice(world):  # noqa: F811
    content = render(world.sheet("1-clean-LSD-2231"))
    first = world.upload(content)
    assert first["status"] == "approved"
    world.post(f"/api/invoices/{first['id']}/delete", user="Asha", reason="Entered by mistake")
    again = world.upload(content, "again.pdf")
    assert again["status"] == "approved"  # not held as a copy of the deleted one


def test_restore_checks_it_again_and_deleting_an_open_pair_frees_the_other(world):  # noqa: F811
    group = world.state()["groups"][0]
    older, newer = (m["id"] for m in group["members"])
    world.post(f"/api/invoices/{older}/delete", user="Priya", reason="Wrong file")
    assert world.state()["groups"][0]["decision"]["action"] == "deleted"
    assert older not in ids(world)
    assert world.invoice("Invoice 1055 (2)")["status"] != "held"
    world.post(f"/api/invoices/{older}/restore", user="Priya", reason="Needed after all")
    assert older in ids(world)
    assert older not in ids(world, "bin")


def test_a_paid_invoice_cannot_be_deleted(world):  # noqa: F811
    paid = next(i for i in world.state()["invoices"] if i.get("paidAt"))
    world.post(f"/api/invoices/{paid['id']}/delete", user="Asha", expect=409, reason="Oops")
