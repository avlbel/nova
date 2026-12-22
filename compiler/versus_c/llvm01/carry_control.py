"""Descriptive control after D124. Only C, same objects and the same readers."""

from functools import partial
import carry
from carry import db, direct, summarize

MODES = tuple(p + k for p in ("", "cl_") for k in ("c", "c_block", "c_third"))
PAIRS = tuple(
    (p + "c", p + k) for p in ("", "cl_") for k in ("c", "c_block", "c_third")
)
ARCHIVE = "carry_control19"
schedule = partial(direct.schedule, rounds=carry.ROUNDS, pairs=PAIRS, links=("ld",))


def build(root, sanitize):
    result = db.build(
        root,
        sanitize,
        variants=MODES,
        setup=carry.setup,
        emit=carry.emit,
        abi=carry.abi,
    )
    if not sanitize:
        old = db.runtime.read(db.HERE / "carry19/builds.csv")
        assert {(r["mode"], r["link"], r["binary"]) for r in result[1]} == {
            (r["mode"], r["link"], r["binary"]) for r in old if r["mode"] in MODES
        }
    return result


if __name__ == "__main__":
    run = partial(
        direct.run,
        builder=build,
        modes=MODES,
        immutable=MODES,
        rounds=carry.ROUNDS,
        orderings=schedule,
        archive=ARCHIVE,
    )
    direct.main(
        run,
        partial(summarize, modes=MODES),
        (2015243,),
        schedule,
        carry.ROUNDS,
        ARCHIVE,
    )
