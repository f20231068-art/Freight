"""The pipeline, S0 to S13. Each stage writes what it saw; rules decide, models only read.

Stages 0-4 read the file (reused on a re-run). Stages 5-8 check the values. Stages 9-13 run
inside one write transaction, so the duplicate and balance checks and the money movement cannot
be separated by another invoice.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import Engine, select

from app import ledger
from app.db import read_session, write_session
from app.enums import InvoiceStatus, VendorStatus
from app.external import Redactor
from app.extraction import reader
from app.extraction.schema import Value
from app.models import File, Invoice, PurchaseOrder, Run, RunStep, Vendor
from app.pipeline import data, groups
from app.pipeline.messages import VENDOR_REQUESTS, finding
from app.rules.duplicates import money, normalise_invoice_no
from app.rules.po_checks import tolerance
from app.rules.po_match import check_po, normalise_po_no
from app.rules.types import Invoice as RuleInvoice
from app.rules.types import Vendor as RuleVendor
from app.rules.vendor import match_vendor, normalise_name
from app.types import utcnow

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
APPROVAL_LIMIT = Decimal("25000.00")  # D-33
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
    tier2: object | None = None
    judge: object | None = None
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

    # --- the run ----------------------------------------------------------------------------

    def process(self, invoice_id: int, from_stage: int = 0, trigger: str = "process") -> None:
        run_id = self._start(invoice_id, from_stage, trigger)
        context: dict = {"findings": [], "notes": []}
        stage = from_stage
        try:
            for stage in range(from_stage, 9):
                started = time.perf_counter()
                with write_session(self.engine) as session:
                    self._step(session, run_id, stage, "running")
                if stage == 4:
                    found = self._read(invoice_id)  # slow and remote: no lock held
                    with write_session(self.engine) as session:
                        self._step(session, run_id, stage, "done", found, started)
                    continue
                with write_session(self.engine) as session:
                    if not self._run_stage(session, run_id, invoice_id, stage, context):
                        return
            stage = 9
            context["judge"] = self._warm_judge(invoice_id)
            with write_session(self.engine) as session:
                for stage in range(9, 14):
                    if not self._run_stage(session, run_id, invoice_id, stage, context):
                        return
                self._finish(session, run_id, "done")
        except Exception as error:  # no stage may fail silently
            words = self.redactor(f"{type(error).__name__}: {error}")[:500]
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

    def _s3(self, session, invoice, context):
        file = self._file(session, invoice)
        if not file.has_text_layer:
            return "Scanned page: type is read with the values"
        from app.extraction.text_layer import document_type

        kind = document_type(reader.inspect(file.storage_path).text)
        self._check_type(invoice, kind)
        return kind.replace("_", " ").capitalize()

    def _check_type(self, invoice, kind: str) -> None:
        kind = kind.strip().lower().replace(" ", "_")
        words = {
            "quote": "quote",
            "estimate": "quote",
            "statement": "statement",
            "credit_note": "credit note",
            "credit_memo": "credit note",
            "reminder": "payment reminder",
        }.get(kind)
        if words is None:
            return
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
        extraction, how = reader.read(file.storage_path, info, self.redactor, self.tier2)
        with write_session(self.engine) as session:
            data.save_extraction(session, session.get(Invoice, invoice_id), extraction)
        return how

    # --- checking the values ------------------------------------------------------------------

    def _s5(self, session, invoice, context):
        data.apply_values(session, invoice)
        kind = data.current_fields(session, invoice.id).get("document_type")
        if kind and kind.text:
            self._check_type(invoice, kind.text)
        count = len(data.lines_of(session, invoice.id))
        return f"{count} charge line{'s' if count != 1 else ''}, {invoice.currency}"

    def _s6(self, session, invoice, context):
        fields = data.current_fields(session, invoice.id)
        self._corroborate(session, invoice, fields)
        fields = data.current_fields(session, invoice.id)

        def get(name) -> Value:
            return fields.get(name, Value(None))

        # Only the vendor can supply these (D-08).
        if not get("invoice_number").text:
            raise self._rejected(invoice, "MISSING_INVOICE_NO", "No invoice number")
        if not get("invoice_date").text:
            raise self._rejected(invoice, "MISSING_INVOICE_DATE", "No invoice date")

        problems = []
        for name, rule, limit in (
            ("vendor_name", "VENDOR", 0.85),
            ("invoice_number", "INVOICE_NO", 0.90),
            ("invoice_date", "INVOICE_DATE", 0.85),
            ("total_amount", "TOTAL", 0.90),
            ("po_number", "PO", 0.85),
        ):
            value = get(name)
            if not value.text:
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
        if data.lines_of(session, invoice.id) and lines.confidence < 0.80:
            problems.append(finding("LOW_CONF_LINES", "review", pct=int(lines.confidence * 100)))
        po_text = get("po_number").text
        if po_text and normalise_invoice_no(invoice.invoice_no)[0] == normalise_po_no(po_text):
            problems.append(finding("INVOICE_NO_IS_PO", "review"))

        if problems:
            raise Stop(
                InvoiceStatus.DATA_REVIEW,
                problems[0]["text"],
                headline="Check what was read",
                why="Compare these values with the page, correct any that are wrong, "
                "then confirm.",
                reason=problems[0]["text"],
                rules=problems,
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
        context["findings"] += problems
        if problems:
            context["flag"] = True
            return problems[0]["text"]
        if not lines:
            return f"No line table; net {money(net)}"
        words = {"separate": "added on top", "embedded": "included in the amounts", "none": "none"}
        return f"Adds up to {money(total)}; tax {words[treatment]}"

    def _s8(self, session, invoice, context):
        fields = data.current_fields(session, invoice.id)
        name = fields["vendor_name"].text
        match = match_vendor(data.known_vendors(session), name)
        if match is None:
            invoice.vendor_id = None
            context["findings"].append(finding("VENDOR_UNKNOWN", name=name))
            context["flag"] = True
            return f"{name} is not in the vendor list"
        vendor = session.get(Vendor, int(match.vendor_id))
        invoice.vendor_id = vendor.id
        if vendor.status != VendorStatus.ACTIVE:
            context["findings"].append(
                finding("VENDOR_BLOCKED", name=vendor.name, status=vendor.status.value)
            )
            context["flag"] = True
        printed = fields.get("bank_fingerprint")
        if vendor.bank_hash and printed and printed.text != vendor.bank_hash:
            context["findings"].append(finding("VENDOR_BANK_CHANGED"))
            context["flag"] = True
        how = {"name": "exact name", "alias": "known alias", "similar_name": "similar name"}
        return f"{vendor.name}, {how.get(match.method, match.method)}"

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
        return RuleInvoice(
            vendor_id=str(invoice.vendor_id),
            net_amount=invoice.net_amount,
            total=invoice.total,
            currency=invoice.currency,
            po_number=chosen or (printed.text if printed else None),
            reference_fields=tuple(refs),
            invoice_date=invoice.invoice_date,
            freight_refs=tuple(refs),
            lines=data.rule_lines(data.lines_of(session, invoice.id)),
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
        context["flag"] = result.po_no is None or "PO_CONFIRM_INFERRED" in result.rules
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
        view = {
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
            suggested=_suggestion(findings, result),
            rules=findings,
        )
        invoice.view = view
        return "Held for a person"


def _suggestion(findings, result) -> str:
    ids = {f["id"] for f in findings}
    if "VENDOR_UNKNOWN" in ids:
        return "Add the vendor (and a PO for them), then check again."
    if ids & {"PO_AMBIGUOUS", "PO_NOT_FOUND"}:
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
