"""Direct Nova 0.1 backend for the supported Linux x86-64 subset."""

from functools import partial
import json
from pathlib import Path
import sys

from ir01 import checked_graphs
from llvm_backend01 import driver, external, owner, records, scalar, write
from syntax01 import Error


def lower(source, *, library=False, capacity=None):
    """Select the supported lowering by graph structure after ordinary checks."""
    graphs = checked_graphs(source, library=library)
    driver.target()
    root = None
    if not library:
        main = graphs["main"]
        root = next((v.type for v in main.ops if v.op == "init"), None)
    try:
        if library and capacity is None:
            ir = external.emit(graphs)
        elif root == owner.ARRAY:
            limit = owner.DEFAULT_CAPACITY if capacity is None else capacity
            ir = owner.emit(graphs, capacity=limit, resize=True)
        elif root and root.startswith("Array<") and root[6:-1] in main.f.comp.records:
            ir = records.emit(graphs, capacity=capacity)
        else:
            if capacity is not None:
                raise ValueError(
                    "--stack-capacity requires a supported root array in main"
                )
            ir = scalar.module(
                graphs,
                library,
                emitter=partial(write.Writer, choice="llvm"),
                validate=write.validate,
            )
    except scalar.Unsupported as exc:
        where = exc.function or "module"
        raise Error(where, str(exc), "E_LLVM_SCOPE") from exc
    info = {name: g.f.comp.info[name] for name, g in graphs.items()}
    return ir, info


def run(args, source):
    ir, info = lower(source, library=args.library, capacity=args.stack_capacity)
    if args.check:
        return
    if args.inspect or args.emit_llvm:
        text = json.dumps(info, indent=2) + "\n" if args.inspect else ir
        if args.o is None:
            sys.stdout.write(text)
        else:
            driver.publish(text, args.o.absolute(), emit_llvm=True)
        return
    output = args.o or Path("a.out")
    driver.publish(ir, output.absolute(), object_only=args.object)
