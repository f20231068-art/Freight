"""The pipeline, S0 to S13. Each stage writes what it saw. Sarvam reads, the rules decide, and
Jev may hold an invoice or stop a rejection, never approve one (DECISIONS.md D-74).

Stages 0-4 read the file (reused on a re-run). Stages 5-8 check the values. Stages 9-13 run
inside one write transaction, so the duplicate and balance checks and the money movement cannot
be separated by another invoice.
"""

import io
import json
import tempfile
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pypdfium2
from sqlalchemy import Engine, select

from app import ledger, tax_rules
from app.db import read_session, write_session
from app.enums import InvoiceStatus, JobStatus, VendorStatus
from app.external import Redactor
from app.extraction import normalise as n
from app.extraction import reader
from app.extraction.schema import Value
from app.llm import checks
from app.models import File, Invoice, Job, PurchaseOrder, Run, RunStep, Vendor
from app.pipeline import data, groups
from app.pipeline.messages import VENDOR_REQUESTS, finding
from app.rules.charge_types import classify
from app.rules.duplicates import money, normalise_invoice_no
from app.rules.po_checks import tolerance
from app.rules.po_match import check_po, normalise_po_no
from app.rules.types import Invoice as RuleInvoice
from app.rules.types import Vendor as RuleVendor
from app.rules.vendor import match_vendor, normalise_name
from app.rules.vendor_facts import LABELS, agreeing, differing, facts_in, shortlist
from app.scrub import scrub
from app.types import utcnow

REVIEW_BELOW = 0.70  # a value read with less confidence is checked by a person (D-89)
STAGES = (
    "Intake",
    "File checks",
    "Exact copy check",
    "Document type",
    "Reading",
    "Tidying values",
    "Completeness",
    "Arithmetic",
    "Vendor",
    "Look-alike check",
    "PO match",
    "Tolerance and balance",
    "Policy checks",
    "Approval",
)
CHECKS_FROM = 5  # a re-run starts here and keeps what was read
TAX_CASES = {
    1: "tax charged, expected",
    2: "tax charged, not expected",
    3: "no tax, expected",
    4: "no tax, not expected",
    5: "tax likely included in the prices",
}
APPROVAL_LIMIT = Decimal("25000.00")  # D-33
VENDOR_POSSIBLE = 0.5  # D-78: below this Jev's guess is not shown
STALE_DAYS = 180


class Stop(Exception):
    """The run ends here with this status."""

    def __init__(self, status: InvoiceStatus, found: str, **view):
        super().__init__(found)
        self.status = status
        self.found = found
        self.view = view


class _RememberingJudge:
    """Ask each question once, outside the write lock; inside it, reuse the answer."""

    def __init__(self, judge):
        self.judge = judge
        self.answers: dict = {}

    def ask(self, index, line, po, candidates):
        key = (line.description, po.po_no, tuple(c.line_no for c in candidates))
        if key not in self.answers:
            try:
                self.answers[key] = self.judge.ask(index, line, po, candidates)
            except Exception as error:
                self.answers[key] = error
        if isinstance(self.answers[key], Exception):
            raise self.answers[key]
        return self.answers[key]


