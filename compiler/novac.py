"""Compile a .nova source file or a Nova JSON graph to a native executable."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from graphlib import CycleError, TopologicalSorter
from nova_text import error_location, parse_graph


class GraphError(ValueError):
    pass


TYPES = {"Key": "int", "Text": "const char *", "Bool": "int", "Unit": "void"}
# Formal inputs, data result, named outgoing control ports.
OPS = {
    "keyboard.read": ({}, "Key", ("next",)),
    "key.name": ({"key": "Key"}, "Text", ()),
    "eq": ({"left": "Key", "right": "Key"}, "Bool", ()),
    "console.print_line": ({"text": "Text"}, None, ("next",)),
    "audit.print_line": ({"text": "Text"}, None, ("next",)),
    "if": ({"condition": "Bool"}, None, ("then", "else")),
    "jump": ({}, None, ("next",)),
}
NAME = re.compile(r"[A-Za-z_][A-Za-z_0-9]*\Z")
CONTROLLED = {"keyboard.read", "console.print_line", "audit.print_line", "if", "return", "jump"}


def require(condition, message):
    if not condition:
        raise GraphError(message)


def only_keys(obj, required, optional, where):
    require(isinstance(obj, dict), f"{where}: expected an object")
    missing = set(required) - obj.keys()
    extra = obj.keys() - set(required) - set(optional)
    require(not missing and not extra,
            f"{where}: missing fields {sorted(missing)}, unexpected fields {sorted(extra)}")


def node_id(name):
    return isinstance(name, str) and name.startswith("@") and NAME.fullmatch(name[1:])


def ordered(dependencies, where):
    try:
        return list(TopologicalSorter(dependencies).static_order())
    except CycleError as error:
        raise GraphError(f"{where}: cycle {' -> '.join(error.args[1])}") from None


def literal_key(s):
    return isinstance(s, str) and (s == "Escape" or len(s) == 1 and " " <= s <= "~")


def c_text(value):
    # Octal escapes have a fixed upper bound of three digits in C.
    return '"' + "".join(f"\\{b:03o}" for b in value.encode("utf-8")) + '"'


class Function:
    def __init__(self, name, obj):
        require(node_id(name), f"bad function name: {name}")
        only_keys(obj, ["entry", "nodes", "returns"], ["params"], name)
        self.name = name
        self.params = obj.get("params", {})
        self.result = obj["returns"]
        self.entry = obj["entry"]
        self.nodes = obj["nodes"]
        require(isinstance(self.params, dict) and all(
            NAME.fullmatch(k) and isinstance(t, str) and t in TYPES and t != "Unit"
            for k, t in self.params.items()), f"{name}: invalid parameters")
        require(isinstance(self.result, str) and self.result in TYPES, f"{name}: invalid result")
        require(isinstance(self.nodes, dict) and all(map(node_id, self.nodes)), f"{name}: invalid nodes")
        require(node_id(self.entry) and self.entry in self.nodes, f"{name}: invalid entry")
        self.forms = {}
        self.targets = {}
        self.sources = {}
        self.callees = set()

    def signature(self):
        args = ", ".join(f"{TYPES[t]} p_{k}" for k, t in self.params.items()) or "void"
        return f"static {TYPES[self.result]} fn_{self.name[1:]}({args})"

    def resolve(self, functions):
        for nid, node in self.nodes.items():
            site = f"{self.name}/{nid}"
            only_keys(node, ["op"], ["inputs", "control", "callee", "type"], site)
            op = node["op"]
            require(isinstance(op, str), f"{site}: invalid op")
            if op == "call":
                callee = node.get("callee")
                require(node_id(callee) and callee in functions and callee != "@main",
                        f"{site}: invalid callee {callee}")
                target = functions[callee]
                form = (target.params, target.result, ())
                self.callees.add(callee)
            elif op == "value":
                t = node.get("type")
                require(isinstance(t, str) and t in TYPES and t != "Unit", f"{site}: invalid value type")
                form = ({"value": t}, t, ())
            elif op == "return":
                inputs = {} if self.result == "Unit" else {"value": self.result}
                form = (inputs, None, ())
            else:
                require(op in OPS, f"{site}: unknown operation {op}")
                form = OPS[op]
            require(op == "call" or "callee" not in node, f"{site}: unexpected callee")
            require(op == "value" or "type" not in node, f"{site}: unexpected type")
            self.forms[nid] = form
            only_keys(node.get("inputs", {}), form[0], [], f"{site} inputs")
            if op in CONTROLLED:
                ctrl = node.get("control", {"out": {}})
                only_keys(ctrl, ["out"], [], f"{site} control")
                edges = ctrl["out"]
                only_keys(edges, form[2], [], f"{site} control.out")
                for port, dest in edges.items():
                    require(node_id(dest) and dest in self.nodes, f"{site}.{port}: unknown target {dest}")
                self.targets[nid] = edges
            else:
                require(node.get("control") is None, f"{site}: pure node with control")
        if self.name != "@main":
            require(self.result != "Unit" and set(self.targets) == {self.entry}
                    and self.nodes[self.entry]["op"] == "return",
                    f"{self.name}: this bootstrap supports pure, value-returning helpers only")

    def bind(self, source, site):
        require(isinstance(source, dict) and len(source) == 1, f"{site}: expected one source")
        kind, value = next(iter(source.items()))
        require(isinstance(value, str), f"{site}: invalid {kind} source")
        if kind == "from":
            nid, sep, port = value.partition(".")
            require(nid in self.nodes and sep and port == "value" and self.forms[nid][1],
                    f"{site}: unknown data output {value}")
            return self.forms[nid][1], (kind, nid)
        if kind == "param" and value in self.params:
            return self.params[value], (kind, value)
        if kind == "text" and "\x00" not in value:
            try:
                value.encode("utf-8")
                return "Text", (kind, value)
            except UnicodeEncodeError:
                raise GraphError(f"{site}: text must be valid UTF-8") from None
        if kind == "key" and literal_key(value):
            return "Key", (kind, str(27 if value == "Escape" else ord(value)))
        raise GraphError(f"{site}: invalid {kind} source")

    def validate(self):
        require(self.entry in self.targets, f"{self.name}: entry must accept control")
        parents = {n: set() for n in self.targets}
        for nid, edges in self.targets.items():
            for dest in edges.values():
                require(dest in parents, f"{self.name}/{nid}: {dest} cannot receive control")
                parents[dest].add(nid)
        reachable = set()
        todo = [self.entry]
        while todo:
            n = todo.pop()
            if n not in reachable:
                reachable.add(n)
                todo.extend(self.targets[n].values())
        require(reachable == set(parents), f"{self.name}: unreachable control nodes {sorted(set(parents)-reachable)}")

        deps = {}
        for nid, (inputs, _, _) in self.forms.items():
            deps[nid] = set()
            bound = {}
            for port, expected in inputs.items():
                site = f"{self.name}/{nid}.{port}"
                actual, src = self.bind(self.nodes[nid]["inputs"][port], site)
                require(actual == expected, f"{site}: expected {expected}, got {actual}")
                bound[port] = src
                if src[0] == "from":
                    deps[nid].add(src[1])
            self.sources[nid] = bound
        self.order = ordered(deps, self.name)
        # A read must have executed on every path to any consumer of its value.
        dom = {n: {n} if n == self.entry else set(reachable) for n in reachable}
        changed = True
        while changed:
            changed = False
            for n in reachable - {self.entry}:
                common = {n} | set.intersection(*(dom[p] for p in parents[n]))
                if common != dom[n]:
                    dom[n] = common
                    changed = True
        self.needs = {}
        for n in self.order:
            self.needs[n] = set(deps[n])
            for source in deps[n]:
                self.needs[n].update(self.needs[source])
            if n in self.targets:
                for source in self.needs[n] & self.targets.keys():
                    require(source in dom[n], f"{self.name}/{n}: {source} may not have executed")

    def arguments(self, nid):
        result = {}
        for port, (kind, value) in self.sources[nid].items():
            if kind == "from":
                value = "v_" + value[1:]
            elif kind == "param":
                value = "p_" + value
            elif kind == "text":
                value = c_text(value)
            result[port] = value
        return result

    def emit(self):
        lines = [self.signature() + " {"]
        for n, (_, t, _) in self.forms.items():
            if t and (n in self.targets or any(n in self.needs[b] for b in self.targets)):
                lines.append(f"    {TYPES[t]} v_{n[1:]};")
        lines.append(f"    goto L_{self.entry[1:]};")
        for n, edges in self.targets.items():
            lines.append(f"L_{n[1:]}:")
            # Calculate the pure dependencies once for this activation.
            for pure in self.order:
                if pure not in self.needs[n] or pure in self.targets:
                    continue
                node = self.nodes[pure]
                args = self.arguments(pure)
                if node["op"] == "eq":
                    expr = f'({args["left"]} == {args["right"]})'
                elif node["op"] == "key.name":
                    expr = f'nova_rt_key_name({args["key"]})'
                elif node["op"] == "value":
                    expr = args["value"]
                else:
                    expr = f'fn_{node["callee"][1:]}({", ".join(args.values())})'
                lines.append(f"    v_{pure[1:]} = {expr};")
            op = self.nodes[n]["op"]
            a = self.arguments(n)
            if op == "if":
                lines.append(f'    if ({a["condition"]}) goto L_{edges["then"][1:]};')
                lines.append(f'    goto L_{edges["else"][1:]};')
            elif op == "return":
                value = " " + a["value"] if a else ""
                lines.append(f"    return{value};")
            else:
                if op == "keyboard.read":
                    lines.append(f"    v_{n[1:]} = nova_rt_read_key();")
                elif op in ("console.print_line", "audit.print_line"):
                    output = "nova_rt_print_line" if op == "console.print_line" else "nova_rt_audit_line"
                    lines.append(f'    {output}({a["text"]});')
                lines.append(f'    goto L_{edges["next"][1:]};')
        return "\n".join(lines + ["}"])


def checked_functions(graph):
    only_keys(graph, ["functions"], [], "program")
    fs = graph["functions"]
    require(isinstance(fs, dict) and "@main" in fs, "program: expected @main")
    functions = {n: Function(n, data) for n, data in fs.items()}
    main = functions["@main"]
    require(not main.params and main.result == "Unit", "@main: expected () -> Unit")
    for f in functions.values():
        f.resolve(functions)
        f.validate()
    order = ordered({n: f.callees for n, f in functions.items()}, "call graph")
    return [functions[n] for n in order]


def emit_c(functions):
    runtime = Path(__file__).with_name("runtime.c").read_text(encoding="utf-8")
    entry = "int main(void) { nova_rt_init_io(); fn_main(); return 0; }"
    return "\n\n".join([runtime, *(f.emit() for f in functions), entry]) + "\n"


def compile_graph(graph):
    return emit_c(checked_functions(graph))


def unique_fields(pairs):
    obj = {}
    for k, v in pairs:
        require(k not in obj, f"duplicate JSON field: {k}")
        obj[k] = v
    return obj


def read_checked_graph(path, *, source=None, input_sites=None, control_sites=None, generated_nodes=None):
    data = source if source is not None else path.read_text(encoding="utf-8")
    locations = {}
    if path.suffix.lower() == ".nova":
        graph, locations = parse_graph(data, OPS, input_sites, control_sites, generated_nodes)
    else:
        graph = json.loads(data, object_pairs_hook=unique_fields)
    try:
        return graph, checked_functions(graph)
    except GraphError as error:
        at = error_location(str(error), locations)
        if at:
            at.fail(str(error))
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("-o", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--emit-c", action="store_true")
    mode.add_argument("--emit-llvm", action="store_true", help="write textual LLVM IR")
    mode.add_argument("--emit-graph", action="store_true", help="write the checked graph as JSON")
    parser.add_argument("--backend", choices=("c", "llvm"), help="native code generator (default: c)")
    parser.add_argument("--cc", default=os.environ.get("CC", "cc"))
    args = parser.parse_args()
    if (args.emit_c and args.backend == "llvm") or (args.emit_llvm and args.backend == "c"):
        parser.error("the requested output format conflicts with --backend")
    try:
        require(args.input.resolve() != args.o.resolve(), "output would overwrite input")
        graph, functions = read_checked_graph(args.input)
        with tempfile.TemporaryDirectory(dir=args.o.parent) as tmp:
            output = Path(tmp) / "output"
            if args.emit_graph:
                output.write_text(json.dumps(graph, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            elif args.emit_c:
                output.write_text(emit_c(functions), encoding="utf-8")
            elif args.emit_llvm or args.backend == "llvm":
                from nova_llvm import emit_llvm
                ir = emit_llvm(functions)
                if args.emit_llvm:
                    output.write_text(ir, encoding="utf-8")
                else:
                    from llvm_native import write_object
                    obj = Path(tmp) / "program.o"
                    write_object(ir, obj)
                    runtime = Path(__file__).with_name("runtime.c")
                    subprocess.run([args.cc, "-std=c11", "-O2", str(runtime), str(obj),
                                    "-o", str(output)], check=True)
            else:
                cfile = Path(tmp) / "source.c"
                cfile.write_text(emit_c(functions), encoding="utf-8")
                subprocess.run([args.cc, "-std=c11", "-O2", str(cfile), "-o", str(output)], check=True)
            output.replace(args.o)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(f"novac: {args.input}:{exc}" if args.input.suffix.lower() == ".nova"
              else f"novac: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
