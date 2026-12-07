"""Every case in evals/po_matching must behave as written."""

import pytest

from evals.runners.po_matching import differences, load_cases, run_case

CASES = load_cases()


def test_the_eval_set_is_present():
    assert len(CASES) >= 100


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_po_case(case):
    assert differences(case, run_case(case)) == {}
