"""Opt-in differential replay of first arithmetic failures. Only for trusted source."""

import argparse
from array import array
import json
import os
from pathlib import Path
import re
import signal
import subprocess as sp
import sys
import tempfile
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Compiler, Error, Node, ctype
from impact.why.explain import TraceCompiler, report
from versus_c.slices.price import bundles
from versus_c.calls.measure import read, write
from trials.fields.case import digest

TOP = (1 << 64) - 1
HERE = Path(__file__).resolve().parent
PURE = {
    "assign",
    "binary",
    "id",
    "return",
    "literal",
    "var",
    "let",
    "field",
    "if",
    "call",
    "record",
}


class Unsupported(ValueError):
    pass


def nodes(x):
    if isinstance(x, Node):
        yield x
        yield from nodes(x.args)
    elif isinstance(x, (tuple, list)):
        for y in x:
            yield from nodes(y)


def fields(c, t):
    if t == "usize":
        return [""]
    schema = c.records.get(t)
    if not schema or set(schema.values()) != {"usize"}:
        raise Unsupported("expected usize or a flat record of usize")
    return list(schema)


def supported(c, name, seen=None):
    if name not in c.fns:
        raise Unsupported("unknown function or external effect")
    if seen is None:
        seen = set()
    if name in seen:
        return
    seen.add(name)
    _, args, ret, body = c.fns[name]
    if ret != "bool":
        fields(c, ret)
    if sum(len(fields(c, t)) for t in args.values()) > 32:
        raise Unsupported("more than 32 words")
    for node in nodes(body):
        if node.op not in PURE:
            raise Unsupported("outside replay subset")
        if node.op == "call":
            target = node.args[0]
            if target.op != "id":
                raise Unsupported("indirect call")
            supported(c, target.args[0], seen)


def driver(c, entries):
    """One translation unit and a flat little-endian vector per invocation."""
    head = """_Static_assert(sizeof(size_t)==8,"64-bit replay");
int main(void){
    size_t i;
    if(fread(&i,8,1,stdin)!=1) return 2;
    switch(i){
"""
    layouts = {}
    for i, name in enumerate(entries):
        supported(c, name)
        _, args, ret, _ = c.fns[name]
        inputs = []
        parts = []
        for k, t in args.items():
            items = []
            for field in fields(c, t):
                offset = len(inputs) + 1
                inputs.append(k + ("." + field if field else ""))
                items.append((f".f_{field}=" if field else "") + f"v[{offset}]")
            parts.append(
                items[0] if t == "usize" else "(" + ctype(t) + "){" + ",".join(items) + "}"
            )
        layouts[name] = inputs
        result = (
            ["(size_t)result"]
            if ret in ("usize", "bool")
            else ["result.f_" + k for k in fields(c, ret)]
        )
        n = len(inputs)
        head += f"""case {i}: {{
    size_t v[{n + 1}];
    if(fread(v+1,8,{n},stdin)!={n} || fgetc(stdin)!=EOF) return 2;
    {ctype(ret)} result=fn_{name}({",".join(parts)});
    size_t out[]={{{",".join(result)}}};
    return fwrite(out,sizeof out,1,stdout)!=1;
}}
"""
    return head + "default: return 3;} }\n", layouts


def tag(c, code):
    tags = {}
    for name, f in c.trace.items():
        local = 0
        lines = list(f.lines)
        for event in f.events:
            if event.reason not in ("overflow", "zero divisor") and not event.reason.startswith(
                "range "
            ):
                continue
            local += 1
            key = len(tags) + 1
            tags[key] = dict(owner=name, id=local, at=event.at, reason=event.reason)
            quoted = '"' + event.reason + '"'
            if lines[event.index] != event.line or event.line.count(quoted) != 1:
                raise Unsupported("cannot identify check")
            lines[event.index] = event.line.replace(quoted, '"' + event.reason + f' @{key}"')
        if local:
            before = c.done[name]
            body = "\n".join(f.lines)
            if code.count(before) != 1 or before.count(body) != 1:
                raise Unsupported("cannot identify body")
            code = code.replace(before, before.replace(body, "\n".join(lines)))
    return code, tags


def reconcile(plain, tagged, tags):
    if (plain.returncode, plain.stdout) != (tagged.returncode, tagged.stdout):
        raise ValueError("exit or output mismatch")
    if plain.returncode == 0:
        if plain.stderr or tagged.stderr or not plain.stdout:
            raise ValueError("incomplete success")
        return None
    match = re.fullmatch(rb"([0-9]+:[0-9]+): Nova trap: (.+) @([0-9]+)\n", tagged.stderr)
    if plain.returncode != -signal.SIGABRT or plain.stdout or not match:
        raise ValueError("unexpected failure")
    key = int(match[3])
    item = tags.get(key)
    if not item or (item["at"], item["reason"]) != (match[1].decode(), match[2].decode()):
        raise ValueError("unknown marker")
    if plain.stderr != match[1] + b": Nova trap: " + match[2] + b"\n":
        raise ValueError("diagnostic mismatch")
    return item


