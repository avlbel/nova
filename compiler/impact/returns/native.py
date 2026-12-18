"""Run generated C on the public fixtures. Target and consumer use separate drivers."""
from contextlib import contextmanager
import os
from pathlib import Path
import signal
import subprocess
import tempfile

from nova01 import Compiler
from impact.returns.effects import Trap


def run(text, function, inputs, *, single=False):
    with compiled(text, function) as batch:
        return batch(inputs, single=single)


@contextmanager
def compiled(text, function):
    """Reuse the executable across batches, with fresh processes and stdin."""
    code = Compiler(text).build(library=True)
    driver = r"""
_Static_assert(sizeof(size_t) == 8, "expected 64-bit usize");
int main(void) {
    size_t x;
    while (scanf("%zu", &x) == 1) printf("%zu\n", fn_FUNCTION(x));
    return 0;
}
""".replace("FUNCTION", function)
    flags = []
    if os.getenv("LANE_SANITIZE"):
        flags = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp)/"run"
        subprocess.run(["cc", "-std=c11", "-O2", *flags, "-x", "c", "-", "-o", exe],
                       input=code+driver, cwd=tmp, text=True, timeout=15, check=True)

        def invoke(xs):
            return subprocess.run([exe], cwd=tmp, input="".join(f"{x}\n" for x in xs),
                                  capture_output=True, timeout=10, text=True)

        def batch(inputs, *, single=False):
            if single:
                return {x: invoke([x]) for x in inputs}
            p = invoke(inputs)
            assert p.returncode == 0 and not p.stderr, (p.returncode, p.stderr)
            return dict(zip(inputs, map(int, p.stdout.splitlines()), strict=True))

        yield batch


def check(p, expected):
    if isinstance(expected, Trap):
        record = (-signal.SIGABRT, "", f"{expected.site}: Nova trap: {expected.reason}\n")
    else:
        record = (0, f"{expected}\n", "")
    actual = p.returncode, p.stdout, p.stderr
    assert actual == record, (actual, record)
    return list(actual)
