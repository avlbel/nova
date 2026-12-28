"""Сверка CLI с 863c7961 на корпусе D134 и записях оснований в S и T."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from compare import COMPILER, cases, padded, sources

sys.path.insert(0, str(COMPILER / "versus_c" / "llvm01"))
import radix_cli as radix

BASE = "863c7961f8e9458036c39cc39752934b22c97f81"
CORPUS = "2a3e8f1e9a2affd3e5fcf705c110ab575cd5bcdae87d0b9c9a7241ada950c4d6"


def install(folder, revision, working):
    commit = subprocess.check_output(
        ["git", "rev-parse", "--verify", "--end-of-options", revision + "^{commit}"],
        cwd=COMPILER,
        text=True,
    ).strip()

    class Commands(radix.Commands):
        base, new = BASE, commit

    cli = Commands(folder)
    if working:
        tree = cli.roots["plain"]
        for file in tree.rglob("*"):
            if file.is_file():
                file.write_bytes((COMPILER / file.relative_to(tree)).read_bytes())
    print("base", BASE, "new", commit, "+ worktree" if working else "", flush=True)
    return cli


def replies(cli, label, library, src):
    """Two revisions, with and without --ir-digits. Also check plain errors."""
    results = {}
    diagnostic = None
    for mode in ("other", "control", "base", "plain"):
        outputs = []
        for inspect in (False, True):
            rc, out, err = cli.invoke(src, mode, library, inspect)[0]
            key = label, library, mode, inspect
            assert bool(out) == (rc == 0) and bool(err) == (rc == 1), key
            if rc:
                raw = cli.invoke(src, mode, library, inspect, False)[0]
                assert raw[0] == 1 and not raw[1] and raw[2], key
                if diagnostic is None:
                    diagnostic = err, raw[2]
                assert (err, raw[2]) == diagnostic, key
            outputs.append((rc, out, err))
        results[mode] = outputs
    assert results["other"] == results["control"], (label, library, "no flag")
    if diagnostic:
        assert all(rc == 1 for pair in results.values() for rc, _, _ in pair), label
        return json.loads(diagnostic[0]), None, None, None

    def output(mode):
        emit, inspect = results[mode]
        return emit[1], inspect[1]

    return None, output("control"), output("base"), output("plain")


def historical(cli):
    inputs = list(radix.old.corpus(True, radix.Prior.new))
    blob = json.dumps(inputs, separators=(",", ":")).encode()
    assert len(inputs) == 242 and sha256(blob).hexdigest() == CORPUS
    counts = Counter()
    for name, library, src in inputs:
        error, control, before, after = replies(cli, name, library, src)
        assert before == after, (name, library, "--ir-digits")
        if error:
            counts["error"] += 1
            continue
        applied = library and name in {
            "versus_c/llvm01/direct.nova", "versus_c/llvm01/close.nova"
        }
        code, report = after
        assert (code != control[0]) == applied, (name, library)
        facts = json.loads(report)
        for data in facts.values():
            assert data["ir"].pop("digits")["applied"] == applied, (name, library)
        assert facts == json.loads(control[1]), (name, library)
        counts["window" if applied else "same"] += 1
    print("D134", dict(counts))
    assert counts == dict(error=107, same=133, window=2)


def mismatch(operands):
    return dict(applied=False, reason="same radix", operands=operands)


def probes(task, src):
    r = cases.RADICES[task][0]
    zero = "0" + str(r)
    yield "canonical", src, None, None
    yield "uniform", src.replace(str(r), zero), None, None
    _, first = radix.edit(src, r, {0: zero}, 0)
    yield "mixed", padded(src), mismatch(first), None
    text, sites = radix.edit(src, r, {1: str(r).zfill(100)}, 0)
    yield "100", text, mismatch(sites), None
    text, sites = radix.edit(src, r, {0: zero, 3: str(r // 2)}, 0)
    yield "unequal", text, mismatch(sites), mismatch(sites)
    text, sites = radix.edit(src, r, {1: f"(\n  {r} + 0\n)"}, 0)
    yield "expression", text, mismatch(sites), mismatch(sites)
    text, sites = radix.edit(src, r, {0: "03", 1: "3", 2: "3", 3: "3"}, 0)
    yield "odd", text, mismatch(sites), dict(applied=False, reason="power of two")
    if task == "T":
        second = cases.RADICES[task][1]
        text, sites = radix.edit(src, second, {2: "16"}, 0)
        yield "second", text, mismatch(sites), mismatch(sites)
        text, _ = radix.edit(text, r, {0: zero}, 0)
        yield "next", text, mismatch(first), mismatch(sites)


def targeted(cli):
    for task, src in sources().items():
        canonical = None
        for label, text, old, new in probes(task, src):
            key = task, label
            error, control, before, after = replies(cli, key, True, text)
            assert error is None, (key, error)
            assert (before == after) == (old == new), key
            if label == "canonical":
                canonical = before
                info = json.loads(before[1])["work"]["ir"]["digits"]
                assert info["applied"] and info["variant"] == "window"
                assert info["radices"] == list(cases.RADICES[task])
                assert info["pair_limit_exclusive"] == min(cases.RADICES[task])
                assert info["fallback"] == "checked" and info["window_pairs"] == 1024
            for reply, expected in ((before, old), (after, new)):
                report = json.loads(reply[1])
                digits = report["work"]["ir"].pop("digits")
                assert report == json.loads(control[1]), key
                if expected is None:
                    assert reply == canonical and reply[0] != control[0], key
                else:
                    assert digits == expected and reply[0] == control[0], (key, digits)
            print(task, label, digits.get("reason", "window"), digits.get("operands", []))

        r = cases.RADICES[task][0]
        text, sites = radix.edit(src, r, {1: str(r).zfill(101)}, 0)
        error = replies(cli, (task, "101"), True, text)[0]
        assert error["code"] == "E_TYPE" and error["pos"] == sites[1][0], error
        print(task, "101", error["code"], error["pos"])


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--revision", default="HEAD", metavar="HASH")
    source.add_argument("--working-tree", action="store_true")
    parser.add_argument("--targeted", action="store_true", help="только S и T")
    args = parser.parse_args()
    with TemporaryDirectory() as work:
        cli = install(Path(work), args.revision, args.working_tree)
        targeted(cli)
        if not args.targeted:
            historical(cli)


if __name__ == "__main__":
    main()
