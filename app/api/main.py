"""The API. Local, single-company demo: no login, the user is picked on screen (PLAN Q7).

Changes require the X-User header, which a page on another site cannot send without a CORS
grant that is never given.
"""

import base64
import hmac
import io
import threading
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

import pypdfium2
from alembic import command
from alembic.config import Config
from fastapi import Body, FastAPI, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, text

from app import po_pdf
from app.api import logs, views
from app.db import make_engine, read_session, write_session
from app.enums import InvoiceStatus, UserRole
from app.external import Redactor
from app.extraction.sarvam import SarvamExtractor
from app.gmail.intake import MailIntake
from app.llm.jev import JevJudge
from app.llm.signature import SignatureCheck
from app.llm.tax import TaxCheck
from app.models import File, Invoice, PurchaseOrder, User
from app.pipeline import actions
from app.pipeline.engine import Pipeline
from app.pipeline.worker import Worker
from app.settings import ROOT, Settings, get_settings

USERS = (("Priya", UserRole.ANALYST), ("Sam", UserRole.ANALYST), ("Asha", UserRole.LEAD))
MAX_UPLOAD = 20 * 1024 * 1024
WEB = ROOT / "web" / "dist"
PDFIUM = threading.Lock()


def migrate(database_url: str) -> None:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    # "%" is special to the config file reader, and common in passwords.
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    command.upgrade(config, "head")


def _password_ok(header: str | None, wanted: bytes) -> bool:
    """Basic sign-in with any user name and the site password."""
    scheme, _, encoded = (header or "").partition(" ")
    if scheme.lower() != "basic":
        return False
    try:
        given = base64.b64decode(encoded, validate=True).partition(b":")[2]
    except ValueError:
        return False
    return hmac.compare_digest(given, wanted)


def ensure_users(engine) -> None:
    with write_session(engine) as session:
        known = set(session.scalars(select(User.name)))
        for name, role in USERS:
            if name not in known:
                session.add(User(name=name, role=role, permissions=["resolve_duplicates"]))


def build_pipeline(settings: Settings, engine) -> Pipeline:
    return Pipeline(
        engine=engine,
        redactor=Redactor(settings.bank_fingerprint_key.get_secret_value()),
        document_ai=SarvamExtractor(settings) if settings.sarvam_api_key else None,
        judge=JevJudge(settings) if settings.openrouter_api_key else None,
        signer=SignatureCheck(settings)
        if settings.openrouter_api_key and settings.require_signature
        else None,
        taxer=TaxCheck(settings) if settings.openrouter_api_key and settings.check_tax else None,
    )


