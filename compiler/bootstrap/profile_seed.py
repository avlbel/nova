"""Reissue the initial B4 C through a private profile and rebuild the B5 kits."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile

import emit_check
import emit_host
import member_coverage
import method_cli
import result_sites
import verify

HERE = Path(__file__).resolve().parent
COMPILERS = ("gcc", "clang")


def cli(folder, name, *flags):
    return sp.run([sys.executable, "-S", folder / "nova01.py", "--library", "--diagnostics=json",
                   *flags, name], cwd=name.parent, capture_output=True, timeout=90)


def inputs(root):
    sp.run(["bash", "-ec", 'source ./b4_sources.sh; b4_collect_inputs "$1"', "inputs", root],
           cwd=HERE, check=True)
    name = root / "generator.nova"
    text = name.read_text()
    assert text == emit_check.program()
    code = verify.check(text).encode()
    failed = root / "broken.nova"
    failed.write_text(text + "\nfn seed_error(){missing()}\nfn seed_later(){later()}\n")
    replies = []
    for path in name, failed:
        for option in (("--emit-c",), ("--inspect", "--compact-json")):
            r = cli(HERE.parent, path, *option)
            if path == name:
                assert r.returncode == 0 and not r.stderr
                if option[0] == "--emit-c":
                    assert r.stdout == code
                else:
                    assert json.loads(r.stdout)
            else:
                assert r.returncode == 1 and not r.stdout
                error = json.loads(r.stderr)
                assert error["code"] == "E_UNKNOWN" and error["pos"] == f"{text.count(chr(10)) + 2}:17"
            replies.append((path, option, r))
    print("input", name.stat().st_size, sha256(name.read_bytes()).hexdigest())
    print("initial C", len(code), sha256(code).hexdigest())
    print("inspect", len(replies[1][2].stdout), sha256(replies[1][2].stdout).hexdigest())
    return text, replies


def measure(study, folder, text, cc):
    data = (json.dumps(text) + "\n").encode()
    (expected, _), = member_coverage.execute(HERE.parent, data)
    (reply, events), = member_coverage.execute(folder, data, "origins")
    assert expected == reply and reply[0] == "ok"
    ref = study.fields.Reference(text)
    counts, _, _ = result_sites.observed(ref, events)
    kinds, _ = member_coverage.initializers(ref)
    assert counts["requests"] == 1528 and counts["sites"] == 960
    if study is not method_cli.study:
        assert counts["new"] == 960
        if study.previous is method_cli.study:
            assert counts["old"] == 900 and counts["literal"] == 54 and counts["element"] == 6
        else:
            assert counts["old"] == 960 and not counts["touched"]
        control = folder.parent / ("control-" + cc)
        study.control.build(control, cc)
        (old, prior), = member_coverage.execute(control, data, "origins")
        assert old == reply
        assert prior == [[*event[:-1], ref.before[event[0]]] for event in events]
        print(cc, "matched", len(prior), sha256(json.dumps(prior).encode()).hexdigest())
        print(cc, "added", counts["literal"], counts["element"])
    seen, missed = {}, Counter()
    for event in events:
        at, owner, _, _, form, use, target = event
        if at in seen:
            assert seen[at] == event
            continue
        seen[at] = event
        if not target:
            if form == "id":
                decl = ref.targets[use] - 1
                assert decl >= 0
                form = kinds.get(decl, ref.roles[decl])
            missed[owner, form] += 1
    assert counts["sites"] == counts["new"] + sum(missed.values())
    print(cc, "generator", counts["requests"], counts["sites"], counts["new"],
          sha256(json.dumps(events).encode()).hexdigest())
    for key, n in sorted(missed.items()):
        print(cc, "lookup", *key, n)
    return events, missed


def issue(study, root, cc, text, replies):
    folder = root / ("host-" + cc)
    study.candidate.build(folder, cc)
    observation = measure(study, folder, text, cc)
    outputs = []
    for path, option, reference in replies:
        r = cli(folder, path, *option)
        assert (r.returncode, r.stdout, r.stderr) == (
            reference.returncode, reference.stdout, reference.stderr), (option, r.stderr[:240])
        outputs.append(r)
    error = json.loads(outputs[2].stderr)
    print(cc, "refused", error["code"], error["pos"])
    # The actual emitted C from this installation is used as the new seed.
    return folder, observation, outputs[0].stdout.decode()


def build_seed(root, cc, code, sources, sanitize):
    sub = root / ("initial-" + cc + ("-san" if sanitize else ""))
    sub.mkdir()
    exe = emit_host.native(sub, cc, sanitize, code, records=True, mode=13)
    if sanitize:
        binary = exe.read_bytes()
        assert b"__asan_" in binary and b"__ubsan_" in binary
    for module, expected in sources:
        actual = emit_check.compile_source(exe, module).encode()
        assert actual == expected
        emit_check.compile_source(exe, module, ok=False, cap=0)
    print(cc, "verified initial C", "sanitized" if sanitize else "normal", flush=True)
    return exe


def kits(root, cc, seeds, sources):
    reference = None
    for label, seed in (("normal", None), *seeds.items()):
        kit = root / ("kit-" + cc + "-" + label)
        args = ["--seed", seed] if seed else []
        sp.run(["bash", "build_b4.sh", "--cc", cc, *args, kit], check=True, cwd=HERE, timeout=240)
        sp.run(["sha256sum", "--quiet", "--strict", "-c", "SHA256SUMS"], cwd=kit, check=True)
        files = [(kit / name).read_bytes() for name in ("emit", "prefix.h", "c11.sh", "SHA256SUMS")]
        if reference is None:
            reference = files
        assert files == reference
        for module, expected in sources:
            cmd = ["bash", kit / "c11.sh", "--diagnostics=json"]
            ok = sp.run(cmd, input=module, capture_output=True, timeout=60)
            assert not ok.returncode and not ok.stderr and ok.stdout == files[1] + expected
            failed = sp.run([*cmd, "--capacity=0"], input=module, capture_output=True, timeout=60)
            assert failed.returncode == 2 and not failed.stdout
            assert json.loads(failed.stderr)["code"] == "B4_EMIT"
        print(cc, label, sha256(files[0]).hexdigest(), sha256(files[3]).hexdigest(), flush=True)


def check(root, study, smoke=False):
    text, replies = inputs(root)
    seeds, previous = {}, None
    for cc in COMPILERS[:1] if smoke else COMPILERS:
        folder, observation, code = issue(study, root, cc, text, replies)
        generator = (folder / "definitions.c").read_bytes()
        parser = (folder / "parser.c").read_bytes()
        prefix = (root / "prefix.h").read_bytes()
        assert prefix + generator == (folder / "bootstrap.c").read_bytes()
        assert parser.startswith(prefix)
        sources = [(text.encode(), generator), (study.module().encode(), parser[len(prefix):])]
        if previous is not None:
            assert previous == (observation, sources)
        previous = observation, sources
        seeds[cc] = build_seed(root, cc, code, sources, False)
        if not smoke:
            build_seed(root, cc, code, sources, True)
    if not smoke:
        for module, body in sources:
            full = prefix + body
            print("output", len(module), len(full), sha256(full).hexdigest())
        for cc in COMPILERS:
            kits(root, cc, seeds, sources)
    return observation[1]


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    opt.add_argument("--smoke", action="store_true")
    variant = opt.add_mutually_exclusive_group()
    variant.add_argument("--records", action="store_true", help="use the record literal and element profile")
    variant.add_argument("--direct-copies", action="store_true", help="include one copy of calls and literals")
    args = opt.parse_args()
    study = method_cli.study
    if args.records:
        import record_cli
        study = record_cli.study
    elif args.direct_copies:
        import direct_cli
        study = direct_cli.study
    with tempfile.TemporaryDirectory() as work:
        gaps = check(Path(work), study, args.smoke)
        if args.records or args.direct_copies:
            assert not gaps
        else:
            assert gaps == {("Inference", "var/record"): 54, ("Stmt", "var/id"): 6}
