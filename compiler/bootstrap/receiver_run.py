"""Compare B4 on named slices with the full language and a UTF-8 byte model."""
from argparse import ArgumentParser
from collections import Counter
from itertools import product
from pathlib import Path
import resource
import signal
import subprocess as sp
from tempfile import TemporaryDirectory

import arithmetic_check as probe
import emit_check
from subset import check


# Distinguish the place of the first trap in each program.
FUNCTION = "fn f(s:String,lo:usize,hi:usize,i:usize)->usize{\n"
NAMED = FUNCTION + "let x=s.slice_bytes(lo,hi)\nreturn x.byte(i)}"
CHAIN = FUNCTION + "return s.slice_bytes(lo,hi).byte(i)}"
WORDS = ("ab", "", "Жя", "a\0b", "Åb", "🙂a", "字a")
MAIN = """
#include <stdio.h>
#include <stdlib.h>
int main(int argc,char **argv){
    if(argc!=5)return 2;
    NString words[]={""" + ",".join(map(emit_check.c_string, WORDS)) + """};
    size_t x[4];
    for(int i=0;i<4;i++) x[i]=strtoull(argv[i+1],0,10);
    printf("%zu\\n",fn_f(words[x[0]],x[1],x[2],x[3]));
}
"""


def expected(word, lo, hi, i, chain):
    raw = WORDS[word].encode()

    def trap(index, why):
        pos = "2:8" if chain else ("3:8" if index else "2:7")
        return -signal.SIGABRT, b"", f"{pos}: Nova trap: {why}\n".encode()

    if lo > hi or hi > len(raw):
        return trap(False, "string slice bounds")
    try:
        # A zero length slice may also start inside a UTF-8 character.
        raw[:lo].decode()
        raw[:hi].decode()
    except UnicodeDecodeError:
        return trap(False, "UTF-8 boundary")
    if i >= hi - lo:
        return trap(True, "index out of range")
    return 0, f"{raw[lo + i]}\n".encode(), b""


def cases():
    for w, text in enumerate(WORDS):
        ends = (*range(len(text.encode()) + 2), 2**64 - 1)
        for lo, hi, at in product(ends, ends, (0, 1, 2**64 - 1)):
            yield w, lo, hi, at


def verify(kit, cc, san, root):
    source = NAMED.encode()
    body = emit_check.compile_source(kit / "emit", source)
    for cap in (0, len(body), 4194560):
        p = sp.run([kit / "emit", "--diagnostics=json", str(cap)], input=CHAIN.encode(),
                   capture_output=True, timeout=10)
        assert (p.returncode, p.stdout, p.stderr) == (
            2, b"", b'{"code":"B4_PROFILE","reason":"body","pos":"1:4","span":[3,4]}\n'
        )
    assert emit_check.compile_source(kit / "emit", source, cap=len(body)) == body
    emit_check.compile_source(kit / "emit", source, False, len(body) - 1)
    units = [((kit / "prefix.h").read_text() + body, False),
             (check(NAMED), False), (check(CHAIN), True)]
    for n, (unit, chain) in enumerate(units):
        exe = probe.build(root, cc, unit + MAIN, san)
        symbols = sp.check_output(["nm", exe])
        for marker in (b"__asan_init", b"__ubsan_handle_"):
            assert (marker in symbols) == san
        counts = Counter()
        for row in cases():
            actual = probe.observe(exe, list(map(str, row)))
            model = expected(*row, chain)
            assert actual == model, (n, row, actual, model)
            counts[model[2].decode().strip() or "ok"] += 1
        print(cc, san, n, sum(counts.values()), dict(counts), flush=True)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("kit", type=Path)
    parser.add_argument("--cc", choices=("gcc", "clang"), required=True)
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with TemporaryDirectory() as work:
        verify(args.kit.resolve(strict=True), args.cc, args.sanitize, Path(work))