def create_app(settings: Settings | None = None, *, start_worker: bool = True) -> FastAPI:
    settings = settings or get_settings()
    engine = make_engine(settings.database_url)
    migrate(settings.database_url)
    ensure_users(engine)
    worker = Worker(build_pipeline(settings, engine))
    mail = MailIntake(engine, settings, worker)

    @asynccontextmanager
    async def lifespan(_app):
        if start_worker:
            worker.start()
            mail.start()
        yield
        mail.stop()
        worker.stop()

    app = FastAPI(title="Invoice-to-Decision", lifespan=lifespan)
    app.state.engine, app.state.worker, app.state.mail = engine, worker, mail

    def user(session, name: str | None) -> User:
        found = session.scalars(select(User).where(User.name == name)).first()
        if found is None:
            raise HTTPException(401, "Choose who you are.")
        return found

    def act(x_user: str | None, work, trigger: str = "recheck"):
        """Run one human action, queue any re-checks in the same transaction."""
        with write_session(engine) as session:
            again = work(session, user(session, x_user))
            for invoice_id in again or []:
                worker.enqueue(session, invoice_id, trigger=trigger)
        worker.wake()
        return {"ok": True}

    if settings.site_password:
        wanted = settings.site_password.get_secret_value().encode()

        @app.middleware("http")
        async def password_gate(request, call_next):
            # The host's health check gets in without it; it shows nothing.
            if request.url.path == "/api/health" or _password_ok(
                request.headers.get("authorization"), wanted
            ):
                return await call_next(request)
            return Response(
                "Password needed.",
                status_code=401,
                headers={"WWW-Authenticate": 'Basic realm="Freight AP", charset="UTF-8"'},
            )

    @app.exception_handler(actions.Refused)
    def refused(_request, error: actions.Refused):
        return JSONResponse({"detail": str(error)}, status_code=409)

    @app.get("/api/health")
    def health():
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"status": "ok", "external_calls": settings.external_calls}

    @app.get("/api/state")
    def state(x_user: str | None = Header(None)):
        with read_session(engine) as session:
            shown = views.state(session, user(session, x_user or "Priya"), date.today())
        return {**shown, "mail": mail.status()}

    @app.post("/api/mail/check")
    def check_mail(x_user: str | None = Header(None)):
        with read_session(engine) as session:
            user(session, x_user)
        added = mail.check()
        return {"added": added, "mail": mail.status()}

    # --- invoices -----------------------------------------------------------------------------

    @app.post("/api/uploads")
    def upload(files: list[UploadFile], process: bool = True, x_user: str | None = Header(None)):
        contents = []
        for item in files[:50]:
            content = item.file.read(MAX_UPLOAD + 1)
            if len(content) > MAX_UPLOAD:
                raise HTTPException(413, f"{item.filename} is larger than 20 MB.")
            contents.append((item.filename or "invoice.pdf", content))
        ids = []
        with write_session(engine) as session:
            me = user(session, x_user)
            for name, content in contents:
                ids.append(actions.upload(session, settings.storage_dir, name, content, me))
                if process:
                    worker.enqueue(session, ids[-1], trigger="upload")
        worker.wake()
        return {"ids": [str(i) for i in ids]}

    @app.post("/api/invoices/process")
    def process(body: dict = Body(...), x_user: str | None = Header(None)):
        def work(session, _me):
            ids = []
            for raw in body.get("ids", []):
                invoice = session.get(Invoice, int(raw))
                if invoice and invoice.status in (
                    InvoiceStatus.RECEIVED,
                    InvoiceStatus.EXTRACTION_FAILED,
                    InvoiceStatus.STAGE_ERROR,
                ):
                    ids.append(invoice.id)
            return ids

        return act(x_user, work, trigger="process")

    @app.post("/api/invoices/{invoice_id}/{action}")
    def invoice_action(
        invoice_id: int, action: str, body: dict = Body({}), x_user: str | None = Header(None)
    ):
        reason, note = str(body.get("reason", "")), str(body.get("note", ""))[:1000]
        handlers = {
            "approve": lambda s, u: actions.approve(s, invoice_id, u, reason, note),
            "reject": lambda s, u: actions.reject(s, invoice_id, u, reason, note),
            "reopen": lambda s, u: actions.reopen(s, invoice_id, u, reason),
            "reverse": lambda s, u: actions.reverse(s, invoice_id, u, reason),
            "delete": lambda s, u: actions.delete_invoice(s, invoice_id, u, reason, note),
            "restore": lambda s, u: actions.restore_invoice(s, invoice_id, u, reason),
            "paid": lambda s, u: actions.mark_paid(s, invoice_id, u),
            "choose-po": lambda s, u: actions.choose_po(
                s, invoice_id, u, str(body.get("po", "")), reason
            ),
            "confirm": lambda s, u: actions.confirm_values(
                s, invoice_id, u, dict(body.get("values") or {}), reason
            ),
            "recheck": lambda s, u: actions.recheck(s, invoice_id, u),
            "same-vendor": lambda s, u: actions.same_vendor(
                s, invoice_id, u, str(body.get("vendor", "")), reason
            ),
            "tax-amount": lambda s, u: actions.set_pre_tax(
                s, invoice_id, u, str(body.get("amount", "")), reason
            ),
            "tax-accept": lambda s, u: actions.accept_tax(s, invoice_id, u, reason),
        }
        if action not in handlers:
            raise HTTPException(404, "No such action.")
        if action == "paid":
            check_may_pay(invoice_id, str(body.get("password", "")), x_user)
        # A reopened invoice is read again from the start.
        fresh = action in ("reopen", "restore")
        return act(x_user, handlers[action], "process" if fresh else "recheck")

    def check_may_pay(invoice_id: int, given: str, x_user: str | None) -> None:
        """An analyst never marks as paid; the lead does, with the payment password."""
        right = settings.payment_password.get_secret_value()
        with write_session(engine) as session:
            me = user(session, x_user)
            if me.role != UserRole.LEAD:
                why, detail = "not the lead", "Only the AP lead can mark an invoice as paid."
            elif not hmac.compare_digest(given.encode(), right.encode()):
                why, detail = "wrong password", "That password is not right."
            else:
                return
            actions.audit(session, me, "mark_paid_refused", "invoice", invoice_id, why)
        raise HTTPException(403, detail)

    @app.get("/api/invoices/{invoice_id}/logs")
    def invoice_logs(invoice_id: int):
        with read_session(engine) as session:
            invoice = session.get(Invoice, invoice_id)
            if invoice is None:
                raise HTTPException(404, "No such invoice.")
            return logs.invoice_logs(session, invoice)

    @app.get("/api/invoices/{invoice_id}/file")
    def invoice_file(invoice_id: int):
        with read_session(engine) as session:
            invoice = session.get(Invoice, invoice_id)
            file = session.get(File, invoice.file_id) if invoice and invoice.file_id else None
            if file is not None:
                actions.original(session, file)
        if file is None or not Path(file.storage_path).exists():
            raise HTTPException(404, "No file.")
        return FileResponse(
            file.storage_path,
            media_type="application/pdf",
            headers={"Content-Disposition": "inline", "X-Content-Type-Options": "nosniff"},
        )

    @app.get("/api/invoices/{invoice_id}/pages/{page}")
    def invoice_page(invoice_id: int, page: int):
        """One page as a picture, so the original looks the same in every browser."""
        with read_session(engine) as session:
            invoice = session.get(Invoice, invoice_id)
            file = session.get(File, invoice.file_id) if invoice and invoice.file_id else None
            if file is not None:
                actions.original(session, file)
        if file is None or not 1 <= page <= 20:
            raise HTTPException(404, "No such page.")
        try:
            with PDFIUM:  # pdfium is not thread-safe
                document = pypdfium2.PdfDocument(file.storage_path)
                image = document[page - 1].render(scale=2).to_pil()
                document.close()
        except Exception:
            raise HTTPException(404, "This page cannot be shown.") from None
        out = io.BytesIO()
        image.save(out, "PNG")
        return Response(
            out.getvalue(), media_type="image/png", headers={"Cache-Control": "max-age=3600"}
        )

    @app.put("/api/mail/schedule")
    def mail_schedule(body: dict = Body(...), x_user: str | None = Header(None)):
        with write_session(engine) as session:
            me = user(session, x_user)
            minutes, before = body.get("everyMinutes"), mail.every_minutes
            try:
                mail.set_every(minutes)
            except ValueError as error:
                raise actions.Refused(str(error)) from None
            actions.audit(
                session,
                me,
                "change_mail_schedule",
                "settings",
                "mail",
                "changed in settings",
                before=before,
                after=minutes,
            )
        return {"mail": mail.status()}

    # --- tax rules ------------------------------------------------------------------------------

    @app.get("/api/tax-rules")
    def get_tax_rules():
        with read_session(engine) as session:
            return views.tax_rules_view(session, checking=pipeline_taxes())

    def pipeline_taxes() -> bool:
        return worker.pipeline.taxer is not None

    @app.put("/api/tax-rules")
    def put_tax_rules(body: dict = Body(...), x_user: str | None = Header(None)):
        return act(
            x_user,
            lambda s, u: actions.save_tax_rules(
                s,
                u,
                str(body.get("text", "")),
                str(body.get("reason", "")),
                bool(body.get("recheck")),
            ),
        )

    # --- vendors (D-81) -------------------------------------------------------------------------

    @app.get("/api/vendors")
    def get_vendors():
        with read_session(engine) as session:
            return views.vendors_view(session)

    fingerprint = Redactor(settings.bank_fingerprint_key.get_secret_value()).fingerprint

    @app.post("/api/vendors")
    def add_vendor(body: dict = Body(...), x_user: str | None = Header(None)):
        return act(
            x_user,
            lambda s, u: actions.save_vendor(
                s, body, u, fingerprint, None, bool(body.get("recheck"))
            ),
        )

    @app.put("/api/vendors/{vendor_id}")
    def change_vendor(vendor_id: int, body: dict = Body(...), x_user: str | None = Header(None)):
        return act(
            x_user,
            lambda s, u: actions.save_vendor(
                s, body, u, fingerprint, vendor_id, bool(body.get("recheck"))
            ),
        )

    # --- duplicate groups -----------------------------------------------------------------------

    def group_number(label: str) -> int:
        try:
            return int(label.upper().removeprefix("DG-"))
        except ValueError:
            raise HTTPException(404, "No such group.") from None

    @app.post("/api/groups/{label}/resolve")
    def resolve(label: str, body: dict = Body(...), x_user: str | None = Header(None)):
        return act(
            x_user,
            lambda s, u: actions.resolve_group(
                s,
                group_number(label),
                u,
                str(body.get("action", "")),
                str(body.get("reason", "")),
                str(body.get("note", ""))[:1000],
            ),
        )

    @app.post("/api/groups/{label}/second")
    def second(label: str, body: dict = Body(...), x_user: str | None = Header(None)):
        return act(
            x_user,
            lambda s, u: actions.second_approval(
                s, group_number(label), u, bool(body.get("accept"))
            ),
        )

    # --- purchase orders ------------------------------------------------------------------------

    def save(x_user, form: dict, existing: str | None):
        with write_session(engine) as session:
            number = actions.save_po(session, form, user(session, x_user), existing)
        return {"po": number}

    @app.post("/api/pos")
    def create_po(body: dict = Body(...), x_user: str | None = Header(None)):
        return save(x_user, body, None)

    @app.put("/api/pos/{po}")
    def change_po(po: str, body: dict = Body(...), x_user: str | None = Header(None)):
        return save(x_user, body, po)

    @app.get("/api/pos/{po}/pdf")
    def download_po(po: str):
        with read_session(engine) as session:
            row = session.scalars(select(PurchaseOrder).where(PurchaseOrder.po_no == po)).first()
            if row is None:
                raise HTTPException(404, "No such purchase order.")
            content = po_pdf.render(views.po_view(session, row, date.today()))
        return Response(
            content,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{row.po_no}.pdf"'},
        )

    # --- the built front end ----------------------------------------------------------------------

    if (WEB / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")

        @app.get("/{path:path}")
        def spa(path: str):
            if path.startswith("api/"):
                raise HTTPException(404, "Not found.")
            return FileResponse(WEB / "index.html")

    return app
