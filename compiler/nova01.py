"""Experimental Nova 0.1 compiler. C11 by default, optional Linux x86-64 LLVM."""

import argparse
from pathlib import Path
import sys

# Preserve Python imports used by tools and by older Nova clients.
from compiler01 import (
    Compiler, Error, Function, Node, Parser, Value, base, borrowed, ctype,
    deref, inner, owner, unique, Counter, Facts, FULL, analyze, arithmetic,
    batches, birth_plan, bounds, check_write, container_code, dataclass,
    intersect, payload_order, plan_store, pool_methods, prec, ranged, scalar,
    simple, stable, storage, store_methods, string_output, write_link,
)


def checked_output(parser, args):
    """Check file identity, including hard links. None denotes stdout."""
    out = args.o
    if out is None:
        if args.inspect or args.emit_c or args.emit_llvm:
            return None
        out = Path("a.out")
    try:
        same = out.samefile(args.source)
    except FileNotFoundError:
        # A new output has no file identity yet.
        return out
    if same:
        parser.error("would overwrite source")
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("-o", type=Path)
    parser.add_argument("--diagnostics", choices=("text", "json"), default="text",
                        help="format Nova source errors on stderr")
    group = parser.add_mutually_exclusive_group()
    parser.add_argument("--backend", choices=("c11", "llvm"), action="append",
                        help="C11 by default or experimental LLVM for Linux x86-64")
    parser.add_argument("--llvm-neighbor", action="store_true",
                        help="try single-loop record specialization for LLVM library objects")
    parser.add_argument("--stack-capacity", type=int, action="append", metavar="ELEMENTS",
                        help="limit the LLVM root array in elements")
    group.add_argument("--emit-llvm", action="store_true", help="print LLVM IR with --backend llvm")
    group.add_argument("--object", action="store_true", help="write a PIC object with --backend llvm -o FILE")
    for flag in ["check", "emit-c", "inspect"]:
        group.add_argument("--" + flag, action="store_true")
    parser.add_argument(
        "--library",
        action="store_true",
        help="allow missing main for checking, inspection, source or object output",
    )
    parser.add_argument("--stream", action="count", default=0,
                        help="run a C11 library with start/feed/finish as a byte stream")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--opt-ranges",
        action="store_true",
        help="specialize proved counted loops with a checked fallback",
    )
    modes.add_argument("--opt-ir", action="store_true",
                       help="enable experimental structured IR with local Store specialization")
    parser.add_argument("--ir-digits", action="store_true",
                        help="try a checked fast path for signed digit pairs with --opt-ir")
    parser.add_argument("--ir-count", action="store_true",
                        help="prove conditional unit counts with --opt-ir, with or without stream")
    parser.add_argument("--ir-sum", action="store_true",
                        help="guard bounded sums by target capacity with --opt-ir")
    parser.add_argument("--ir-reserve", choices=("plain", "view"), action="append",
                        help="try a single stack reservation in separate loops with --opt-ir")
    parser.add_argument("--ir-fusion", choices=("lookup", "stream", "project", "select"), action="append",
                        help="try a table fold, stream, record projections or selection with --opt-ir")
    parser.add_argument("--ir-split", action="store_true",
                        help="try a frame-free hot path with --opt-ir --ir-fusion stream")
    parser.add_argument("--no-ir-pack", action="store_true",
                        help="disable local array packing with --opt-ir")
    parser.add_argument("--no-ir-eliminate", action="store_true",
                        help="disable removal of proven checks with --opt-ir")
    parser.add_argument("--no-compact", action="store_true",
                        help="disable automatic local Store specialization")
    parser.add_argument("--compact-json", action="store_true",
                        help="print --inspect JSON without indentation")
    parser.add_argument("--partial", action="store_true",
                        help="report verified functions and unknown dependencies on stdout with --inspect")
    parser.add_argument("--focus", action="append", metavar="NAME",
                        help="restrict --inspect --partial to a function and its unknown path")
    parser.add_argument("--store-layout", action="store_true",
                        help="include local Store sizes and decisions with --inspect (C11, cc and nm)")
    args = parser.parse_args()
    if args.compact_json and not args.inspect:
        parser.error("--compact-json requires --inspect")
    if args.backend and len(args.backend) != 1:
        parser.error("choose only one --backend")
    native = args.backend == ["llvm"]
    if args.stream:
        if args.stream != 1 or args.library or native or args.partial:
            parser.error("--stream requires C11 and excludes --library, --partial and repeated --stream")
    as_library = args.library or bool(args.stream)
    if args.llvm_neighbor and (not native or not args.object or not args.library or args.stack_capacity):
        parser.error("--llvm-neighbor requires --backend llvm --library --object without --stack-capacity")
    if args.focus is not None:
        if not args.partial or len(args.focus) != 1:
            parser.error("--focus requires --inspect --partial and one function name")
        args.focus = args.focus[0]
    if args.partial and (not args.inspect or native or args.opt_ir or args.opt_ranges
                         or args.store_layout or args.o):
        parser.error("--partial requires plain C11 --inspect on stdout")
    if args.store_layout and (not args.inspect or native):
        parser.error("--store-layout requires --inspect with the C11 backend")
    if native:
        if args.emit_c or args.opt_ir or args.opt_ranges or args.no_compact:
            parser.error("--backend llvm excludes C emission and C optimization flags")
        if args.object and not args.o:
            parser.error("--object requires -o FILE")
        if args.stack_capacity:
            if len(args.stack_capacity) != 1:
                parser.error("choose only one --stack-capacity")
            args.stack_capacity = args.stack_capacity[0]
            if not 1 <= args.stack_capacity < 2**32:
                parser.error("--stack-capacity must be in 1..4294967295 elements")
    elif args.emit_llvm or args.object or args.stack_capacity:
        parser.error("--emit-llvm, --object and --stack-capacity require --backend llvm")
    if args.library and not (args.check or args.emit_c or args.inspect or args.emit_llvm or args.object):
        if native:
            parser.error("--library requires --check, --inspect, --emit-llvm or --object")
        parser.error("--library requires --check, --inspect or --emit-c")
    if (args.no_ir_pack or args.no_ir_eliminate) and not args.opt_ir:
        parser.error("--no-ir-pack and --no-ir-eliminate require --opt-ir")
    fusion = None
    if args.ir_fusion:
        if len(args.ir_fusion) != 1:
            parser.error("choose only one --ir-fusion mode")
        if not args.opt_ir or args.no_ir_eliminate:
            parser.error("--ir-fusion requires --opt-ir without --no-ir-eliminate")
        fusion = args.ir_fusion[0]
    if args.ir_split and fusion != "stream":
        parser.error("--ir-split requires --opt-ir --ir-fusion stream")
    if args.ir_digits and (not args.opt_ir or args.no_ir_eliminate or fusion
                           or args.ir_count or args.ir_sum or args.ir_reserve):
        parser.error("--ir-digits requires --opt-ir with elimination and no other loop proofs")
    if args.ir_count and (not args.opt_ir or args.no_ir_eliminate or fusion == "lookup"):
        parser.error("--ir-count requires --opt-ir with check elimination and excludes lookup")
    if args.ir_sum and (not args.opt_ir or args.no_ir_eliminate or fusion == "lookup"):
        parser.error("--ir-sum requires --opt-ir with check elimination and excludes lookup")
    reserve = None
    if args.ir_reserve:
        if len(args.ir_reserve) != 1:
            parser.error("choose only one --ir-reserve mode")
        if not args.opt_ir or args.no_ir_eliminate or fusion:
            parser.error("--ir-reserve requires --opt-ir with check elimination and separate loops")
        reserve = args.ir_reserve[0]
    failures = (OSError, UnicodeError, RecursionError)
    if native or args.store_layout or not (args.check or args.emit_c or args.inspect):
        import subprocess
        failures += (subprocess.CalledProcessError,)
    try:
        source = args.source.read_text(encoding="utf8")
        if native:
            from llvm_backend01.backend import run
            if not args.check:
                checked_output(parser, args)
            try:
                run(args, source)
            except Error:
                raise
            except ValueError as exc:
                print(f"{args.source}: {exc}", file=sys.stderr)
                return 1
            return 0
        if args.opt_ir:
            from ir01 import optimize, report
            comp, graphs = optimize(
                source, compact=not args.no_compact, library=as_library,
                pack=not args.no_ir_pack, eliminate=not args.no_ir_eliminate,
                fuse_lookup=fusion == "lookup", stream=fusion == "stream",
                project=fusion == "project", select=fusion == "select",
                split_frame=args.ir_split, digits=args.ir_digits,
                prove_count=args.ir_count, prove_sum=args.ir_sum, reserve=reserve,
            )
        else:
            comp = Compiler(source, args.opt_ranges, compact=not args.no_compact)
        code = comp.build(as_library)
        if args.stream:
            import stream01
            stream01.validate(comp.program)
            if not (args.check or args.inspect):
                code = stream01.executable(code)
        if args.check:
            return 0
        out = checked_output(parser, args)
        if args.inspect or args.emit_c:
            if args.store_layout:
                from store_layout01 import report as store_report
                for name, entries in store_report(comp, code).items():
                    comp.info[name]["store_layout"] = entries
            if args.inspect and args.opt_ir:
                for name, result in comp.trace.items():
                    comp.info[name]["ir"] = report(result, graphs[name], fusion)
            if args.partial:
                from partial01 import render, report
                text = render(report(source, comp.info, {}), args.focus, compact=args.compact_json)
                if text is None:
                    parser.error("no such function for --focus")
            else:
                text = code
                if args.inspect:
                    import json
                    fmt = dict(separators=(",", ":")) if args.compact_json else dict(indent=2)
                    text = json.dumps(comp.info, **fmt) + "\n"
            if out:
                out.write_text(text, encoding="utf8")
            else:
                sys.stdout.write(text)
        else:
            subprocess.run(
                ["cc", "-std=c11", "-O2", "-x", "c", "-", "-o", str(out)],
                input=code,
                text=True,
                check=True,
            )
    except Error as e:
        if args.partial and e.code == "E_UNKNOWN":
            from partial01 import recover, render
            result = recover(source, e, compact=not args.no_compact)
            if result is not None:
                text = render(result, args.focus, compact=args.compact_json)
                if text is not None:
                    sys.stdout.write(text)
        if args.diagnostics == "json":
            import json
            diagnostic = dict(source=str(args.source), pos=e.pos, code=e.code,
                              message=e.message, related=e.related)
            print(json.dumps(diagnostic, separators=(",", ":")), file=sys.stderr)
        else:
            print(f"{args.source}: {e}", file=sys.stderr)
        return 1
    except failures as e:
        print(f"{args.source}: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
