"""A12. Closed stream program only. Keep the regular typed compiler and diagnostics."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
COMPILER = HERE.parents[1]
sys.path.insert(0, str(COMPILER))
from compiler01 import Compiler, Error, ctype
from diagnostics01 import all_nodes, nodes
import stream01

MODES = ("plain", "bytes")
VIEW = "typedef struct { NFrame frame; size_t len; const unsigned char *data; } NStreamInput;\n"


def decision(comp):
    # The stream contract identifies the input by position. Header names,
    # member names and unrelated functions are not local uses of the parameter.
    for _, _, _, body in comp.fns.values():
        for node in all_nodes(body):
            if node.op == "call" and node.args[0].op == "id" and node.args[0].args[0] == "feed":
                return "called"
    _, params, _, body = comp.fns["feed"]
    name = list(params)[1]

    def parameter(node):
        return node.op == "id" and node.args[0] == name

    allowed = set()
    loads = 0
    # Same preorder as the compiler's liveness queries. A direct callee
    # belongs to the function namespace. All of its arguments still count.
    for node in nodes(body):
        if node.op == "unary" and node.args[0].startswith("&"):
            place = node.args[1]
            if place.op == "field" and parameter(place.args[0]):
                return "use"
        if node.op == "field" and node.args[1] == "len" and parameter(node.args[0]):
            allowed.add(id(node.args[0]))
        if node.op == "let":
            value = node.args[2]
            if value.op == "index" and parameter(value.args[0]):
                allowed.add(id(value.args[0]))
                loads += 1
    # Match the actual node, including when another expression has the same spelling.
    # This is the unshared AST made by the regular source parser.
    if any(parameter(x) and id(x) not in allowed for x in nodes(body)):
        return "use"
    return "bytes" if loads else "unused"


class Closed(Compiler):
    def finish_function(self, k, params, ret, body, f):
        super().finish_function(k, params, ret, body, f)
        if k == "feed":
            self.feed_lines = tuple(f.lines)


def definition(comp, *, view):
    _, params, result, _ = comp.fns["feed"]
    args = [(("NStreamInput *" if view and i == 1 else ctype(t)) + " v_" + name)
            for i, (name, t) in enumerate(params.items())]
    return (ctype(result) + " fn_feed(" + ", ".join(args) + ") {\n"
            + "\n".join(comp.feed_lines) + "\n}\n")


def generate(source, mode):
    if mode not in MODES:
        raise ValueError(mode)
    comp = Closed(source)
    unit = comp.build(library=True)
    stream01.validate(comp.program)
    status = decision(comp) if mode != "plain" else "plain"
    if status != "bytes":
        return status, stream01.executable(unit).encode()
    # Do not silently drop a future lowering. The candidate only knows the
    # unmodified body of this compiler, even if the stream contract holds.
    bodies = "".join(comp.done.values())
    if not unit.endswith(bodies) or definition(comp, view=False) != comp.done["feed"]:
        return "lowering", stream01.executable(unit).encode()
    output = [unit[:-len(bodies)], VIEW]
    for name, body in comp.done.items():
        output.append(definition(comp, view=True) if name == "feed" else body)
    output.extend(["\n", (HERE / "bytes.h").read_text()])
    return status, "".join(output).encode()


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in MODES:
        raise SystemExit("python3 -BS generate.py plain|bytes SOURCE")
    _, mode, file = sys.argv
    try:
        _, code = generate(Path(file).read_text(encoding="utf-8"), mode)
    except (Error, OSError, UnicodeError) as error:
        print(f"{file}: {error}", file=sys.stderr)
        sys.exit(1)
    sys.stdout.buffer.write(code)