@dataclass
class Pipeline:
    engine: Engine
    redactor: Redactor
    document_ai: object | None = None
    judge: object | None = None
    signer: object | None = None
    taxer: object | None = None
    today: Callable[[], date] = date.today

    # --- bookkeeping -----------------------------------------------------------------------

    def _start(self, invoice_id: int, from_stage: int, trigger: str) -> int:
        with write_session(self.engine) as session:
            run = Run(invoice_id=invoice_id, trigger=trigger, from_stage=from_stage)
            session.add(run)
            invoice = session.get(Invoice, invoice_id)
            invoice.status = (
                InvoiceStatus.EXTRACTING if from_stage < CHECKS_FROM else InvoiceStatus.VALIDATING
            )
            session.flush()
            return run.id

    def _step(
        self, session, run_id, stage, status, found=None, started=None, rules=(), notes=()
    ) -> None:
        step = session.scalars(
            select(RunStep).where(RunStep.run_id == run_id, RunStep.stage == stage)
        ).first()
        if step is None:
            step = RunStep(run_id=run_id, stage=stage, status=status)
            session.add(step)
        step.status = status
        step.output_json = {
            "found": found,
            # What this step raised, for the invoice's log.
            "rules": [{"id": r["id"], "text": r["text"]} for r in rules],
            "notes": list(notes),
        }
        if started is not None:
            step.duration_ms = max(1, int((time.perf_counter() - started) * 1000))
        session.flush()

    def _restore_original(self, invoice_id: int) -> None:
        from app.pipeline import actions  # it imports this module

        with read_session(self.engine) as session:
            invoice = session.get(Invoice, invoice_id)
            if invoice is not None and invoice.file_id is not None:
                actions.original(session, session.get(File, invoice.file_id))

    # --- the run ----------------------------------------------------------------------------

    def process(self, invoice_id: int, from_stage: int = 0, trigger: str = "process") -> None:
        self._restore_original(invoice_id)
        run_id = self._start(invoice_id, from_stage, trigger)
        context: dict = {"findings": [], "notes": []}
        stage = from_stage
        try:
            for stage in range(from_stage, 9):
                started = time.perf_counter()
                with write_session(self.engine) as session:
                    self._step(session, run_id, stage, "running")
                if stage == 3:
                    found, split = self._split(invoice_id)
                    with write_session(self.engine) as session:
                        self._step(
                            session, run_id, stage, "flagged" if split else "done", found, started
                        )
                        if split:
                            self._finish(session, run_id, "stopped")
                    if split:
                        return
                    continue
                if stage == 4:
                    found = self._read(invoice_id)  # slow and remote: no lock held
                    with write_session(self.engine) as session:
                        self._step(session, run_id, stage, "done", found, started)
                    continue
                if stage == 6:
                    context["vendor"] = self._identify_vendor(invoice_id)  # remote: no lock held
                if stage == 7:
                    context["tax"] = self._ask_tax(invoice_id)  # slow and remote: no lock held
                with write_session(self.engine) as session:
                    if not self._run_stage(session, run_id, invoice_id, stage, context):
                        return
            stage = 9
            context["judge"] = self._warm_judge(invoice_id)
            self._ask_jev(invoice_id, context)
            with write_session(self.engine) as session:
                for stage in range(9, 14):
                    if not self._run_stage(session, run_id, invoice_id, stage, context):
                        return
                self._finish(session, run_id, "done")
        except Exception as error:  # no stage may fail silently
            words = self.redactor(scrub(f"{type(error).__name__}: {error}"))[:500]
            failed = InvoiceStatus.EXTRACTION_FAILED if stage == 4 else InvoiceStatus.STAGE_ERROR
            with write_session(self.engine) as session:
                invoice = session.get(Invoice, invoice_id)
                invoice.status = failed
                invoice.view = {
                    "headline": "Could not read this file" if stage == 4 else "A check failed",
                    "why": words,
                    "reason": f"{STAGES[stage]} failed",
                    "suggested": "Try again, or upload a clearer file.",
                    "rules": [],
                }
                self._step(session, run_id, stage, "flagged", words)
                self._finish(session, run_id, "failed")

    def _run_stage(self, session, run_id, invoice_id, stage, context) -> bool:
        """False when the stage ended the run. A stop is committed with what the stage wrote."""
        started = time.perf_counter()
        invoice = session.get(Invoice, invoice_id)
        before, noted = len(context["findings"]), len(context["notes"])
        try:
            found = getattr(self, f"_s{stage}")(session, invoice, context)
        except Stop as stop:
            self._apply_stop(session, invoice, stop)
            raised = stop.view.get("rules", [])
            self._step(session, run_id, stage, "flagged", stop.found, started, raised)
            self._finish(session, run_id, "stopped")
            return False
        status = "flagged" if context.pop("flag", False) else "done"
        # The decision step lists every rule behind the outcome.
        raised = (invoice.view or {}).get("rules", []) if stage == 13 else None
        self._step(
            session,
            run_id,
            stage,
            status,
            found,
            started,
            context["findings"][before:] if raised is None else raised,
            context["notes"][noted:],
        )
        return True

    def _finish(self, session, run_id, status) -> None:
        run = session.get(Run, run_id)
        run.status, run.ended_at = status, utcnow()

    def _apply_stop(self, session, invoice: Invoice, stop: Stop) -> None:
        invoice.status = stop.status
        if stop.status != InvoiceStatus.DUPLICATE_REVIEW:
            ledger.release_all(session, invoice, "pipeline")
            invoice.view = {"suggested": None, "rules": [], **stop.view}
            invoice.decision = stop.status.value
        elif stop.view:
            invoice.view = {"suggested": None, "rules": [], **stop.view}

    # --- one file, several invoices -----------------------------------------------------------

    def _split(self, invoice_id: int) -> tuple[str, bool]:
        """(what was found, True when the file was divided into one invoice each)."""
        with read_session(self.engine) as session:
            invoice = session.get(Invoice, invoice_id)
            file = session.get(File, invoice.file_id)
        if (file.pages or 1) < 2 or not hasattr(self.document_ai, "segments"):
            return "One document", False
        try:
            segments = self.document_ai.segments(file.storage_path)
        except Exception as error:
            # Kept on the invoice, so a later re-check cannot forget it.
            with write_session(self.engine) as session:
                data.set_field(session, invoice_id, "split_unchecked", Value("yes", 1.0, "system"))
            return self.redactor(scrub(f"Could not check for several invoices: {error}"))[
                :300
            ], False
        parts = _invoices_in(segments, file.pages)
        if len(parts) < 2:
            return "One invoice", False

        pdf = pypdfium2.PdfDocument(file.storage_path)
        try:
            pieces = [(number, _pages(pdf, pages), pages) for number, pages in parts]
        finally:
            pdf.close()
        numbers = ", ".join(number for number, _ in parts)
        from app.pipeline import actions  # it imports this module

        with write_session(self.engine) as session:
            invoice = session.get(Invoice, invoice_id)
            stem = Path(invoice.filename).stem
            for number, content, _ in pieces:
                child = actions.split_off(
                    session,
                    Path(file.storage_path).parent,
                    f"{stem} ({number}).pdf",
                    content,
                    invoice,
                )
                session.get(Invoice, child).status = InvoiceStatus.QUEUED
                session.add(Job(kind="process", invoice_id=child, status=JobStatus.PENDING))
            words = f"Split into {len(pieces)} invoices: {numbers}"
            invoice.status = InvoiceStatus.SUPERSEDED
            invoice.decision = "superseded"
            invoice.view = {
                "headline": f"This file held {len(pieces)} invoices",
                "why": f"{words}. Each is checked on its own; this file is not paid.",
                "reason": words,
                "suggested": None,
                "rules": [],
            }
        return words, True

    # --- Jev, asked outside any lock ------------------------------------------------------------

    def _can_ask(self) -> bool:
        return hasattr(self.judge, "choose") and hasattr(self.document_ai, "text")

    def _ask_about_reading(self, path, extraction) -> None:
        """Before anything is rejected: is it really not a bill, or was something just not read?"""
        questions = []
        kind = (extraction.get("document_type").text or "").strip().lower()
        if kind not in ("", "invoice"):
            questions.append(("jev_kind", lambda text: checks.kind_of(self.judge, text)))
        for name, field, thing in (
            ("jev_has_number", "invoice_number", "an invoice number"),
            ("jev_has_date", "invoice_date", "a date of issue"),
        ):
            if not extraction.get(field).text:
                questions.append(
                    (name, lambda text, t=thing: checks.is_printed(self.judge, text, t))
                )
        if not questions or not self._can_ask():
            return
        for name, question in questions:
            try:
                choice, sure = question(self.document_ai.text(path))
            except Exception:  # no answer is "unsure": a person looks, nothing is rejected
                choice, sure = "unsure", 0.0
            extraction.fields[name] = Value(choice, sure, "jev")

    def _ask_jev(self, invoice_id: int, context: dict) -> None:
        """A second look at what may be approved, and a guess at an unknown vendor."""
        if not self._can_ask():
            return
        with read_session(self.engine) as session:
            invoice = session.get(Invoice, invoice_id)
            file = session.get(File, invoice.file_id)
            fields = data.current_fields(session, invoice.id)
            read = {
                "vendor": fields["vendor_name"].text
                if "vendor_name" in fields
                else session.get(Vendor, invoice.vendor_id).name,
                "invoice_number": invoice.invoice_no,
                "total": str(invoice.total),
                "tax": str(invoice.tax) if invoice.tax else None,
                "charges": [
                    {"description": x.description, "amount": str(x.amount)}
                    for x in data.lines_of(session, invoice.id)
                ],
            }
            orders = [
                {
                    "number": po.po_no,
                    "covers": [x.description for x in data.po_lines_of(session, po.id)],
                    "also_allowed": po.allowed_charge_types,
                }
                for po in session.scalars(
                    select(PurchaseOrder).where(PurchaseOrder.vendor_id == invoice.vendor_id)
                )
            ]
            if invoice.vendor_id is None:
                return  # held anyway; who sent it was asked before the vendor check
        try:
            text = self.document_ai.text(file.storage_path)
            context["opinion"] = checks.second_opinion(self.judge, text, read, orders)
        except Exception:
            context["notes"].append("Jev was not available for a second look")

    def _identify_vendor(self, invoice_id: int) -> dict:
        """D-78. The facts on the page, and, when the name read matches no vendor, Jev's choice
        among the 20 likeliest with how sure it is and which facts agree. Rules apply it at S6
        and S8; nothing here decides."""
        with read_session(self.engine) as session:
            invoice = session.get(Invoice, invoice_id)
            file = session.get(File, invoice.file_id)
            fields = data.current_fields(session, invoice_id)
            name = fields["vendor_name"].text if "vendor_name" in fields else None
            bank = fields["bank_fingerprint"].text if "bank_fingerprint" in fields else None
            records = data.vendor_records(session)
            matched = match_vendor(data.known_vendors(session), name) is not None
        found: dict = {"guess": None, "note": None}
        if not hasattr(self.document_ai, "text"):
            return found
        try:
            text = self.document_ai.text(file.storage_path)
        except Exception:
            found["note"] = "The page text could not be read to identify the vendor"
            return found
        page = facts_in(text)
        with write_session(self.engine) as session:
            data.set_field(
                session, invoice_id, "page_facts", Value(json.dumps(page.to_json()), 1.0, "rules")
            )
        if matched or not records:
            return found

        short = shortlist(records, name, text, page, bank)
        record, sure = None, 0.0
        if hasattr(self.judge, "choose"):
            try:
                chosen, sure = checks.same_company(self.judge, name, text, [r.name for r in short])
                record = next((r for r in short if r.name == chosen), None)
            except Exception:
                found["note"] = "Jev was not available to suggest the vendor"
        if record is None or sure < VENDOR_POSSIBLE:
            # Without a usable answer, a fact that only one vendor holds is still worth showing.
            backed = [r for r in records if agreeing(r, page, bank, records)]
            if len(backed) == 1:
                record, sure = backed[0], None
            else:
                return found
        facts = agreeing(record, page, bank, records)
        if sure is None:
            tier = "facts"
        elif sure >= checks.SURE:
            tier = "auto" if facts else "likely"
        else:
            tier = "possible"
        found["guess"] = {
            "id": record.id,
            "name": record.name,
            "sure": sure,
            "facts": facts,
            "tier": tier,
        }
        return found

    def _ask_tax(self, invoice_id: int):
        """Gemini's reading of the tax rules and the pages: a TaxVerdict, the words of a failure,
        or None when there is nothing to ask (the check is off, or a person has decided)."""
        if self.taxer is None:
            return None
        with read_session(self.engine) as session:
            invoice = session.get(Invoice, invoice_id)
            if _tax_decided(invoice):
                return None
            file = session.get(File, invoice.file_id)
            fields = data.current_fields(session, invoice.id)
            facts = {
                "vendor": fields["vendor_name"].text if "vendor_name" in fields else None,
                "invoice_number": invoice.invoice_no,
                "subtotal": str(invoice.subtotal) if invoice.subtotal is not None else None,
                "tax_amount": str(invoice.tax) if invoice.tax else None,
                "total": str(invoice.total) if invoice.total is not None else None,
                "charges": [
                    {"description": x.description, "amount": str(x.amount)}
                    for x in data.lines_of(session, invoice.id)
                ],
            }
            rules = tax_rules.current(session).text
        try:
            # Bank details are blacked out first; if they cannot be located, nothing is sent.
            hide = self.document_ai.private_areas(file.storage_path)
            return self.taxer.look(Path(file.storage_path), hide, rules, facts)
        except Exception as error:
            return self.redactor(scrub(f"{type(error).__name__}: {error}"))[:300]

    # --- reading the file ---------------------------------------------------------------------

    def _file(self, session, invoice) -> File:
        return session.get(File, invoice.file_id)

    def _rejected(self, invoice, rule_id: str, found: str, **params) -> Stop:
        item = finding(rule_id, "reject", **params)
        request = VENDOR_REQUESTS.get(rule_id)
        if request:
            invoice.vendor_draft = {
                "text": request.format(
                    file=invoice.filename,
                    no=invoice.invoice_no or "(no number)",
                    date=f"{invoice.invoice_date:%d %b %Y}".lstrip("0")
                    if invoice.invoice_date
                    else "(no date)",
                    total=money(invoice.total) if invoice.total is not None else "(no total)",
                )
            }
        return Stop(
            InvoiceStatus.REJECTED,
            found,
            headline=f"Rejected: {item['text'][0].lower()}{item['text'][1:]}",
            why=f"{item['text']}. The vendor has to send a corrected document.",
            reason=item["text"],
            suggested="Send the vendor the note below." if request else None,
            rules=[item],
        )

    def _s0(self, session, invoice, context):
        return f"Received {invoice.filename}"

    def _s1(self, session, invoice, context):
        file = self._file(session, invoice)
        try:
            info = reader.inspect(file.storage_path)
        except reader.FileProblem as problem:
            raise self._rejected(invoice, problem.rule, problem.words) from problem
        file.pages, file.has_text_layer = info.pages, info.has_text_layer
        return f"PDF, {info.pages} page{'s' if info.pages != 1 else ''}, " + (
            "has text" if info.has_text_layer else "scanned image"
        )

    def _s2(self, session, invoice, context):
        earlier = session.scalars(
            select(Invoice)
            .where(
                Invoice.file_id == invoice.file_id,
                Invoice.id < invoice.id,
                Invoice.status.not_in(groups.NOT_COMPARED),
            )
            .order_by(Invoice.id)
        ).first()
        if earlier is None or groups.kept_apart(session, earlier.id, invoice.id):
            return "No earlier copy of this file"
        # The same bytes need no second reading: take the earlier values.
        for name, value in data.current_fields(session, earlier.id).items():
            data.set_field(session, invoice.id, name, value)
        for row in data.lines_of(session, earlier.id):
            session.add(
                type(row)(
                    invoice_id=invoice.id,
                    line_no=row.line_no,
                    description=row.description,
                    qty=row.qty,
                    unit=row.unit,
                    unit_price=row.unit_price,
                    amount=row.amount,
                    po_line_id=row.po_line_id,
                )
            )
        session.flush()
        data.apply_values(session, invoice)
        invoice.vendor_id, invoice.po_id = earlier.vendor_id, earlier.po_id
        invoice.net_amount = earlier.net_amount
        session.flush()
        self._hold(session, invoice, earlier, groups.compare_pair(session, earlier, invoice))

    def _check_type(self, invoice, kind: str, second, context: dict) -> None:
        kind = kind.strip().lower().replace(" ", "_")
        words = {
            "quote": "quote",
            "quotation": "quote",
            "estimate": "quote",
            "pro_forma": "quote",
            "pro_forma_invoice": "quote",
            "proforma_invoice": "quote",
            "statement": "statement",
            "credit_note": "credit note",
            "credit_memo": "credit note",
            "reminder": "payment reminder",
        }.get(kind)
        if words is None:
            return
        if second is not None:
            sure = second.confidence >= checks.SURE
            if sure and second.text == "bill":
                context["findings"].append(finding("DOC_TYPE_DISPUTED", doc_type=words))
                context["flag"] = True
                return
            if words == "quote" and not (sure and second.text == "quote"):
                words = "quote, though Jev is not sure"
        if words == "quote":
            raise self._rejected(invoice, "DOC_NOT_INVOICE", "A quote", doc_type=words)
        item = finding("DOC_NOT_INVOICE", doc_type=words)
        raise Stop(
            InvoiceStatus.EXCEPTION,
            item["text"],
            headline=item["text"],
            why="It has not been entered for payment.",
            reason=item["text"],
            suggested="Reject it, or handle it outside invoice processing.",
            rules=[item],
        )

    def _read(self, invoice_id: int) -> str:
        with read_session(self.engine) as session:
            invoice = session.get(Invoice, invoice_id)
            file = session.get(File, invoice.file_id)
        info = reader.inspect(file.storage_path)
        # The signature check needs the page text too: ask for it while the values are read (D-84).
        with ThreadPoolExecutor(max_workers=1) as beside:
            areas = None
            if self.signer is not None and self.document_ai is not None:
                areas = beside.submit(self.document_ai.private_areas, file.storage_path)
            extraction, how = reader.read(file.storage_path, info, self.document_ai)
        how += self._without_attachments(file.storage_path, info, extraction)
        self._ask_about_reading(file.storage_path, extraction)
        how += self._check_signature(file.storage_path, extraction, areas)
        with write_session(self.engine) as session:
            data.save_extraction(session, session.get(Invoice, invoice_id), extraction)
        return how

    def _check_signature(self, path, extraction, areas: Future) -> str:
        """Any page may carry it. If the check cannot run, a person looks: nothing is rejected."""
        if self.signer is None:
            return ""
        try:
            # Bank details are blacked out first; if they cannot be located, nothing is sent.
            mark = self.signer.look(path, areas.result())
        except Exception as error:
            extraction.fields["signature"] = Value("unchecked", 0.0, "gemini")
            return self.redactor(scrub(f". Signature check did not run: {error}"))[:300]
        extraction.fields["signature"] = Value(mark.verdict, mark.score, "gemini")
        words = {
            "present": f"found on page {mark.page}",
            "absent": "none on any page",
            "unclear": "could not tell",
        }[mark.verdict]
        return f". Signature or stamp: {words} (score {mark.score:.2f})"

    def _without_attachments(self, path, info, extraction) -> str:
        """Receipts and backup pages can repeat the money. If the charges do not add up but those
        on page 1 alone do, for the same invoice and total, use page 1's charges."""
        if info.pages < 2 or _adds_up(extraction):
            return ""
        pdf = pypdfium2.PdfDocument(path)
        try:
            content = _pages(pdf, [1])
        finally:
            pdf.close()
        try:
            with tempfile.TemporaryDirectory() as folder:
                first = Path(folder) / "page1.pdf"
                first.write_bytes(content)
                page = self.document_ai.extract(first)
        except Exception as error:  # no stage fails silently: the log says page 1 was not tried
            return self.redactor(scrub(f". Could not read page 1 on its own: {error}"))[:300]
        same = (
            n.money(page.get("total_amount").text) == n.money(extraction.get("total_amount").text)
            and page.get("invoice_number").text == extraction.get("invoice_number").text
        )
        if not (same and page.lines and _adds_up(page)):
            return ""
        extraction.lines, extraction.line_confidence = page.lines, page.line_confidence
        for name in ("subtotal", "tax_total", "po_number"):
            extraction.fields.pop(name, None)
            if name in page.fields:
                extraction.fields[name] = page.fields[name]
        return ". Charges taken from page 1: later pages repeat them or add receipts"

    # --- checking the values ------------------------------------------------------------------

    def _s5(self, session, invoice, context):
        data.apply_values(session, invoice)
        fields = data.current_fields(session, invoice.id)
        kind = fields.get("document_type")
        if kind and kind.text:
            self._check_type(invoice, kind.text, fields.get("jev_kind"), context)
        count = len(data.lines_of(session, invoice.id))
        return f"{count} charge line{'s' if count != 1 else ''}, {invoice.currency}"

    def _s6(self, session, invoice, context):
        fields = data.current_fields(session, invoice.id)
        self._corroborate(session, invoice, fields)
        fields = data.current_fields(session, invoice.id)

        def get(name) -> Value:
            return fields.get(name, Value(None))

        signature = get("signature").text
        if any(o.get("signed") for o in invoice.overrides or []):
            context["notes"].append("Signature or stamp confirmed by a person")
            signature = None
        if signature == "absent":
            raise self._rejected(invoice, "MISSING_SIGNATURE", "No signature or stamp")
        held = {"unclear": "SIGNATURE_UNCLEAR", "unchecked": "SIGNATURE_UNCHECKED"}
        split = "DOC_SPLIT_UNCHECKED" if get("split_unchecked").text else None
        for rule in (held.get(signature), split):
            if rule:  # not a value to correct, so it holds the invoice at the end
                context["findings"].append(finding(rule))
                context["flag"] = True

        problems = []
        # Only the vendor can supply these (D-08), unless Jev sees one that was not read.
        for name, asked, rule, found in (
            ("invoice_number", "jev_has_number", "INVOICE_NO", "No invoice number"),
            ("invoice_date", "jev_has_date", "INVOICE_DATE", "No invoice date"),
        ):
            if get(name).text:
                continue
            second = fields.get(asked)
            if second is None or (second.text == "absent" and second.confidence >= checks.SURE):
                raise self._rejected(invoice, f"MISSING_{rule}", found)
            problems.append(finding(f"UNREAD_{rule}", "review"))
        for name, rule, limit in (
            ("vendor_name", "VENDOR", REVIEW_BELOW),
            ("invoice_number", "INVOICE_NO", REVIEW_BELOW),
            ("invoice_date", "INVOICE_DATE", REVIEW_BELOW),
            ("total_amount", "TOTAL", REVIEW_BELOW),
            # A PO number read with low confidence is checked against the charges at S10 (D-79).
        ):
            value = get(name)
            if not value.text:
                if rule == "VENDOR" and _vendor_guess(context, "auto"):
                    continue  # identified another way at S8
                if rule in ("VENDOR", "TOTAL"):
                    problems.append(finding(f"MISSING_{rule}", "review"))
            elif value.confidence < limit:
                problems.append(
                    finding(f"LOW_CONF_{rule}", "review", pct=int(value.confidence * 100))
                )
        if get("invoice_date").text and invoice.invoice_date is None:
            problems.append(finding("AMBIGUOUS_DATE", "review", value=get("invoice_date").text))
        if get("total_amount").text and invoice.total is None:
            problems.append(finding("MISSING_TOTAL", "review"))
        lines = get("line_confidence")
        if data.lines_of(session, invoice.id) and lines.confidence < REVIEW_BELOW:
            problems.append(finding("LOW_CONF_LINES", "review", pct=int(lines.confidence * 100)))
        po_text = get("po_number").text
        if po_text and normalise_invoice_no(invoice.invoice_no)[0] == normalise_po_no(po_text):
            problems.append(finding("INVOICE_NO_IS_PO", "review"))

        if problems:
            guess = _vendor_guess(context)
            missing = any(p["id"] == "MISSING_VENDOR" for p in problems)
            raise Stop(
                InvoiceStatus.DATA_REVIEW,
                problems[0]["text"],
                headline="Check what was read",
                why="Compare these values with the page, correct any that are wrong, then confirm.",
                reason=problems[0]["text"],
                rules=problems,
                suggested=_vendor_words(guess) if missing and guess else None,
                vendorGuess=guess["name"] if missing and guess else None,
            )
        return "Every required value is present and clear"

    def _corroborate(self, session, invoice, fields) -> None:
        """D-51: a value that matches our own records exactly is as good as certain."""
        vendor = fields.get("vendor_name")
        if vendor and vendor.text and vendor.confidence < 0.95:
            wanted = normalise_name(vendor.text)
            if any(
                normalise_name(name) == wanted
                for known in data.known_vendors(session)
                for name in (known.name, *known.aliases)
            ):
                data.set_field(
                    session, invoice.id, "vendor_name", Value(vendor.text, 0.95, vendor.extractor)
                )
        po = fields.get("po_number")
        if po and po.text and po.confidence < 0.95:
            if session.scalars(
                select(PurchaseOrder.id).where(PurchaseOrder.po_no == po.text.strip().upper())
            ).first():
                data.set_field(session, invoice.id, "po_number", Value(po.text, 0.95, po.extractor))
        session.flush()

    def _s7(self, session, invoice, context):
        lines = data.lines_of(session, invoice.id)
        total, tax = invoice.total, invoice.tax or Decimal(0)
        problems = []
        for line in lines:
            if line.qty is not None and line.unit_price is not None:
                if abs(line.qty * line.unit_price - line.amount) > 1:
                    problems.append(finding("MATH_LINE", line=line.description))
        lines_sum = sum((x.amount for x in lines), Decimal(0))
        treatment, net = "none", total - tax
        if lines:
            if invoice.subtotal is not None and abs(lines_sum - invoice.subtotal) > 1:
                if abs(lines_sum - tax - invoice.subtotal) > 1:
                    problems.append(
                        finding(
                            "MATH_LINES_SUBTOTAL", lines_sum=lines_sum, subtotal=invoice.subtotal
                        )
                    )
            if abs(lines_sum + tax - total) <= 1:  # T1: tax is separate
                treatment, net = ("separate" if tax else "none"), total - tax
                if lines_sum + tax != total:
                    context["notes"].append("Totals differ by a rounding amount")
            elif tax and abs(lines_sum - total) <= 1:  # T2: tax is inside the amounts
                treatment, net = "embedded", total - tax
            else:  # T8
                problems.append(finding("MATH_TOTAL", lines_sum=lines_sum, tax=tax, total=total))
        invoice.tax_treatment, invoice.net_amount = treatment, net
        problems += self._check_tax(session, invoice, context, lines, lines_sum)
        context["findings"] += problems
        if problems:
            context["flag"] = True
            return problems[0]["text"]
        if not lines:
            return f"No line table; net {money(invoice.net_amount)}"
        words = {"separate": "added on top", "embedded": "included in the amounts", "none": "none"}
        return f"Adds up to {money(total)}; tax {words[invoice.tax_treatment]}"

    def _check_tax(self, session, invoice, context, lines, lines_sum) -> list[dict]:
        """D-76: Gemini names the case from the tax rules; these lines decide what it means."""
        for override in reversed(invoice.overrides or []):
            if override.get("net"):
                net = Decimal(override["net"])
                invoice.net_amount = net
                # Prices with the tax inside: lines are put on the PO's basis before comparing.
                inside = net != invoice.total and abs(lines_sum - invoice.total) <= 1
                invoice.tax_treatment = "embedded" if inside else invoice.tax_treatment
                context["notes"].append(
                    f"Amount before tax set to {money(net)} by {override['by']}"
                )
                return []
            if override.get("tax_ok"):
                context["notes"].append(f"Tax accepted as shown by {override['by']}")
                return []
        verdict = context.get("tax")
        if verdict is None:
            return []
        if isinstance(verdict, str):
            context["notes"].append(f"Tax check did not run: {verdict}")
            return [finding("TAX_UNCHECKED")]

        found = []
        if verdict.sure < checks.SURE:
            found.append(
                finding("TAX_UNSURE", case=TAX_CASES[verdict.case], pct=int(verdict.sure * 100))
            )
        elif verdict.case in (2, 3, 5):
            found.append(
                finding({2: "TAX_NOT_EXPECTED", 3: "TAX_MISSING", 5: "TAX_INCLUDED_UNSTATED"}[
                    verdict.case
                ])
            )  # fmt: skip
        read, seen = bool(invoice.tax), verdict.tax_shown >= 0.5
        if read != seen:
            which = (
                "Gemini sees a tax amount that Sarvam did not read"
                if seen
                else "Sarvam read a tax amount that Gemini does not see"
            )
            found.append(finding("TAX_READINGS_DIFFER", which=which))
        if invoice.tax_treatment == "embedded" and verdict.says_included < 0.5:
            found.append(finding("TAX_NOT_ADDED", tax=invoice.tax))
        if invoice.tax and invoice.net_amount and invoice.net_amount > 0:
            rules = tax_rules.current(session)
            fuel = any(classify(x.description) == "fuel" for x in lines)
            limit = rules.fuel_max_rate if fuel else rules.max_rate
            rate = invoice.tax / invoice.net_amount * 100
            if rate > limit:
                found.append(
                    finding("TAX_RATE_HIGH", rate=f"{rate:.1f}", limit=f"{limit.normalize():f}")
                )
        context["notes"].append(f"Tax: {TAX_CASES[verdict.case]} ({verdict.sure:.0%} sure)")
        return found

    def _s8(self, session, invoice, context):
        fields = data.current_fields(session, invoice.id)
        name = fields["vendor_name"].text if "vendor_name" in fields else None
        match = match_vendor(data.known_vendors(session), name)
        lookup = context.get("vendor") or {}
        if lookup.get("note"):
            context["notes"].append(lookup["note"])
        guess = _vendor_guess(context)
        auto = _vendor_guess(context, "auto")
        if match is None and auto is None:
            invoice.vendor_id = None
            shown = name or "The vendor"
            context["findings"].append(finding("VENDOR_UNKNOWN", name=shown))
            context["flag"] = True
            if guess:
                context["notes"].append(_vendor_words(guess))
            return f"{shown} is not in the vendor list"
        if match is not None:
            vendor = session.get(Vendor, int(match.vendor_id))
            how = {"name": "exact name", "alias": "known alias", "similar_name": "similar name"}
            found = f"{vendor.name}, {how.get(match.method, match.method)}"
        else:
            vendor = session.get(Vendor, auto["id"])
            found = (
                f"{vendor.name}: Jev is {auto['sure']:.0%} sure and the "
                f"{_joined(auto['facts'])} on the page match earlier bills"
            )
            context["notes"].append(f"Vendor identified as {found}")
        invoice.vendor_id = vendor.id
        self._compare_facts(session, invoice, vendor, fields, context)
        if vendor.status != VendorStatus.ACTIVE:
            context["findings"].append(
                finding("VENDOR_BLOCKED", name=vendor.name, status=vendor.status.value)
            )
            context["flag"] = True
        printed = fields.get("bank_fingerprint")
        if vendor.bank_hash and printed and printed.text != vendor.bank_hash:
            context["findings"].append(finding("VENDOR_BANK_CHANGED"))
            context["flag"] = True
        return found

    def _compare_facts(self, session, invoice, vendor, fields, context) -> None:
        """D-78: registration numbers that differ from this vendor's earlier bills, or that belong
        to another of our vendors, hold the invoice. Bank changes have their own rule."""
        page = data.page_facts(session, invoice.id)
        bank = fields["bank_fingerprint"].text if "bank_fingerprint" in fields else None
        records = data.vendor_records(session)
        own = next((r for r in records if r.id == vendor.id), None)
        if own is not None:
            changed = differing(own, page)
            if changed:
                context["findings"].append(finding("VENDOR_ID_CHANGED", what=_joined(changed)))
                context["flag"] = True
        for other in records:
            if other.id == vendor.id:
                continue
            # A domain can be ours or a shared portal: only numbers and bank details count here.
            theirs = [f for f in agreeing(other, page, bank, records) if f != "email domain"]
            if theirs:
                context["findings"].append(
                    finding("VENDOR_FACTS_OTHER", what=_joined(theirs), other=other.name)
                )
                context["flag"] = True
                break

    # --- money, under one lock ----------------------------------------------------------------

    def _hold(self, session, invoice, other, match) -> None:
        existing = groups.open_group_of(session, other.id)
        if existing:
            name = groups.label(existing.id)
            raise Stop(
                InvoiceStatus.DUPLICATE_REVIEW,
                f"Looks like an invoice in {name}",
                headline=f"Held: settle {name} first",
                why=f"This looks like an invoice already held in {name}. It is checked again "
                "once that group is settled.",
                reason=f"Waiting for {name}",
                waitingFor=existing.id,
            )
        group = groups.form(session, other, invoice, match)
        raise Stop(
            InvoiceStatus.DUPLICATE_REVIEW,
            f"Held with {other.invoice_no} in group {groups.label(group.id)}",
        )

    def _s9(self, session, invoice, context):
        found = groups.find_look_alike(session, invoice)
        if found is None:
            return "No earlier invoice looks like this one"
        other, match = found
        if not match.forms_group:
            context["notes"].append(f"Similar to {other.invoice_no} (score {match.score})")
            return f"Similar to {other.invoice_no}, score {match.score}: not held"
        self._hold(session, invoice, other, match)

    def _rule_invoice(self, session, invoice) -> RuleInvoice:
        fields = data.current_fields(session, invoice.id)
        chosen = None
        for override in reversed(invoice.overrides or []):
            if override.get("po"):
                chosen = override["po"]
                break
        printed = fields.get("po_number")
        refs = data.refs_of(session, invoice.id)
        lines = data.rule_lines(data.lines_of(session, invoice.id))
        net, total = invoice.net_amount, invoice.total
        if invoice.tax_treatment == "embedded" and net and total and net != total:
            # Prices with the tax inside are compared with the PO's rates before tax.
            share = net / total
            lines = tuple(
                replace(
                    x,
                    amount=_cents(x.amount * share) if x.amount is not None else None,
                    unit_price=_cents(x.unit_price * share) if x.unit_price is not None else None,
                )
                for x in lines
            )
        return RuleInvoice(
            vendor_id=str(invoice.vendor_id),
            net_amount=invoice.net_amount,
            total=invoice.total,
            currency=invoice.currency,
            po_number=chosen or (printed.text if printed else None),
            po_number_confidence=1.0 if chosen or not printed else printed.confidence,
            po_chosen=bool(chosen),
            reference_fields=tuple(refs),
            invoice_date=invoice.invoice_date,
            freight_refs=tuple(refs),
            lines=lines,
        )

    def _check_po(self, session, invoice, judge):
        vendor = session.get(Vendor, invoice.vendor_id)
        return check_po(
            self._rule_invoice(session, invoice),
            RuleVendor(str(vendor.id), vendor.allow_po_inference),
            data.all_pos(session, ignoring=invoice.id),
            judge,
        )

    def _warm_judge(self, invoice_id: int):
        if self.judge is None:
            return None
        judge = _RememberingJudge(self.judge)
        with read_session(self.engine) as session:
            invoice = session.get(Invoice, invoice_id)
            if invoice.vendor_id and invoice.net_amount is not None:
                self._check_po(session, invoice, judge)
        return judge

    def _s10(self, session, invoice, context):
        context["po"] = context["result"] = None
        if invoice.vendor_id is None:
            return "Skipped: the vendor is not known"
        result = self._check_po(session, invoice, context.get("judge"))
        context["result"] = result
        context["flag"] = result.po_no is None or bool(
            result.rules & {"PO_CONFIRM_INFERRED", "PO_NUMBER_NOT_OURS", "PO_NUMBER_UNSURE"}
        )
        if result.po_no is None:
            invoice.po_id = invoice.po_match_method = None
            return "No PO fits" if not result.candidates else f"{len(result.candidates)} POs fit"
        po = session.scalars(select(PurchaseOrder).where(PurchaseOrder.po_no == result.po_no)).one()
        context["po"] = po
        invoice.po_id = po.id
        confirmed = any(o.get("po") for o in invoice.overrides or [])
        invoice.po_match_method = "confirmed" if confirmed else result.match_method[:10]
        by_line = {c.line_index: c.po_line_no for c in result.line_checks}
        po_lines = {x.line_no: x.id for x in data.po_lines_of(session, po.id)}
        for index, row in enumerate(data.lines_of(session, invoice.id)):
            row.po_line_id = po_lines.get(by_line.get(index))
        if confirmed:
            return f"{po.po_no}, chosen by a person"
        if result.match_method == "inferred":
            return f"{po.po_no} chosen from the invoice details"
        return f"{po.po_no} is printed on the invoice"

    def _s11(self, session, invoice, context):
        result, po = context["result"], context["po"]
        if result is None:
            return "Skipped"
        context["findings"] += [
            finding(r.rule_id, **r.reason_params)
            for r in result.results
            if r.outcome == "exception"
        ]
        context["notes"] += [
            r.rule_id.replace("_", " ").capitalize() for r in result.results if r.outcome == "note"
        ]
        if po is not None:
            _add_guesses(session, invoice, po, result, context["findings"])
        context["flag"] = bool(result.rules - {"PO_CONFIRM_INFERRED"})
        if po is None:
            ledger.release_all(session, invoice, "pipeline")
            return "Skipped: no PO"
        snapshot = data.po_snapshot(session, po, ignoring=invoice.id)
        amount = invoice.total if snapshot.amount_basis == "gross" else invoice.net_amount
        context["balance"] = {
            "po": po.po_no,
            "approved": str(snapshot.approved_amount),
            "billed": str(snapshot.billed),
            "reserved": str(snapshot.reserved),
            "available": str(snapshot.available),
            "invoice": str(amount),
            "after": str(snapshot.available - amount),
        }
        context["amount"] = amount
        # Reserve only what the PO can actually cover.
        if 0 < amount <= snapshot.available + tolerance(snapshot, snapshot.available):
            ledger.reserve(session, invoice, po.id, amount, "pipeline")
        else:
            ledger.release_all(session, invoice, "pipeline")
        left = snapshot.available - amount
        if left < 0:
            return f"{money(-left)} over what is left on {po.po_no}"
        return f"{money(left)} would be left on {po.po_no}"

    def _s12(self, session, invoice, context):
        problems = []
        today = self.today()
        if invoice.invoice_date > today + timedelta(days=1):
            problems.append(finding("DATE_FUTURE"))
        if invoice.invoice_date < today - timedelta(days=STALE_DAYS):
            problems.append(finding("DATE_STALE"))
        if invoice.vendor_id and invoice.tax:
            if session.get(Vendor, invoice.vendor_id).tax_exempt:
                problems.append(finding("TAX_ON_EXEMPT"))
        if invoice.total > APPROVAL_LIMIT:
            problems.append(finding("APPROVAL_LIMIT", limit=APPROVAL_LIMIT))
        context["findings"] += problems
        context["flag"] = bool(problems)
        return problems[0]["text"] if problems else "Dates, tax and approval limit are fine"

    def _s13(self, session, invoice, context):
        findings = context["findings"]
        result, po = context["result"], context["po"]
        opinion = context.get("opinion")
        if po is not None and not findings and opinion:
            choice, sure = opinion
            if choice == "accept":
                context["notes"].append(f"Jev agrees ({sure:.0%} sure)")
            elif choice in ("review", "reject") and sure >= 0.5:
                rule = "JEV_REVIEW" if choice == "review" else "JEV_NOT_PAYABLE"
                findings.append(finding(rule))
            else:
                context["notes"].append("Jev's second look was inconclusive")
        view = {
            "vendorGuess": (_vendor_guess(context) or {}).get("name")
            if invoice.vendor_id is None
            else None,
            "balance": context.get("balance"),
            "notes": context["notes"],
            "candidates": list(result.candidates) if result else [],
            "allocation": _allocation(result),
            "lineChecks": {str(c.line_index): [c.status, c.po_line_no] for c in result.line_checks}
            if result
            else {},
        }
        if po is not None and not findings:
            ledger.bill(session, invoice, po.id, context["amount"], "pipeline")
            learned = data.learn_vendor_facts(session, invoice)
            if learned:
                context["notes"].append(f"Kept the vendor's {_joined(learned, labels=True)}")
            invoice.approved_at, invoice.approved_by = utcnow(), "Automatic"
            invoice.decision = "approved"
            ledger.refresh_status(session, po)
            note = f" Notes: {'; '.join(context['notes'])}." if context["notes"] else ""
            invoice.view = {
                **view,
                "headline": "Approved automatically",
                "why": f"Every charge is on {po.po_no}, at the agreed rate, within the balance."
                + note,
                "reason": "Matches the PO",
                "suggested": None,
                "rules": [],
            }
            return f"Approved and billed to {po.po_no}"

        if not findings:
            findings = [finding("PO_NOT_FOUND")]
        invoice.status = InvoiceStatus.EXCEPTION
        invoice.decision = "exception"
        invoice.approved_at = invoice.approved_by = None
        if po is not None:
            ledger.refresh_status(session, po)
        context["flag"] = True
        view.update(
            headline=findings[0]["text"],
            why=". ".join(f["text"] for f in findings) + ".",
            reason=findings[0]["text"],
            suggested=_suggestion(findings, result, _vendor_guess(context)),
            rules=findings,
        )
        invoice.view = view
        return "Held for a person"


