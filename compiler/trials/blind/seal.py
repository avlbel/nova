"""Freeze the participant interface, randomized schedule, oracle and input schedule."""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.why import callers, explain
from trials.blind.case import (
    HERE,
    TASKS,
    SEATS,
    LAUNCH,
    JOBS,
    CLIENTS,
    BUDGET,
    module,
    card,
    digest,
    lookup,
)
from trials.blind.play import token_counter
from trials.blind.measure import RUNS, vectors
from random import Random


def seal(oracle):
    enc = token_counter()
    tasks = {}
    for m in TASKS:
        price = enc(lookup(m, "read", list(CLIENTS[m])))
        assert price <= BUDGET
        tasks[m] = dict(
            card=digest(card(m) + "\n"),
            tokens=enc(card(m) + "\n"),
            read_all=price,
            source=digest(module(m, JOBS[m][1])),
        )
    series = {}
    for run, (seed, n) in RUNS.items():
        rng = Random(seed)
        series[run] = dict(
            seed=seed,
            rounds=n,
            inputs={
                m: {
                    key: digest(json.dumps(xs))
                    for key, xs in vectors(oracle, m, rng, run == "repeat").items()
                }
                for m in TASKS
            },
        )
    return dict(
        tasks=tasks,
        seats={s: list(v) for s, v in SEATS.items()},
        series=series,
        launch={s: enc(LAUNCH.format(seat=s)) for s in SEATS},
        files={
            name: digest((HERE / name).read_text())
            for name in ("case.py", "play.py", "measure.py", "seal.py")
        },
        helpers={
            Path(f.__file__).name: digest(Path(f.__file__).read_text()) for f in (callers, explain)
        },
        oracle=digest(Path(oracle.__file__).read_text()),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--private", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    dest = HERE / "sealed.json"
    if args.private:
        sys.path.insert(0, str(args.private))
        import oracle

        with dest.open("x") as f:
            print(json.dumps(seal(oracle), indent=2), file=f)
    else:
        from trials.blind import oracle

        assert seal(oracle) == json.loads(dest.read_text())
    print(len(SEATS), "sessions, oracle", digest(Path(oracle.__file__).read_text()))
