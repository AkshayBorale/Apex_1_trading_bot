"""Keep this isolated package importable from arbitrary working directories."""
from pathlib import Path
import pytest
import sys
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Also ensure the evidence_interface package in this directory is importable
HERE = Path(__file__).resolve().parent
EI_DIR = HERE / 'evidence_interface'
if str(EI_DIR) not in sys.path:
    sys.path.insert(0, str(EI_DIR))


@pytest.fixture(autouse=True)
def install_synthetic_test_clock(monkeypatch):
    """Install a per-test synthetic authority; production code never uses this fixture."""
    from evidence_interface import clock as clock_module
    from tests.support import NOW, TestClockAuthority
    authority = TestClockAuthority(NOW)
    monkeypatch.setattr(clock_module, "_CLOCK_AUTHORITY", authority)
    return authority
