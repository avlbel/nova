"""Exercise the opt-in straight-line loan forecast with the refs wire protocol."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import subprocess as sp
import tempfile

import flow_kit
import loan_cases as cases
import names_check
import refs_check as refs
import verify as v


def program():
    return refs.program() + (v.HERE / "loan.nova").read_text()


def previous():
    head = "fn f(z:&i32,a:&i32,flag:bool)->&i32{\nlet v=Array<i32>()\n"
    new = {
        head + body + "}"
        for body in (
            "let r=&v[0]\nlet q=v\nreturn r",
            "let r=&v[0]\nlet q=v\nreturn a",
            "let q=v\nlet r=&v[0]\nreturn r",
        )
    }
    for _, text, answer in cases.base.expected():
        if text in new:
            assert answer is None
            answer = cases.base.flow.straight.full(text)
            new.remove(text)
        yield text.encode(), answer
    assert not new


def boundary():
    for name in ("_", "x" * 2048):
        text = f"// 🙂\nfn f(p:&i32)->&i32{{let v=Array<i32>()\nlet {name}=&v[0]\nlet q=v\nreturn {name}}}"
        answer = cases.base.flow.straight.full(text)
        assert answer[0] == "E_BORROW"
        yield text.encode(), answer
        yield text.encode().ljust(refs.LIMIT), answer
        yield text.encode().ljust(refs.LIMIT + 1), "size"
    # Bound a long chain by construction. The final binding is the only one live.
    n = 4096
    init = "fn f(p:&bool)->&bool{\nlet v=Array<bool>()\nlet x0=&v[0]\n"
    chain = "".join(f"let x{i}=x{i - 1}\n" for i in range(1, n + 1))
    end = f"let q=v\nreturn x{n}}}"
    raw = (init + chain + end).encode()
    assert len(raw) < refs.LIMIT
    yield raw, cases.conflict(f"{n + 4}:7", f"x{n}", False, f"{n + 3}:11", f"{n + 5}:8")


def capacity(root, code):
    (root / "lexer.c").write_bytes(code)
    text = "fn f(z:&i32)->&i32{let v=Array<i32>()\nlet r=&v[0]\nlet b=v\nreturn r}"
    answer = cases.base.flow.straight.full(text)
    assert answer[0] == "E_BORROW"
    size = len(refs.wire(answer)[1])
    target = root / "capacity"
    for room in (0, size - 1, size):
        sp.run(
            [
                "gcc",
                *v.FLAGS,
                f"-DREF_OUTPUT={room}",
                "-I",
                root,
                v.HERE / "loan_driver.c",
                "-o",
                target,
            ],
            check=True,
        )
        refs.verify(target, text.encode(), answer if room == size else "output")
    print("output limits", 0, size - 1, size, flush=True)


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--smoke", action="store_true")
    mode.add_argument("--baseline", nargs=2, type=Path)
    mode.add_argument("--tools", nargs=2, type=Path)
    mode.add_argument("--kits", nargs=2, type=Path)
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        if args.baseline:
            tools = [p.resolve(strict=True) for p in args.baseline]
            refs.replay(tools, ((s.encode(), None) for _, s, _ in cases.cases()))
            return
        if args.smoke:
            tools = list(
                names_check.build(root, True, False, program, "loan_driver.c").values()
            )
            rows = list(cases.special())
            for _, text, answer in rows:
                if answer:
                    assert answer == cases.base.flow.straight.full(text)
        else:
            if args.tools:
                tools = [p.resolve(strict=True) for p in args.tools]
            else:
                code = flow_kit.emit(args.kits, program().encode())
                print("C", len(code), sha256(code).hexdigest(), flush=True)
                capacity(root, code)
                tools = list(flow_kit.build(root, code, "loan_driver.c", True).values())
            rows = cases.cases()
        refs.replay(tools, ((s.encode(), a) for _, s, a in rows))
        refs.replay(tools, boundary())
        if not args.smoke:
            refs.replay(tools, previous())
            refs.replay(tools, refs.special())
            refs.io_checks(tools)


if __name__ == "__main__":
    main()
