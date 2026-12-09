"""A database job queue with one worker thread: a crash re-queues, it never drops (LOGIC §10)."""

import logging
import threading
from traceback import format_exc

from sqlalchemy import select, update

from app.db import write_session
from app.enums import InvoiceStatus, JobStatus
from app.models import Invoice, Job
from app.pipeline.engine import CHECKS_FROM, Pipeline
from app.scrub import scrub
from app.types import utcnow

log = logging.getLogger("worker")


class Worker:
    def __init__(self, pipeline: Pipeline):
        self.pipeline = pipeline
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def enqueue(self, session, invoice_id: int, *, trigger: str) -> None:
        """Call inside the same transaction as the change that made the work necessary."""
        invoice = session.get(Invoice, invoice_id)
        invoice.status = InvoiceStatus.QUEUED
        already = session.scalars(
            select(Job).where(Job.invoice_id == invoice_id, Job.status == JobStatus.PENDING)
        ).first()
        if already is None:
            session.add(Job(kind=trigger, invoice_id=invoice_id, status=JobStatus.PENDING))

    def wake(self) -> None:
        self._wake.set()

    def recover(self) -> None:
        with write_session(self.pipeline.engine) as session:
            session.execute(
                update(Job).where(Job.status == JobStatus.RUNNING).values(status=JobStatus.PENDING)
            )

    def run_one(self) -> bool:
        with write_session(self.pipeline.engine) as session:
            job = session.scalars(
                select(Job).where(Job.status == JobStatus.PENDING).order_by(Job.id)
            ).first()
            if job is None:
                return False
            job.status, job.attempts, job.locked_at = JobStatus.RUNNING, job.attempts + 1, utcnow()
            job_id, invoice_id, kind = job.id, job.invoice_id, job.kind
            gone = session.get(Invoice, invoice_id)
            if gone is not None and gone.status == InvoiceStatus.DELETED:
                job.status, job.last_error = JobStatus.DONE, "invoice deleted"
                return True
        # Values already read are kept on a re-run.
        from_stage = CHECKS_FROM if kind == "recheck" else 0
        error = None
        try:
            self.pipeline.process(invoice_id, from_stage, kind)
        except Exception as failure:  # the pipeline records its own failures; this is a bug
            log.error("job %s failed: %s", job_id, scrub(format_exc()))
            error = type(failure).__name__
        with write_session(self.pipeline.engine) as session:
            job = session.get(Job, job_id)
            job.status = JobStatus.FAILED if error else JobStatus.DONE
            job.last_error = error
        return True

    def drain(self) -> None:
        while self.run_one():
            pass

    def start(self) -> None:
        def loop():
            while not self._stop.is_set():
                try:
                    if self.run_one():
                        continue
                except Exception:
                    log.error("worker loop: %s", scrub(format_exc()))
                self._wake.wait(1.0)
                self._wake.clear()

        self.recover()
        self._thread = threading.Thread(target=loop, daemon=True, name="pipeline")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=5)
