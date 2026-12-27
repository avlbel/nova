"""Build the separate --schedule frontend with definitions from Nova itself."""

from argparse import ArgumentParser
import os
from pathlib import Path
import re
import subprocess as sp
import tempfile

import emit_check
import scalar_check
import scalar_scope
import tree_host
import verify as v
from compiler01 import Compiler, ctype, deref, inner


def records_module(source):
    # Use the same source-order fragments for extraction and replacement.
    from record_check import Expected
    from bind_ref import Reference

    lines = source.splitlines(keepends=True)
    ref = Reference(source)
    parts = []
    functions = {}
    check = Expected(source)
    if check.status:
        raise ValueError("outside B4 profile")
    for h, row in zip(ref.tree.heads, check.rows, strict=True):
        if row[0] == 5:
            continue
        if row[0] > 1:
            raise ValueError("invalid bootstrap body")
        a, b = [int(ref.items[i - 1][1].split(":")[0]) for i in (h[0], h[-1])]
        fragment = "".join(lines[a - 1 : b])
        parts.append(fragment)
        if row[0] == 1:
            functions[ref.items[h[0]][0]] = fragment
    return "\n".join(parts), functions


def match_arrays(comp, selected, definitions, prefix):
    # Descriptors stay in Python's preamble. Require the exact field tokens
    # (including the element type) from the standalone generator first.
    arrays = {}
    for name in selected:
        for t in comp.fns[name][1].values():
            if t.startswith("&") and deref(t).startswith("Array<"):
                typename = ctype(t).removesuffix(" *")
                element = ctype(inner(deref(t)))
                arrays[typename] = (
                    "typedef struct {NFrame frame;size_t len;"
                    + element
                    + " *data;} "
                    + typename
                    + ";"
                )
    dense = "".join(prefix.split())
    for schema in arrays.values():
        line, sep, definitions = definitions.partition("\n")
        if not sep or schema != line or dense.count("".join(schema.split())) != 1:
            raise ValueError("unexpected array ABI")
    if definitions.startswith("typedef "):
        raise ValueError("extra descriptor")
    return definitions


def assemble(
    source, definitions, *, records=False, calls=None, views=False, whole=False
):
    """The Python compiler still checks the entire module, including these bodies."""
    comp = Compiler(source)
    raw = comp.build(library=True)
    if whole:
        if not records or calls is not None or not views:
            raise ValueError("invalid whole-module mode")
        calls = dict.fromkeys(comp.fns)
        original = definitions
    selected = (
        calls
        if calls is not None
        else (
            records_module(source)[1]
            if records
            else dict(scalar_scope.extract(scalar_check.program()))
        )
    )
    bodies = "".join(comp.done.values())
    if not raw.endswith(bodies) or not bodies:
        raise ValueError("review changed library layout")
    prefix = raw[: -len(bodies)]
    if records:
        lines = definitions.splitlines(keepends=True)
        schemas = "".join(lines[: len(comp.records)])
        if (
            not schemas
            or prefix.count(schemas) != 1
            or not all(
                row.startswith("typedef struct {") for row in schemas.splitlines()
            )
        ):
            raise ValueError("unexpected record ABI")
        definitions = definitions[len(schemas) :]
        if calls is not None:
            definitions = match_arrays(comp, selected, definitions, prefix)
    decls = []
    names = re.findall(r"^\w+ fn_(\w+)\([^;\n]*\) \{", definitions, flags=re.MULTILINE)
    if calls is not None:
        prototypes = re.findall(
            r"^\w+ fn_(\w+)\([^;\n]*\);$", definitions, flags=re.MULTILINE
        )
        if prototypes != names:
            raise ValueError("unexpected prototypes")
        prefix += (v.HERE / "arithmetic_runtime.h").read_text()
        if views and "NString" in prefix:
            prefix += (v.HERE / "views_runtime.h").read_text()
    if names != list(selected):
        raise ValueError("missing, reordered or duplicate definitions")
    for name, fragment in selected.items():
        if (not whole and source.count(fragment) != 1) or name not in comp.done:
            raise ValueError("different source for " + name)
        _, params, result, _ = comp.fns[name]
        arguments = ",".join(map(ctype, params.values())) or "void"
        decls.append(f"{ctype(result)} fn_{name}({arguments});\n")
    # Prototypes enforce the expected ABI in the same translation unit.
    remaining = "".join(c for k, c in comp.done.items() if k not in selected)
    if whole:
        import arithmetic_host

        # Do not link the reference implementation, even for one function.
        # Compare actual C declarations after dropping numbered parameters.
        end = definitions.index(" {\n")
        proto = definitions[: definitions.rfind("\n", 0, end) + 1]
        tokens = r"\w+|[^\s]"
        actual = re.findall(tokens, re.sub(r"\bv[0-9]+\b", "", proto))
        if remaining or actual != re.findall(tokens, "".join(decls)):
            raise ValueError("unexpected whole-module ABI")
        return arithmetic_host.READER_PREAMBLE + original
    return prefix + "".join(decls) + definitions + remaining


