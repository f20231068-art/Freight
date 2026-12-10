"""D-81, D-94: anyone adds an approved vendor; the AP lead keeps the list."""

from sqlalchemy import select
from test_pipeline import world  # noqa: F401
from test_second_look import CLEAN, Reader, use

from app.db import read_session
from app.demo.invoice_pdf import render
from app.extraction.schema import Value
from app.models import AuditLog, Vendor

LEAD = {"X-User": "Asha"}
ANALYST = {"X-User": "Priya"}
NEW = {
    "name": "Summit Haulers LLC",
    "aliases": ["SUMMIT", "Summit Haul"],
    "mc": "MC-778899",
    "usdot": "3456789",
    "ein": "12-3456789",
    "domain": "billing@summithaulers.com",
    "bankAccount": "000987654321",
    "reason": "Onboarded by procurement",
}


def vendors(world):  # noqa: F811
    return world.client.get("/api/vendors").json()


def test_the_lead_adds_a_vendor_and_the_bank_number_is_never_kept(world):  # noqa: F811
    response = world.client.post("/api/vendors", json=NEW, headers=LEAD)
    assert response.status_code == 200, response.text
    added = next(v for v in vendors(world)["vendors"] if v["name"] == "Summit Haulers LLC")
    assert (added["mc"], added["usdot"], added["ein"]) == ("778899", "3456789", "123456789")
    assert added["domain"] == "summithaulers.com"
    assert added["aliases"] == ["SUMMIT", "Summit Haul"]
    assert added["bankLast4"] == "4321"
    with read_session(world.engine) as session:
        row = session.scalars(select(Vendor).where(Vendor.name == "Summit Haulers LLC")).one()
        assert row.bank_hash and "987654321" not in row.bank_hash
        logged = session.scalars(select(AuditLog).where(AuditLog.action == "add_vendor")).all()
        kept = [str((a.before_json, a.after_json, a.note)) for a in logged]
        assert kept and all("987654321" not in k for k in kept)
        assert "ending 4321" in kept[-1]


def test_anyone_adds_a_vendor_but_only_the_lead_changes_one(world):  # noqa: F811
    assert world.client.post("/api/vendors", json=NEW, headers=ANALYST).status_code == 200
    vid = next(v["id"] for v in vendors(world)["vendors"] if v["name"] == "Summit Haulers LLC")
    edit = {**NEW, "bankAccount": "111122223333"}
    assert world.client.put(f"/api/vendors/{vid}", json=edit, headers=ANALYST).status_code == 409
    got = next(v for v in vendors(world)["vendors"] if v["id"] == vid)
    assert got["bankLast4"] == "4321"


def test_a_reason_is_needed(world):  # noqa: F811
    no_reason = {**NEW, "reason": ""}
    assert world.client.post("/api/vendors", json=no_reason, headers=ANALYST).status_code == 409


def test_bad_or_duplicate_details_are_refused(world):  # noqa: F811
    world.client.post("/api/vendors", json=NEW, headers=LEAD)
    for change, words in (
        ({"name": "Summit Haulers, LLC"}, "already a vendor"),
        ({"name": "Other Co", "mc": "778899"}, "already has MC number"),
        ({"name": "Other Co", "mc": "12"}, "4 to 8 digits"),
        ({"name": "Other Co", "ein": "1234"}, "9 digits"),
        ({"name": "Other Co", "domain": "not a domain"}, "Email domain"),
        ({"name": "Other Co", "bankAccount": "12"}, "6 to 17 digits"),
    ):
        form = {"reason": "test", "name": change.pop("name"), **change}
        response = world.client.post("/api/vendors", json=form, headers=LEAD)
        assert response.status_code == 409 and words in response.json()["detail"], (
            form,
            response.text,
        )


def test_editing_keeps_the_bank_unless_a_new_number_is_given(world):  # noqa: F811
    world.client.post("/api/vendors", json=NEW, headers=LEAD)
    vid = next(v["id"] for v in vendors(world)["vendors"] if v["name"] == "Summit Haulers LLC")
    edit = {**NEW, "bankAccount": "", "status": "blocked", "reason": "Insurance lapsed"}
    assert world.client.put(f"/api/vendors/{vid}", json=edit, headers=LEAD).status_code == 200
    got = next(v for v in vendors(world)["vendors"] if v["id"] == vid)
    assert (got["status"], got["bankLast4"]) == ("blocked", "4321")


def test_adding_a_held_vendor_checks_its_bills_again(world):  # noqa: F811
    def from_summit(found):
        found.fields["vendor_name"] = Value("Coastal Freight Partners", 0.98)
        return found

    use(world, Reader(from_summit), None)
    got = world.upload(render(world.sheet(CLEAN)))
    assert {r["id"] for r in got["rules"]} == {"VENDOR_UNKNOWN"}
    assert vendors(world)["unknown"] == [
        {"name": "Coastal Freight Partners", "invoices": [got["id"]]}
    ]

    form = {"name": "Coastal Freight Partners", "reason": "New carrier", "recheck": True}
    assert world.client.post("/api/vendors", json=form, headers=LEAD).status_code == 200
    world.worker.drain()
    again = next(i for i in world.state()["invoices"] if i["id"] == got["id"])
    assert "VENDOR_UNKNOWN" not in {r["id"] for r in again["rules"]}
    assert vendors(world)["unknown"] == []
