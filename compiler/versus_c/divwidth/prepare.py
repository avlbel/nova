"""One invariant usize parameter, a separate factor per enclosing while."""
from collections import defaultdict
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if not __package__:
    sys.path.insert(0, str(HERE.parents[1]))
from compiler01 import Compiler, Error
from syntax01 import Node
from versus_c.divcall.lower import Capture, D78, WIDE, identifier

MODES = ("base", "guarded", "lazy")


def sites(f, body):
    """Match only the nearest enclosing while body, never its condition."""
    groups = defaultdict(list)
    loops = {}
    pending = [(body, None)]
    while pending:
        item, loop = pending.pop()
        if isinstance(item, (list, tuple)):
            pending.extend((child, loop) for child in reversed(item))
        elif isinstance(item, Node):
            if item.op in ("while", "loop"):
                if item.op == "while":
                    loops[id(item)] = item
                pending.append((item.args[1], id(item) if item.op == "while" else None))
                continue
            if loop is not None and id(item) in f.mods:
                name = identifier(item.args[2])
                if f.params.get(name) == "usize" and name not in f.writes:
                    groups[loop, name].append(f.mods[id(item)])
            pending.append((item.args, loop))
    for (loop, name), operations in groups.items():
        if len(operations) >= 2:
            yield loops[loop], name, sorted(operations, key=lambda x: x.index)


class Direct(Compiler):
    def __init__(self, source, mode):
        if mode not in MODES[1:]:
            raise ValueError(mode)
        super().__init__(source, compact=True)
        self.mode = mode
        self.groups = []

    def checked_function(self, k, params, ret, body):
        f = Capture(self, k, params, ret)
        if not f.block(body, set()) and ret != "void":
            raise Error(self.fns[k][0], "missing return")
        return self.specialize(f, body)

    def _store_function(self, k, params, ret, body, plan):
        f = Capture(self, k, params, ret, plan)
        f.block(body, set())
        return self.specialize(f, body)

    def specialize(self, f, body):
        if f.next_site is not None:
            raise ValueError("unmaterialized operand")
        for loop, name, operations in sites(f, body):
            start, end = f.statement_lines[id(loop)]
            self.groups.append(dict(function=f.function_name, compact=f.local is not None,
                                    loop=loop.pos, parameter=name,
                                    sites=[op.node.pos for op in operations]))
            index = len(self.groups)
            factor, valid = f"nv_factor_{index}", f"nv_valid_{index}"
            lazy = self.mode == "lazy"
            init = (f"FlowScale {factor} = 0; bool {valid} = false;" if lazy else
                    f"FlowScale {factor} = v_{name} ? flow_prepare(v_{name}) : 0;")
            f.lines[start] = f"{WIDE}\n{init}\n#endif\n" + f.lines[start]
            for op in operations:
                if not start < op.index < end:
                    raise ValueError("operation outside loop")
                a, b = op.args
                first = (f"if (!{valid}) {{ {factor} = flow_prepare({b}); {valid} = true; }}\n"
                         if lazy else "")
                line = op.assign(f"flow_mod({a},{b},{factor})")
                f.lines[op.index] = f"{WIDE}\n{first}{line}\n#else\n{f.lines[op.index]}\n#endif"
        return f

    def declarations(self, peak=None):
        code = super().declarations(peak)
        if self.groups:
            code += D78.replace("#define FLOW_WIDE 1\n", "")
        return code


def emit(source, mode):
    if mode == "base":
        return Compiler(source, compact=True).build(True), []
    c = Direct(source, mode)
    return c.build(True), c.groups


def main():
    import argparse
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--mode", choices=MODES, required=True)
    parser.add_argument("--report", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    try:
        code, groups = emit(args.source.read_text(encoding="utf-8"), args.mode)
    except Error as exc:
        print(exc, file=sys.stderr)
        return 2
    if args.report:
        print(json.dumps(groups, sort_keys=True))
    else:
        print(code, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