def native(root, cc, sanitize, code, records=False, mode=0):
    scratch = root / "lexer.c"
    scratch.write_text(code)
    exe = root / "emit"
    flags = v.FLAGS.copy()
    if cc == "clang":
        flags.append("-Werror=parentheses-equality")
    if records:
        flags.append("-DEMIT_RECORDS=1")
    if mode:
        flags.append(f"-DEMIT_MODE={mode}")
    if sanitize:
        flags.extend([*v.SAN, "-no-pie"])
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags.extend(["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]])
    sp.run(
        [
            cc,
            *flags,
            "-I",
            root,
            v.HERE / "emit_driver.c",
            "-o",
            exe,
        ],
        check=True,
    )
    return exe


def cycle(root, cc, sanitize=False, records=False, mode=0):
    """Compile the selected module twice. Stage two runs the first-stage definitions."""
    text = emit_check.program()

    def emit(stage):
        if mode:
            return with_calls(text, stage, mode)
        sample = records_module(text)[0] if records else emit_check.library()
        code = emit_check.compile_source(stage, sample)
        return code, assemble(text, code, records=records)

    raw = v.check(text)
    stage0 = native(root, cc, sanitize, raw, records, mode)
    first, rebuilt = emit(stage0)
    if rebuilt == raw:
        raise ValueError("no substitution")
    stage1 = native(root, cc, sanitize, rebuilt, records, mode)
    second, repeated = emit(stage1)
    if second != first or repeated != rebuilt:
        raise ValueError("unstable definitions")
    return second


def with_calls(text, stage, mode):
    views, readers = mode >= 6, mode >= 7
    from call_parts import call_module

    previous = records_module(text)[1]
    selected, code = call_module(
        text,
        stage,
        require_all=views,
        readers=readers,
        stores=mode >= 9,
        procedures=mode >= 11,
        input_limit=emit_check.PUSH_INPUT if mode >= 12 else 65536,
    )
    if not previous.keys() < selected.keys():
        raise ValueError("lost earlier definition or no new coverage")
    return code, assemble(text, code, records=True, calls=selected, views=views)


def profile(
    calls=False, views=False, readers=False, forward=False, stores=False, push=False
):
    if push:
        return 12
    if stores:
        return 9
    return 8 if forward else 7 if readers else 6 if views else 5 if calls else 0


def build(
    folder,
    cc="gcc",
    sanitize=False,
    *,
    records=False,
    calls=False,
    views=False,
    readers=False,
    forward=False,
    stores=False,
    push=False,
    places=False,
    guards=False,
    snapshots=False,
    members=False,
    extended_fields=False,
    direct_copies=False,
):
    profiles = (guards, snapshots, members, extended_fields, direct_copies)
    if any(profiles):
        others = (records, calls, views, readers, forward, stores, push, places)
        if sum(map(bool, profiles)) > 1 or any(others):
            raise ValueError("select only one private build profile")
        import whole_host

        if direct_copies or extended_fields:
            if direct_copies:
                from direct_patch import ordered
            else:
                from record_patch import ordered

            return whole_host.build(folder, cc, sanitize, guards=True, snapshots=True,
                                    members=True, parameters=True, indexed=True, elements=True,
                                    results=True, values=True, receiver_profile=ordered)
        return whole_host.build(folder, cc, sanitize, guards=True,
                                snapshots=snapshots or members, members=members)
    if places:
        import whole_host

        return whole_host.build(folder, cc, sanitize)
    mode = profile(calls, views, readers, forward, stores, push)
    records = records or bool(mode)
    if not __debug__:
        raise RuntimeError("use Python without -O")
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        definitions = cycle(root, cc, sanitize, records, mode)

        def generate(src):
            if mode:
                return with_calls(src, root / "emit", mode)[1]
            if not records:
                return assemble(src, definitions)
            parser = emit_check.compile_source(root / "emit", records_module(src)[0])
            return assemble(src, parser, records=True)

        cli = tree_host.build(
            folder,
            cc,
            sanitize,
            schedule=True,
            generate=generate,
        )
        (folder / "definitions.c").write_text(definitions)
        (folder / "bootstrap.c").write_text((root / "lexer.c").read_text())
        (folder / "emit").write_bytes((root / "emit").read_bytes())
        (folder / "emit").chmod(0o755)
        return cli


if __name__ == "__main__":
    opt = ArgumentParser()
    opt.add_argument("folder", type=Path)
    opt.add_argument("--cc", choices=("gcc", "clang"), default="gcc")
    mode = opt.add_mutually_exclusive_group()
    mode.add_argument("--records", action="store_true")
    mode.add_argument("--calls", action="store_true")
    mode.add_argument("--views", action="store_true")
    mode.add_argument("--readers", action="store_true")
    mode.add_argument("--forward", action="store_true")
    mode.add_argument("--stores", action="store_true")
    mode.add_argument("--push", action="store_true")
    mode.add_argument("--places", action="store_true")
    mode.add_argument("--guards", action="store_true",
                      help="private CLI with if/while let bindings")
    mode.add_argument("--snapshots", action="store_true",
                      help="private CLI with if/while let bindings and Store snapshot types")
    mode.add_argument("--members", action="store_true",
                      help="private CLI with Store snapshot types and direct field targets")
    mode.add_argument("--extended-fields", action="store_true",
                      help="private CLI with field targets through record literals and element copies")
    mode.add_argument("--direct-copies", action="store_true",
                      help="private CLI with field targets for one copy of a call result or a record literal")

    args = opt.parse_args()
    print(
        build(
            args.folder,
            args.cc,
            records=args.records,
            calls=args.calls,
            views=args.views,
            readers=args.readers,
            forward=args.forward,
            stores=args.stores,
            push=args.push,
            places=args.places,
            guards=args.guards,
            snapshots=args.snapshots,
            members=args.members,
            extended_fields=args.extended_fields,
            direct_copies=args.direct_copies,
        )
    )
