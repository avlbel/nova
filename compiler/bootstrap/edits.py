"""Experimental, bounded local compiler session. See EDITS.md."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import re
import sys

LIMIT = 32
MAX_LINE = 4096
USAGE = """usage: edits.py [--] FILE
Send up to 32 ASCII lines, one at a time:
  check [--opt-ir]
  inspect [--opt-ir | --partial [--focus NAME]]
  emit-c [--opt-ir]
Each reply is a JSON object with status, stdout and stderr. Close stdin to finish."""


def arguments(line):
    if not line.isascii():
        return None
    words = line.decode("ascii").split()
    if not words or words[0] not in ("check", "inspect", "emit-c"):
        return None
    mode, *options = words
    if options and options != ["--opt-ir"]:
        if mode != "inspect" or options[0] != "--partial":
            return None
        if len(options) != 1 and not (len(options) == 3 and options[1] == "--focus"
                                      and re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", options[2])):
            return None
    if mode == "inspect":
        options.insert(0, "--compact-json")
    return ["--" + mode, *options]


def reply(status, out, err):
    print(json.dumps(dict(status=status, stdout=out, stderr=err),
                     separators=(",", ":")), flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--help"]:
        print(USAGE)
        sys.exit(0)
    if len(sys.argv) == 3 and sys.argv[1] == "--":
        source = sys.argv[2]
    elif len(sys.argv) == 2 and not sys.argv[1].startswith("-"):
        source = sys.argv[1]
    else:
        print(USAGE, file=sys.stderr)
        sys.exit(2)

    root = Path(__file__).resolve().parent
    if not (root / "series.py").is_file():
        raise SystemExit("missing local series.py")
    sys.path.insert(0, str(root))
    from series import stream_value

    if root.name == "bootstrap" and (root / "guard_cli.py").is_file():
        root = root.parent
    if not (root / "nova01.py").is_file():
        raise SystemExit("missing local compiler")
    sys.path.insert(0, str(root))
    import nova01

    # As in series.py, keep main at the same stack depth as in nova01.py.
    original = sys.argv
    for _ in range(LIMIT):
        request = sys.stdin.buffer.readline(MAX_LINE + 1)
        if not request:
            break
        if len(request) > MAX_LINE or not request.endswith(b"\n"):
            reply(2, None, "expected a complete request of at most 4096 bytes including LF")
            sys.exit(2)
        flags = arguments(request)
        if flags is None:
            reply(2, None, "invalid request, see edits.py --help")
            continue
        stdout, stderr = StringIO(), StringIO()
        sys.argv = ["nova01.py", "--library", *flags, "--diagnostics=json", "--", source]
        try:
            with redirect_stdout(stdout), redirect_stderr(stderr):
                status = nova01.main()
        finally:
            sys.argv = original
        reply(status, stream_value(stdout.getvalue(), pretty=False),
              stream_value(stderr.getvalue(), pretty=False))
        del stdout, stderr
