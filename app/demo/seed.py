"""Fill an empty database with fictional vendors, POs and invoices, run through the real pipeline.

uv run python -m app.demo.seed          # only into an empty database
uv run python -m app.demo.seed --reset  # delete the local database and files first
uv run python -m app.demo.seed --edge-cases  # add the POs for demo_edge_cases/ to what is there

Also writes PDFs to demo_invoices/ for uploading by hand.
"""

import shutil
import sys
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.engine import make_url

from app.api.main import build_pipeline, ensure_users, migrate
from app.db import make_engine, read_session, write_session
from app.demo.invoice_pdf import Line, Sheet, render, scanned
from app.demo.sample_reader import SampleReader
from app.gmail import mailbox
from app.models import Invoice, PurchaseOrder, User
from app.pipeline import actions
from app.pipeline.worker import Worker
from app.settings import ROOT, Settings, get_settings

FOLDER = ROOT / "demo_invoices"


def _lane(description: str, rate: str) -> list[dict]:
    return [
        {"description": description, "type": "base_rate", "unit": "load", "rate": rate},
        {"description": "Fuel surcharge", "type": "fuel_surcharge"},
    ]


def _po(number, vendor, approved, lines, today, *, start=-60, end=55, **extra) -> dict:
    return {
        "po": number,
        "vendor": vendor,
        "approved": approved,
        "lines": lines,
        "validFrom": (today + timedelta(days=start)).isoformat(),
        "validTill": (today + timedelta(days=end)).isoformat(),
        "issued_on": (today + timedelta(days=start - 3)).isoformat(),
        "buyer_name": "Asha Rao",
        "buyer_email": "procurement@meridian.example",
        "payment_terms": "Net 30",
        "freight_terms": "Prepaid",
        "ship_via": "Road",
        "vendor_contact": "Billing desk",
        "ship_to": "Meridian Foods distribution centre",
        "extras": ["detention"],
        "notes": "Quote this PO number on every invoice. Detention needs signed in and out times.",
        "reason": "Seeded for the demo",
        **extra,
    }


def purchase_orders(today: date) -> list[dict]:
    drayage = [
        {"description": "Drayage Port of Houston to Katy", "type": "drayage", "unit": "load",
         "rate": "1200.00"},
        {"description": "Chassis", "type": "chassis", "unit": "day", "rate": "50.00"},
        {"description": "Fuel surcharge", "type": "fuel_surcharge"},
    ]  # fmt: skip
    return [
        _po("PO-5390", "Acme Trucking", "9500.00", _lane("Linehaul Chicago to Dallas", "8600.00"),
            today, start=-160, end=-70),
        _po("PO-5460", "Acme Trucking", "9590.00", _lane("Linehaul Chicago to Dallas", "9000.00"),
            today, refs=["LOAD-4390"]),
        _po("PO-5488", "Acme Trucking", "15600.00", _lane("Linehaul Chicago to Atlanta", "7800.00"),
            today),
        _po("PO-5521", "Acme Trucking", "9270.00", _lane("Linehaul Chicago to Dallas", "9000.00"),
            today, refs=["LOAD-4471"]),
        _po("PO-5602", "Lone Star Drayage", "8700.00", drayage, today, extras=[]),
        _po("PO-5710", "Great Lakes Carriers", "8600.00",
            _lane("Linehaul Detroit to Columbus", "2150.00"), today),
        _po("PO-5744", "Great Lakes Carriers", "6450.00",
            _lane("Linehaul Detroit to Columbus", "2150.00"), today),
        _po("PO-5801", "Prairie Line Logistics", "10500.00",
            _lane("Linehaul Omaha to Denver", "9000.00"), today),
        _po("PO-5850", "Blue Ridge Haulage", "5000.00",
            _lane("Linehaul Nashville to Charlotte", "1640.00"), today),
        _po("PO-5900", "Cascade Freight", "7500.00",
            _lane("Linehaul Seattle to Boise", "1875.00"), today, end=12),
    ]  # fmt: skip


def edge_case_purchase_orders(today: date) -> list[dict]:
    """The POs behind the files in demo_edge_cases/. Each is set up to make one point."""
    return [
        # 1. Near duplicate: GL-2001 and GL-2087 name this PO and the same load. It can pay both,
        # so the hold comes from the look-alike check, not from the balance.
        _po("PO-6101", "Great Lakes Carriers", "6000.00",
            _lane("Linehaul Toledo to Indianapolis", "2400.00"), today, start=-20, end=70,
            refs=["LOAD-6101"]),
        # 2. Two invoices in one PDF: one PO each, both with room to approve.
        _po("PO-6201", "Blue Ridge Haulage", "2500.00",
            _lane("Linehaul Knoxville to Atlanta", "1900.00"), today, start=-20, end=70),
        _po("PO-6202", "Blue Ridge Haulage", "3000.00",
            _lane("Linehaul Memphis to Louisville", "2300.00"), today, start=-20, end=70),
        # 3. No PO number printed: only the shipment reference points here. The vendor's other PO
        # (PO-5801, Omaha to Denver) is a different lane, so it must not win.
        _po("PO-6301", "Prairie Line Logistics", "2000.00",
            _lane("Linehaul Omaha to Kansas City", "1500.00"), today, start=-20, end=70,
            refs=["LOAD-6301"]),
        # 4. Item not on the PO: drayage and fuel only, no extras, so pallet storage is not covered.
        _po("PO-6401", "Lone Star Drayage", "1500.00",
            [
                {"description": "Drayage Port of Houston to Baytown", "type": "drayage",
                 "unit": "load", "rate": "950.00"},
                {"description": "Fuel surcharge", "type": "fuel_surcharge"},
            ],
            today, start=-20, end=70, extras=[]),
    ]  # fmt: skip


