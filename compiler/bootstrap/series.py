"""Private batch driver. Usage: python3 -S series.py check|inspect|inspect-json FILE ..."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys

LIMIT = 16


def stream_value(text, *, pretty):
    """Use objects only when the original stream can be reconstructed exactly."""
    if not text:
        return None
    if text.startswith("{"):
        try:
            value = json.loads(text)
            fmt = dict(indent=2) if pretty else dict(separators=(",", ":"))
            if isinstance(value, dict) and json.dumps(value, allow_nan=False, **fmt) + "\n" == text:
                return value
        except (ValueError, RecursionError):
            pass
    return text


if __name__ == "__main__":
    if not (3 <= len(sys.argv) <= LIMIT + 2 and sys.argv[1] in ("check", "inspect", "inspect-json")):
        print(f"expected check, inspect or inspect-json and 1..{LIMIT} source paths", file=sys.stderr)
        sys.exit(2)

    root = Path(__file__).resolve().parent
    if root.name == "bootstrap" and (root / "guard_cli.py").is_file():
        root = root.parent
    if not (root / "nova01.py").is_file():
        raise SystemExit("missing local compiler")
    sys.path.insert(0, str(root))
    import nova01

    # Keep main() at the same stack depth as in nova01.py. Use a fresh
    # compiler even for repeated paths. Never forward an option from a path.
    original = sys.argv
    nested = original[1] == "inspect-json"
    mode = "inspect" if nested else original[1]
    for name in original[2:]:
        stdout, stderr = StringIO(), StringIO()
        sys.argv = ["nova01.py", "--library", "--" + mode, "--diagnostics=json", "--", name]
        try:
            with redirect_stdout(stdout), redirect_stderr(stderr):
                status = nova01.main()
        finally:
            sys.argv = original
        out, err = stdout.getvalue(), stderr.getvalue()
        if nested:
            out = stream_value(out, pretty=True)
            err = stream_value(err, pretty=False)
        print(json.dumps(dict(source=name, status=status, stdout=out, stderr=err),
                         separators=(",", ":")), flush=True)
        del out, err

        import gc
        gc.collect()
