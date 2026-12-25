"""Audit the --members profile against the measured hosts and real batch commands."""

from argparse import ArgumentParser
from pathlib import Path
import subprocess as sp
import sys
import tempfile

import emit_host
import host
import install_check
import member_cases
import member_cli
import snapshot_cli
import snapshot_install
import snapshot_ref


def conflicts(root):
    flags = (*snapshot_install.FLAGS, "snapshots")
    for flag in flags:
        folder = root / flag
        cmd = [sys.executable, "-S", emit_host.__file__, folder, "--members", "--" + flag]
        p = sp.run(cmd, capture_output=True, timeout=30)
        assert p.returncode == 2 and b"--members" in p.stderr and not folder.exists(), flag
        try:
            emit_host.build(folder, members=True, **{flag: True})
        except ValueError:
            assert not folder.exists()
        else:
            raise AssertionError(flag)
    print("conflicts CLI and API", len(flags), flush=True)


def check_ir(folders):
    sensor = snapshot_cli.HERE.parent / "versus_c/integration/sensor.nova"
    flags = ["--library", "--emit-c", "--opt-ir", "--ir-split", "--ir-fusion", "stream"]
    outputs = set()
    for key, folder in folders.items():
        cmd = [sys.executable, "-S", folder / "nova01.py"]
        p = sp.run([*cmd, *flags, sensor], capture_output=True, timeout=30)
        assert not p.returncode and not p.stderr and p.stdout, (key, p.stderr[-500:])
        outputs.add(p.stdout)
        p = sp.run([*cmd, "--members", "--check", sensor], capture_output=True, timeout=30)
        assert p.returncode == 2 and b"--members" in p.stderr and not p.stdout, key
    assert len(outputs) == 1
    print("sensor C bytes", len(outputs.pop()), flush=True)


def check(root, exact):
    conflicts(root)
    ref = install_check.read("member-results")["builds"]
    folders = {}
    for key in snapshot_cli.KEYS:
        folder = folders[key] = root / key
        if key == "python":
            host.build(folder, None)
        else:
            variant, cc = key.split("-")
            flag = "--snapshots" if variant == "old" else "--members"
            cmd = [sys.executable, "-S", emit_host.__file__, folder, "--cc", cc, flag]
            sp.run(cmd, check=True, stdout=sp.PIPE, timeout=180)
        same = install_check.verify(folder, ref[key])
        print(key, "all" if same else "except emit", flush=True)
        if exact:
            assert same, key

    check_ir(folders)
    inputs = member_cases.controls()
    extra = [
        ("two.nova", inputs[0], "ok"),
        ("different.nova", member_cases.mixed(2), "ok"),
        ("field.nova", snapshot_ref.example("if let x=a[h]{return x.missing}"), "E_TYPE"),
        ("key.nova", inputs[1], "E_TYPE"),
        ("moved.nova", inputs[2], "E_MOVE"),
        ("shadow.nova", inputs[3], "E_TYPE"),
        ("unknown.nova", inputs[4], "E_UNKNOWN"),
        ("nested.nova", member_cases.nested(), "ok"),
    ]
    snapshot_install.requests(
        root, folders, base=member_cli.BASE, extra=extra,
        counts={"ok": 79, "E_TYPE": 33, "E_UNKNOWN": 11, "E_SYNTAX": 2},
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    opt.add_argument("--exact", action="store_true")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        check(Path(work), args.exact)
