"""Predict the entire reset_count output from counter C and replay both new kits."""

from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path
import re

import driver_check as dc
from native_check import HERE, check


# Match only a complete pair of arms. Tie the loads, arithmetic and stores
# to the same temporaries and the same local in both directions.
INCREMENT = (
    rb"size_t (?P<load>t\d+)=%s;\nsize_t (?P<unit>t\d+)=1ULL;\n"
    rb"""size_t (?P<sum>t\d+)=nv_unsigned\((?P=load),'\+',(?P=unit),(?P<site>"\d+:\d+")\);\n"""
    rb"(?P=v)=(?P=sum);\n"
)
RESET = rb"size_t (?P<zero>t\d+)=0ULL;\n%s=(?P=zero);\n"


def block(first, second):
    return re.compile(
        rb"^if\((?P<t>t\d+)\)\{\n" + first % rb"(?P<v>v\d+)" +
        rb"\}else\{\n" + second % rb"(?P=v)" + rb"\}\n", re.M
    )


FORWARD = block(INCREMENT, RESET)
REVERSE = block(RESET, INCREMENT)
COUNTER = re.compile(rb"""^(v\d+)=nv_unsigned\(\1,'\+',t\d+,"\d+:\d+"\);$""", re.M)


def predict(body):
    body, a = FORWARD.subn(rb"""\g<v>=nv_unsigned(\g<t>?\g<v>:0,'+',\g<t>,\g<site>);\n""", body)
    body, b = REVERSE.subn(rb"""\g<v>=nv_unsigned(\g<t>?0:\g<v>,'+',!\g<t>,\g<site>);\n""", body)
    return body, (a, b)


def compare(previous, current, context):
    status, body, error = previous
    expected, hits = predict(body)
    assert current == (status, expected, error), (context, hits, current[2])
    return hits


def corruptions(previous, current, name):
    status, body, error = current
    if status:
        yield status, body, error[:-1]
        yield 0, body, error
    else:
        yield previous
        yield 0, re.sub(rb'"\d+:\d+"', b'"0:0"', body, count=1), b""
        yield 0, body.replace(b":0,", b":1,").replace(b"?0:", b"?1:"), b""
        step = b"!" if name == "reverse" else b""
        yield 0, body.replace(b",'+'," + step, b",'+'," + (b"" if step else b"!")), b""


def controls(previous, current, name):
    detected = 0
    for bad in corruptions(previous, current, name):
        assert bad != current, name
        try:
            compare(previous, bad, name)
        except AssertionError:
            detected += 1
        else:
            raise AssertionError(("missed corruption", name))
    return detected


def nested(depth):
    return ("fn f(b:bool,seed:usize)->usize{var n=seed\n" + "if b{" * (depth - 1) +
            "if b{n=n+1}else{n=0}" + "}" * (depth - 1) + "\nreturn n}")


