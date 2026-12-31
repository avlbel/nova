"""Post-trial controls only. Change one argument at a time in the two rejections."""
import json
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from play import ROOT, digest
from judge import data, run, trial


def compare(cli, stream):
    samples = list(data("W", True))
    for seat in ("08", "12"):
        original = (ROOT / "submissions" / f"{seat}-1.nova").read_bytes()
        assert original.count(b", out)") == 3
        for changes in range(4):
            text = original.replace(b", out)", b", &mut out)", changes)
            with TemporaryDirectory() as work:
                source = Path(work) / "candidate.nova"
                source.write_bytes(text)
                for name, tool, opts in (
                        ("A3", [cli, "--stream"], ["--diagnostics=json"]),
                        ("A4", [stream], [])):
                    p = sp.run([*tool, *opts, "--check", source], capture_output=True, timeout=30)
                    assert not p.stdout
                    if changes == 3:
                        assert p.returncode == 0 and not p.stderr
                        exe = Path(work) / name
                        assert not run([*tool, "-o", exe, source])
                        n = trial(exe, samples, all_inputs=True)
                        assert n == 358
                        result = dict(elf=digest(exe.read_bytes()), passed=n)
                    else:
                        result = json.loads(p.stderr)
                        if name == "A3":
                            assert result.pop("source") == str(source) and p.returncode == 1
                            assert result["code"] == "E_MOVE" and result["pos"] == f"{41+2*changes}:5"
                            assert result["related"] == [
                                dict(role="move", pos=f"{40+2*changes}:22", name="out")]
                        else:
                            assert p.returncode == 2 and result["code"] == "B4_PROFILE"
                            assert result["reason"] == "body" and result["pos"] == "39:4"
                    yield dict(seat=seat, replacements=changes, path=name,
                               sha256=digest(text), response=result)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3:
        raise SystemExit("python3 -BS repair.py NOVA NOVA_STREAM")
    for record in compare(*(Path(x).absolute() for x in sys.argv[1:])):
        print(json.dumps(record, sort_keys=True))
