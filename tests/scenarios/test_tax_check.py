"""The tax check: Gemini names the case from the tax rules, code decides. No network."""

import json

import pytest
from test_pipeline import TODAY, world  # noqa: F401
from test_second_look import CLEAN, Reader, use

from app import tax_rules
from app.db import read_session
from app.demo.invoice_pdf import render
from app.extraction.schema import Value
from app.llm.tax import TaxCheck, TaxVerdict
from app.models import AuditLog, Invoice
from app.settings import Settings


class Taxer:
    """Gemini stand-in: one verdict, and what it was shown."""

    def __init__(self, case=4, sure=0.95, shown=None, included=0.05, error=None):
        self.case, self.sure, self.included, self.error = case, sure, included, error
        self.shown = (0.9 if case in (1, 2) else 0.05) if shown is None else shown
        self.asked = []

    def look(self, _path, _hide, rules, facts):
        self.asked.append((rules, facts))
        if self.error:
            raise self.error
        return TaxVerdict(self.case, self.sure, self.shown, self.included)


def taxed(amount, total):
    def change(found):
        found.fields["tax_total"] = Value(amount, 0.99)
        found.fields["total_amount"] = Value(total, 0.99)
        return found

    return change


def run(world, taxer, change=None):  # noqa: F811
    use(world, Reader(change), None)
    world.worker.pipeline.taxer = taxer
    return world.upload(render(world.sheet(CLEAN)))


def ids(got):
    return {r["id"] for r in got["rules"]}


# The clean sample's lines add to 1,400.00 and match PO-5602.
@pytest.mark.parametrize(
    ("case", "change", "status", "rule"),
    [
        (4, None, "approved", None),
        (1, taxed("100.00", "1500.00"), "approved", None),
        (2, taxed("100.00", "1500.00"), "exception", "TAX_NOT_EXPECTED"),
        (3, None, "exception", "TAX_MISSING"),
        (5, None, "exception", "TAX_INCLUDED_UNSTATED"),
    ],
)
def test_each_case(world, case, change, status, rule):  # noqa: F811
    got = run(world, Taxer(case), change)
    assert got["status"] == status, got
    assert ids(got) == ({rule} if rule else set())


def test_gemini_is_shown_the_current_rules_and_what_was_read(world):  # noqa: F811
    taxer = Taxer(4)
    run(world, taxer)
    rules, facts = taxer.asked[0]
    assert "## 7. The five cases" in rules
    assert facts["total"] == "1400.00" and facts["tax_amount"] is None
    assert [c["description"] for c in facts["charges"]][-1] == "Fuel surcharge"


@pytest.mark.parametrize(
    ("taxer", "change", "rule"),
    [
        (Taxer(4, sure=0.6), None, "TAX_UNSURE"),
        (Taxer(error=TimeoutError("no answer")), None, "TAX_UNCHECKED"),
        (Taxer(4, shown=0.9), None, "TAX_READINGS_DIFFER"),
        (Taxer(1, shown=0.1), taxed("100.00", "1500.00"), "TAX_READINGS_DIFFER"),
        # 400 on 1,400 is 28.6%, over the 12% maximum.
        (Taxer(1), taxed("400.00", "1800.00"), "TAX_RATE_HIGH"),
        # A tax amount shown, but the total is only the lines, and no words say it is included.
        (Taxer(1, included=0.1), taxed("100.00", "1400.00"), "TAX_NOT_ADDED"),
    ],
)
def test_code_holds_what_gemini_cannot_settle(world, taxer, change, rule):  # noqa: F811
    got = run(world, taxer, change)
    assert got["status"] == "exception", got
    assert rule in ids(got)


def test_the_case_is_held_but_a_person_sets_the_amount_before_tax(world):  # noqa: F811
    taxer = Taxer(5)
    got = run(world, taxer)
    assert ids(got) == {"TAX_INCLUDED_UNSTATED"}
    world.post(f"/api/invoices/{got['id']}/tax-amount", expect=409, amount="2000", reason="x")
    world.post(f"/api/invoices/{got['id']}/tax-amount", amount="1300.00", reason="8% included")
    again = world.invoice(got["number"])
    with read_session(world.engine) as session:
        row = session.get(Invoice, int(got["id"]))
        assert (str(row.net_amount), row.tax_treatment) == ("1300.00", "embedded")
    # The prices carried the tax: before tax they are below PO-5602's rates.
    assert "RATE_MISMATCH" in ids(again) and "TAX_INCLUDED_UNSTATED" not in ids(again)
    assert len(taxer.asked) == 1, "Gemini is not asked again once a person has decided"


