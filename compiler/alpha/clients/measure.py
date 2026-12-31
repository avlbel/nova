"""Whole-process pairs. Run in isolation under taskset -c 0 on Linux x86-64."""
from argparse import ArgumentParser
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import random
from statistics import median
import subprocess as sp
from tempfile import TemporaryDirectory
import time

from inputs import TASKS, variants, answer
from score import joined

HERE = Path(__file__).resolve().parent
BASES = ("byte", "wide")
KINDS = ("text", "binary")
SEEDS = (31102, 31103)
FLAGS = ["-std=c11", "-O2", "-pedantic-errors"]
N = 32
PAIR = ("round", "task", "input", "base", "variant", "order",
        "a_ns", "b_ns", "a_kib", "b_kib")


def digest(buf):
    return sha256(buf).hexdigest()


def run(args, **kw):
    p = sp.run(args, capture_output=True, timeout=180, **kw)
    if p.returncode or p.stderr:
        raise AssertionError((args, p.returncode, p.stderr[:400]))
    return p.stdout


def system():
    assert platform.system() == "Linux" and platform.machine() == "x86_64"
    assert os.sched_getaffinity(0) == {0} and not os.getenv("LD_PRELOAD")
    info = dict(line.split(":", 1) for line in Path("/proc/cpuinfo").read_text().split("\n\n")[0]
                .splitlines() if ":" in line)
    info = {k.strip(): v.strip() for k, v in info.items()}
    return dict(cpu=info["model name"], flags=info["flags"], kernel=platform.release(),
                affinity=[0], machine=platform.machine(), python=platform.python_version(),
                cc=run(["cc", "--version"]).decode().splitlines()[0],
                gcc=run(["gcc", "--version"]).decode().splitlines()[0],
                binutils=run(["size", "--version"]).decode().splitlines()[0],
                glibc=os.confstr("CS_GNU_LIBC_VERSION"))


def runner(root):
    root.mkdir()
    meter = root / "meter"
    run(["gcc", *FLAGS, HERE / "meter.c", "-o", meter])
    observations = []
    for kib in (1024, 16384):
        exe = root / ("touch-" + str(kib))
        run(["gcc", *FLAGS, "-DBYTES=" + str(kib * 1024), HERE / "touch.c", "-o", exe])
        p = sp.run([meter, exe], capture_output=True, timeout=10, check=True)
        assert not p.stdout
        ns, rss = map(int, p.stderr.split())
        assert ns > 0 and rss > 0
        observations.append(rss)
    assert 13 * 1024 <= observations[1] - observations[0] <= 17 * 1024, observations
    return meter, observations


class Streams:
    def __init__(self, meter, tasks):
        self.meter = meter
        self.fds, self.expected = {}, {}
        self.out = os.memfd_create("out")
        frozen = {r["kind"]: r for r in map(json.loads, (HERE / "inputs.jsonl").read_text()
                                             .splitlines()[1:])}
        for kind, data in variants():
            assert [len(data), digest(data)] == frozen[kind]["source"]
            fd = os.memfd_create("in")
            assert os.write(fd, data) == len(data)
            self.fds[kind] = fd
            for task in tasks:
                result = answer(task, data)
                assert [len(result), digest(result)] == frozen[kind]["outputs"][task]
                self.expected[task, kind] = result

    def close(self):
        for fd in [*self.fds.values(), self.out]:
            os.close(fd)

    def invoke(self, exe, task, kind):
        src = self.fds[kind]
        os.lseek(src, 0, 0)
        os.ftruncate(self.out, 0)
        os.lseek(self.out, 0, 0)
        p = sp.run([self.meter, exe], stdin=src, stdout=self.out, stderr=sp.PIPE, timeout=30)
        if p.returncode:
            raise AssertionError((exe, task, kind, p.returncode, p.stderr[:400]))
        ns, rss = map(int, p.stderr.split())
        assert p.stderr == f"{ns} {rss}\n".encode() and ns > 0 and rss > 0
        expected = self.expected[task, kind]
        assert os.pread(self.out, len(expected) + 1, 0) == expected, (exe, task, kind)
        return ns, rss


def text_size(path):
    sizes = [int(line.split()[1]) for line in run(["size", "-A", path]).decode().splitlines()
             if line.startswith(".text")]
    assert sizes and sum(sizes) > 0
    return sum(sizes)


def manual(task, base, exe):
    assert base in BASES
    extra = ["-DWORDS"] if base == "wide" else []
    run(["gcc", *FLAGS, "-DMANUAL", f"-DTASK={TASKS.index(task)+1}", *extra,
         HERE / "host.c", "-o", exe])


def clients():
    result = {}
    for row in joined():
        assert row["final_ok"]
        ident = (row["task"], row["final"][:12])
        file = HERE / "submissions" / f'{row["seat"]}-{row["commands"]-1}.nova'
        assert digest(file.read_bytes()) == row["final"]
        if ident in result:
            assert file.read_bytes() == result[ident].read_bytes()
        result.setdefault(ident, file)
    return result


