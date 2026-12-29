"""Load this trial's original, sealed audit even when another seal.py is on sys.path."""
from pathlib import Path
from runpy import run_path

verify = run_path(str(Path(__file__).with_name("seal.py")))["verify"]
