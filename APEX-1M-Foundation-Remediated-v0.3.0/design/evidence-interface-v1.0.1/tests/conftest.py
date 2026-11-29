"""Keep this isolated package importable from arbitrary working directories."""
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Also ensure the evidence_interface package in this directory is importable
HERE = Path(__file__).resolve().parent
EI_DIR = HERE / 'evidence_interface'
if str(EI_DIR) not in sys.path:
    sys.path.insert(0, str(EI_DIR))
