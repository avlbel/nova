"""Generate all fixture bytes outside the timed processes. One exact reply per revision."""
from argparse import ArgumentParser
from array import array
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from cards import digest, HERE
from truth import cases, wallet, queue, FIELDS

PARTS = {"W": ("probe", "short", "wide"), "Q": ("probe", "short", "wide", "churn")}
REVISIONS = range(-1, 6)


def make(task, part):
    rows = list(cases(task, part))
    data = array("Q", [len(rows), 0])
    assert data.itemsize == 8 and sys.byteorder == "little"
    for row in rows:
        if task == "W":
            initial, events = row
            data.extend((initial, len(events)))
            for event in events:
                data.extend(event)
        else:
            data.extend(row)
    data[1] = len(data)-2
    return rows, data.tobytes()


def oracle(task, block, rows):
    model = wallet if task == "W" else queue
    result = array("Q")
    for row in rows:
        result.extend(model(*row, block))
    assert len(result) == len(rows) * (len(FIELDS) if task == "W" else 1)
    return result.tobytes()


def vector_files(root, task, part, block):
    return root / f"{task}-{part}.in", root / f"{task}-{part}-{block}.out"


def create(folder):
    folder.mkdir()
    manifest = {}
    for task, parts in PARTS.items():
        for part in parts:
            rows, raw = make(task, part)
            ref, _ = vector_files(folder, task, part, -1)
            ref.write_bytes(raw)
            manifest[ref.name] = [len(raw), digest(raw)]
            for block in REVISIONS:
                _, out = vector_files(folder, task, part, block)
                data = oracle(task, block, rows)
                out.write_bytes(data)
                manifest[out.name] = [len(data), digest(data)]
    return manifest


def read(folder, task, part, block):
    meta = json.loads((HERE / "vectors.json").read_text())
    path, ref = vector_files(folder, task, part, block)
    for entry in path, ref:
        data = entry.read_bytes()
        assert meta[entry.name] == [len(data), digest(data)]
    return path, data


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--new", type=Path, help="keep the generated inputs and replies outside the checkout")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    with TemporaryDirectory() as work:
        data = create(args.new or (Path(work) / "vectors"))
        print(json.dumps(data, sort_keys=True, indent=1))