def _vendor_guess(context: dict, tier: str | None = None) -> dict | None:
    """Jev's suggested vendor from S6 (D-78), only if it has this tier when one is given."""
    guess = (context.get("vendor") or {}).get("guess")
    if guess is None or (tier and guess["tier"] != tier):
        return None
    return guess


def _joined(items, labels: bool = False) -> str:
    words = [LABELS[i] for i in items] if labels else list(items)
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


def _vendor_words(guess: dict) -> str:
    """What a person is told about a suggested vendor, by how much backs it."""
    name, facts = guess["name"], guess["facts"]
    if guess["tier"] == "facts":
        return f"The {_joined(facts)} on the page match {name}'s earlier bills. Confirm it is them."
    sure = f"{guess['sure']:.0%}"
    if guess["tier"] == "possible":
        return f"Possibly {name} (Jev is {sure} sure). Check the page, then confirm or add it."
    return (
        f"This looks like {name} (Jev is {sure} sure), but nothing else on the page confirms it. "
        "Confirm it is the same company."
    )


def _suggestion(findings, result, vendor_guess=None) -> str:
    ids = {f["id"] for f in findings}
    if "VENDOR_UNKNOWN" in ids and vendor_guess:
        return _vendor_words(vendor_guess)
    if "VENDOR_UNKNOWN" in ids:
        return "Add the vendor (and a PO for them), then check again."
    if ids & {"PO_AMBIGUOUS", "PO_NOT_FOUND", "PO_NUMBER_CONFLICT"}:
        return "Choose the PO this was booked on, or add the PO and check again."
    if ids & {"TOL_EXCEEDED", "PO_INSUFFICIENT_FUNDS"}:
        return "Ask the buyer to raise the PO and check again, or reject the invoice."
    if result and result.suggested_po:
        return f"{result.suggested_po} fits these charges better."
    return "Approve with a reason, or reject."


