"""Cross real Nova 0.1 CLI outputs with an aliased source in a temporary tree."""

from collections import Counter
import os
from pathlib import Path
import subprocess as sp
import tempfile

from detach_check import PYTHON, sources
from verify import NOVA


def invoke(tmp, flags, mode, dest=None):
    cmd = [PYTHON, "-BS", NOVA, *flags, mode, "input.nova"]
    if dest is not None:
        cmd.extend(["-o", dest])
    result = sp.run(
        cmd, cwd=tmp, capture_output=True, timeout=60, env=dict(os.environ, PATH="")
    )
    assert b"Traceback" not in result.stderr, (cmd, result.stderr[:300])
    return result.returncode, result.stdout, result.stderr


def verify(tmp):
    source = tmp / "input.nova"
    alias = tmp / "hard link"
    via = tmp / "link to hard link"
    out = tmp / "separate output"
    source.touch()
    alias.hardlink_to(source)
    via.symlink_to(alias.name)
    counts = Counter()
    for name, library, text in sources():
        source.write_text(text, encoding="utf-8")
        original = source.read_bytes()
        for backend in ("c11", "opt-ir", "llvm"):
            flags = ["--library"] if library else []
            if backend == "opt-ir":
                flags.append("--opt-ir")
            elif backend == "llvm":
                flags.extend(["--backend", "llvm"])
            native = backend == "llvm"
            for mode in ("--inspect", "--emit-llvm" if native else "--emit-c"):
                key = name, library, backend, mode
                out.write_bytes(b"keep")
                rc, data, err = invoke(tmp, flags, mode)
                assert rc in (0, 1) and (bool(data), bool(err)) == (rc == 0, rc == 1), (
                    key
                )
                assert invoke(tmp, flags, mode, out) == (rc, b"", err), key
                assert out.read_bytes() == (b"keep" if rc else data), key
                # C diagnoses an invalid source before checking destinations.
                # LLVM checks the destination before building the graph.
                for path in (alias, via):
                    result = invoke(tmp, flags, mode, path)
                    if rc and not native:
                        assert result == (rc, b"", err), key
                        counts[backend, "source"] += 1
                    else:
                        assert result[:2] == (2, b"") and result[2].endswith(
                            b"would overwrite source\n"
                        ), key
                        counts[backend, "collision"] += 1
                    assert (
                        via.is_symlink()
                        and alias.samefile(source)
                        and via.samefile(source)
                    ), key
                    assert source.read_bytes() == original, key
                counts[backend, "ordinary"] += 1
    for key, count in sorted(counts.items()):
        print(*key, count)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    with tempfile.TemporaryDirectory() as root:
        verify(Path(root))
