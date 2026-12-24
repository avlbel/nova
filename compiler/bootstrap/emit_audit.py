"""Audit the new frontend against the original Python CLI and the B4 corpus."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import subprocess as sp
import sys
import tempfile

import audit_cli as cli
import bound_audit
import emit_check
import emit_host
import host
import tree_host
import verify as v


def jobs(samples=None):
    if samples is None:
        texts = (emit_check.library(), emit_check.program())
    else:
        # Keep the compiler under test current. Only the two input texts change.
        texts = tuple((samples / name).read_bytes().decode("utf-8")
                      for name in ("library.nova", "generator.nova"))
    for index, s in enumerate(texts):
        for mode in cli.COMMANDS:
            for diag in (0, 1):
                yield ("emit", index, -1), s.encode(), mode, diag
    yield from bound_audit.jobs(True)


def check(
    root,
    cc,
    sanitize,
    count,
    records,
    calls,
    views,
    readers,
    forward,
    stores,
    push,
    places,
    stream=False,
):
    push = push or places
    stores = stores or push
    forward = forward or stores
    readers = readers or forward
    views = views or readers
    calls = calls or views
    folder = root / cc
    exe = emit_host.build(
        folder,
        cc,
        sanitize,
        records=records,
        calls=calls,
        views=views,
        readers=readers,
        forward=forward,
        stores=stores,
        push=push,
        places=places,
    )
    if stream:
        import stream_time

        stream_time.install(folder)
    code = (folder / "definitions.c").read_bytes()
    print(
        cc,
        "definitions",
        len(code),
        sha256(code).hexdigest(),
        "module",
        (folder / tree_host.MODULE).stat().st_size,
        flush=True,
    )
    emit_check.reject(
        {cc: folder / "emit"}, records or calls, calls, views, readers, push
    )
    if calls:
        import cycle_check

        cycle_check.check(folder, folder / "emit", cc, sanitize)
        if views:
            cycle_check.slices(folder, folder / "emit", cc, sanitize)
        if readers:
            cycle_check.arrays(folder, folder / "emit", cc, sanitize)
        if forward:
            cycle_check.arrays(folder, folder / "emit", cc, sanitize, True)
        if stores:
            cycle_check.stores(folder, folder / "emit", cc, sanitize)
        if push:
            cycle_check.push(folder, folder / "emit", cc, sanitize)
        if places:
            import whole_host

            again = emit_check.compile_source(folder / "emit", emit_check.program())
            rebuilt = whole_host.unit(emit_check.program(), again)
            whole_host.reject(emit_check.program(), again)
            parser = (folder / "parser.c").read_bytes()
            print(cc, "parser", len(parser), sha256(parser).hexdigest(), flush=True)
        else:
            again, rebuilt = emit_host.with_calls(
                emit_check.program(),
                folder / "emit",
                emit_host.profile(calls, views, readers, forward, stores, push),
            )
        assert (
            again.encode() == code and rebuilt == (folder / "bootstrap.c").read_text()
        )
    if sanitize:
        sp.run(
            [
                sys.executable,
                "-S",
                v.HERE / "bound_compare.py",
                "--schedule",
                "--child",
                folder,
                "--random",
                str(count),
            ],
            env=host.instrument(cc),
            check=True,
        )
    else:
        source = emit_check.program()
        for flags in ([], ["--opt-ir"]):
            src = folder / "own.nova"
            src.write_text(source)

            def generate(script):
                return sp.check_output(
                    [
                        sys.executable,
                        "-S",
                        script,
                        "--library",
                        "--emit-c",
                        *flags,
                        src,
                    ],
                    timeout=60,
                )

            baseline = generate(v.HERE.parent / "nova01.py")
            assert generate(exe) == baseline
            if not flags and not calls:
                assert (
                    emit_host.assemble(source, code.decode(), records=records)
                    == (folder / "bootstrap.c").read_text()
                )
            print(cc, flags, len(baseline), sha256(baseline).hexdigest(), flush=True)
    return exe


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--sanitize", action="store_true")
    opt.add_argument("--samples", type=Path, help="directory with fixed CLI input texts")
    opt.add_argument("--random", type=int, default=20000)
    mode = opt.add_mutually_exclusive_group()
    mode.add_argument("--records", action="store_true")
    mode.add_argument("--calls", action="store_true")
    mode.add_argument("--views", action="store_true")
    mode.add_argument("--readers", action="store_true")
    mode.add_argument("--forward", action="store_true")
    mode.add_argument("--stores", action="store_true")
    mode.add_argument("--push", action="store_true")
    mode.add_argument("--places", action="store_true")
    mode.add_argument("--stream", action="store_true", help="check the combined B3 adapter on --places")
    args = opt.parse_args()
    if args.stream:
        args.places = True
    if args.samples and args.sanitize:
        opt.error("--samples is only used for the non-instrumented CLI comparison")
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        runs = [host.build(root / "python", None)]
        for cc in ("gcc", "clang"):
            runs.append(
                check(
                    root,
                    cc,
                    args.sanitize,
                    args.random,
                    args.records,
                    args.calls,
                    args.views,
                    args.readers,
                    args.forward,
                    args.stores,
                    args.push,
                    args.places,
                    args.stream,
                )
            )
        assert (root / "gcc/definitions.c").read_bytes() == (
            root / "clang/definitions.c"
        ).read_bytes()
        if args.places:
            for file in ("bootstrap.c", "parser.c"):
                assert (root / "gcc" / file).read_bytes() == (
                    root / "clang" / file
                ).read_bytes()
        if not args.sanitize:
            cli.audit(root, False, 0, 1, 0, None, runs, jobs(args.samples))


if __name__ == "__main__":
    main()
