"""Jev's second look, split files and receipt pages. Stand-ins for Sarvam and Jev; no network."""

import pytest
from test_pipeline import TODAY, world  # noqa: F401

from app.db import read_session
from app.demo.invoice_pdf import render
from app.demo.sample_reader import SampleReader
from app.extraction import normalise
from app.extraction.schema import Value
from app.llm.signature import Mark
from app.models import Invoice
from app.rules.types import JudgeAnswer


class Reader(SampleReader):
    """Sample values, with whatever a test wants changed, and a page text."""

    def __init__(self, change=None, segments=None):
        super().__init__(TODAY)
        self.change = change
        self._segments = segments

    def extract(self, path):
        found = super().extract(path)
        return self.change(found) if self.change else found

    def text(self, _path):
        return "the page"

    def private_areas(self, _path):
        return {}


class Jev:
    """Answers by the kind of question; anything not set is a confident 'accept'."""

    def __init__(self, **answers):
        self.answers = answers
        self.asked = []

    def ask(self, *_args):
        return JudgeAnswer("unsure")

    def choose(self, _state, instructions, criteria):
        key = next(
            k
            for k, words in (
                ("kind", "What is this document"),
                ("printed", "printed on this document"),
                ("opinion", "about to be approved"),
                ("vendor", "Which of these companies"),
            )
            if words in instructions
        )
        self.asked.append(key)
        default = {"kind": "other", "printed": "absent", "opinion": "accept", "vendor": "none"}
        choice = self.answers.get(key, default[key])
        return (choice(criteria) if callable(choice) else choice), 0.9


def use(world, reader, jev):  # noqa: F811
    world.worker.pipeline.document_ai, world.worker.pipeline.judge = reader, jev


CLEAN = "1-clean-LSD-2231"


@pytest.mark.parametrize(
    ("opinion", "status", "rule"),
    [
        ("accept", "approved", None),
        ("review", "exception", "JEV_REVIEW"),
        ("reject", "exception", "JEV_NOT_PAYABLE"),
        ("unsure", "approved", None),
    ],
)
def test_jevs_second_look_can_hold_an_approval(world, opinion, status, rule):  # noqa: F811
    use(world, Reader(), Jev(opinion=opinion))
    got = world.upload(render(world.sheet(CLEAN)))
    assert got["status"] == status
    assert {r["id"] for r in got["rules"]} == ({rule} if rule else set())


def test_jev_cannot_approve_what_the_rules_hold(world):  # noqa: F811
    jev = Jev(opinion="accept")
    use(world, Reader(), jev)
    got = world.upload(render(world.sheet("4-wrong-rate-GL-0101")))
    assert got["status"] == "exception"
    assert "RATE_MISMATCH" in {r["id"] for r in got["rules"]}


def titled(kind):
    def change(found):
        found.fields["document_type"] = Value(kind, 0.99)
        return found

    return change


@pytest.mark.parametrize(
    ("kind", "jev_says", "status", "rule"),
    [
        ("statement", "bill", "exception", "DOC_TYPE_DISPUTED"),
        ("statement", "statement", "exception", "DOC_NOT_INVOICE"),
        ("quote", "quote", "rejected", "DOC_NOT_INVOICE"),
        ("quote", "bill", "exception", "DOC_TYPE_DISPUTED"),
        ("quote", "other", "exception", "DOC_NOT_INVOICE"),
    ],
)
def test_jev_is_asked_before_calling_it_not_an_invoice(world, kind, jev_says, status, rule):  # noqa: F811
    use(world, Reader(titled(kind)), Jev(kind=jev_says))
    got = world.upload(render(world.sheet(CLEAN)))
    assert got["status"] == status, got
    assert rule in {r["id"] for r in got["rules"]}


def no_number(found):
    found.fields.pop("invoice_number")
    return found


@pytest.mark.parametrize(
    ("jev_says", "status", "rule"),
    [("absent", "rejected", "MISSING_INVOICE_NO"), ("printed", "review", "UNREAD_INVOICE_NO")],
)
def test_a_number_jev_can_see_is_not_a_rejection(world, jev_says, status, rule):  # noqa: F811
    use(world, Reader(no_number), Jev(printed=jev_says))
    got = world.upload(render(world.sheet(CLEAN)))
    assert got["status"] == status, got
    assert rule in {r["id"] for r in got["rules"]}


