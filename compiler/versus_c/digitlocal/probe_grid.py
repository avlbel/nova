"""Driver sensitivity to late errors. No interval clocks or application timings."""
from pathlib import Path
import signal
from struct import pack
import subprocess as sp
from tempfile import TemporaryDirectory

import grid_time as grid

MOCK = r"""
#include <stdint.h>
#include <stddef.h>

void solve(const void *words, size_t n, int64_t *out) {
    const int32_t *p = words;
    static size_t calls;
    ++calls;
    for (int i = 0; i != 5; ++i) out[i] = 0;
    if (n && calls == 65537) {
        if (p[0] == 1) out[4] = 42;
        if (p[0] == 2) out[5] = 0;
        if (p[0] == 3) ((int32_t *)words)[1] = 0;
    }
}
"""


def verify(tmp):
    (tmp / "probe.c").write_text(MOCK)
    app = tmp / "probe"
    for cc in grid.rt.CC:
        sp.run([cc, *grid.rt.FLAGS, "-DWIDTH=2", grid.DRIVER, "probe.c", "-o", app],
               cwd=tmp, check=True, timeout=30)
        for tag in range(4):
            pkt = pack("<QQ5qii", 1, 0, *([0]*5), tag, 1)
            p = sp.run([app], input=pkt, capture_output=True, timeout=15)
            assert p.returncode == (-signal.SIGABRT if tag else 0)
            assert p.stdout == (b"" if tag else bytes(16))
        for bad in (pkt[:8] + pack("<Q", 2) + pkt[16:], pkt[:-1], pkt+b"x"):
            p = sp.run([app], input=bad, capture_output=True, timeout=15)
            assert p.returncode == 2 and not p.stdout
        print(cc, "correct 1 late errors 3 malformed packets 3")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    with TemporaryDirectory() as work:
        verify(Path(work))
