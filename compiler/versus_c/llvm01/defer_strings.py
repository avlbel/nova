"""Differential string and error checks for the measured D132 compiler tree."""

from pathlib import Path
from tempfile import TemporaryDirectory

from defer_check import BASE, invoke, literal, s

ACCEPTED = "aee2cc8c12367c06863fb558e6ef8f1ebd91aafa"

VALID = (
    '""',
    '"Москва 🌿"',
    '"\\u0000"',
    '"\\u0041"',
    '"\\uD83C\\uDF3F"',
    '"\\n\\r\\t"',
    '"\\b\\f"',
    '"\\/"',
    '"\\\\"',
    '"\\""',
    '"e\\u0301"',
    '"\\u007F\\u0080"',
    '"\\uD7FF\\uE000"',
    '"\\uDBFF\\uDFFF"',
)
INVALID = (
    '"\\uD800"',
    '"\\udfff"',
    '"\\uDC00\\uD800"',
    '"\\ud800x"',
    '"\\ud800\\ud800"',
    '"\\uZZZZ"',
    '"\\u1"',
    '"\\x41"',
    '"\\0"',
    '"\\a"',
    '"\\U00010000"',
    '"\\uDFFF\\udfff"',
)


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    base = s.files(BASE)
    updated = s.files(ACCEPTED)
    assert updated == literal(base)
    env = {"PATH": "", "PYTHONHASHSEED": "0"}
    pairs = 0
    with TemporaryDirectory() as work:
        root = Path(work)
        trees = [
            p
            for (mode, cache), p in s.install(
                root, dict(base=base, updated=updated)
            ).items()
            if cache == "warm"
        ]
        for string in (*VALID, *INVALID):
            text = "fn main() -> i32 {\n let s = " + string + "\n return 0\n}\n"
            (root / "input.nova").write_text(text)
            for args in (
                ["--check"],
                ["--emit-c"],
                ["--inspect", "--diagnostics=json"],
                ["--inspect", "--partial"],
                ["--opt-ir", "--emit-c", "--diagnostics=json"],
            ):
                a, b = (invoke(root, tree, args, env) for tree in trees)
                assert a == b and a[0] == int(string in INVALID), (
                    string,
                    args,
                    a[0],
                    a[2][:100],
                )
                pairs += 1
    print(len(VALID), "valid", len(INVALID), "invalid", pairs, "identical pairs")


if __name__ == "__main__":
    main()
