"""Verify installed B4 inputs and early failures without compiling or executing a seed."""
from collections import Counter
from itertools import product
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory

from pair_bound import bounded
from pair_stage import tree
from series_install import HERE, TOOLS

SCRIPTS = HERE / "dual-shell"

# All seven local and seven emission anchors in the two owner_sources awk passes.
# Match whole physical lines by a unique prefix, including significant indentation.
COMMON = {
    "locals.nova": (
        "    let updates = mode >= 3",
        "                if lhs.kind != 1 { return lhs }",
        "                if row.kind == 15 { row.at = nodes[row.at].at }",
        "            if targets[s.at + 1] != s.at + 2",
        "            var ok = true",
        "                        if !scalar_shape(text, &tokens, statement,",
        "            if ok {",
    ),
    "emit.nova": (
        "    var j: usize = 0",
        "        var parent: usize = 0",
        "                if j == outer.finish {",
        "                if s.kind == 7 || s.kind == 8 {",
        "            if s.one == 0 {",
        '                    if !append_c(&mut out, cap, "return ")',
        '        if !append_c(&mut out, cap, "}\\n")',
    ),
}


def inputs(root, source, env):
    ref = bounded(root / "trial")
    stock = tree(root / "stock", "before")
    for name in ("owner_sources.sh", "owner_emit.nova"):
        fresh = (source / name).read_bytes()
        assert fresh == (ref / name).read_bytes() != (stock / name).read_bytes(), name

    def compare(script, *args):
        return sp.check_output(["bash", SCRIPTS / script, *args], env=env, timeout=30)

    match = root / "match"
    result = compare("compare.sh", ref, source, match)
    # Pin both old generators and discard's checker independently of shared inputs.
    assert result.splitlines()[:5] == (SCRIPTS / "first-test.txt").read_bytes().splitlines()[:5]
    for mode, count in (("base", 3), ("discard", 6), ("owner", 9),
                        ("counter", 11), ("reset_count", 12)):
        out = match / (mode + " candidate")
        assert len(list(out.iterdir())) == count
        if mode in ("base", "discard"):
            folder = root / (mode + " #402")
            folder.mkdir()
            script = ("source ./b4_sources.sh; b4_collect_inputs \"$1\"" if mode == "base"
                      else "source ./discard_sources.sh; discard_sources \"$1\"")
            sp.run(["bash", "-euc", script, mode, folder], cwd=stock, env=env,
                   check=True, timeout=10)
            assert {p.name: p.read_bytes() for p in folder.iterdir()} == {
                p.name: p.read_bytes() for p in out.iterdir()}
        else:
            raw = out / ("owner-raw.nova" if mode == "owner" else "unpacked.nova")
            stripped = b"".join(b"\n" if line.lstrip(b" \t").startswith(b"//") else line
                               for line in raw.read_bytes().splitlines(keepends=True))
            assert stripped == (out / "generator.nova").read_bytes()
        for name in ("check.nova", "generator.nova"):
            if mode != "base" or name == "generator.nova":
                assert 0 < (out / name).stat().st_size <= 131072, (mode, name)
    print("5 profiles, 41 files equal; 9 lower-profile files retained from #402")

    # Four split combinations before --pack-columns, which requires an actual seed.
    rows = compare("matrix.sh", source, root / "current matrix")
    assert rows == compare("matrix.sh", ref, root / "reference matrix")
    expected = {f"{family}-{mode}-e{e}c{c}-{name}.nova" for family, mode, e, c, name
                in product(("plain", "shrink"), ("owner", "counter"), (0, 1), (0, 1),
                           ("generator", "check"))}
    assert len(rows.splitlines()) == len(expected) == 32
    assert {row.split()[1] for row in rows.decode().splitlines()} == expected
    print("32 source hashes equal after optional array and phase transformations")
    return match / "owner candidate/prefix.h"


