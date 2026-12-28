"""Use the digitlocal driver, compiler and archived D134 programs from this checkout."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
VERSUS = ROOT.parent
sys.path.insert(0, str(VERSUS / "digitlocal"))
import local_scan
