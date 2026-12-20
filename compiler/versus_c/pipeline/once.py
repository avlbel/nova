"""Reuse the already checked projection sites and preserve the original fallback."""

from copy import copy
from pathlib import Path
import re
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Compiler
from ranges01 import Unknown
from versus_c.call_range.project import Use, mask
from versus_c.call_range.width import bound
from versus_c.pipeline.aliasing import BOTH
from versus_c.pipeline.auto import Auto
from versus_c.pipeline.join import recognize
from versus_c.pipeline.measure import HERE, Kernel, source
from versus_c.pipeline.partition import SplitCompiler
from versus_c.pipeline.proofs import typed
from versus_c.pipeline.reuse import Reuse, projection_arg
from versus_c.pipeline.transfer import suite, tail_cases
from versus_c.residue.kernels import build
from versus_c.calls.measure import read


def replacement(f, row, field, interval, serial):
    expr = row.args[1]
    arg = projection_arg(row)
    target = expr.args[0].args[0]
    fn = f.comp.fns.get(target)
    if not fn or fn[2] != "usize" or arg.args[1] != field or id(arg) not in f.loads:
        return
    proof = bound(fn, interval)
    if not proof:
        return
    _, index, value = f.loads[id(arg)]
    if not index < f.statement_lines[id(row)][1]:
        return
    match = re.fullmatch(
        r"size_t (t[0-9]+) = " + re.escape(f"fn_{target}({value});"), f.lines[index]
    )
    if not match:
        return
    bits = mask(interval)
    use = Use(f.owner_name, target, expr.pos, arg.pos, interval, bits)
    local = f"call_arg_{serial}"
    width = f.comp.width
    operand = f"((size_t)(({value}) & UINT64_C({bits})))"
    line = (
        f"{width} {local} = ({width})({operand});\n"
        f"size_t {match[1]} = {proof.render(local, width)};"
    )
    return index, line, use, proof.result


class Once(Reuse):
    def checked_function(self, k, params, ret, body):
        original = SplitCompiler.checked_function(self, k, params, ret, body)
        try:
            _, first, second, store, total = recognize(original, body, require_calls=False)
        except Unknown:
            return original
        record, fields = store.args[1].args
        field, value = fields[0]
        if not total or self.records[record][field] != "usize":
            return self.join(original, k, params, body)
        interval = original.intervals.get(id(value))
        if mask(interval) is None:
            return original
        count = len(self.inlined)
        edits = [
            replacement(original, row, field, interval, count + i)
            for i, row in enumerate((first, second))
        ]
        if not all(edits):
            return original
        specialized = copy(original)
        specialized.lines = original.lines.copy()
        for index, line, use, result in edits:
            specialized.lines[index] = line
            self.inlined.append((use, result))
        result = self.join(specialized, k, params, body, fallback=original)
        if k not in self.plans:
            del self.inlined[count:]
            return original
        self.uses.extend(row[2] for row in edits)
        self.plans[k]["inferred"] = interval
        return result


def normalized(code):
    # The transformed and fallback loops are separate C scopes. Renumber
    # temporaries consistently within each branch, keeping all other text.
    parts = code.split("} else {")
    for j, part in enumerate(parts):
        names = {}

        def rename(m):
            return names.setdefault(m[0], "t" + str(len(names)))

        parts[j] = re.sub(r"\bt[0-9]+\b", rename, part)
    return "} else {".join(parts)


def equivalent(text):
    old, new = Auto(text), Once(text)
    a, b = old.build(True), new.build(True)
    assert normalized(a) == normalized(b)
    assert old.info == new.info and old.plans == new.plans
    assert old.inlined == new.inlined and old.uses == new.uses
    return b


def check(match, sanitize):
    study = suite()
    root = HERE / "transfer"
    study.replay(root)
    saved = {(r["case"], r["tool"], r["mode"]): r for r in read(root / "builds.csv")}
    for key, program in study.programs():
        name, tool, mode = key
        if mode != "auto":
            continue
        k = Kernel(equivalent(program.text) + BOTH, "once")
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "build"
            record = build(folder, tool, k, sanitize)
            study.cases[name].verify(folder / "app", k)
            equal = all(record[f] == saved[key][f] for f in ("binary", "assembly"))
            if match:
                assert equal, key
            label = "sanitized" if sanitize else ("identical" if equal else "different")
            print(name, tool, "checked", label)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    if "--validate" in sys.argv:
        from versus_c.pipeline.validate import cli

        sys.argv.remove("--validate")
        cli({"base": Compiler, "once": Once}, source, cases=tail_cases)
    elif "--budget" in sys.argv or "--from-base" in sys.argv:
        from versus_c.pipeline.budget import cli

        if "--from-base" in sys.argv:
            sys.argv.remove("--from-base")
            cli("base_price", {"base": (Compiler, source), "once": (Once, source)}, 201220)
        else:
            sys.argv.remove("--budget")
            cli(
                "once_price",
                {"reuse": (Reuse, typed), "auto": (Auto, source), "once": (Once, source)},
                201219,
            )
    else:
        check("--match" in sys.argv, "--sanitize" in sys.argv)