def failures(root, source, prefix, env):
    seed = root / "seed"
    seed.mkdir()
    marker = root / "calls"
    env = dict(env, CALLS=str(marker))
    for name in ("emit", "check"):
        path = seed / name
        path.write_text('#!/usr/bin/env bash\necho "${0##*/}" >> "$CALLS"\nexit 93\n')
        path.chmod(0o700)
    shutil.copyfile(prefix, seed / "prefix.h")
    output = root / "destination"
    output.mkdir()
    dest = output / "new kit"
    flags = ["--array-shrink", "--with-series", "--split-steps", "--split-check", "--pack-columns"]
    commands = {
        "base": ["build_b4.sh", "--seed", seed / "emit"],
        "discard": ["build_discard.sh", seed],
        "series": ["build_series_check.sh", "--array-shrink", "--split-check",
                   "--local", "--brief", seed],
        "reset": ["build_reset_count.sh", seed],
    }
    for profile in ("owner", "counter"):
        cmd = ["build_b4.sh", "--profile", profile, "--seed", seed / "emit"]
        commands[profile] = cmd
        commands[profile + "+"] = cmd + flags
    all_pairs = ("owner", "counter", "owner+", "counter+", "series", "reset")
    extended = ("owner+", "counter+")
    counts = Counter()

    def probe(group, status, reason):
        for label in group:
            marker.write_bytes(b"")
            p = sp.run(["bash", *commands[label], dest], cwd=source, env=env,
                       capture_output=True, timeout=10)
            calls = marker.read_bytes()
            observed = p.returncode, p.stdout, calls
            assert observed == (status, b"", b"emit\n" if status == 93 else b""), (
                label, reason, observed, p.stderr)
            assert not list(output.iterdir()), (label, reason)
            counts[status] += 1

    def damage(name, anchor, group):
        path = source / name
        raw = path.read_bytes()
        lines = raw.splitlines(keepends=True)
        index, = [i for i, line in enumerate(lines) if line.startswith(anchor.encode())]
        try:
            for n in (0, 2):
                path.write_bytes(b"".join(lines[:index] + [lines[index]] * n + lines[index + 1:]))
                probe(group, 2, (name, anchor, n))
        finally:
            path.write_bytes(raw)

    probe(commands, 93, "before")
    for name, anchors in COMMON.items():
        for anchor in anchors:
            damage(name, anchor, all_pairs)
    assert counts[2] == 14 * 2 * len(all_pairs)
    for name, anchor, group in (
        ("emit.nova", "            var wrap = true", ("counter", "counter+", "reset")),
        ("emit.nova", "            let push = mode >= 12", (*extended, "series")),
        ("native_check.nova", "    let plan = CallBudget ", (*extended, "series")),
        ("emit_driver.c", "static int compile(", extended),
        ("split_body.c", "    S_Step step = fn_profile_begin(", (*extended, "series")),
        ("native_check_driver.c", "    int status = fn_profile_accept(", (*extended, "series")),
    ):
        damage(name, anchor, group)

    for name, group in (("first_forward.nova", all_pairs), ("dual_site.nova", all_pairs),
                        ("owner_emit.nova", all_pairs), ("pack_owner.sh", all_pairs),
                        ("column_pack.sh", extended)):
        saved = (source / name).rename(root / name)
        try:
            probe(group, 1, name)
            probe(("base", "discard"), 93, name)
        finally:
            saved.rename(source / name)
    # Historical transforms are never required in the installed source bundle.
    for name in ("owner_order.nova", "receiver_path.nova"):
        (source / name).rename(root / name)
    probe(commands, 93, "restored")
    assert counts == {2: 202, 1: 26, 93: 26}, counts
    print("rejected before seed", counts[2], "anchor mutations,", counts[1],
          "missing files; seed controls", counts[93])


def run(root, candidate):
    tools = root / "tools"
    tools.mkdir()
    for name in TOOLS.split():
        if name not in ("gcc", "clang", "as", "ld"):
            (tools / name).symlink_to(shutil.which(name))
    env = {"LC_ALL": "C", "PATH": str(tools)}
    assert not any(shutil.which(s, path=env["PATH"])
                   for s in ("python", "python3", "git", "gcc", "clang"))
    # Collect and mutate only in this private, non-Python copy.
    source = root / "bootstrap"
    source.mkdir()
    for ext in ("sh", "nova", "h", "c"):
        for path in candidate.glob("*." + ext):
            shutil.copyfile(path, source / path.name)
    shutil.copyfile(candidate.parent / "runtime01.h", root / "runtime01.h")
    prefix = inputs(root, source, env)
    failures(root, source, prefix, env)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions enabled")
    with TemporaryDirectory() as work:
        run(Path(work), HERE)
