"""Whole B4 modules. There is deliberately no partial fallback."""

from argparse import ArgumentParser
from pathlib import Path
import tempfile

import emit_check
import emit_host
import order_check
import tree_host
import verify as v


def unit(source, definitions):
    return emit_host.assemble(source, definitions, records=True, views=True, whole=True)


def reject(source, code):
    # A missing body, mismatched prototype or changed descriptor must
    # fail closed before handing the generated file to the C compiler.
    prefix, _, body = code.rpartition("\n}")
    assert prefix and not body.strip()
    for wrong in (
        code[: code.rindex("\n", 0, code.rindex(" {\n"))],
        code.replace("size_t len;", "int32_t len;", 1),
        code.replace("bool fn_", "size_t fn_", 1),
    ):
        assert wrong != code
        try:
            unit(source, wrong)
        except ValueError:
            continue
        raise AssertionError("ABI mismatch accepted")


def cycle(root, cc, sanitize):
    source = emit_check.program()
    parser = order_check.program()
    seed = emit_host.native(root, cc, sanitize, v.check(source), True, 13)
    first = emit_check.compile_source(seed, source)
    tree = emit_check.compile_source(seed, parser)
    rebuilt = unit(source, first)
    generated = unit(parser, tree)
    fresh = emit_host.native(root, cc, sanitize, rebuilt, True, 13)
    if emit_check.compile_source(fresh, source) != first:
        raise ValueError("unstable generator")
    if emit_check.compile_source(fresh, parser) != tree:
        raise ValueError("unstable parser")
    return fresh, first, generated


def build(folder, cc="gcc", sanitize=False, *, guards=False, snapshots=False,
          members=False, parameters=False, indexed=False, elements=False, results=False,
          values=False, receiver_profile=None):
    if not __debug__:
        raise RuntimeError("use Python without -O")
    if receiver_profile is not None and not values:
        raise ValueError("extended field passes require the value profile")
    if values and not results:
        raise ValueError("value copies require the call result profile")
    if results and not elements:
        raise ValueError("call results require the local element profile")
    if elements and not indexed:
        raise ValueError("local elements require indexed targets")
    if indexed and not parameters:
        raise ValueError("indexed targets require parameter fields")
    if parameters and not members:
        raise ValueError("parameters require field targets")
    if members and not snapshots:
        raise ValueError("members require snapshot types")
    if snapshots and not guards:
        raise ValueError("snapshots require conditional bindings")
    if guards and folder.exists():
        raise FileExistsError(folder)
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        exe, code, generated = cycle(root, cc, sanitize)
        base = order_check.program()
        if guards:
            import guard_patch

            if snapshots:
                import snapshot_patch

                if values:
                    import value_patch

                    extend = value_patch.ordered if receiver_profile is None else receiver_profile
                    parser = extend(base)
                elif results:
                    import result_patch

                    parser = result_patch.ordered(base)
                elif elements:
                    import let_patch

                    parser = let_patch.ordered(base)
                elif indexed:
                    import indexed_patch

                    parser = indexed_patch.ordered(base)
                elif parameters:
                    import param_patch

                    parser = param_patch.ordered(base)
                elif members:
                    import member_patch

                    parser = member_patch.ordered(base)
                else:
                    parser = snapshot_patch.ordered(base)
            else:
                parser = guard_patch.extend(base)
            definitions = emit_check.compile_source(exe, parser)
            generated = unit(parser, definitions)
            reject(parser, definitions)
            if emit_check.compile_source(exe, parser) != definitions:
                raise ValueError("unstable guard parser")

        def generate(src):
            if src != base:
                raise ValueError("unexpected parser source")
            return generated

        cli = tree_host.build(
            folder, cc, sanitize, schedule=True, packed=True, generate=generate
        )
        if guards:
            guard_patch.consumer(folder)
            if snapshots:
                snapshot_patch.consumer(folder)
                if members:
                    import member_patch

                    member_patch.consumer(folder, parameters=parameters)
        (folder / "definitions.c").write_text(code)
        (folder / "bootstrap.c").write_bytes((root / "lexer.c").read_bytes())
        (folder / "parser.c").write_text(generated)
        (folder / "emit").write_bytes(exe.read_bytes())
        (folder / "emit").chmod(0o755)
        return cli


if __name__ == "__main__":
    opt = ArgumentParser()
    opt.add_argument("folder", type=Path)
    opt.add_argument("--cc", choices=("gcc", "clang"), default="gcc")
    args = opt.parse_args()
    print(build(args.folder, args.cc))
