"""Reproduce the v0.9.0 representability/bridge boundary before timing."""

from pathlib import Path
import subprocess as sp
import tempfile

from batch import ZED_FLAGS


def probe(root, name, ty, message):
    folder = root / name
    folder.mkdir()
    decl = "struct Batch { a: u64, b: u64 }\n" if ty == "Batch" else ""
    src = decl + f'@export("c")\nfn_work(xs: {ty}) -> {ty} = xs;\n'
    (folder / "work.zed").write_text(src)
    lib = folder / "libwork.a"

    def run(*args):
        return sp.run(["zedc", *args], cwd=folder, capture_output=True, timeout=90, text=True)

    header = run("abi", "dump", "--header", "work.zed")
    result = run("build", "work.zed", *ZED_FLAGS, "-o", lib)
    if message:
        assert result.returncode == 1 and message in result.stderr, (name, result)
        assert not lib.exists()
    else:
        assert result.returncode == 0 and lib.is_file()
    if message == TYPE:
        assert header.returncode == 1 and TYPE in header.stderr
    else:
        assert header.returncode == 0 and "work_fn_work(" in header.stdout, header
    print(name, "header", header.returncode, "library", result.returncode)


TYPE = "E_FFI_UNREPRESENTABLE_TYPE"
BRIDGE = "unsupported C-library bridge parameter"


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    with tempfile.TemporaryDirectory() as work:
        for name, ty, message in (
            ("vec", "Vec(u64)", TYPE),
            ("dynamic", "[u64]", TYPE),
            ("fixed", "[u64; 4]", BRIDGE),
            ("pair", "Batch", BRIDGE),
            ("ptr", "Ptr(u64)", None),
        ):
            probe(Path(work), name, ty, message)
