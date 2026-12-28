"""Use the existing wire protocol and library harness without changing old data."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
BUNDLE = ROOT.parent/"bundle"
sys.path.insert(0, str(BUNDLE))

from cases import digest, stamp, save, event, read_log, manifest, NAMES, TASKS
from terminal import single, batch, DENIED, DONE

SEED = 201780
SEEDS = (SEED+1, SEED+2)


def checked_kit(kit):
    import json
    current = manifest(kit)
    assert current == json.loads((ROOT/"sealed.json").read_text())["kit"]
    return current