def _allocation(result) -> list[dict]:
    if result is None:
        return []
    return [
        {
            "po": a.po_no,
            "score": a.score,
            "blocker": a.blocker,
            "criteria": [
                {
                    "key": c.key,
                    "earned": str(round(c.earned)),
                    "possible": c.possible,
                    "detail": c.detail,
                }
                for c in a.criteria
            ],
        }
        for a in result.allocation
    ]


def _add_guesses(session, invoice, po, result, findings) -> None:
    """Almost the same wording: name the PO line it looks like, for a person to confirm."""
    rows = data.lines_of(session, invoice.id)
    po_lines = {x.line_no: x.description for x in data.po_lines_of(session, po.id)}
    hints = [
        f"“{rows[c.line_index].description[:60]}” looks like "
        f"“{po_lines[c.guess]}” ({c.sure:.0%} sure)"
        for c in result.line_checks
        if c.guess in po_lines and c.sure >= 0.4 and c.line_index < len(rows)
    ]
    for item in findings:
        if item["id"] == "PO_LINE_UNVERIFIED" and hints:
            more = f" and {len(hints) - 3} more" if len(hints) > 3 else ""
            item["text"] = f"Check against {po.po_no}: {'; '.join(hints[:3])}{more}"


def _tax_decided(invoice) -> bool:
    """A person has set the amount before tax or accepted the tax: Gemini is not asked."""
    return any(o.get("net") or o.get("tax_ok") for o in invoice.overrides or [])


