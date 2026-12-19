"""Cross-check AST enumeration against ordinary codegen and audit summaries on trusted inputs."""

import argparse
from collections import Counter
import gc
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import median
import sys
import tempfile
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Compiler, Error, Function
from impact.batch.review import compile_one, observe, Cost
from impact.why.callers import analyze, calls, compact, scope, TraceCompiler
from impact.why.explain import report, brief
from trials.hints import oracle
from trials.hints.case import module, DATA, bodies, digest
from trials.repair.play import token_counter
from versus_c.calls.measure import read, write
from versus_c.slices.price import bundles

HERE = Path(__file__).resolve().parent
SEED = 191270
ROUNDS = 40
COPIES = 16


class AuditFunction(Function):
    def call(self, node):
        head = node.args[0]
        if head.op == "id":
            self.comp.visited[head.args[0], id(node)] += 1
        return super().call(node)


class AuditCompiler(Compiler):
    def checked_function(self, k, params, ret, body):
        self.visited = Counter()
        f = AuditFunction(self, k, params, ret)
        if not f.block(body, set()) and ret != "void":
            raise Error(self.fns[k][0], "missing return")
        assert self.visited == Counter((target, id(n)) for target, n in calls(body))
        return f


def sources():
    return {m: module(m, oracle.WIDE[m]) for m in DATA}


def audit():
    for section, items in [("corpus", bundles()["corpus"]), ("tasks", sources())]:
        for label, text in items.items():
            entry = dict(group=section, name=label, source=digest(text))
            outputs = []
            for cls in (Compiler, AuditCompiler, TraceCompiler):
                try:
                    c = cls(text)
                    outputs.append((c.build(True), c.info))
                except Error as exc:
                    outputs.append((None, str(exc)))
            assert outputs[0] == outputs[1] == outputs[2]
            valid = outputs[0][0] is not None
            counts = Counter()
            if valid:
                for k, (_, params, _, body) in c.fns.items():
                    counts["functions"] += 1
                    counts["calls"] += sum(1 for _ in calls(body))
                    if list(params.values()) != ["usize"]:
                        continue
                    r = scope(c, k, closed=True)
                    counts["targets"] += 1
                    counts["sites"] += len(r["sites"])
                    counts[r["status"]] += 1
                    counts["advice"] += bool(r["projections"])
            keys = "functions calls targets sites unused unknown wide bounded advice".split()
            yield dict(**entry, valid=int(valid), **{k: counts[k] for k in keys})


def execute():
    cost = Cost()
    for m, text in sources().items():
        bounds = {}
        for k, (n, f) in oracle.CALLS[m].items():
            values = list(map(f, range(n)))
            bounds[k] = (min(values), max(values))
        info = analyze(text, "rule", closed=True)
        assert not analyze(text, "rule")["projections"]
        assert len(info["sites"]) == len(bounds)
        assert {r["caller"]: r["bounds"] for r in info["sites"]} == bounds
        assert info["internal_hi"] == max(b for _, b in bounds.values())
        (item,) = info["projections"]
        expr = limited(m, item)
        assert oracle.grade(m, expr)[0] == "ok" and expr == oracle.FIXED[m]
        print(m, compact(info))

    # Make the largest B caller pass 16384..24575. Old narrowing loses the high bit.
    def changed(expr):
        return module("B", expr).replace("rule(x + 8192)", "rule(x + 16384)")

    info = analyze(changed(oracle.WIDE["B"]), "rule", closed=True)
    (item,) = info["projections"]
    assert item["modulus"] == 1536 and info["internal_hi"] == 24575
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / "test"
        for code, expected_errors in [(oracle.FIXED["B"], 8192), (limited("B", item), 0)]:
            compile_one(exe, changed(code), ["archive", "rule"], cost)
            for i, (size, base) in enumerate(((8192, 16384), (24576, 0))):
                got = observe(exe, i, range(size), cost)
                assert len(got) == size
                assert (
                    sum(y != 32768 + ((x + base) >> 4 << 4) for x, y in enumerate(got))
                    == expected_errors
                )
        print("expanded B", compact(info))
        # The call is bounded if reached, but dividing by zero still has to fail first.
        witness = []
        for code in (oracle.WIDE["A"], oracle.FIXED["A"]):
            extra = "fn sample(x: usize) -> usize { return rule(97 / x) }\n"
            text = module("A", code) + extra
            assert analyze(text, "rule", closed=True)["internal_hi"] == 16383
            compile_one(exe, text, ["sample"], cost)
            witness.append(observe(exe, 0, range(100), cost))
        assert witness[0] == witness[1] and "zero divisor" in str(witness[0][0])
        print("first stop", witness[0][0])


