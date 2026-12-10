"""Find, inspect, or edit a node in a checked Nova graph."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile

from nova_text import parse_graph
from novac import GraphError, NAME, OPS, checked_functions, read_checked_graph, require, unique_fields
from nova_insert import PrintInsertion, added_print


class SelectionError(GraphError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def card(function, node_id):
    node = function.nodes[node_id]
    inputs, result_type, _ = function.forms[node_id]
    op = node["op"]
    outputs = {}
    if result_type:
        users = sorted(
            f"{consumer}.{port}"
            for consumer, bindings in function.sources.items()
            for port, binding in bindings.items() if binding == ("from", node_id)
        )
        outputs["value"] = {"type": result_type, "used_by": users}

    control = None
    if node_id in function.targets:
        incoming = sorted(
            f"{source}.{port}"
            for source, edges in function.targets.items()
            for port, target in edges.items() if target == node_id
        )
        if node_id == function.entry:
            incoming.insert(0, "$entry.next")
        control = {"in": incoming, "out": function.targets[node_id]}

    info = {"scope": function.name, "id": node_id, "op": op}
    if op == "call":
        info["callee"] = node["callee"]
    info.update(
        inputs={p: {"type": t, **node["inputs"][p]} for p, t in inputs.items()},
        outputs=outputs,
        effects=[op] if op in {"keyboard.read", "console.print_line", "audit.print_line"} else [],
        control=control,
    )
    return info


def edit_source(source, operand, after, expected_graph, site):
    require(operand.op in {"key", "text", "ref", "param"},
            f"{site}: replacing this inline operation would also remove its graph node; "
            "edit one of that node's inputs instead")
    tokens = (*operand.key_prefix, operand.at)
    kind, value = next(iter(after.items()))
    if kind == "key":
        member = value if NAME.fullmatch(value) else json.dumps(value)
        if operand.op == "key":
            if operand.at.kind == "string":
                member = json.dumps(value)
            tokens = (operand.at,)
            spelling = member
        else:
            spelling = "Key." + member
    elif kind == "text":
        spelling = json.dumps(value, ensure_ascii=False)
    elif kind == "from":
        spelling = value.removesuffix(".value")
    else:
        spelling = value  # A parameter.

    # Leave trivia between tokens in place, including comments inside Key . A.
    tail = source[tokens[-1].start + len(tokens[-1].text):]
    gaps = "".join(source[left.start + len(left.text):right.start]
                   for left, right in zip(tokens, tokens[1:]))
    head = source[:tokens[0].start]
    # Parentheses can be needed at a lexical boundary, e.g. return"old" -> return(p).
    for replacement in (spelling, "(" + spelling + ")"):
        candidate = head + replacement + gaps + tail
        try:
            rebuilt, _ = parse_graph(candidate, OPS)
        except ValueError as error:
            reason = str(error)
            continue
        if rebuilt == expected_graph:
            return candidate
        reason = "reparsed graph also changes another node or connection"
    raise GraphError(f"{site}: edit cannot be expressed at this source location: {reason}")


def write_result(path, data, original=None):
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / "result"
        staged.write_bytes(data)
        if original is None:
            staged.replace(path)
            return

        # Serialize cooperating in-place writers and reject stale source snapshots.
        lock = path.with_name("." + path.name + ".novagraph.lock")
        try:
            lock.mkdir()
        except FileExistsError:
            raise GraphError(f"{path}: in-place edit locked by {lock.name}") from None
        try:
            if path.read_bytes() != original:
                raise SelectionError("stale_selection", f"{path}: source changed during edit; select again")
            if original != data:
                shutil.copymode(path, staged)
                staged.replace(path)
        finally:
            lock.rmdir()


def set_input(args, graph):
    site = f"{args.scope}/{args.node}.{args.port}"
    functions = graph["functions"]
    require(args.scope in functions, f"unknown function {args.scope}")
    nodes = functions[args.scope]["nodes"]
    require(args.node in nodes, f"{args.scope}/{args.node}: unknown node")
    node = nodes[args.node]
    require(args.port in node.get("inputs", {}), f"{site}: unknown input")
    before = node["inputs"][args.port]
    if args.expect is not None:
        expected = json.loads(args.expect, object_pairs_hook=unique_fields)
        require(before == expected, f"{site}: input has changed; current source is {json.dumps(before)}")
    after = json.loads(args.to, object_pairs_hook=unique_fields)
    node["inputs"][args.port] = after
    checked_functions(graph)
    return (args.scope, args.node, args.port), before, after


def apply_single_delta(graph, revised):
    if graph == revised:
        return None, None, None
    message = "apply requires exactly one changed input and no other graph changes"
    for scope, function in graph["functions"].items():
        targets = revised["functions"].get(scope, {}).get("nodes", {})
        for nid, node in function["nodes"].items():
            bindings = targets.get(nid, {}).get("inputs", {})
            inputs = node.get("inputs", {})
            for port, before in inputs.items():
                if port in bindings and before != bindings[port]:
                    after = bindings[port]
                    inputs[port] = after
                    require(graph == revised, message)
                    return (scope, nid, port), before, after
    raise GraphError(message)


def edit_binding(args, graph, revised, source, input_sites):
    if revised is None:
        address, before, after = set_input(args, graph)
    else:
        address, before, after = apply_single_delta(graph, revised)
    if address is None:
        return source, {"changed": False}
    scope, nid, port = address
    if source is not None and before != after:
        source = edit_source(source, input_sites[address], after, graph, f"{scope}/{nid}.{port}")
    return source, {"scope": scope, "id": nid, "port": port, "before": before, "after": after}


def edit_program(args):
    output = args.input if args.in_place else args.output
    same_file = output.resolve() == args.input.resolve()
    data = args.input.read_bytes()
    base = getattr(args, "base", None)
    if base is not None and hashlib.sha256(data).hexdigest() != base:
        raise SelectionError("stale_selection", "source changed since selection; select the node again")
    generated_nodes = set()
    source = None
    input_sites = {}
    control_sites = {}
    if output.suffix.lower() == ".nova":
        require(args.input.suffix.lower() == ".nova", "source write-back requires the original .nova input")
        source = data.decode("utf-8")
    else:
        require(not same_file, "output would overwrite input; in-place editing requires .nova")
        require(output.suffix.lower() == ".json", "output requires a .nova or .json file")
    graph, _ = read_checked_graph(args.input, source=data.decode("utf-8"), generated_nodes=generated_nodes,
                                  input_sites=input_sites if source is not None else None,
                                  control_sites=control_sites if source is not None else None)
    if args.command in ("set-input", "insert-before") and (args.scope, args.node) in generated_nodes and base is None:
        raise SelectionError("base_required", "generated node ID requires --base from the selection")
    revised = insertion = None
    if args.command == "apply":
        require(source is not None, "apply requires .nova output")
        require(args.graph.suffix.lower() == ".json", "--graph requires a .json file")
        revised, _ = read_checked_graph(args.graph)
        insertion = added_print(graph, revised)
    elif args.command == "insert-before":
        insertion = PrintInsertion(args.scope, args.node, args.id, args.print_text)
    if insertion is None:
        edited, receipt = edit_binding(args, graph, revised, source, input_sites)
    else:
        changed = insertion.update(graph)
        require(revised is None or revised == graph, "insertion would require additional graph changes")
        edited = source
        if source is not None and changed:
            anchor = control_sites[insertion.scope, insertion.target]
            edited = insertion.source_text(source, anchor, graph)
        receipt = {"changed": changed, "scope": insertion.scope, "id": insertion.name, "before": insertion.target}
    if source is not None:
        write_result(output.resolve() if same_file else output, edited.encode("utf-8"),
                     source.encode("utf-8") if same_file else None)
    else:
        write_result(output, (json.dumps(graph, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    return receipt


def query(args):
    data = args.input.read_bytes()
    generated_nodes = set()
    _, functions = read_checked_graph(args.input, source=data.decode("utf-8"), generated_nodes=generated_nodes)
    base = hashlib.sha256(data).hexdigest() if args.input.suffix.lower() == ".nova" else None

    def selection(nid):
        if base is None:
            return {}
        return {"base": base, "generated": (args.scope, nid) in generated_nodes}

    scopes = {f.name: f for f in functions}
    require(args.scope in scopes, f"unknown function {args.scope}")
    function = scopes[args.scope]
    if args.command == "find":
        return [{"scope": args.scope, "id": nid, "op": args.op, **selection(nid)}
                for nid in sorted(function.nodes) if function.nodes[nid]["op"] == args.op]
    require(args.node in function.nodes, f"{args.scope}/{args.node}: unknown node")
    return {**card(function, args.node), **selection(args.node)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    find = commands.add_parser("find", help="list nodes with a given operation")
    inspect = commands.add_parser("inspect", help="show a node and its immediate connections")
    edit = commands.add_parser("set-input", help="change one input and write the validated graph")
    insert = commands.add_parser("insert-before", help="insert a named print statement before a control node")
    insert.add_argument("--id", required=True, help="new stable node ID")
    insert.add_argument("--print", dest="print_text", required=True, help="text to print")
    apply = commands.add_parser("apply", help="apply one input change or print insertion from a saved graph")
    apply.add_argument("input", type=Path, help="original .nova source")
    apply.add_argument("--graph", type=Path, required=True, help="edited JSON graph")
    for command in (find, inspect, edit, insert):
        command.add_argument("input", type=Path, help="Nova source or JSON graph")
        command.add_argument("--scope", default="@main", help="function name (default: @main)")
    find.add_argument("--op", required=True)
    for command in (inspect, edit, insert):
        command.add_argument("--node", required=True)
    for command in (edit, insert):
        command.add_argument("--base", help="SHA-256 from find or inspect; required for generated .nova IDs")
    edit.add_argument("--port", required=True)
    edit.add_argument("--to", required=True, help="new input source as JSON")
    edit.add_argument("--expect", help="apply only if the existing source equals this JSON")
    for command in (edit, insert, apply):
        dest = command.add_mutually_exclusive_group(required=True)
        dest.add_argument("-o", "--output", type=Path, help="write the edited file")
        dest.add_argument("--in-place", action="store_true", help="update the .nova input file")
    args = parser.parse_args()

    try:
        result = query(args) if args.command in ("find", "inspect") else edit_program(args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except SelectionError as error:
        print(json.dumps({"file": str(args.input), "code": error.code, "error": str(error)}), file=sys.stderr)
        return 3
    except (OSError, ValueError) as error:
        print(json.dumps({"file": str(args.input), "error": str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