def _cents(value: Decimal | None) -> Decimal | None:
    return None if value is None else value.quantize(Decimal("0.01"))


def _adds_up(extraction) -> bool:
    total = n.money(extraction.get("total_amount").text)
    amounts = [n.money(x.get("amount")) for x in extraction.lines]
    if total is None or not amounts:
        return True  # nothing to compare: the completeness checks deal with it
    summed = sum((a for a in amounts if a is not None), Decimal(0))
    tax = n.money(extraction.get("tax_total").text) or Decimal(0)
    return abs(summed + tax - total) <= 1 or abs(summed - total) <= 1


def _invoices_in(segments: list[dict], pages: int) -> list[tuple[str, list[int]]]:
    """[(invoice number, pages)] for each invoice in the file. Pages that are not an invoice of
    their own go with the one before them."""
    starts: dict[int, str] = {}
    seen: set[str] = set()
    for segment in segments:
        number = str(segment.get("identifier") or "").strip()
        key = normalise_invoice_no(number)[0]
        if segment.get("type") == "invoice" and key and key not in seen and segment.get("pages"):
            seen.add(key)
            starts[min(segment["pages"])] = number
    if len(starts) < 2:
        return []
    parts: list[tuple[str, list[int]]] = []
    for page in range(1, pages + 1):
        if page in starts:
            parts.append((starts[page], []))
        if parts:
            parts[-1][1].append(page)
    parts[0][1][:0] = range(1, min(starts))  # cover pages belong to the first
    return parts


def _pages(pdf, pages: list[int]) -> bytes:
    """Those pages as a PDF of their own."""
    new = pypdfium2.PdfDocument.new()
    new.import_pages(pdf, [p - 1 for p in pages])
    out = io.BytesIO()
    new.save(out)
    new.close()
    return out.getvalue()
