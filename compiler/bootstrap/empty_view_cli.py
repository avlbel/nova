"""Recheck string users on the post-fix C11 header and both complete builds."""

from pathlib import Path
import tempfile

import audit_cli
import host
import places_check
import whole_host


def jobs():
    sources = (
        "fn f(s:String)->String{return s.slice_bytes(0,0)}",
        "fn f(s:String)->String{return s.slice(0,0)}",
        'fn f()->usize{return "Я".slice_bytes(0,2).len}',
        "fn f(s:String)->usize{return s.slice_bytes(true,0).byte_len}",
        places_check.SOURCE,
        "fn f(i:i32)->i32{return i+1}",
    )
    for i, source in enumerate(sources):
        for command in audit_cli.COMMANDS:
            for diag in (0, 1):
                yield ("slice", i, -1), source.encode(), command, diag


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        runs = [host.build(root / "python", None)]
        for cc in ("gcc", "clang"):
            runs.append(whole_host.build(root / cc, cc))
        audit_cli.audit(root, False, 0, 1, 0, None, runs, jobs())
