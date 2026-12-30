"""Public Stats functions accept arbitrary usize fields, even outside scan's invariant."""
from pathlib import Path
import signal
from struct import Struct
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

RETRY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RETRY / "profile"))
sys.path.insert(0, str(RETRY / "classify"))
from boundaries import HALT, MAX
from model import FIELDS, FRAME, HERE, digest, truth
from prepare import CHECK_ENV, flags, run


# Compile an independent caller. No private name, function body or optimizer facts.
API = dict(start=0, step=1, extend_word=0, finish_line=2,
           finish_word=1, clear_word=0, clear_line=0)
HEADER = Struct("<3Q")


def driver():
    fields = "".join(f"size_t f_{k};" for k in FIELDS)
    declarations, calls = [], []
    for i, (name, count) in enumerate(API.items()):
        types = [] if name == "start" else ["S_Stats"]
        args = [] if name == "start" else ["v"]
        for j in range(count):
            types.append("size_t")
            args.append(f"op[{j+1}]")
        declarations.append(f"S_Stats fn_{name}({', '.join(types) or 'void'});")
        calls.append(f"case {i}: v = fn_{name}({', '.join(args)}); break;")
    declarations = "\n".join(declarations)
    calls = "\n        ".join(calls)
    return f"""#include <stdio.h>
typedef struct {{ {fields} }} S_Stats;
_Static_assert(sizeof(size_t)==8 && sizeof(S_Stats)=={FRAME.size}, "Stats ABI");
{declarations}
int main(void) {{
    size_t op[3];
    S_Stats v;
    if (fread(op, sizeof op, 1, stdin)!=1 || fread(&v, sizeof v, 1, stdin)!=1) return 2;
    switch (op[0]) {{
        {calls}
        default: return 3;
    }}
    return fwrite(&v, sizeof v, 1, stdout)!=1 || fflush(stdout);
}}
"""


def cases():
    """Each case gives the public call, initial fields and all outputs or first trap."""
    source = (HERE / "profile.nova").read_text().splitlines()
    sites = {}
    for word, fields, site in HALT:
        field = fields[0]
        line, column = map(int, site.split(":"))
        assert source[line-1][column-1:].startswith(f"s.{field} + 1")
        assert sites.setdefault(field, site) == site
        yield ("step", word), dict.fromkeys(fields, MAX), site
    assert len(sites) == len(set(sites.values())) == 12

    # Exercise each increment in isolation, both at MAX and one step below.
    for field, site in sites.items():
        word = next(w for w, fields, _ in HALT if fields[0] == field)
        if (word, (field,), site) not in HALT:
            yield ("step", word), {field: MAX}, site
        one = bytes([word if word < 256 else 128])
        expected = dict(zip(FIELDS, truth(one), strict=True))
        assert expected[field] == 1
        expected[field] = MAX
        if field == "word_len":
            expected.update(words=0, max_word=MAX)  # This is an existing word.
        elif field == "line_len":
            expected["max_line"] = MAX
        yield ("step", word), {field: MAX-1}, expected

    # Unreached increments must not trap. LF snapshots the old lengths before reset.
    full = dict.fromkeys(FIELDS, MAX)
    near = MAX-1
    yield ("step", 49), dict(full, bytes=near, line_len=near, digits=near, word_len=near), full
    before = dict(full, bytes=near, lines=near, word_len=MAX-2, last_line=7, last_word=9)
    yield ("step", 10), before, dict(full, line_len=0, word_len=0, last_word=MAX-2)
    yield ("step", 10), dict(full, bytes=near, lines=near, line_len=0, word_len=0,
                              empty_lines=near), dict(full, line_len=0, word_len=0, last_line=0)
    before = dict(full, bytes=near, line_len=near, high=near, last_word=7)
    yield ("step", MAX), before, dict(full, word_len=0)

    yield ("start",), full, {}
    yield ("clear_word",), full, dict(full, word_len=0)
    yield ("clear_line",), full, dict(full, line_len=0, word_len=0)
    yield ("finish_word", 0), full, full
    yield ("finish_word", MAX), dict(full, last_word=7), full

    yield ("extend_word",), dict(full, word_len=0), sites["words"]
    yield ("extend_word",), full, sites["word_len"]
    yield ("extend_word",), dict(full, word_len=near, max_word=0), full
    yield ("extend_word",), dict(full, words=near, word_len=0), dict(full, word_len=1)

    yield ("finish_line", 0, MAX), full, sites["lines"]
    yield ("finish_line", 0, MAX), dict(full, lines=near), sites["empty_lines"]
    yield ("finish_line", MAX, 0), dict(full, lines=near, last_line=7), full
    yield ("finish_line", 0, MAX), dict(full, lines=near, empty_lines=near,
                                       last_word=9), dict(full, last_line=0)


def pack(fields):
    assert fields.keys() <= set(FIELDS)
    return FRAME.pack(*(fields.get(name, 0) for name in FIELDS))


def verify(code: str, cc: str, san: bool):
    """Compile the supplied Nova C library and compare one fresh process per call."""
    if not __debug__ or sys.byteorder != "little":
        raise RuntimeError("requires assertions and little endian")
    caller = driver()
    feed, output, errors = [], [], []
    sites = set()
    with TemporaryDirectory() as work:
        wd = Path(work)
        opts = flags(cc, san)
        for name, source in (("unit", code), ("caller", caller)):
            (wd / (name+".c")).write_text(source)
            run(wd, cc, "-std=c11", *opts, "-DNOVA_CAP=524288",
                "-c", name+".c", "-o", name+".o")
            if san:
                symbols = run(wd, "nm", "-u", name+".o")
                assert "__asan_report_" in symbols and "__ubsan_handle_" in symbols, (cc, name, symbols)
        run(wd, cc, *opts, *(["-no-pie"] if san else []), "unit.o", "caller.o", "-o", "test")
        for call, state, expected in cases():
            name, *args = call
            assert len(args) == API[name]
            header = HEADER.pack(tuple(API).index(name), *args, *([0]*(2-len(args))))
            request = header + pack(state)
            feed.append(request)
            p = sp.run([wd / "test"], input=request, cwd=wd, env=CHECK_ENV,
                       capture_output=True, timeout=10)
            if isinstance(expected, str):
                wanted = (-signal.SIGABRT, b"", f"{expected}: Nova trap: overflow\n".encode())
                sites.add(expected)
                errors.append(p.stderr)
            else:
                wanted = (0, pack(expected), b"")
                output.append(p.stdout)
            actual = p.returncode, p.stdout, p.stderr
            assert actual == wanted, (cc, san, call, state, wanted, actual)
    assert len(feed) == len(set(feed)) and len(sites) == 12
    return dict(cases=len(feed), ok=len(output), traps=len(errors), sites=len(sites),
                driver=digest(caller.encode()), feed=digest(b"".join(feed)),
                reply=digest(b"".join(output)), errors=digest(b"".join(errors)))
