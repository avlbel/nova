"""Audit and time actual stock and selection CLIs with no research modules installed."""

import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import platform
from statistics import median, quantiles
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from diagnostic_check import corpus, s
from journal_build import HERE, runtime
from select_check import WIDE, SUM, DIV, verify, generate, baseline
from select_count import BASE as CHANGES

BASE = "45ed87904e8740c8401fee5cf35dfe3ee52c9a80"
NEW = "3b02666dc05bbef75303d483ca62d46018fae61f"
PAIRS = (("plain", "plain"), ("base", "plain"), ("plain", "select"))
SEED = 2015222
ROUNDS = 40
CASES = {
    "journal": WIDE,
    "changes": CHANGES,
    "escape": WIDE.replace("count = count + 1", "count = count + j"),
    "stride": SUM.replace("i = i + 1", "i = i + 2"),
    "direct": (HERE / "direct.nova").read_text(),
    "store": (HERE.parents[1] / "queue/entity/access/bind1.nova").read_text(),
    "choose": (HERE.parents[1] / "examples/v01/choose.nova").read_text(),
}


class Commands:
    base, new = BASE, NEW
    cases, pairs, feature = CASES, PAIRS, "select"
    changed = ("journal", "changes")

    def options(self, mode):
        return ["--ir-fusion", "select"] if mode == "select" else []

    def expected(self, text):
        return generate(text)[0].encode()

    def __init__(self, tmp):
        self.tmp = tmp
        self.env = {"PATH": "", "PYTHONHASHSEED": "0"}
        paths = s.install(tmp, {"base": s.files(self.base), "plain": s.files(self.new)})
        self.roots = {k: paths[k, "warm"] for k in ("base", "plain")}
        self.roots[self.feature] = self.roots["plain"]

    def invoke(self, text, mode, library=True, inspect=False, json_error=True):
        src = self.tmp / "test.nova"
        src.write_text(text)
        flags = ["--inspect" if inspect else "--emit-c", "--opt-ir"]
        if json_error:
            flags += ["--diagnostics=json"]
        if library:
            flags += ["--library"]
        flags += self.options(mode)
        cmd = [sys.executable, "-S", self.roots[mode] / "nova01.py", src.name, *flags]
        start = perf_counter_ns()
        p = sp.run(cmd, env=self.env, cwd=self.tmp, capture_output=True, timeout=30)
        elapsed = perf_counter_ns() - start
        assert p.returncode in (0, 1) and b"Traceback" not in p.stderr, p
        return (p.returncode, p.stdout, p.stderr), elapsed

    def emit(self, text):
        (rc, code, err), _ = self.invoke(text, "select")
        assert rc == 0 and not err
        (rc, out, err), _ = self.invoke(text, "select", inspect=True)
        assert rc == 0 and not err
        report = json.loads(out)
        expected, trace = generate(text)
        assert code == expected.encode()
        for name, f in report.items():
            selection = f["ir"]["fusion"]
            assert selection["applied"] == trace[name]["fused"]
            if trace[name].get("deferred"):
                continue
            assert selection == dict(
                mode="select", applied=trace[name]["fused"], **trace[name]["selection"]
            )
        return code.decode(), trace


def audit(cli):
    counts = Counter()
    historical = Counter()
    additions = {
        f"versus_c/llvm01/{x}.nova" for x in ("direct", "selected", "select_count")
    }
    for name, library, text in corpus(True, NEW):
        applies = library and text in (CHANGES, WIDE)
        for inspect in (False, True):

            def get(mode):
                return cli.invoke(text, mode, library, inspect)[0]

            before = get("base")
            assert before == get("plain"), name
            rc, out, err = get("select")
            if applies and not inspect:
                assert not rc and not err and out == generate(text)[0].encode()
                assert out != before[1]
            elif rc or not inspect:
                assert before == (rc, out, err), name
            else:
                selected = json.loads(out)
                for entry in selected.values():
                    report = entry["ir"].pop("fusion")
                    assert report["applied"] == applies and report["mode"] == "select"
                assert selected == json.loads(before[1]) and not err
            if rc:
                original = cli.invoke(text, "base", library, inspect, False)[0]
                for mode in ("plain", "select"):
                    assert (
                        cli.invoke(text, mode, library, inspect, False)[0] == original
                    )
        key = "error" if rc else "selected" if applies else "unchanged"
        counts[key] += 1
        if name not in additions:
            historical[key] += 1
    assert historical == dict(error=101, unchanged=129)
    assert counts == dict(error=104, unchanged=130, selected=2)
    print("legacy", dict(historical), "all", dict(counts))


def schedule(seed, cases=CASES, pairs=PAIRS):
    return s.lay.schedule(cases, pairs, ["warm"], ROUNDS, seed)