def limited(m, item):
    d = item["divisor"]
    assert d == DATA[m][1]
    return f"{DATA[m][2]} + x / {d} % {item['modulus']} * {d}"


def generate(text, mode):
    c = (Compiler if mode == "base" else TraceCompiler)(text)
    c.build(True)
    if mode == "all":
        return compact(scope(c, "rule", closed=True))
    if mode == "open":
        return compact(scope(c, "rule"))
    if mode == "trace":
        return brief(report(c, "rule"))


def prices():
    tokens = token_counter()
    for m, text in sources().items():
        for label in ("read", "trace", "open", "all"):
            output = "".join(bodies(m).values()) if label == "read" else generate(text, label)
            yield dict(module=m, mode=label, tokens=tokens(output), sha256=digest(output))


def schedule():
    rng = Random(SEED)
    flips = {}
    for mode in ("base", "trace", "all"):
        seq = [0, 1] * (ROUNDS // 2)
        rng.shuffle(seq)
        flips[mode] = seq
    order = list(flips)
    for i in range(ROUNDS):
        rng.shuffle(order)
        for m in order:
            yield dict(round=i, mode=m, flip=flips[m][i])


def collect(root):
    assert os.sched_getaffinity(0) == {0}
    root.mkdir()
    write(root / "sources.csv", list(audit()))
    write(root / "tokens.csv", list(prices()))
    env = dict(seed=SEED, cpu=0, rounds=ROUNDS, copies=COPIES, python=platform.python_version())
    (root / "env.json").write_text(json.dumps(env, indent=2) + "\n")
    texts = list(sources().values()) * COPIES
    rows = []
    for plan in schedule():
        t = [0, 0]
        for i in (plan["flip"], 1 - plan["flip"]):
            mode = plan["mode"] if i else "base"
            gc.collect()
            start = perf_counter_ns()
            for text in texts:
                generate(text, mode)
            t[i] = perf_counter_ns() - start
        rows.append(dict(plan, base=t[0], variant=t[1]))
    write(root / "timing.csv", rows)


def check(root, verify):
    env = json.loads((root / "env.json").read_text())
    assert (env["seed"], env["rounds"], env["copies"]) == (SEED, ROUNDS, COPIES)

    def table(rows):
        return [{k: str(v) for k, v in row.items()} for row in rows]

    data = list(audit())
    assert read(root / "sources.csv") == table(data)
    for group in ("corpus", "tasks"):
        print(
            group,
            {
                k: sum(r[k] for r in data if r["group"] == group)
                for k in data[0]
                if isinstance(data[0][k], int)
            },
        )
    tokens = read(root / "tokens.csv")
    if verify:
        assert tokens == table(prices())
        execute()
    for r in tokens:
        print(r["module"], r["mode"], r["tokens"])
    samples = {}
    for plan, r in zip(schedule(), read(root / "timing.csv"), strict=True):
        assert all(r[k] == str(v) for k, v in plan.items())
        x, y = int(r["base"]), int(r["variant"])
        assert min(x, y) > 0
        samples.setdefault(plan["mode"], []).append((x, y, plan["flip"]))
    for mode, rows in sorted(samples.items()):
        print(
            mode,
            "ms",
            *[round(median(r[i] for r in rows) / 1e6 / COPIES, 3) for i in (0, 1)],
            "% all AB BA",
            *[
                round(100 * median(y / x - 1 for x, y, f in rows if flip in (None, f)), 2)
                for flip in (None, 0, 1)
            ],
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--new", type=Path)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.new:
        collect(args.new)
    check(args.new or HERE / "coverage", args.verify)
