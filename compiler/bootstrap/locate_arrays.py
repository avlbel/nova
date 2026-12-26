"""Static perturbation only. A caller-owned array changes the signature and lifetime."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from pathlib import Path
import subprocess as sp

import driver_check as dc
from native_check import BASE, CC, HERE, check, decision
import snapshot_ref
from subset import Node, nodes
from verify import Parser


def normal(item, omit):
    if isinstance(item, Node):
        return item.op, normal(item.args, omit)
    if isinstance(item, (list, tuple)):
        return tuple(normal(x, omit) for x in item if id(x) not in omit)
    return item


def changes(name, text, fn, pos):
    parsed = Parser(text).parse()
    site, args, _, body = parsed.functions[fn]
    arrays = [n for n in nodes(body) if n.op == "var" and n.args[2].op == "init"
              and n.args[2].args[0].startswith("Array<")]
    if not arrays or arrays[0].pos != pos:
        return
    assert not any(n.op == "call" and n.args[0].op == "id" and n.args[0].args[0] == fn
                   for _, _, _, block in parsed.functions.values() for n in nodes(block)), name
    for how, chosen in (("first", arrays[:1]), ("all", arrays)):
        lines = text.splitlines(keepends=True)
        extra = {}
        for node in chosen:
            var, ty, init = node.args
            typ, = init.args
            assert ty is None and var not in args and var not in extra
            extra[var] = "&mut " + typ
            i = int(node.pos.split(":")[0]) - 1
            assert "".join(lines[i].split()) == "var" + var + "=" + typ + "()", name
            lines[i] = "\n"
        i = int(site.split(":")[0]) - 1
        assert lines[i].count(")") == 1
        params = ", ".join(key + ": " + value for key, value in extra.items())
        lines[i] = lines[i].replace(")", (", " if args else "") + params + ")", 1)
        changed = "".join(lines)
        result = Parser(changed).parse()
        assert result.records == parsed.records and result.entities == parsed.entities
        assert list(result.functions) == list(parsed.functions)
        for label, (oldsite, params, ret, oldbody) in parsed.functions.items():
            additions = extra if label == fn else {}
            newsite, current, typ, newbody = result.functions[label]
            assert oldsite == newsite and ret == typ
            assert list(current.items()) == list((params | additions).items())
            assert normal(oldbody, {id(x) for x in chosen}) == normal(newbody, set()), name
        yield how, changed, len(chosen)


def assess(src, kits, locator):
    raw = src.encode()
    py = decision(src)
    replies = [dc.invoke(k / "emit", raw, dc.FLAG) for k in kits]
    (rc, body, err), other = replies
    assert replies[0] == other
    for kit in kits:
        assert check(kit / "check", raw) == (rc, err)
    status, note = check(locator, raw)
    assert rc == status
    if rc == 0:
        assert py == "ok" and body and not note
        unit = (kits[0] / "prefix.h").read_bytes() + body
        for cc in CC:
            sp.run([cc, "-std=c11", "-pedantic-errors", "-fsyntax-only", "-x", "c", "-"],
                   input=unit, timeout=30, check=True)
        return py, "ok", "-", sha256(unit).hexdigest()
    d = dc.decode(raw, note)
    return py, d["code"] + "/" + d["reason"], d["pos"], sha256(err).hexdigest()


def audit(kits, locator):
    originals = dict(snapshot_ref.files(BASE, 134))
    records = (HERE / "diagnostic-results/locations.txt").read_text().splitlines()
    totals, outcomes, inputs = Counter(), Counter(), set()
    for line in records:
        if not line.startswith("change valid "):
            continue
        _, _, name, fn, _, pos, reason, _ = line.split()
        source = originals[name]
        for how, changed, count in changes(name, source, fn, pos):
            if how == "first":
                py, code, location, _ = assess(source, kits, locator)
                assert (py, code, location) == ("ok", "B4_PROFILE/" + reason, pos)
            inputs.add(changed)
            py, code, at, digest = assess(changed, kits, locator)
            totals[how] += 1
            outcomes[how, py, code] += 1
            print(how, name, fn, count, py, code, at, sha256(changed.encode()).hexdigest(), digest)
    assert totals == {"first": 19, "all": 19}
    for key in sorted(outcomes):
        print("count", *key, outcomes[key])
    print("different", len(inputs), "threshold", outcomes["all", "ok", "ok"] >= 10)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("locator", type=Path)
    opt.add_argument("kits", type=Path, nargs=2)
    args = opt.parse_args()
    audit([p.resolve() for p in args.kits], args.locator.resolve())
