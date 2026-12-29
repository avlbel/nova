"""Audit the immutable part of the trial with the original checkout and GNU tools."""
from argparse import ArgumentParser
import json

from cards import digest, HERE, COMPILER, FILES, schedule
from preflight import control

FROZEN = ("cards.py desk.py preflight.py cards.json MEASURE_PLAN.md PLAN.md driver.c "
          "forge.py truth.py vectors.py vectors.json qualify.py mutations.txt native.jsonl seal.py").split()
CLIENT = "rcs_packet.py snapshot_client.py retry_client.py reader.py seen.py revise/retry.py".split()


def hashes():
    paths = [HERE / name for name in FROZEN] + list((HERE / "native").glob("*"))
    paths.extend(HERE.parent / "readpacks" / name for name in CLIENT)
    paths.extend(COMPILER / name for name in [*FILES.values(), "bootstrap/driver_meter.c"])
    return {str(p.relative_to(COMPILER)): digest(p.read_bytes()) for p in paths}


def verify():
    assert hashes() == json.loads((HERE / "locked.json").read_text())
    assert {seat: control(seat) for seat in schedule()} == json.loads((HERE / "cards.json").read_text())


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("--print", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.print:
        print(json.dumps(hashes(), sort_keys=True, indent=1))
    else:
        verify()
