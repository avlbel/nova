"""Private B4 phase-sharing experiment. Supply a trusted current kit of this profile."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
FLAG = "--diagnostics=json"
CYCLE = b"fn f()->bool{return false && f()}"
OK = b"fn f()->usize{return 42}"


def invoke(exe, raw, *args):
    p = sp.run([exe, *args], input=raw, capture_output=True, timeout=30,
               env={"PATH": "", "ASAN_OPTIONS": "detect_leaks=0"})
    assert p.returncode in (0, 2), (exe, p.returncode, p.stderr[:300])
    if not p.returncode or FLAG not in args:
        assert not p.stderr
    else:
        assert p.stderr.count(b"\n") == 1
        assert set(json.loads(p.stderr)) == {"code", "reason", "pos", "span"}
    assert bool(p.stdout) == (p.returncode == 0)
    return p.returncode, p.stdout, p.stderr


def phase_names(split):
    return ("fn_profile_begin(", "fn_profile_finish(") if split else ("fn_profile_steps(",)


def collect(d, kit, profile, cc, smoke, split=False):
    # The smoke check deliberately skips convergence and uses a single seed.
    if smoke:
        script = """
        source "./${1}_sources.sh"
        "${1}_sources" "$2"
        if [[ $6 == split ]]; then
            source ./split_sources.sh
            split_sources "$2"
        else
            source ./unify_sources.sh
            unify_sources "$2"
        fi
        """
    else:
        script = """
        source ./variant_chain.sh
        b4_stage_variant "$1" "$4" "$3/emit" "$2" "$3/prefix.h" "$5" "$6"
        """
    series = str(int((kit/"check-series").is_file()))
    sp.run(["bash", "-euo", "pipefail", "-c", script, "unify", profile, d, kit, cc, series,
            "split" if split else "unified"],
           cwd=HERE, check=True, timeout=240)
    driver = (d/"emit_driver.c").read_text()
    assert all(s in driver for s in (*phase_names(split), "fn_profile_accept("))
    for old in ("fn_index_names(", "fn_parse_file(", "fn_signatures(", "fn_bind_names(",
                "fn_call_ranges(", "fn_visit_plan(", "fn_check_profile("):
        assert old not in driver
    assert (d/"prefix.h").read_bytes() == (kit/"prefix.h").read_bytes()
    if not smoke:
        sp.run(["sha256sum", "--check", "--strict", "--quiet", "SHA256SUMS"], cwd=d/"kit", check=True)
        for name in ("check", "prefix.h", "c11.sh", *(["check-series"] if series=="1" else [])):
            assert (d/"kit"/name).read_bytes() == (kit/name).read_bytes(), name


def candidate(d, seed, cc, source, tag, split, sanitize=False):
    status, body, _ = invoke(seed, source, FLAG)
    assert not status and all(s.encode() in body for s in phase_names(split))
    (d/"lexer.c").write_bytes((d/"prefix.h").read_bytes()+body)
    exe = d/tag
    flags = ["-O0"]
    if sanitize:
        flags = ["-O1", "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                 "-fno-omit-frame-pointer", "-no-pie"]
        if cc=="clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
    sp.run([cc, "-std=c11", "-fPIC", "-DEMIT_RECORDS=1", "-DEMIT_MODE=13", *flags,
            "-I", d, "-I", HERE, "emit_driver.c", "-o", exe], cwd=d, check=True, timeout=180)
    if sanitize:
        symbols = sp.check_output(["nm", exe])
        assert b"__asan_report_" in symbols and b"__ubsan_handle_" in symbols
    return exe


def audit(d, args):
    kit = args.kit.resolve(strict=True)
    seed = kit/"emit"
    collect(d, kit, args.profile, args.cc, args.smoke, args.split)
    source = (d/"generator.nova").read_bytes()
    assert len(source)<=131072
    check = (d/"check.nova").read_bytes()
    if args.smoke:
        exe = candidate(d, seed, args.cc, source, "smoke", args.split)
    else:
        exe = d/"kit"/"emit"
    programs = [exe]
    if args.sanitize:
        programs.append(candidate(d, exe, args.cc, source, "instrumented", args.split, True))

    def compare(raw, *options, status=None, reason=None, oracle=None):
        expected = invoke(seed, raw, *options)
        if status is not None:
            assert expected[0]==status, (raw[:80], expected[2])
        if reason is not None:
            assert json.loads(expected[2])["reason"]==reason
        if oracle is not None:
            assert expected[2]==oracle, (raw[:80], expected[2], oracle)
        for program in programs:
            assert invoke(program, raw, *options) == expected, (program, raw[:90], options)

    probes = [
        (OK, (), 0, None), (OK, (FLAG,), 0, None), (OK, (FLAG, "0"), 2, "generation"),
        (b"", (FLAG,), 2, "no_declarations"), (CYCLE, (), 2, None),
        (CYCLE, (FLAG, "0"), 2, "recursive_call"), (b"\xf0\x9f", (FLAG,), 2, "utf8"),
        (OK.ljust(131072), (FLAG,), 0, None), (OK.ljust(131073), (FLAG,), 2, "size"),
        (check, (FLAG,), 0, None), (source, (FLAG,), 0, None),
    ]
    for raw, opts, status, reason in probes:
        compare(raw, *opts, status=status, reason=reason)
    print(args.profile, args.cc, len(source), sha256(source).hexdigest(),
          len(programs), "x", len(probes), "probes", flush=True)
    if args.smoke:
        return

    import fixed_diagnostics
    oracle = d/"oracle"
    fixed_diagnostics.prepare(oracle)
    for i in range(242):
        raw = (oracle/f"{i}.nova").read_bytes()
        reply = (oracle/f"{i}.json").read_bytes()
        compare(raw, FLAG, oracle=reply)
    # A classification deliberately changed in the Nova phase controller
    # must be visible to the emitter, not overwritten by the old C path.
    marker = b"return state(26, step.at)"
    assert source.count(marker)==1
    changed = source.replace(marker, b"return state(25, step.at)")
    control = candidate(d, exe, args.cc, changed, "changed", args.split)
    before = json.loads(invoke(exe, CYCLE, FLAG)[2])
    after = json.loads(invoke(control, CYCLE, FLAG)[2])
    assert before["code"]=="B4_CYCLE" and after==dict(before, code="B4_PROFILE", reason="signature")
    assert invoke(control, OK, FLAG)==invoke(exe, OK, FLAG)
    print("ok", len(programs), "x 242 oracle, control", before["code"], after["code"],
          "emit", sha256(exe.read_bytes()).hexdigest())


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("kit", type=Path)
    parser.add_argument("--cc", choices=("gcc","clang"), default="gcc")
    parser.add_argument("--profile", choices=("owner","counter"), default="owner")
    parser.add_argument("--split", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--smoke", action="store_true")
    mode.add_argument("--sanitize", action="store_true")
    options = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    with TemporaryDirectory() as work:
        audit(Path(work), options)
