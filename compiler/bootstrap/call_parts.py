"""Select closed groups of value functions for the experimental B4 installation."""

import subprocess as sp

from bind_ref import Reference
from compiler01 import Compiler
import emit_check


def call_module(
    source,
    exe,
    *,
    require_all=False,
    readers=False,
    stores=False,
    procedures=False,
    input_limit=65536,
):
    # Python still validates the full module. Try callees before callers but
    # preserve declaration order in each request to the standalone emitter.
    compiler = Compiler(source)
    compiler.check_module(library=True)
    ref = Reference(source)
    lines = source.splitlines(keepends=True)
    headers = []
    end = 0
    for head in ref.tree.heads:
        a, b = [int(ref.items[i - 1][1].split(":")[0]) for i in (head[0], head[-1])]
        if a <= end:
            raise ValueError("bootstrap declarations must have separate lines")
        end = b
        kind = ref.items[head[0] - 1][0]
        if kind not in ("fn", "struct"):
            raise ValueError("unsupported bootstrap declaration")
        name = ref.items[head[0]][0] if kind == "fn" else None
        headers.append((a - 1, b, name))

    def extract(accepted):
        # Keep the original trap coordinates, including gaps between functions.
        parts = ["\n"] * len(lines)
        selected = {}
        for start, stop, name in headers:
            if name is None or name in accepted:
                parts[start:stop] = lines[start:stop]
                if name is not None:
                    selected[name] = "".join(lines[start:stop])
        return "".join(parts), selected

    accepted = set()
    for name in compiler.done:
        _, params, result, _ = compiler.fns[name]
        if (result == "void" and not procedures) or any(
            "&" in t
            and not (readers and t.startswith("&Array<"))
            and not (stores and t.startswith("&mut Array<"))
            for t in (result, *params.values())
        ):
            continue
        sample, _ = extract(accepted | {name})
        if len(sample.encode()) > input_limit:
            raise ValueError("split bootstrap library before adding functions")
        run = sp.run([exe], input=sample.encode(), capture_output=True, timeout=30)
        if run.returncode == 2 and not run.stderr and not run.stdout:
            if (
                require_all
                and result != "void"
                and not any("&" in t for t in params.values())
            ):
                raise ValueError("unsupported value function: " + name)
            continue
        if run.returncode or run.stderr or not run.stdout:
            raise ValueError(("emitter error", name, run.returncode, run.stderr[:300]))
        accepted.add(name)

    sample, selected = extract(accepted)
    if not selected or accepted != selected.keys():
        raise ValueError("invalid bootstrap selection")
    return selected, emit_check.compile_source(exe, sample)