def collect(cli, root, seed, match):
    refs = {}
    outputs = []
    for name, text in cli.cases.items():
        for mode in cli.roots:
            reply, _ = cli.invoke(text, mode)
            rc, out, err = refs[name, mode] = reply
            assert rc == 0 and not err
            outputs.append(
                dict(
                    case=name,
                    mode=mode,
                    source=runtime.digest(text.encode()),
                    output=runtime.digest(out),
                    size=len(out),
                )
            )
        assert refs[name, "base"] == refs[name, "plain"]
        assert (refs[name, "plain"] != refs[name, cli.feature]) == (name in cli.changed)
        assert refs[name, cli.feature][1] == cli.expected(text)
    env = dict(
        base=cli.base,
        new=cli.new,
        cpu=0,
        python=platform.python_version(),
        os=platform.platform(),
        processor=runtime.environment(0)["model name"],
        seed=seed,
        rounds=ROUNDS,
    )
    if match:
        assert json.loads((root / "env.json").read_text()) == env
        assert runtime.read(root / "outputs.csv") == [
            {k: str(v) for k, v in r.items()} for r in outputs
        ]
        print("matched")
        return
    assert os.sched_getaffinity(0) == {0}
    root.mkdir()
    (root / "env.json").write_text(json.dumps(env, indent=2) + "\n")
    s.sc.write(root / "outputs.csv", outputs)
    rows = []
    for row in schedule(seed, cli.cases, cli.pairs):
        if not row["position"]:
            print("round", row["round"] + 1, flush=True)
        for side in "ba" if row["flip"] else "ab":
            name, mode = row["case"], row[side]
            reply, row[side + "_ns"] = cli.invoke(cli.cases[name], mode)
            assert reply == refs[name, mode]
        rows.append(row)
    s.sc.write(root / "times.csv", rows)


def report(root, seed, cli_type=Commands):
    env = json.loads((root / "env.json").read_text())
    assert (env["base"], env["new"], env["seed"], env["rounds"]) == (
        cli_type.base,
        cli_type.new,
        seed,
        ROUNDS,
    )
    groups = defaultdict(list)
    for row, expected in zip(
        runtime.read(root / "times.csv"),
        schedule(seed, cli_type.cases, cli_type.pairs),
        strict=True,
    ):
        assert all(row[k] == str(v) for k, v in expected.items())
        groups[row["case"], row["a"], row["b"]].append(row)
    for a, b in cli_type.pairs:
        ratios = []
        for name in cli_type.cases:
            rows = groups[name, a, b]
            assert len(rows) == ROUNDS
            x = [int(r["b_ns"]) / int(r["a_ns"]) for r in rows]
            ratios.append(median(x))
            q = quantiles(x, method="inclusive")
            byorder = [
                median(v for r, v in zip(rows, x) if int(r["flip"]) == j)
                for j in (0, 1)
            ]
            parts = [median(x[: ROUNDS // 2]), median(x[ROUNDS // 2 :])]
            print(
                name,
                a,
                b,
                "ms",
                *[
                    round(median(int(r[k]) for r in rows) / 1e6, 3)
                    for k in ("a_ns", "b_ns")
                ],
                "q/order/half",
                [round(100 * (v - 1), 2) for v in q + byorder + parts],
                "wins",
                sum(v < 1 for v in x),
            )
        if a == b:
            print("self beyond 5%", sum(not 0.95 <= v <= 1.05 for v in ratios))
        else:
            m, w = (1.05, 1.10) if a == "base" else (1.15, 1.25)
            print(
                "gate",
                a,
                b,
                median(ratios),
                max(ratios),
                median(ratios) <= m and max(ratios) <= w,
            )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = argparse.ArgumentParser()
    p.add_argument("--folder", type=Path, default=HERE / "select_cli19")
    p.add_argument("--repeat", type=int, default=0)
    options = p.add_mutually_exclusive_group()
    options.add_argument("--new", type=Path)
    for opt in ("match", "corpus", "check", "sanitize"):
        options.add_argument("--" + opt, action="store_true")
    args = p.parse_args()
    root = args.new or args.folder
    seed = SEED + args.repeat
    if args.new or args.match or args.corpus or args.check or args.sanitize:
        with TemporaryDirectory() as work:
            tmp = Path(work)
            cli = Commands(tmp)
            if args.corpus:
                audit(cli)
            elif args.check or args.sanitize:
                for text in (CHANGES, WIDE, DIV, SUM):
                    assert cli.invoke(text, "plain")[0][1] == baseline(text).encode()
                    cli.emit(text)
                verify(tmp, cli.emit, args.sanitize)
            else:
                collect(cli, root, seed, args.match)
    if not (args.corpus or args.check or args.sanitize):
        report(root, seed)