def vectors(n):
    for value in (0, 1, 7, 2**32 - 1, TOP):
        yield (value,) * n
    for i in range(n):
        yield tuple(TOP if i == j else 0 for j in range(n))


def run_all(c, code, entries, provided=None):
    suffix, layouts = driver(c, entries)
    tagged, tags = tag(c, code)
    if sys.byteorder != "little" or array("Q").itemsize != 8:
        raise Unsupported("expected little-endian host")
    flags = (
        ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
        if os.getenv("LANE_SANITIZE")
        else []
    )
    results = {}
    with tempfile.TemporaryDirectory() as d:
        for i, src in enumerate((code, tagged)):
            sp.run(
                ["cc", "-O2", "-std=c11", *flags, "-x", "c", "-", "-o", str(i)],
                input=(src + suffix).encode(),
                capture_output=True,
                check=True,
                timeout=60,
                cwd=d,
            )
        for index, name in enumerate(entries):
            args = layouts[name]
            values = provided if provided is not None else list(dict.fromkeys(vectors(len(args))))
            events = []
            for xs in values:
                if len(xs) != len(args) or any(type(x) is not int or not 0 <= x <= TOP for x in xs):
                    raise ValueError("expected one unsigned word per argument field")
                data = array("Q", [index, *xs]).tobytes()
                a, b = (
                    sp.run(
                        ["./" + str(i)],
                        input=data,
                        cwd=d,
                        capture_output=True,
                        timeout=5,
                        env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"),
                    )
                    for i in range(2)
                )
                event = reconcile(a, b, tags)
                if event:
                    events.append(dict(**event, inputs=dict(zip(args, xs, strict=True))))
            results[name] = (len(values), events)
    return results


def probe(text, name, *, run=False, values=None):
    if run is not True:
        raise Unsupported("pass --run only on trusted input")
    c = TraceCompiler(text)
    code = c.build(True)
    assert code == Compiler(text).build(True)
    return run_all(c, code, [name], values)[name][1]


def audit(name, text):
    start = perf_counter_ns()
    c = TraceCompiler(text)
    original = Compiler(text)
    code = c.build(True)
    assert code == original.build(True) and c.info == original.info
    entries = []
    previous = set()
    checks = 0
    for k in c.trace:
        rows = report(c, k)["checks"]
        checks += len(rows)
        previous.update((k, r["id"]) for r in rows if r["evidence"] == "witness")
        try:
            supported(c, k)
        except Unsupported:
            continue
        if rows:
            entries.append(k)
    output = run_all(c, code, entries) if entries else {}
    first = {}
    for k, (_, events) in output.items():
        for event in events:
            key = event["owner"], event["id"]
            first.setdefault(key, dict(entry=k, **event))
    return dict(
        file=name,
        source=digest(text),
        checks=checks,
        functions=len(c.trace),
        eligible=len(entries),
        calls=sum(n for n, _ in output.values()),
        failed=sum(len(e) for _, e in output.values()),
        reached=len(first),
        prior=len(previous),
        extra=len(first.keys() - previous),
        ns=perf_counter_ns() - start,
    ), list(first.values())


def sweep(root, save):
    rows = []
    examples = {}
    for name, text in bundles()["corpus"].items():
        try:
            Compiler(text).build(True)
        except Error:
            continue
        row, events = audit(name, text)
        rows.append(row)
        if events:
            examples[name] = events
    if save:
        root.mkdir()
        write(root / "replay.csv", rows)
        (root / "first.json").write_text(json.dumps(examples, indent=2) + "\n")
    for saved, row in zip(read(root / "replay.csv"), rows, strict=True):
        assert all(saved[k] == str(v) for k, v in row.items() if k != "ns")
    assert json.loads((root / "first.json").read_text()) == examples


def summary(root):
    rows = read(root / "replay.csv")
    events = json.loads((root / "first.json").read_text())
    for r in rows:
        assert int(r["reached"]) == len(events.get(r["file"], []))
    print("files", len(rows), "with replay", sum(int(r["eligible"]) > 0 for r in rows))
    print({k: sum(int(r[k]) for r in rows) for k in rows[0] if k not in ("file", "source")})
    print("nested", sum(e["owner"] != e["entry"] for v in events.values() for e in v))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path, nargs="?")
    p.add_argument("function", nargs="?")
    p.add_argument("--run", action="store_true")
    p.add_argument("--new", type=Path)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    if args.source:
        if not (args.run and args.function):
            p.error("provide a function and --run for trusted source")
        print(json.dumps(probe(args.source.read_text(), args.function, run=True), indent=2))
    else:
        folder = args.new or HERE / "observed"
        if args.new or args.verify:
            sweep(folder, bool(args.new))
        summary(folder)
