"""Private checks. No participant-facing command reads this module."""

from functools import cache
from hashlib import sha256
from pathlib import Path
import subprocess as sp
import tempfile

import oracle
import play
from tasks import FUNCTIONS, layout

HERE = Path(__file__).resolve().parent


@cache
def expected(task):
    return oracle.vector(task)


def build(task, path, cc="gcc", extra=()):
    sp.run(
        [
            cc,
            "-O3",
            "-std=c11",
            "-DTASK=" + str("ABCD".index(task) + 1),
            *extra,
            "answer.c",
            HERE / "ref.c",
            HERE / "run.c",
            "-o",
            "run",
        ],
        cwd=path,
        capture_output=True,
        check=True,
        timeout=12,
    )


def evaluate(task, source):
    with tempfile.TemporaryDirectory() as name:
        path = Path(name)
        try:
            if play.nova(source, path):
                return "build", "", b""
            code = (path / "answer.c").read_bytes()
            build(task, path)
            result = sp.run(["./run"], cwd=path, capture_output=True, timeout=3)
        except sp.SubprocessError:
            return "failure", "", b""
        if result.returncode:
            return "stop", "", b""
        assert result.stdout[::2] == expected(task)
        return "ran", sha256(code).hexdigest(), result.stdout[1::2]


def admission():
    for k, s in FUNCTIONS.items():
        for style in ("one", "zero"):
            assert [x[0] for x in play.Parser(s).items] == [
                x[0] for x in play.Parser(layout(s, style)).items
            ]
        for j, t in enumerate(oracle.examples(k, s)):
            msg = play.check(k, t)
            assert bool(msg) == (j == 0), msg
            status, sha, got = evaluate(k, t)
            assert status == "ran"
            wrong = sum(a != b for a, b in zip(got, expected(k), strict=True))
            assert (wrong == 0) == (j == 1)
            assert len(got) == oracle.DOMAIN
            print(k, j, wrong, sha, sha256(got).hexdigest())
    assert evaluate("A", "fn fail()")[0] == "build"


if __name__ == "__main__":
    admission()