def examples():
    # Expected counts are (increment first, reset first, old counter).
    header = "fn f(b:bool,seed:usize)->usize{var n=seed\n"
    inc = "if b{n=n+1}else{n=0}"
    rev = "if !b{n=0}else{n=n+1}"
    for name, body, counts in (
        ("forward", inc, (1, 0, 0)),
        ("reverse", rev, (0, 1, 0)),
        ("parentheses", "if b{n=(n+1)}else{n=(0)}", (1, 0, 0)),
        ("lazy", "if b || 4 / seed > 0{n=0}else{n=n+1}", (0, 1, 0)),
        ("siblings", inc + "\n" + rev, (1, 1, 0)),
        ("nested", "if b{" + rev + "}else{" + inc + "}", (1, 1, 0)),
        ("loop", "while b{" + inc + "\nbreak}", (1, 0, 0)),
        ("counter", "if b{n=n+1}", (0, 0, 1)),
        ("empty-else", "if b{n=n+1}else{}", (0, 0, 1)),
        ("mixed", "if b{if b{n=n+1}}else{" + rev + "}", (0, 1, 1)),
    ):
        yield name, header + body + "\nreturn n}", counts
    for name, body in (
        ("other-store", "var m=seed\nif b{n=n+1}else{m=0}"),
        ("other-source", "var m=seed\nif b{n=0}else{n=m+1}"),
        ("other-target", "var m=seed\nif b{n=0}else{m=n+1}"),
        ("step", "if b{n=n+2}else{n=0}"),
        ("order", "if b{n=0}else{n=1+n}"),
        ("operator", "if b{n=n-1}else{n=0}"),
        ("nonzero", "if b{n=n+1}else{n=1}"),
        ("extra-left", "if b{n=n+1\nn=n+1}else{n=0}"),
        ("extra-right", "if b{n=n+1}else{n=0\nn=0}"),
        ("increments", "if b{n=n+1}else{n=n+1}"),
        ("resets", "if b{n=0}else{n=0}"),
        ("array", "var a=Array<usize>()\nif b{a[0]=a[0]+1}else{a[0]=0}"),
    ):
        yield name, header + body + "\nreturn n}", (0, 0, 0)
    yield "signed", header.replace("usize", "i32") + inc + "\nreturn n}", (0, 0, 0)
    yield "field", ("struct A{n:usize}\nfn f(b:bool)->usize{var a=A{n:0}\n"
                    "if b{a.n=a.n+1}else{a.n=0}\nreturn a.n}"), (0, 0, 0)
    yield "rename", ("fn next(x:usize,enabled:bool)->usize{var total=x\n"
                     "if enabled && x>0{total=0}else{total=total+1}\nreturn total}"), (0, 1, 0)
    yield "depth-64", nested(64), (1, 0, 0)
    for i, body in enumerate(("if b{n=n+true}else{n=0}", "if b{n=n+1}else{n=ghost}",
                              "if b{seed=seed+1}else{seed=0}", inc + "\nunknown()")):
        yield f"invalid-{i}", header + body + "\nreturn n}", None


def run(kit, raw, context):
    result = dc.invoke(kit / "emit", raw, dc.FLAG)
    status, body, error = result
    assert bool(body) == (status == 0), context
    assert check(kit / "check", raw) == (status, error), (context, kit.name)
    return result


def directed(kits):
    counts, digest = Counter(), sha256()
    for name, source, want in examples():
        raw = source.encode()
        previous, current, other = (run(kit, raw, name) for kit in kits)
        assert current == other, name
        hits = compare(previous, current, name)
        if want is None:
            assert current[0] == 2, name
            counts["rejected"] += 1
        else:
            assert current[0] == 0, (name, current[2])
            actual = (*hits, len(COUNTER.findall(current[1])))
            assert actual == want, (name, actual, want)
            counts["changed" if sum(hits) else "same"] += 1
            counts.update(dict(zip(("forward", "reverse", "counter"), actual, strict=True)))
        if name in ("forward", "reverse", "invalid-0"):
            counts["detected"] += controls(previous, current, name)
        if name == "forward":
            # Counter normalizes the literals in C. The source spelling
            # independently requires unchanged C in these two cases.
            for alt in (raw.replace(b"+1", b"+01"), raw.replace(b"=0", b"=00")):
                for kit in kits:
                    assert run(kit, alt, "spelling") == previous, (kit.name, alt)
                counts["spelling"] += 1
        if name in ("forward", "reverse"):
            size = len(current[1])
            inside = current[1].index(b"?") + 1
            for kit in kits[1:]:
                exe = kit / "emit"
                assert dc.invoke(exe, raw, dc.FLAG, str(size)) == current, name
                for cap in (0, inside, size - 1):
                    assert dc.refusal(exe, raw, str(cap))["reason"] == "generation", (name, cap)
        for data in (raw, bytes([current[0]]), previous[1], current[1], current[2]):
            digest.update(sha256(data).digest())
    # At 65 nested if statements, checking succeeds but ordinary emission
    # fails. Rewriting the innermost if must not bypass that depth limit.
    raw = nested(65).encode()
    errors = set()
    for kit in kits:
        assert check(kit / "check", raw) == (0, b"")
        status, _, error = dc.invoke(kit / "emit", raw, dc.FLAG)
        assert status == 2 and dc.decode(raw, error)["reason"] == "generation"
        errors.add(error)
    assert len(errors) == 1
    print("directed", dict(sorted(counts.items())), digest.hexdigest(), flush=True)


