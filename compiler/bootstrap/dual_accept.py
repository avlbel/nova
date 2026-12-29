"""Cross-check collected inputs and test failed B4 installations before the seed runs."""
from collections import Counter
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory

from dual_stage import HERE, stage
from series_install import TOOLS


def run(root, *, front=False):
    from front_stage import original as stock, stage as prefix
    candidate = HERE if front else stock(root/"stock")
    order_file = "first_forward.nova" if front else "owner_order.nova"
    # This independent reference is the pre-installation Python transformation.
    reference = (prefix if front else stage)(root/"historical")
    tools = root/"tools"
    tools.mkdir()
    for name in TOOLS.split():
        (tools/name).symlink_to(shutil.which(name))
    env = {"LC_ALL":"C", "PATH":str(tools)}
    prior = HERE/"dual-shell"
    for script, args, expected in (
        ("compare.sh", [reference, candidate, root/"match"], "first-test.txt"),
        ("matrix.sh", [candidate, root/"matrix"], "matrix.txt"),
    ):
        result = sp.check_output(["bash", prior/script, *args], env=env, timeout=30)
        if front:
            if script == "compare.sh":
                # Both lower profiles must also retain the #397 fingerprints.
                assert result.splitlines()[:5] == (prior/expected).read_bytes().splitlines()[:5]
            else:
                target = root/"matrix-trial"
                assert result == sp.check_output(["bash", prior/script, reference, target],
                                                 env=env, timeout=30)
        else:
            assert result == (prior/expected).read_bytes()
        print(script, "prefix" if front else expected, "ok")

    source = root/"bootstrap"
    source.mkdir()
    for suffix in ("*.sh", "*.c", "*.h", "*.nova"):
        for path in candidate.glob(suffix):
            shutil.copyfile(path, source/path.name)
    shutil.copyfile(HERE.parent/"runtime01.h", root/"runtime01.h")
    seed = root/"seed"
    seed.mkdir()
    for name in ("emit", "check"):
        path = seed/name
        path.write_text("#!/usr/bin/env bash\necho 'called seed' >&2\nexit 93\n")
        path.chmod(0o700)
    shutil.copyfile(root/"match/owner candidate/prefix.h", seed/"prefix.h")
    dest = root/"tmp final"
    commands = [
        ["build_b4.sh", "--profile", "owner", "--seed", seed/"emit"],
        ["build_b4.sh", "--profile", "counter", "--with-series", "--split-steps",
         "--array-shrink", "--pack-columns", "--split-check", "--seed", seed/"emit"],
        ["build_series_check.sh", "--array-shrink", "--split-check", "--local", "--brief", seed],
        ["build_reset_count.sh", seed],
    ]
    lower = [["build_b4.sh", "--seed", seed/"emit"], ["build_discard.sh", seed]]
    counts = Counter()

    def probe(group, expected):
        for command in group:
            run = sp.run(["bash", *command, dest], cwd=source, capture_output=True, env=env, timeout=10)
            assert run.returncode == expected and not run.stdout, (command,run)
            assert (b"called seed" in run.stderr) == (expected == 93)
            assert not dest.exists() and not list(root.glob(".nova-*"))
            counts[expected] += 1

    probe(commands+lower, 93)
    current = source/"locals.nova"
    original = current.read_text()
    for line in ("    let updates = mode >= 3", "                if lhs.kind != 1 { return lhs }",
                 "                if row.kind == 15 { row.at = nodes[row.at].at }"):
        assert original.count(line+"\n") == 1
        for keep in (0, 2):
            current.write_text(original.replace(line+"\n", (line+"\n")*keep))
            probe(commands, 2)
    current.write_text(original)
    for name in (order_file, "dual_site.nova", "receiver_path.nova"):
        saved = (source/name).rename(root/name)
        probe(commands, 93 if name == "receiver_path.nova" else 1)
        probe(lower, 93)
        saved.rename(source/name)
    if front:
        # The old dependency helper is present only for historical replays.
        (source/"owner_order.nova").rename(root/"owner_order.nova")
        probe(commands, 93)
    assert counts == {93:20 if front else 16, 2:24, 1:8}
    print("seed controls", counts[93], "bad anchors", counts[2], "absent sources", counts[1])


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    with TemporaryDirectory() as work:
        run(Path(work))
