"""The values and the page text are asked for at the same time (D-84)."""

import threading

from test_pipeline import world  # noqa: F401
from test_second_look import CLEAN, Jev, Reader, use

from app.demo.invoice_pdf import render
from app.llm.signature import Mark


class Signer:
    def __init__(self):
        self.hidden = None

    def look(self, _path, hide):
        self.hidden = hide
        return Mark("present", 0.9, 1)


def test_the_page_text_is_read_while_the_values_are(world):  # noqa: F811
    # Both calls must be inside at once to pass the barrier; one after the other would time out.
    together = threading.Barrier(2, timeout=10)

    class Both(Reader):
        def extract(self, path):
            together.wait()
            return super().extract(path)

        def private_areas(self, _path):
            together.wait()
            return {1: []}

    use(world, Both(), Jev())
    signer = world.worker.pipeline.signer = Signer()
    got = world.upload(render(world.sheet(CLEAN)))
    assert got["status"] == "approved"
    assert signer.hidden == {1: []}  # the signature check got what was read beside the values


def test_a_failed_page_text_holds_the_invoice_and_is_asked_once(world):  # noqa: F811
    asked = []

    class NoText(Reader):
        def private_areas(self, _path):
            asked.append(1)
            raise RuntimeError("parse is down")

    use(world, NoText(), Jev())
    signer = world.worker.pipeline.signer = Signer()
    got = world.upload(render(world.sheet(CLEAN)))
    assert got["status"] == "exception"
    assert signer.hidden is None  # nothing is sent if the bank details cannot be located
    assert len(asked) == 1