def inputs(index):
    """Match the historical bytes hashed by counter-replay.txt, including row 90."""
    if index:
        yield from dc.inputs(10000, index - 1)
        return
    from unittest.mock import patch
    import emit_check
    from node_study import measured_generator

    text = measured_generator()
    assert sha256(text.encode()).hexdigest() == "db70b0a56c8de2f8ce4fedfd26b176e324007ed1f65d166c8db5ff0220a3a98b"
    with patch.object(emit_check, "program", return_value=text):
        yield from dc.inputs(10000, None)


def group(kits, index):
    old, gcc, clang = kits
    before, after, answers = sha256(), sha256(), sha256()
    total = ok = changed = forward = reverse = 0
    unique = {}
    for i, text in enumerate(inputs(index)):
        raw = text.encode()
        key = sha256(raw).digest()
        context = (index, i)
        current = run(gcc, raw, context)
        assert current == run(clang, raw, context), context
        status, body, error = current
        # All failures publish empty C. Authenticate their diagnostics against
        # the historical digest. Rerun counter for *every* accepted input,
        # so a missing rewrite is caught even if both kits leave C unchanged.
        original = b""
        if not status:
            previous = dc.invoke(old / "emit", raw, dc.FLAG)
            original = previous[1]
            a, b = compare(previous, current, context)
            if a + b:
                assert unique.setdefault(key, (a, b)) == (a, b), context
                changed += 1
                forward += a
                reverse += b
            ok += 1
        diagnostic = sha256(error).digest()
        before.update(key + sha256(original).digest() + diagnostic)
        after.update(key + sha256(body).digest() + diagnostic)
        answers.update(key + bytes([status]) + diagnostic)
        total += 1
    return (index, total, ok, changed, forward, reverse, before.hexdigest(), after.hexdigest(),
            answers.hexdigest(), unique)


def replay(kits, jobs):
    log = (HERE / "diagnostic-results/counter-replay.txt").read_text().splitlines()
    expected = [line.split() for line in log if line[:1].isdigit()]
    assert len(expected) == 6
    total = ok = changed = forward = reverse = 0
    unique = {}
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for want, row in zip(expected, pool.map(group, [kits] * 6, range(6)), strict=True):
            i, size, accepted, count, a, b, before, after, answers, partial = row
            assert list(map(str, (i, size, accepted))) == want[:3], row[:-1]
            assert [before, answers] == want[6:], row[:-1]
            print(*row[:-1], flush=True)
            total += size
            ok += accepted
            changed += count
            forward += a
            reverse += b
            for key, hits in partial.items():
                assert unique.setdefault(key, hits) == hits
    assert (total, ok) == (200575, 5649)
    print("verified", total, ok, "changed", changed, forward, reverse,
          "unique", len(unique), sum(a for a, _ in unique.values()), sum(b for _, b in unique.values()))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("kits", type=Path, nargs=3)
    opt.add_argument("--jobs", type=int, default=2, choices=range(1, 7))
    opt.add_argument("--quick", action="store_true", help="run only directed controls")
    args = opt.parse_args()
    paths = [p.resolve() for p in args.kits]
    assert len(set(paths)) == 3
    assert len({(p / "prefix.h").read_bytes() for p in paths}) == 1
    directed(paths)
    if not args.quick:
        replay(paths, args.jobs)
