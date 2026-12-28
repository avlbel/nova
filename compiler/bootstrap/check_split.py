"""Private standalone two-phase B4 checks. Supply trusted current kits with series."""
from argparse import ArgumentParser
import json
from pathlib import Path
import subprocess as sp
from time import perf_counter_ns

from native_series_check import isolated
from native_time import stamp
from series_replay import HERE, TAGS


SCRIPT = r"""
profile=$1 cc=$2 root=$3 kit=$4
source "./${profile}_sources.sh"
"${profile}_sources" "$root"
cp native_check_driver.c series_check.c bridge.c probe_arrays.h emit_diagnostics.h "$root/"
cmp "$kit/prefix.h" "$root/prefix.h"
if [[ $5 == b ]]; then
    source ./split_sources.sh
    split_sources "$root"
    source ./check_split_sources.sh
    check_split_sources "$root"
fi
cd "$root"
"$kit/emit" --diagnostics=json < check.nova > body.c
test -s body.c
cat prefix.h body.c > lexer.c
"$cc" -std=c11 -O2 -pedantic-errors native_check_driver.c -o check
"$cc" -std=c11 -O2 -pedantic-errors -DB4_LOCAL_SCRATCH -DB4_BRIEF series_check.c -o check-series
"""
FILES = ("check", "check-series", "check.nova", "body.c", "native_check_driver.c")


def verify_kit(kit):
    sp.run(["sha256sum","-c","--strict","--quiet","SHA256SUMS"],cwd=kit,check=True)
    return stamp((kit/"SHA256SUMS").read_bytes())[1]


def verify(d, kit, variant):
    source = (d/"check.nova").read_bytes()
    assert len(source)<=131072
    driver = (d/"native_check_driver.c").read_text()
    body = (d/"body.c").read_text()
    if variant=="a":
        for name in ("check","check-series"):
            assert (d/name).read_bytes()==(kit/name).read_bytes(), (d,name)
        phases = ("steps","accept")
    else:
        pair = (d/"phase-pair.nova").read_bytes()
        assert (d/"generator.nova").read_bytes().endswith(pair)
        assert source==(d/"common.nova").read_bytes()+pair
        assert "profile_steps(" not in body+driver
        phases = ("begin","finish","accept")
    for p in phases:
        token = f"fn_profile_{p}("
        assert source.count(f"fn profile_{p}(".encode())==driver.count(token)==1
        assert token in body
    for name in ("parse_file","index_names","signatures","bind_names","call_ranges",
                 "visit_plan","check_profile","emit_module"):
        assert f"fn_{name}(" not in driver
    assert "fn_emit_module(" not in body
    return {name:stamp((d/name).read_bytes()) for name in FILES}


def build(root, kits):
    root, kits = root.resolve(), kits.resolve()
    env = isolated(root/"bin")
    results = {}
    for tag in TAGS:
        profile, cc = tag.split("-")
        kit = kits/tag
        manifest = verify_kit(kit)
        rows = results[tag] = {}
        for variant in "ab":
            d = root/tag/variant
            d.mkdir(parents=True)
            start = perf_counter_ns()
            sp.run(["bash","-euo","pipefail","-c",SCRIPT,"test",profile,cc,d,kit,variant],
                   cwd=HERE, check=True, env=env, timeout=180)
            elapsed = perf_counter_ns()-start
            rows[variant]=dict(build_ns=elapsed,kit_sha256=manifest,**verify(d,kit,variant))
        assert manifest==verify_kit(kit)
    return results


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("kits", type=Path)
    p.add_argument("output", type=Path)
    args=p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    args.output.mkdir()
    print(json.dumps(build(args.output,args.kits),indent=2))
