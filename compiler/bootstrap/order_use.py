"""Run both semantic passes using the actual Nova schedule as their only DFS."""

from argparse import ArgumentParser
from collections import Counter
import hashlib
from itertools import chain
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

import bind_use
import host
import names_check
import order_check as check
import order_patch
import order_ref as ref
import verify as v


class Trial(bind_use.Trial):
    def __init__(self, root):
        self.stats = Counter()
        self.fingerprint = hashlib.sha256()
        self.inputs = hashlib.sha256()
        self.count = 0
        self.queue = []
        self.runners = names_check.build(
            root, True, False, check.program, "order_probe.c"
        )
        self.children = []
        for mode in ("stock", "plan"):
            folder = root / mode
            host.build(folder, None)
            if mode == "plan":
                order_patch.install(folder)
            for name in ("bind_child.py", "order_child.py"):
                shutil.copyfile(v.HERE / name, folder / name)
            self.children.append(
                sp.Popen(
                    [sys.executable, "-S", "order_child.py", mode],
                    cwd=folder,
                    stdin=sp.PIPE,
                    stdout=sp.PIPE,
                    text=True,
                    env=dict(os.environ, PYTHONHASHSEED="0"),
                )
            )

    def add(self, s):
        try:
            p = ref.Schedule(s)
        except ref.Outside:
            self.stats["conditional"] += 1
            return
        except v.Error:
            self.stats["syntax"] += 1
            return
        self.queue.append((s, p))
        self.count += len(s)
        if self.count >= 200000 or len(self.queue) >= 128:
            self.flush()

    def flush(self):
        if not self.queue:
            return
        batch = [(s, (len(p.items),) * 3) for s, p in self.queue]
        data, raw = check.execute(self.runners, batch)
        self.inputs.update(data)
        for (s, p), (status, at, _, _, visits) in zip(
            self.queue, check.unpack(raw, batch), strict=True
        ):
            assert not status and visits == p.events
            a, c = self.ask(s, visits)
            assert a == c and all(x[0] != "RecursionError" for x in c), (s[:400], a, c)
            self.fingerprint.update(json.dumps(a).encode() + b"\n")
            self.stats["sources"] += 1
            if visits and visits[-1][0] == 3:
                self.stats["cycles"] += 1
                premature = ["E_CYCLE", p.items[at][0], "recursive call", []]
                if premature != a[0]:
                    self.stats["wrong_first"] += 1
            for i, answer in enumerate(a):
                self.stats[("ir_" if i else "") + answer[0]] += 1
        self.queue.clear()
        self.count = 0

    def controls(self):
        # If the plan is ignored both of these corruptions will go unnoticed.
        for s, code in [
            ("fn f(a:Bad){f(a)}", "E_TYPE"),
            ("fn g(){let x=missing}\nfn f(){f()}", "E_TYPE"),
        ]:
            visits = ref.Schedule(s).events
            a, c = self.ask(s, [visits[-1]])
            assert all(x[0] == code for x in a), a
            assert all(x[0] == "E_CYCLE" for x in c), c
        s = "fn f(){}\nfn g(){}"
        visits = ref.Schedule(s).events
        a, c = self.ask(s, visits[2:] + visits[:2])
        assert all(x[0] == "ok" for x in a + c) and all(x != y for x, y in zip(a, c))

    def deep(self, n):
        for cycle in (False, True):
            s = ref.long_chain(n, cycle)
            p = ref.Schedule(s)
            batch = [(s, (len(p.items),) * 3)]
            _, raw = check.execute(self.runners, batch)
            [(status, _, _, _, visits)] = check.unpack(raw, batch)
            assert not status and visits == p.events
            a, c = self.ask(s, visits)
            if cycle:
                assert c == [["E_CYCLE", f"job{n // 2}", "recursive call", []]] * 2, c
            else:
                assert all(x[0] == "ok" for x in c), c
            assert all(x == y or x == ["RecursionError"] for x, y in zip(a, c))
            print("long_chain", n, cycle, a, c, flush=True)


def errors(sources):
    for i, s in enumerate(sources):
        # Prefix two kinds of failure before a possibly cyclic graph.
        if i % 5 == 1:
            yield "fn start(x:Bad){}\n" + s
        elif i % 5 == 3:
            yield "fn start(){let x=missing}\n" + s
        else:
            yield s


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--random", type=int, default=2000)
    opt.add_argument("--smoke", action="store_true")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        trial = Trial(Path(work))
        try:
            trial.controls()
            trial.add(check.program())
            trial.report("self")
            for s in chain(ref.tricky(), bind_use.more()):
                trial.add(s)
            if not args.smoke:
                for _, s in v.corpus():
                    trial.add(s)
                for s in ref.exhaustive():
                    trial.add(s)
            trial.report("cases")
            for s in errors(ref.generated(20 if args.smoke else args.random, 2477)):
                trial.add(s)
            trial.report("final")
            trial.deep(64 if args.smoke else 2048)
        finally:
            trial.close()


if __name__ == "__main__":
    main()
