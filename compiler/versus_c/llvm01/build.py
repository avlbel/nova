"""Experimental Linux x86-64 Nova 0.1 compiler and direct LLD driver."""

import argparse
from pathlib import Path
import subprocess as sp
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from versus_c.llvm01.scalar import lower

from llvm_backend01.driver import link, linker, publish, target, write_object

__all__ = ["link", "linker", "native", "target", "write_object"]


def native(
    text,
    output,
    *,
    library=False,
    emit_llvm=False,
    object_only=False,
    multiple=False,
    borrow=False,
    write=False,
    array_stack=False,
    stack_capacity=None,
    fixed_fields=False,
    prepare_remainder=False,
    remainder=None,
):
    target()
    if library and not (object_only or emit_llvm):
        raise ValueError("a library requires --object or --emit-llvm")
    if prepare_remainder and not borrow:
        raise ValueError("--prepare-remainder requires --borrow")
    if write and borrow:
        raise ValueError("--write and --borrow are mutually exclusive")
    if write and remainder is not None:
        raise ValueError("--remainder requires --borrow")
    if fixed_fields and not write:
        raise ValueError("--fixed-fields requires --write")
    if stack_capacity is not None and not array_stack:
        raise ValueError("--stack-capacity requires --array-stack")
    if array_stack:
        if library or borrow or write or remainder is not None:
            raise ValueError("--array-stack is a standalone program mode")
        from versus_c.llvm01.owner import DEFAULT_CAPACITY, lower as owned

        cap = DEFAULT_CAPACITY if stack_capacity is None else stack_capacity
        ir = owned(text, capacity=cap, multiple=multiple)
    elif fixed_fields:
        from versus_c.llvm01.descriptor import lower as fixed

        ir = fixed(text, "snapshot", library=library, multiple=multiple)
    elif write:
        from versus_c.llvm01.write import lower as with_write

        ir = with_write(text, library=library, multiple=multiple)
    elif remainder is not None:
        if not borrow or prepare_remainder or remainder not in ("proof", "mask"):
            raise ValueError(
                "--remainder requires --borrow without --prepare-remainder"
            )
        from versus_c.llvm01.power import lower as controlled_read

        mode = "both" if remainder == "mask" else "proof"
        ir = controlled_read(text, mode, library=library, multiple=multiple)
    elif borrow:
        if prepare_remainder:
            from versus_c.llvm01.divisor import lower as with_borrow
        else:
            from versus_c.llvm01.borrow import lower as with_borrow

        ir = with_borrow(text, library=library, multiple=multiple)
    elif multiple:
        from versus_c.llvm01.loops import lower as controlled

        ir = controlled(text, "multiple", library=library)
    else:
        ir = lower(text, library=library)
    publish(ir, output, emit_llvm=emit_llvm, object_only=object_only)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("-o", required=True, type=Path)
    parser.add_argument("--library", action="store_true")
    parser.add_argument(
        "--multiple",
        action="store_true",
        help="optimize usize divisibility by odd literals",
    )
    parser.add_argument(
        "--fixed-fields",
        action="store_true",
        help="reuse length and data pointer for fixed-size exclusive arrays (requires --write)",
    )
    parser.add_argument(
        "--stack-capacity",
        type=int,
        help="root stack limit in words, 1..4294967295 (requires --array-stack)",
    )
    arrays = parser.add_mutually_exclusive_group()
    arrays.add_argument(
        "--array-stack",
        action="store_true",
        help="standalone program with one root Array<usize> in main",
    )
    arrays.add_argument(
        "--write",
        action="store_true",
        help="allow one borrowed Array<usize> including exclusive fixed-length writes",
    )
    arrays.add_argument(
        "--borrow",
        action="store_true",
        help="allow one read-only &Array<usize> parameter per function",
    )
    remainders = parser.add_mutually_exclusive_group()
    remainders.add_argument(
        "--remainder",
        choices=("proof", "mask"),
        help="prepare remainders and prove exact indices, optionally split at powers of two (requires --borrow)",
    )
    remainders.add_argument(
        "--prepare-remainder",
        action="store_true",
        help="prepare remainders by an invariant array length (requires --borrow)",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--emit-llvm", action="store_true")
    group.add_argument("--object", action="store_true")
    args = parser.parse_args()
    if args.source.resolve() == args.o.resolve():
        parser.error("would overwrite source")
    try:
        native(
            args.source.read_text(encoding="utf-8"),
            args.o.absolute(),
            library=args.library,
            emit_llvm=args.emit_llvm,
            object_only=args.object,
            multiple=args.multiple,
            borrow=args.borrow,
            write=args.write,
            array_stack=args.array_stack,
            stack_capacity=args.stack_capacity,
            fixed_fields=args.fixed_fields,
            prepare_remainder=args.prepare_remainder,
            remainder=args.remainder,
        )
    except (ValueError, OSError, RecursionError, sp.CalledProcessError) as exc:
        print(f"{args.source}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
