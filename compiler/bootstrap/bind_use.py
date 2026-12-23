"""Exercise demand-driven name resolution, also when the first error isn't a name."""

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

import bind_check as b
import bind_patch
from bind_ref import Reference, Outside
import bind_samples as samples
import host
import names_check
import verify as v


def changes(source):
    parser = Reference(source)
    rows = source.splitlines(keepends=True)
    offsets = [0]
    for line in rows:
        offsets.append(offsets[-1] + len(line))
    for j in sorted(parser.roles):
        word, pos = parser.items[j]
        y, x = map(int, pos.split(":"))
        at = offsets[y - 1] + x - 1
        assert source[at : at + len(word)] == word
        yield source[:at] + "unbound_" + word + source[at + len(word) :]


def immediate(p):
    for i, role in sorted(p.roles.items()):
        word, pos = p.items[i]
        if role == "missing":
            return ["E_TYPE", pos, "unknown variable " + word, []]
        if role == "shadow":
            return ["E_TYPE", p.items[i - 1][1], "shadowing " + word, []]
        if role == "absent":
            start = next(site for site, head in p.calls.items() if head == i)
            return ["E_UNKNOWN", start, "unknown function (effects: unknown)", []]


def more():
    yield "fn f(){let x:bool = 1\nreturn not_found}"
    yield "fn f(){let x:i32 = false\nlet x = unknown}"
    yield "fn f(a:usize){let b = a\nif true {let c = b}\nlet c = a\nlet d = c}"
    yield "fn f() {a(no)}\nfn a(s:usize) {b(s)}\nfn b(t:usize){return}"
    yield "fn f(x:usize){ x() }"
    yield "fn f(){ g(wrong) }\nfn g(t:usize) {let t=absent}"
    yield "fn f(i:usize) {if true {return}\nreturn\nlet f=bad}"
    yield "fn f() {if true {let t=1} else { let t=2 }\nlet t=3}"
    yield "fn f(x:usize){let a = x + z + y}"
    yield "fn f(a:usize,b:usize)->usize { return a + b }"


class Trial:
    def __init__(self, root):
        self.stats = Counter()
        self.fingerprint = hashlib.sha256()
        self.inputs = hashlib.sha256()
        self.count = 0
        self.queue = []
        self.runners = names_check.build(root, True, False, b.program, "bind_probe.c")
        self.children = []
        for mode in ("stock", "bound"):
            folder = root / mode
            host.build(folder, None)
            if mode == "bound":
                bind_patch.install(folder)
            shutil.copyfile(v.HERE / "bind_child.py", folder / "child.py")
            self.children.append(
                sp.Popen(
                    [sys.executable, "-S", "child.py", mode],
                    cwd=folder,
                    stdin=sp.PIPE,
                    stdout=sp.PIPE,
                    text=True,
                    env=dict(os.environ, PYTHONHASHSEED="0"),
                )
            )

    def close(self):
        for p in self.children:
            p.stdin.close()
            assert p.wait(timeout=15) == 0
            p.stdout.close()

    def add(self, s):
        try:
            p = Reference(s)
        except Outside:
            self.stats["conditional"] += 1
            return
        except v.Error:
            self.stats["syntax"] += 1
            return
        self.queue.append((s, p))
        self.count += len(s)
        if self.count >= 200000 or len(self.queue) >= 128:
            self.flush()

    def ask(self, s, targets):
        request = json.dumps([s, targets]) + "\n"
        for p in self.children:
            p.stdin.write(request)
            p.stdin.flush()
        return [json.loads(p.stdout.readline()) for p in self.children]

    def flush(self):
        if not self.queue:
            return
        batch = [(s, len(p.items), len(p.items)) for s, p in self.queue]
        data, raw = b.execute(self.runners, batch)
        self.inputs.update(data)
        for (s, p), (status, at, got, high) in zip(
            self.queue, b.unpack(raw, len(batch)), strict=True
        ):
            assert not status and tuple(p.targets) == got
            a, c = self.ask(s, got)
            assert a == c, (s[:400], a, c)
            self.fingerprint.update(json.dumps(a).encode() + b"\n")
            self.stats["sources"] += 1
            premature = immediate(p)
            if premature:
                self.stats["premature"] += 1
                if premature != a[0]:
                    self.stats["wrong_first"] += 1
                    if a[0][0] == "ok":
                        self.stats["spurious"] += 1
            for i, answer in enumerate(a):
                self.stats[("ir_" if i else "") + answer[0]] += 1
        self.queue.clear()
        self.count = 0

    def controls(self):
        for source, role in [
            ("fn f(a:usize)->usize{return a}", "local"),
            ("fn f(a:usize)->usize{let b = a\nreturn b}", "decl"),
            ("fn f()->usize{return g()}\nfn g()->usize{return 0}", "call"),
        ]:
            p = Reference(source)
            index = next(j for j, r in p.roles.items() if r == role)
            p.targets[index] = 0
            a, c = self.ask(source, p.targets)
            assert all(x[0] == "ok" for x in a)
            assert all(x[0] != "ok" for x in c), (role, a, c)
        # A corrupted link to another in-scope parameter changes the emitted C.
        s = "fn f(a:usize,b:usize)->usize{return a}"
        p = Reference(s)
        j = next(j for j, r in p.roles.items() if r == "local")
        p.targets[j] = next(
            i + 1 for i, r in p.roles.items() if r == "param" and p.items[i][0] == "b"
        )
        a, c = self.ask(s, p.targets)
        assert all(x[0] == "ok" for x in a + c) and all(x != y for x, y in zip(a, c))

    def report(self, label):
        self.flush()
        print(
            label,
            dict(self.stats),
            self.inputs.hexdigest(),
            self.fingerprint.hexdigest(),
            flush=True,
        )


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--random", type=int, default=2000)
    opt.add_argument("--smoke", action="store_true")
    opt.add_argument("--mutate", action="store_true")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        trial = Trial(Path(work))
        try:
            trial.controls()
            if args.mutate:
                docs = changes(b.program())
            else:
                trial.add(b.program())
                trial.report("self")
                if not args.smoke:
                    for name, s in v.corpus():
                        trial.add(s)
                    trial.report("corpus")
                for s in chain(samples.directed(), more()):
                    trial.add(s)
                trial.report("directed")
                docs = samples.generated(32 if args.smoke else args.random, 2413)
            for i, s in enumerate(docs, 1):
                trial.add(s)
                if i % 5000 == 0 or (args.mutate and i % 250 == 0):
                    trial.report(i)
            trial.report("final")
        finally:
            trial.close()


if __name__ == "__main__":
    main()