def two_pages(first, second) -> bytes:
    import io

    import pypdfium2

    out = pypdfium2.PdfDocument.new()
    for content in (first, second):
        out.import_pages(pypdfium2.PdfDocument(content))
    buffer = io.BytesIO()
    out.save(buffer)
    return buffer.getvalue()


def test_a_file_with_two_invoices_is_split(world):  # noqa: F811
    one, two = world.sheet(CLEAN), world.sheet("4-wrong-rate-GL-0101")
    bundle = two_pages(render(one), render(two))

    class Bundle(Reader):
        def segments(self, _path):
            return [
                {"type": "invoice", "pages": [1], "identifier": one.number},
                {"type": "invoice", "pages": [2], "identifier": two.number},
            ]

        def extract(self, path):
            import pdfplumber

            from app.demo.sample_reader import _answer

            with pdfplumber.open(path) as pdf:
                assert len(pdf.pages) == 1, "each part is read on its own"
                text = pdf.pages[0].extract_text()
            return _answer(one if one.number in text else two)

    use(world, Bundle(), None)
    parent = world.upload(bundle, "bundle.pdf")
    assert parent["status"] == "superseded"
    assert "2 invoices" in parent["headline"]
    got = {i["number"]: i["status"] for i in world.state()["invoices"]}
    assert (got[one.number], got[two.number]) == ("approved", "exception")


def test_a_split_that_cannot_be_checked_holds_the_file(world):  # noqa: F811
    class Down(Reader):
        def segments(self, _path):
            raise TimeoutError("no answer")

        def extract(self, _path):
            from app.demo.sample_reader import _answer

            return _answer(world.sheet(CLEAN))

    use(world, Down(), None)
    got = world.upload(two_pages(render(world.sheet(CLEAN)), render(world.sheet(CLEAN))))
    assert got["status"] == "exception"
    assert "DOC_SPLIT_UNCHECKED" in {r["id"] for r in got["rules"]}


def test_a_receipt_page_does_not_count_twice(world):  # noqa: F811
    sheet = world.sheet(CLEAN)

    class Receipt(Reader):
        def segments(self, _path):
            return [{"type": None, "pages": [1, 2], "identifier": None}]

        def extract(self, path):
            import pdfplumber

            from app.demo.sample_reader import _answer

            with pdfplumber.open(path) as pdf:
                pages = len(pdf.pages)
            found = _answer(sheet)
            if pages == 2:  # the receipt's line is picked up too
                found.lines = [*found.lines, {"description": "Lawn patch", "amount": "299.90"}]
            return found

    use(world, Receipt(), None)
    got = world.upload(two_pages(render(sheet), render(world.sheet("5-unknown-vendor-SH-14"))))
    assert got["status"] == "approved", got
    assert "Lawn patch" not in {line["description"] for line in got["lines"]}


class Signer:
    def __init__(self, verdict="present", error=None):
        self.verdict, self.error = verdict, error

    def look(self, _path, _hide):
        if self.error:
            raise self.error
        return Mark(self.verdict, 0.9, 1)


@pytest.mark.parametrize(
    ("signer", "status", "rule"),
    [
        (Signer("present"), "approved", None),
        (Signer("absent"), "rejected", "MISSING_SIGNATURE"),
        (Signer("unclear"), "exception", "SIGNATURE_UNCLEAR"),
        (Signer(error=TimeoutError("no answer")), "exception", "SIGNATURE_UNCHECKED"),
    ],
)
def test_a_signature_or_stamp_is_required(world, signer, status, rule):  # noqa: F811
    use(world, Reader(), None)
    world.worker.pipeline.signer = signer
    got = world.upload(render(world.sheet(CLEAN)))
    assert got["status"] == status, got
    assert {r["id"] for r in got["rules"]} == ({rule} if rule else set())


def test_a_person_who_sees_the_signature_overrules_the_model(world):  # noqa: F811
    use(world, Reader(), None)
    world.worker.pipeline.signer = Signer("absent")
    got = world.upload(render(world.sheet(CLEAN)))
    world.post(f"/api/invoices/{got['id']}/reopen", reason="Rejected in error")
    again = next(i for i in world.state()["invoices"] if i["id"] == got["id"])
    assert again["status"] == "rejected", "any other reason keeps the check"
    world.post(f"/api/invoices/{got['id']}/reopen", reason="I can see the signature or stamp")
    again = next(i for i in world.state()["invoices"] if i["id"] == got["id"])
    assert again["status"] == "approved", again


