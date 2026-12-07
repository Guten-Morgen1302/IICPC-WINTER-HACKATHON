"""Test isolation: the Gate 1 to 4 tests assert the declared default LLR table (config.LLR_DEFAULTS); only test_gate5, test_gate7 and the
benchmark see the calibrated table that ships in evidence_engine/calibration/lexical.json."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "starter-kit"), os.path.dirname(os.path.abspath(__file__))):
    if p not in sys.path:
        sys.path.insert(0, p)

from evidence_engine import config  # noqa: E402


@pytest.fixture(autouse=True)
def declared_llr_table(request):
    if os.path.basename(str(request.node.fspath)) in ("test_gate5.py", "test_gate7.py"):
        yield
        return
    shipped, source = dict(config.LLR_TABLE), config.LLR_SOURCE
    config.LLR_TABLE.clear()
    config.LLR_TABLE.update(config.LLR_DEFAULTS)
    config.LLR_SOURCE = "declared default table (tests)"
    try:
        yield
    finally:
        config.LLR_TABLE.clear()
        config.LLR_TABLE.update(shipped)
        config.LLR_SOURCE = source
