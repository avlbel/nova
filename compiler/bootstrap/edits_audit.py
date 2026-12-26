"""Replay the edits study with the earlier independent scheduler and reference."""

from argparse import ArgumentParser
import hashlib
import json
from pathlib import Path

import indexed_time
import let_sequence
import pipe_audit as audit

HERE = Path(__file__).resolve().parent
SIZES = (8, 16, 32)


def verify(folder, rounds):
    meta = json.loads((folder / "host.json").read_text())
    assert meta["rounds"] == rounds and meta["seed"] == 29624 and meta["cpu"] == [0]
    assert tuple(meta["sizes"]) == SIZES and meta["machine"] == "x86_64"
    for name in ("series.py", "edits.py"):
        assert hashlib.sha256((HERE / name).read_bytes()).hexdigest() == meta["scripts"][name]
    # The translation unit is shared with the measuring tool, not the
    # encoding of the JSON replies or the generated schedule.
    from edits_time import client
    assert hashlib.sha256(client()).hexdigest() == meta["scripts"]["client"]
    src = (HERE / "pipe-results/host.json").read_bytes()
    assert hashlib.sha256(src).hexdigest() == meta["scripts"]["reference"]
    ref = json.loads(src)
    direct = audit.digests(ref)
    corpus = indexed_time.element_inputs()
    texts = [t.encode() for t, _, _ in let_sequence.cases()]
    texts.extend(corpus[n] for n in ("borrow512", "writeIndex16", "indexedModule",
                                     "readLet512", "letModule"))
    requests = [b" ".join(s[2:].encode() if i == 0 else s.encode()
                          for i, s in enumerate(r["args"]) if s != "--compact-json") + b"\n"
                for r in ref["sources"]]
    signatures = {}
    for key in audit.KEYS:
        def reply(i):
            status, out, err = ref["answers"][key][i]
            if requests[i].startswith(b"emit-c") and out:
                stdout = json.dumps(out)
            else:
                stdout = out.rstrip("\n") or "null"
            stderr = err.rstrip("\n") or "null"
            return ('{"status":%d,"stdout":%s,"stderr":%s}\n' % (status, stdout, stderr)).encode()

        for trace, indices in audit.TRACES.items():
            for n in SIZES:
                h = hashlib.sha256(audit.word(n))
                for i in indices[:n]:
                    for value in (texts[i], requests[i], ref["answers"][key][i][0], reply(i), b""):
                        if isinstance(value, bytes):
                            h.update(audit.word(len(value)) + value)
                        else:
                            h.update(audit.word(value))
                for mode in audit.MODES:
                    value = direct[key, trace, n] if mode.startswith("fresh") else h.hexdigest()
                    signatures[key, trace, n, mode] = value
    audit.audit_rows(folder, rounds, SIZES, 29624, signatures)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    opt.add_argument("folder", type=Path)
    opt.add_argument("--pilot", action="store_true")
    args = opt.parse_args()
    verify(args.folder, 1 if args.pilot else 24)
