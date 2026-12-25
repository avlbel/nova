"""Measure isolated parameter field lookups against --members and Python."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import tempfile

import member_time
import param_cases
import param_cli
import param_fields
import snapshot_time as timing

HERE = Path(__file__).resolve().parent
ROUNDS = 64
GROUPS = {**member_time.GROUPS, "parameters": (42, 50), "modules": (50, 52)}


def inputs():
    texts = member_time.inputs()
    for n in (16, 512):
        texts[f"readParam{n}"] = param_cases.repeated(n).encode()
        texts[f"writeParam{n}"] = param_cases.writes(n).encode()
        wide = param_fields.wide(n)
        texts[f"wideParam{n}"] = wide.encode()
        texts[f"unusedParam{n}"] = (wide.split("fn f(")[0] + "fn f(p:&S)->i32{return 0}").encode()
    for name, text in zip(("memberModule", "paramModule"), param_cli.modules(), strict=True):
        texts[name] = text.encode()
    assert len(set(texts.values())) == len(texts) == 52
    return texts


def validate(save):
    data = json.loads((save / "host.json").read_text())
    prior = json.loads((HERE / "member-results/host.json").read_text())
    for name, body in list(inputs().items())[:42]:
        assert sha256(body).hexdigest() == prior["docs"][name]["sha256"]
    for name in list(inputs())[42:]:
        assert all(r == ["ok", 0, "", ""] for r in data["docs"][name]["answers"].values())
    builds = data["builds"]
    assert builds["python"] == prior["builds"]["python"]
    for cc in ("gcc", "clang"):
        control = builds["old-" + cc]
        assert control == prior["builds"]["new-" + cc]
        new = builds["new-" + cc]
        assert new.keys() == control.keys()
        changed = {path for path in new if new[path] != control[path]}
        assert changed == {"member_values.py", "parser.c", "tree_adapter.py",
                           "_nova_parse.cpython-312-x86_64-linux-gnu.so"}, changed


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", type=Path)
    mode.add_argument("--match", type=Path)
    opt.add_argument("--pilot", action="store_true")
    args = opt.parse_args()
    count = 1 if args.pilot else ROUNDS
    if args.new:
        with tempfile.TemporaryDirectory() as work:
            timing.run(Path(work), args.new, count, corpus=inputs, install=param_cli.install)
    save = args.new or args.match
    validate(save)
    timing.report(save, count, corpus=inputs, groups=GROUPS)