def test_any_page_may_carry_the_signature(tmp_path):
    from dataclasses import replace

    from app.demo.seed import sheets
    from app.llm.signature import SignatureCheck, page_images
    from app.settings import Settings

    sheet = sheets(TODAY)[1][CLEAN]
    path = tmp_path / "two.pdf"
    path.write_bytes(two_pages(render(replace(sheet, mark=None)), render(sheet)))

    class Scores(SignatureCheck):
        def __init__(self, *scores):
            super().__init__(Settings(_env_file=None, call_cache_dir=tmp_path))
            self.scores = iter(scores)

        def score(self, _image):
            return next(self.scores)

    assert Scores(0.1, 0.8).look(path, {}).verdict == "present"
    assert Scores(0.1, 0.2).look(path, {}).verdict == "absent"
    assert Scores(0.1, 0.4).look(path, {}).verdict == "unclear"
    plain, hidden = page_images(path, {}), page_images(path, {1: [[0, 0, 1, 0.2]]})
    assert plain[0] != hidden[0] and plain[1] == hidden[1]


def test_bank_details_are_located_for_blacking_out():
    from app.extraction.sarvam import _is_private

    assert _is_private("Bank: First National  Routing 021000021")
    assert _is_private("Account No: ****6789")
    assert _is_private("IBAN GB82 WEST 1234 5698 7654 32")
    assert not _is_private("Invoice 81708  Total 5,342.25")
    assert not _is_private("Please wire promptly")


# The clean sample's lines add to 1,400.00 against PO-5602.
@pytest.mark.parametrize(
    ("tax", "total", "treatment", "net"),
    [
        (None, "1400.00", "none", "1400.00"),
        ("100.00", "1500.00", "separate", "1400.00"),
        ("100.00", "1400.00", "embedded", "1300.00"),
        ("100.00", "1700.00", None, None),
    ],
)
def test_tax_is_worked_out_from_the_arithmetic(world, tax, total, treatment, net):  # noqa: F811
    def change(found):
        found.fields["total_amount"] = Value(total, 0.99)
        if tax:
            found.fields["tax_total"] = Value(tax, 0.99)
        return found

    use(world, Reader(change), None)
    got = world.upload(render(world.sheet(CLEAN)))
    with read_session(world.engine) as session:
        row = session.get(Invoice, int(got["id"]))
        if treatment is None:
            assert {r["id"] for r in got["rules"]} == {"MATH_TOTAL"}
        elif treatment == "embedded":
            # The prices carry the tax: before tax they are below the PO rates, so it is held.
            assert (row.tax_treatment, str(row.net_amount)) == (treatment, net)
            assert got["status"] == "exception"
            assert "RATE_MISMATCH" in {r["id"] for r in got["rules"]}
        else:
            assert (got["status"], row.tax_treatment, str(row.net_amount)) == (
                "approved",
                treatment,
                net,
            )


def short_name(found):
    found.fields["vendor_name"] = Value("LONESTAR", 0.98)
    return found


def test_an_unknown_name_can_be_confirmed_as_a_vendor(world):  # noqa: F811
    guess = lambda criteria: next(k for k, v in criteria.items() if v == "Lone Star Drayage")  # noqa: E731
    use(world, Reader(short_name), Jev(vendor=guess))
    got = world.upload(render(world.sheet(CLEAN)))
    assert got["status"] == "exception"
    assert got["vendorGuess"] == "Lone Star Drayage"
    world.post(f"/api/invoices/{got['id']}/same-vendor", vendor="Lone Star Drayage", reason="Logo")
    done = next(i for i in world.state()["invoices"] if i["id"] == got["id"])
    assert (done["status"], done["vendor"]) == ("approved", "Lone Star Drayage")


def test_formats_seen_on_real_invoices():
    from app.rules.vendor import normalise_name

    assert str(normalise.parse_date("4-27-26")) == "2026-04-27"
    assert normalise_name("Braun Intertec Corporation") == normalise_name("Braun Intertec")