def add_edge_case_pos(settings: Settings, today: date | None = None) -> list[str]:
    """Add those POs to the database as it is, skipping any that already exist. Nothing is
    deleted or changed. Returns the numbers added."""
    today = today or date.today()
    migrate(settings.database_url)
    engine = make_engine(settings.database_url)
    ensure_users(engine)
    added = []
    with write_session(engine) as session:
        sam = session.scalars(select(User).where(User.name == "Sam")).one()
        have = set(session.scalars(select(PurchaseOrder.po_no)))
        for form in edge_case_purchase_orders(today):
            if form["po"] in have:
                continue
            form["reason"] = "Added for the edge-case demo"
            actions.save_po(session, form, sam)
            added.append(form["po"])
    engine.dispose()
    return added


def sheets(today: date) -> tuple[dict, dict]:
    """(seeded history, files left for you to upload)."""

    def ago(days):
        return today - timedelta(days=days)

    def drayage(number, issued, chassis_days="3"):
        return Sheet(
            "Lone Star Drayage",
            number,
            issued,
            (
                Line("Drayage Port of Houston to Katy", "1200.00", "1", "load", "1200.00"),
                Line("Chassis", f"{int(chassis_days) * 50}.00", chassis_days, "days", "50.00"),
                Line("Fuel surcharge", "100.00"),
            ),
            po="PO-5602",
        )

    resent = (
        Line("Linehaul Chicago to Dallas", "9000.00", "1", "load", "9000.00"),
        Line("Fuel surcharge", "590.00"),
    )
    prairie = (
        Line("Linehaul Omaha to Denver", "9000.00", "1", "load", "9000.00"),
        Line("Fuel surcharge", "620.00"),
        Line("Detention at delivery", "250.00", "5", "hr", "50.00"),
    )
    history = {
        "LSD-2198": drayage("LSD-2198", ago(9)),
        "INV-1032": Sheet(
            "Acme Trucking", "INV-1032", ago(13), resent, po="PO-5460", shipment="LOAD-4390"
        ),
        "LSD-2207": drayage("LSD-2207", ago(4)),
        "INV-1041": Sheet(
            "Acme Trucking",
            "INV-1041",
            ago(3),
            (
                Line("Linehaul Chicago to Dallas", "9000.00", "1", "load", "9000.00"),
                Line("Fuel surcharge", "620.00"),
                Line("Detention at delivery", "250.00", "5", "hr", "50.00"),
            ),
            shipment="LOAD-4471",
        ),
        "GL-0093": Sheet(
            "Great Lakes Carriers",
            "GL-0093",
            ago(5),
            (
                Line("Linehaul Detroit to Columbus", "2150.00", "1", "load", "2150.00"),
                Line("Fuel surcharge", "250.00"),
            ),
        ),
        "BR-no-number": Sheet(
            "Blue Ridge Haulage",
            None,
            ago(5),
            (Line("Linehaul Nashville to Charlotte", "1640.00", "1", "load", "1640.00"),),
            po="PO-5850",
        ),
        "INV-1055": Sheet(
            "Prairie Line Logistics",
            "INV-1055",
            ago(4),
            prairie,
            po="PO-5801",
            shipment="PRO 881204",
        ),
        "Invoice 1055 (2)": Sheet(
            "Prairie Line Logistics",
            "Invoice 1055 (2)",
            ago(3),
            (*prairie, Line("Detention at pickup", "450.00", "9", "hr", "50.00")),
            po="PO-5801",
            shipment="PRO 881204",
        ),
        "LSD-2214": Sheet(
            "Lone Star Drayage",
            "LSD-2214",
            today,
            (
                Line("Drayage Port of Houston to Katy", "1200.00", "1", "load", "1200.00"),
                Line("Fuel surcharge", "100.00"),
            ),
            po="PO-5602",
        ),
    }
    uploads = {
        "1-clean-LSD-2231": drayage("LSD-2231", ago(1), "2"),
        "2-resend-of-paid-INV-1032": Sheet(
            "Acme Trucking", "INV 1032", ago(13), resent, po="PO-5460", shipment="LOAD-4390"
        ),
        "3-scanned-CF-7781": Sheet(
            "Cascade Freight",
            "CF-7781",
            ago(2),
            (Line("Linehaul Seattle to Boise", "1875.00", "1", "load", "1875.00"),),
            po="PO-5900",
            shipment="PRO 550017",
        ),
        "4-wrong-rate-GL-0101": Sheet(
            "Great Lakes Carriers",
            "GL-0101",
            ago(1),
            (
                Line("Linehaul Detroit to Columbus", "2400.00", "1", "load", "2400.00"),
                Line("Fuel surcharge", "250.00"),
            ),
            po="PO-5710",
            mark="stamp",
        ),
        "5-unknown-vendor-SH-14": Sheet(
            "Summit Haulers",
            "SH-14",
            ago(1),
            (Line("Linehaul Reno to Fresno", "1320.00", "1", "load", "1320.00"),),
        ),
        "6-quote-not-an-invoice": Sheet(
            "Blue Ridge Haulage",
            "Q-88",
            ago(1),
            (Line("Linehaul Nashville to Charlotte", "1640.00", "1", "load", "1640.00"),),
            title="QUOTE",
        ),
        "7-does-not-add-up-BR-310": Sheet(
            "Blue Ridge Haulage",
            "BR-310",
            ago(1),
            (
                Line("Linehaul Nashville to Charlotte", "1640.00", "1", "load", "1640.00"),
                Line("Fuel surcharge", "180.00"),
            ),
            po="PO-5850",
            total="2020.00",
        ),
        "8-not-signed-LSD-2240": replace(drayage("LSD-2240", ago(1), "1"), mark=None),
        # A carrier's haul with Texas sales tax added: the tax rules expect none.
        "9-tax-on-a-haul-LSD-2245": replace(drayage("LSD-2245", ago(1), "1"), tax="111.38"),
    }
    return history, uploads


