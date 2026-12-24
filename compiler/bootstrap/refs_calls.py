"""Named responses from the optional --paths tool. Full checks stay independent."""

import os
import subprocess as sp

import refs_check as refs
import substitute_cases as cases
from subset import Compiler, Error


def named(answer, caller):
    return (*answer, caller) if answer[0] == "ok" else answer


def frozen():
    for text, answer in cases.frozen():
        yield text.encode(), named(answer, "f")


def oracle(text):
    """The compiler visits the dependency before the caller in this profile."""
    try:
        comp = Compiler(text)
        comp.build(library=True)
    except Error as err:
        return err.code, err.pos, err.message, tuple(err.related)
    name = next(reversed(comp.info))
    answer = "ok", tuple(comp.info[name]["returns_ref_from"])
    return named(answer, name) if len(comp.info) == 2 else answer


def matrix():
    for suite, name in ((cases.matrix, "use"), (cases.widths, "outer")):
        for text, answer in suite():
            expected = named(answer, name)
            assert oracle(text) == expected
            yield text.encode(), expected


def boundaries():
    for i, text in enumerate(cases.excluded(), 1):
        # The incomplete call fails in parse_file. The isolated leaf is a
        # valid one-function request, outside only the substitution observer.
        expected = {16: "parse", 25: ("ok", ("z",))}.get(i, "profile")
        yield text.encode(), expected
    leaf = "fn get(z:&i32,y:&i32)->&i32{if true{return z}else{return y}}"
    for name in ("code", "function", "unknown", "Z_", "a" * 8192):
        caller = "fn " + name + "(q:&i32,Q:&i32)->&i32{return get(q,Q)}"
        for text in (leaf + "\n" + caller, caller + "\n" + leaf):
            answer = "ok", ("Q", "q"), name
            assert oracle(text) == answer
            yield text.encode(), answer
    text = leaf + "\nfn outer(p:&i32)->&i32{return get(p,p)}"
    for size in (refs.LIMIT - 1, refs.LIMIT, refs.LIMIT + 1):
        yield text.encode().ljust(size), ("ok", ("p",), "outer") if size <= refs.LIMIT else "size"
    for name in ("u", "caller"):
        # A local root in the first position and a type error in the second.
        prefix = "// Пример 🙂\r\n" + leaf + "\r\nfn " + name + "(w:&bool)->&i32{\r\n"
        text = prefix + "let x=1\r\nlet r=&x\r\nreturn get(r,w)}"
        expected = "E_TYPE", "6:14", "expected &i32, got &bool", ()
        assert oracle(text) == expected
        yield text.encode(), expected


def io_checks(tools):
    raw, answer = next(frozen())
    for tool in tools:
        refs.verify(tool, raw, answer)
        with open("/dev/full", "wb") as target:
            p = sp.run([tool], input=raw, stdout=target, stderr=sp.PIPE, timeout=15)
            assert p.returncode == 1 and not p.stderr
        # Linux returns EISDIR for a read on an open directory descriptor.
        fd = os.open(".", os.O_RDONLY)
        try:
            p = sp.run([tool], stdin=fd, capture_output=True, timeout=15)
            assert p.returncode == 1 and not p.stderr and not p.stdout
        finally:
            os.close(fd)
    print("named write and input errors ok", flush=True)
