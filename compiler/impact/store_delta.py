"""Compare measured C11 Store layouts. Never execute either Nova program."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nova01 import Compiler, Error
from store_layout01 import report


def snapshot(text, compact=True, cc="cc"):
    comp = Compiler(text, compact=compact)
    code = comp.build(library=True)
    return report(comp, code, cc)


def signature(entries):
    # A relocated opening or a different rejection site is not a layout change.
    return [
        {k: v for k, v in x.items() if k not in ("site", "reason")} for x in entries
    ]


def compare(before, after, compact=True, cc="cc"):
    def checked(side, text):
        try:
            return snapshot(text, compact, cc)
        except (Error, OSError, UnicodeError, RecursionError) as exc:
            raise OSError(f"{side}: {exc}") from exc

    left, right = checked("before", before), checked("after", after)
    changes = {}
    for name in sorted(left.keys() | right.keys()):
        old, new = left.get(name, []), right.get(name, [])
        if signature(old) != signature(new):
            changes[name] = dict(before=old, after=new)
    return dict(
        before=sha256(before.encode()).hexdigest(),
        after=sha256(after.encode()).hexdigest(),
        changes=changes,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--no-compact", action="store_true")
    parser.add_argument("--cc", choices=("cc", "gcc", "clang"), default="cc")
    args = parser.parse_args()
    try:
        result = compare(
            args.before.read_text(encoding="utf-8"),
            args.after.read_text(encoding="utf-8"),
            not args.no_compact,
            args.cc,
        )
    except (Error, OSError, UnicodeError, RecursionError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