def write_uploads(today: date, folder: Path = FOLDER) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, sheet in sheets(today)[1].items():
        content = render(sheet)
        if "scanned" in name:
            content = scanned(content)
        (folder / f"{name}.pdf").write_bytes(content)


def seed(settings: Settings, today: date | None = None, folder: Path = FOLDER) -> None:
    today = today or date.today()
    migrate(settings.database_url)
    engine = make_engine(settings.database_url)
    ensure_users(engine)
    pipeline = build_pipeline(settings, engine)
    pipeline.judge = None
    # Sarvam reads the history too when calls are live; otherwise the stand-in does.
    if settings.external_calls == "replay" or pipeline.document_ai is None:
        pipeline.document_ai = SampleReader(today)
        pipeline.signer = pipeline.taxer = None  # nothing is looked at offline
    pipeline.today = lambda: today
    worker = Worker(pipeline)

    with write_session(engine) as session:
        sam = session.scalars(select(User).where(User.name == "Sam")).one()
        for form in purchase_orders(today):
            actions.save_po(session, form, sam)
        actions.find_vendor(session, "Acme Trucking").allow_po_inference = True

    def add(name, sheet, process=True) -> int:
        with write_session(engine) as session:
            who = session.scalars(select(User).where(User.name == "Sam")).one()
            filename = f"{name.replace(' ', '_')}.pdf"
            invoice_id = actions.upload(session, settings.storage_dir, filename, render(sheet), who)
            if process:
                worker.enqueue(session, invoice_id, trigger="upload")
        worker.drain()
        return invoice_id

    history, _ = sheets(today)
    history_waiting = history.pop("LSD-2214")  # left unprocessed, for "Process all ready"
    for name, sheet in history.items():
        invoice_id = add(name, sheet)
        if name in ("LSD-2198", "INV-1032"):
            with write_session(engine) as session:
                who = session.scalars(select(User).where(User.name == "Asha")).one()
                actions.mark_paid(session, invoice_id, who)
    add("LSD-2214", history_waiting, process=False)
    write_uploads(today, folder)

    with read_session(engine) as session:
        for invoice in session.scalars(select(Invoice).order_by(Invoice.id)):
            print(
                f"  {invoice.filename:28} {invoice.status:18} "
                f"{(invoice.view or {}).get('reason', '')}"
            )
        print(f"{len(session.scalars(select(PurchaseOrder)).all())} purchase orders")
    engine.dispose()


def main(argv: list[str]) -> int:
    settings = get_settings()
    if "--edge-cases" in argv:
        added = add_edge_case_pos(settings)
        print(f"Added {', '.join(added)}." if added else "Those POs are already there.")
        return 0
    if "--reset" in argv:
        if make_url(settings.database_url).get_backend_name() != "sqlite":
            print("--reset only wipes a local SQLite database, never a hosted one.")
            return 1
        database = Path(make_url(settings.database_url).database)
        for path in (
            database,
            database.with_name(database.name + "-wal"),
            database.with_name(database.name + "-shm"),
        ):
            path.unlink(missing_ok=True)
        shutil.rmtree(settings.storage_dir, ignore_errors=True)
        mailbox.start_from_now(settings.gmail_dir)
    migrate(settings.database_url)
    engine = make_engine(settings.database_url)
    with read_session(engine) as session:
        used = session.scalars(select(PurchaseOrder.id)).first() is not None
    engine.dispose()
    if used:
        print("The database already has data. Use --reset to start again.")
        return 1
    seed(settings)
    print(f"Upload practice files are in {FOLDER}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
