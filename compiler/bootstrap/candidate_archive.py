"""Verify the installed two-owner collectors using the standard clean-archive chain."""
from argparse import ArgumentParser
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_install_archive import extract, oracle, snapshot
import dual_archive
from dual_check import FAMILIES, MODES
from front_cost import extra
import loan_install_archive as installed
from loan_kits import manifest
from native_time import stamp
from pair_limits import cases as limits
import pair_values
from series_install import HERE, TAGS


def archive(revision, dest, patterns):
    # Additional files belong only in the reference data, outside both source trees.
    if "bootstrap/loan-action/kits.json" in patterns:
        patterns = [*patterns, "bootstrap/pair-results/bounded.json",
                    "bootstrap/pair-results/diagnostics.jsonl", "bootstrap/pair-cases/*.txt",
                    "bench01/work.nova", "versus_c/study/lines.nova"]
    extract(revision, dest, patterns)


def references(env, trial, data):
    matrix = json.loads((HERE/"pair-install/matrix.json").read_bytes())
    records = json.loads((data/"pair-results/bounded.json").read_bytes())
    assert set(matrix) == set(FAMILIES) and len(records) == 8
    refs = {}
    for family, tag in product(FAMILIES, TAGS):
        assert set(matrix[family]) == set(TAGS) and set(matrix[family][tag]) == set(MODES)
        row, = [r for r in records if r["tag"] == tag and r["shrink"] is (family == installed.SHRUNK)]
        for mode in MODES:
            folder = trial/family/tag/mode/"kit"
            files = matrix[family][tag][mode]
            hashes = manifest(folder)
            assert set(hashes) == {n for n in files if not n.endswith((".nova", ".c"))}
            for name, digest in hashes.items():
                assert [(folder/name).stat().st_size, digest] == files[name], (folder, name)
            if mode not in (installed.ORDINARY, installed.SPLIT):
                continue
            actual = snapshot(folder, env)
            if mode == installed.ORDINARY:
                assert hashes == row["new"] and hashes != row["old"], folder
            else:
                base = refs[tag, family, installed.ORDINARY]
                assert all(bits == base[n][0] for n, (bits, _) in actual.items())
                assert all(actual[n] == base[n] for n in ("prefix.h", "c11.sh"))
            refs[tag, family, mode] = actual
    return refs


def compare(root, env, kit, inputs):
    # loan_install_archive also calls the oracle on each relocated installation.
    if kit.parent.name in FAMILIES and kit.name in TAGS:
        kit = kit/installed.ORDINARY/"kit"
    return oracle(root, env, kit, inputs)


def profile(error):
    assert (error["code"], error["reason"]) == ("B4_PROFILE", "body")
    ordered = {k: error[k] for k in ("code", "reason", "pos", "span")}
    return (json.dumps(ordered, separators=(",", ":")) + "\n").encode()


def pair_inputs(root, data):
    history = (data/"pair-results/diagnostics.jsonl").read_bytes().splitlines()
    saved = {r["name"]: r for r in map(json.loads, history[1:])}
    with patch.object(pair_values, "COMPILER", data.parent):
        texts = {name: raw for name, raw, *_ in pair_values.targets()}
    texts.update({p.stem: p.read_bytes() for p in (data/"pair-cases").glob("*.txt")})
    inputs = {}
    for name, raw in texts.items():
        row = saved[name]
        assert stamp(raw)[1] == row["source"], name
        err = row["after"]
        if err:
            assert err == row["before"], name
        inputs[name] = raw, profile(err) if err else b""
    for name, text, (_, _, admit) in limits():
        if name.startswith(("stmts-", "nodes-")) and name.endswith("-2-1"):
            error = dict(code="B4_PROFILE", reason="body", pos="1:4", span=[3, 4])
            inputs[name] = text.encode(), b"" if admit else profile(error)
    # applications checks two readable successes first, then a refusal, in each group.
    for names in (("pair", "lines", "type-two", "order-two", "nodes-256-2-1", "nodes-257-2-1",
                   "stmts-256-2-1", "stmts-257-2-1"),
                  ("ok-two", "ok-loop", "loan-two", "no-inner", "no-outer", "no-three",
                   "no-branches", "no-loops")):
        batch = {}
        for name in names:
            raw, error = inputs[name]
            path = root/f"owners {name}.nova"
            path.write_bytes(raw)
            batch[path] = error
        assert len(batch) == 8 and list(map(bool, batch.values()))[:3] == [False, False, True]
        yield batch


def groups(root, source, data, costs):
    # Retain the array, loan and #402 diagnostic groups on the same installations.
    result = dual_archive.groups(root, source, data, costs)
    batches = list(pair_inputs(root, data))
    for side in result.values():
        side.extend(batches)
    return result


def verify(trial, revision):
    with TemporaryDirectory() as work, patch.object(dual_archive, "extra", extra), patch.multiple(
            installed, extract=archive, references=references, oracle=compare, groups=groups):
        installed.verify(Path(work).resolve(), trial, revision)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("pre410", type=Path, help="directory produced by candidate_matrix.py")
    parser.add_argument("revision", help="revision containing the installed source collectors")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    verify(args.pre410.resolve(strict=True), args.revision)