def compile_all(folder, ids, compile_one, seed, prior=None, families=None):
    rng = random.Random(seed)
    folder.mkdir()
    keys = sorted(ids)
    assert len(set(keys)) == len(keys)
    done = set()
    for task, tag in keys:
        family = families[tag] if families is not None else (tag if tag in BASES else "nova")
        command = (task, family)
        if command in done:
            continue
        done.add(command)
        exe = folder / ("warm-" + "-".join(command))
        compile_one(task, tag, exe)
        assert exe.stat().st_size
    rng.shuffle(keys)
    programs, facts = {}, []
    for task, tag in keys:
        exe = folder / (task + "-" + tag)
        start = time.monotonic_ns()
        compile_one(task, tag, exe)
        elapsed = time.monotonic_ns() - start
        program = exe.read_bytes()
        assert elapsed > 0 and len(program) > 0
        programs[task, tag] = exe
        facts.append(dict(task=task, variant=tag, time_ns=elapsed, size=len(program),
                          text=text_size(exe), sha256=digest(program)))
    if prior:
        assert {k: v.read_bytes() for k, v in prior.items()} == {
            k: v.read_bytes() for k, v in programs.items()}
    return programs, facts


def schedule(keys, control, seed):
    groups = []
    for (task, tag) in sorted(keys):
        if (tag in BASES) != control:
            continue
        for base in ([tag] if control else BASES):
            for kind in KINDS:
                groups.append((task, kind, base, tag))
    yield from balanced(groups, control, seed)


def balanced(groups, control, seed):
    """Shuffle a private list of groups with equal AB and BA within each group."""
    groups = list(groups)
    rng = random.Random(seed * 2 + int(control))
    directions = {g: ["AB", "BA"] * (N // 2) for g in groups}
    for v in directions.values():
        rng.shuffle(v)
    for i in range(N):
        rng.shuffle(groups)
        for group in groups:
            yield i, *group, directions[group][i]


def pairs(path, programs, streams, control, seed, assign=schedule):
    values = {}
    with path.open("x", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(PAIR)
        for i, task, kind, base, tag, order in assign(programs, control, seed):
            if order == "AB":
                a, b = [streams.invoke(programs[task, k], task, kind) for k in (base, tag)]
            else:
                b, a = [streams.invoke(programs[task, k], task, kind) for k in (tag, base)]
            writer.writerow((i, task, kind, base, tag, order, a[0], b[0], a[1], b[1]))
            values.setdefault((task, kind, base, tag), []).append(b[0] / a[0])
            f.flush()
    centers = [median(v) for v in values.values()]
    print(seed, path.name, len(values) * N, "pairs", min(centers), max(centers),
          "groups outside 5%", sum(not .95 <= x <= 1.05 for x in centers), flush=True)


def save(path, data):
    with path.open("x") as f:
        print(json.dumps(data, sort_keys=True, indent=2), file=f)


def series(root, out, ids, compile_one, seeds=SEEDS, extra=None, families=None,
           verified=None, assign=schedule):
    out.mkdir()
    machine = system()
    meter, rss = runner(root / "sensor")
    machine.update(sensor_kib=rss, extra=extra or {})
    save(out / "machine.json", machine)
    streams = Streams(meter, sorted({task for task, _ in ids}))
    previous = None
    try:
        for index, seed in enumerate(seeds, 1):
            folder = out / str(index)
            folder.mkdir()
            assert system().items() <= machine.items()
            programs, facts = compile_all(root / str(index), ids, compile_one, seed, previous, families)
            if verified is not None:
                assert {(b["task"], b["variant"]): b["sha256"] for b in facts} == verified
            save(folder / "builds.json", facts)
            previous = programs
            warm = []
            for (task, tag), path in programs.items():
                for kind in KINDS:
                    ns, rss = streams.invoke(path, task, kind)
                    warm.append(dict(task=task, variant=tag, kind=kind, ns=ns, rss=rss))
            save(folder / "warm.json", warm)
            for control, name in [(True, "self"), (False, "pairs")]:
                pairs(folder / (name + ".csv"), programs, streams, control, seed, assign)
    finally:
        streams.close()


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("stream", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    cli = args.stream.absolute()
    sources = clients()
    assert len(sources) == 16

    def make(task, tag, exe):
        if tag in BASES:
            manual(task, tag, exe)
        else:
            assert not run([cli, "-o", exe, sources[task, tag]])

    ids = list(sources) + [(t, b) for t in "SUN" for b in BASES]
    with TemporaryDirectory() as work:
        series(Path(work), args.output, ids, make,
               extra=dict(owner=digest((cli.parent.parent / "lib/SHA256SUMS").read_bytes())))
