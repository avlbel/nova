"""Differential command tests for deep function and value graphs."""

from collections import Counter
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import resource
import subprocess as sp
import sys
import tempfile

import emit_host
import host
import module_time
import order_ref
import schedule_check
import snapshot_cli
import snapshot_run
import tree_host
from wide_check import baseline

N = 4096
MODES = (("--check",), ("--inspect",), ("--emit-c",), ("--emit-c", "--opt-ir"))
PARTIAL = ("--inspect", "--partial", "--compact-json")
ENV = dict(os.environ, PYTHONHASHSEED="0")


def ordinary():
    yield "calls", order_ref.long_chain(128, False)
    yield "repeated", order_ref.fan(128)
    yield "cycle", order_ref.long_chain(128, True)
    yield "local", "fn test(reserve:i32)->i32{return reserve}\nfn reserve(){let k=test(1)}"
    yield "diamond", "fn root(){b()\na()\nb()}\nfn a(){c()}\nfn b(){c()}\nfn c(){}"
    yield "order", "fn f(){missing()\nz()\na()}\nfn z(){z()}\nfn a(){a()}"
    yield "signature", "fn f(x:Bad){f(x)}"
    yield "records", module_time.records(128, False)
    yield "recursive", module_time.records(128, True)
    yield "late", "struct X{left:Y\nright:Bad}\nstruct Y{x:X}"
    yield "early", "struct X{right:Bad\nleft:Y}\nstruct Y{x:X}"
    yield "shared", "struct A{x:B\ny:C}\nstruct B{x:C}\nstruct C{v:usize}"
    yield "missing", "fn u(){nope()}\n" + order_ref.long_chain(128, False)
    yield "second", "fn u(){nope()}\n" + order_ref.long_chain(128, True)


class Check:
    def __init__(self, root):
        self.before = root / "before"
        baseline(self.before, module_time.BASE)
        self.current = [root / mode for mode in ("python", "schedule", "snapshots")]
        after, plan, installed = self.current
        host.build(after, None)
        tree_host.build(plan, "gcc", schedule=True)
        emit_host.build(installed, "clang", snapshots=True)
        for folder in (plan, installed):
            schedule_check.controls(folder)
        self.count = Counter()
        self.digest = sha256()

    def compare(self, name, text, modes, *, ref=None, old_failure=False):
        for folder in self.current:
            (folder / "sample.nova").write_text(text)
        if old_failure:
            (self.before / "sample.nova").write_text(text)
            p = sp.run([sys.executable, "-S", "nova01.py", "--library", "--check",
                        "--diagnostics=json", "sample.nova"], cwd=self.before, env=ENV,
                       timeout=60, capture_output=True)
            assert p.returncode == 1 and not p.stdout and b"maximum recursion depth" in p.stderr
            self.count["old-depth-error"] += 1
        if ref is not None:
            (self.before / "sample.nova").write_text(ref)
        replies = {}
        for flags in modes:
            rows = [snapshot_cli.execute(folder, flags, ENV) for folder in self.current]
            if ref is not None:
                rows.append(snapshot_cli.execute(self.before, flags, ENV))
            for row in rows:
                assert row == rows[0], (name, flags, row[0], row[-1][:160])
            code, status, out, err = rows[0]
            self.count[code] += len(rows)
            self.digest.update(sha256(bytes([status]) + out + b"\0" + err).digest())
            replies[flags] = out, err
        return replies

    def depth(self):
        for calls in (True, False):
            family = "calls" if calls else "types"
            for cycle in (False, True):
                if calls:
                    source = schedule_check.value_chain(N, cycle)
                    reversed_source = "\n".join(reversed(source.splitlines())) + "\n"
                else:
                    source = module_time.records(N, cycle)
                    reversed_source = module_time.records(N, cycle, reverse=True)
                name = (family, cycle)
                # Reversing valid declarations gives the *same* dependency order
                # with shallow visits. For cycles it could change the first site.
                replies = self.compare(name, source, MODES, old_failure=True,
                                       ref=None if cycle else reversed_source)
                if cycle:
                    code = "E_CYCLE" if calls else "E_TYPE"
                    pos = ("job" if calls else "R") + str(N // 2)
                    for out, err in replies.values():
                        data = json.loads(err)
                        assert not out and data["code"] == code and data["pos"] == pos
                    print(family, "cycle", code, pos, flush=True)
                else:
                    data = json.loads(replies["--inspect",][0])
                    expected = [f"job{i}" for i in reversed(range(N))] if calls else ["f"]
                    assert list(data) == expected
                    c, ir = (replies[flags][0] for flags in MODES[2:])
                    assert c == ir and c.count(b"int32_t fn_job" if calls else b"} S_R") == N
                    print(family, N, len(data), sha256(c).hexdigest(), flush=True)
                    yield calls, c

    def partial(self):
        for suffix in ("", "fn other(){other()}", "struct Wrong{bad:Wrong}"):
            source = "fn first(){missing()}\n" + order_ref.long_chain(N, False) + "\n" + suffix
            flags = (*PARTIAL, "--focus", "job0")
            replies = self.compare("partial", source, (PARTIAL, flags))
            (self.before / "sample.nova").write_text(source)
            for mode, (out, err) in replies.items():
                prev = snapshot_cli.execute(self.before, mode, ENV)
                assert prev[0] == "E_UNKNOWN" and prev[2:] == (b"", err)
                self.count["old-empty"] += 1
                assert json.loads(err)["pos"] == "1:12"
                if suffix:
                    assert not out
                    continue
                data = json.loads(out)
                assert data["status"] == "unknown"
                assert data["sha256"] == sha256(source.encode()).hexdigest()
                assert set(data["unknown"]) == ({"first"} if mode == PARTIAL else set())
                assert len(data["checked"]) == (N if mode == PARTIAL else 1)
                assert not data["checked"]["job0"]["unknown_effects"]
        print("partial", N, "focus", 1, "other errors suppress both outputs", flush=True)


def run(root):
    check = Check(root)
    for name, source in ordinary():
        check.compare(name, source, (*MODES, PARTIAL), ref=source)
    print("common", dict(sorted(check.count.items())), flush=True)
    for calls, c in check.depth():
        expr = "fn_job0()==42" if calls else "sizeof(S_R0)==sizeof(int32_t)"
        # A constant result may leave no UBSan site at -O2. Use a dynamic
        # array access in the client and verify both runtimes in execute().
        client = f"""
int main(void) {{
    volatile size_t index = 1;
    int values[] = {{1, {expr} ? 0 : 1}};
    return values[index];
}}
""".encode()
        for opts in product(("gcc", "clang"), (False,), (False, True)):
            reply = snapshot_run.execute(root, c + client, *opts)
            assert reply == (0, b"", b""), (opts, reply)
            check.count["runs"] += 1
    check.partial()
    print("final", dict(sorted(check.count.items())), check.digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory() as work:
        run(Path(work))
