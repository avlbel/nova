"""Negative control for the deliberately coordinate-free AST comparison."""
import signal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from impact.compare import compare, snapshot
from impact.study import cli
from nova01 import Compiler
from test_effects01 import trapped
from test_native01 import execute

SOURCE = """fn divide(d: usize) -> usize {
    return 10 / d
}
fn relay(d: usize) -> usize { return divide(d) }
"""


def check():
    texts = (SOURCE, SOURCE.replace("    return 10", "    // input\n    return 10"))
    snaps = list(map(snapshot, texts))
    diff = compare(*snaps)
    assert diff["status"] == "compared" and not diff["review"] and not diff["facts"]
    for line, (text, snap) in enumerate(zip(texts, snaps), 2):
        cli(text, snap)
        code = Compiler(text).build(True)
        execute(code, "int main(void){return fn_divide(2)!=5 || fn_relay(2)!=5;}")
        for fn in ("divide", "relay"):
            status, diagnostic = trapped(code, f"fn_{fn}(0)")
            assert status == -signal.SIGABRT
            assert diagnostic == f"{line}:12: Nova trap: zero divisor\n".encode()
            print(fn, status, diagnostic.decode().strip())


if __name__ == "__main__":
    check()