def test_a_person_can_accept_the_tax_as_shown(world):  # noqa: F811
    got = run(world, Taxer(2), taxed("100.00", "1500.00"))
    world.post(f"/api/invoices/{got['id']}/tax-accept", reason="Taxable in this state")
    assert world.invoice(got["number"])["status"] == "approved"


def test_a_person_can_reject_for_tax(world):  # noqa: F811
    got = run(world, Taxer(2), taxed("100.00", "1500.00"))
    world.post(f"/api/invoices/{got['id']}/reject", reason="Tax charged that we do not owe")
    again = world.invoice(got["number"])
    assert again["status"] == "rejected"
    assert "tax charged that we do not owe" in again["vendorNote"]


def test_only_the_lead_changes_the_rules_and_held_invoices_are_checked_again(world):  # noqa: F811
    taxer = Taxer(3)
    got = run(world, taxer)
    assert ids(got) == {"TAX_MISSING"}
    current = world.client.get("/api/tax-rules").json()
    assert current["version"] == 0 and current["maxRate"] == "12"
    changed = current["text"] + "\n## Vendor overrides\n\nLonestar Drayage: No.\n"
    body = {"text": changed, "reason": "Lonestar is a carrier", "recheck": True}
    url = "/api/tax-rules"
    refused = world.client.put(url, json=body, headers={"X-User": "Priya"})
    assert refused.status_code == 409
    broken = {**body, "text": changed.replace("more than **12%**", "more than twelve percent")}
    assert world.client.put(url, json=broken, headers={"X-User": "Asha"}).status_code == 409

    taxer.case = 4
    response = world.client.put(url, json=body, headers={"X-User": "Asha"})
    assert response.status_code == 200, response.text
    world.worker.drain()
    assert world.invoice(got["number"])["status"] == "approved"
    assert "Lonestar Drayage: No." in taxer.asked[-1][0]
    after = world.client.get(url).json()
    assert after["version"] == 1 and after["history"][0]["by"] == "Asha"
    with read_session(world.engine) as session:
        assert session.query(AuditLog).filter_by(action="change_tax_rules").count() == 1


def test_the_rates_are_read_from_the_rules():
    text = tax_rules.default_text()
    assert tax_rules.limits(text) == (12, 15)
    with pytest.raises(ValueError):
        tax_rules.limits("no rates here")


def test_the_request_shape(tmp_path):
    """Several pages, three questions, no retention of training data, hashes in the cache."""
    path = tmp_path / "one.pdf"
    path.write_bytes(render(_sheet()))
    sent = {}

    class Response:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {
                "answers": {
                    "case": {
                        "type": "choice",
                        "choice": "case_2",
                        "probabilities": {"case_2": 0.8},
                        "confidence": 0.75,
                    },
                    "tax_shown": {"type": "noul", "noul": 0.9},
                    "says_included": {"type": "noul", "noul": 0.1},
                }
            }

    def post(url, json, headers, timeout):  # noqa: A002
        sent.update(json)
        return Response()

    settings = Settings(
        external_calls="live",
        openrouter_api_key="k",
        call_cache_dir=tmp_path / "cache",
        _env_file=None,
    )
    verdict = TaxCheck(settings, post=post).look(path, {}, "RULES", {"total": "1.00"})
    assert verdict == TaxVerdict(2, 0.75, 0.9, 0.1)
    assert sent["provider"] == {"data_collection": "deny"}
    assert set(sent["questions"]) == {"case", "tax_shown", "says_included"}
    assert sent["state"][0].endswith("RULES")
    assert sum(1 for part in sent["state"] if isinstance(part, dict)) == 1
    cached = "".join(p.read_text() for p in (tmp_path / "cache").rglob("*") if p.is_file())
    assert "base64" not in cached and json.dumps("RULES") not in cached


def _sheet():
    from app.demo.seed import sheets

    return sheets(TODAY)[1][CLEAN]
