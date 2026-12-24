"""Private batch driver. Usage: python3 -S series.py check|inspect FILE ..."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys

LIMIT = 16


if __name__ == "__main__":
    if not (3 <= len(sys.argv) <= LIMIT + 2 and sys.argv[1] in ("check", "inspect")):
        print(f"expected check or inspect and 1..{LIMIT} source paths", file=sys.stderr)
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
    for name in original[2:]:
        stdout, stderr = StringIO(), StringIO()
        sys.argv = ["nova01.py", "--library", "--" + original[1], "--diagnostics=json", "--", name]
        try:
            with redirect_stdout(stdout), redirect_stderr(stderr):
                status = nova01.main()
        finally:
            sys.argv = original
        print(json.dumps(dict(source=name, status=status, stdout=stdout.getvalue(),
                              stderr=stderr.getvalue()), separators=(",", ":")), flush=True)

        import gc
        gc.collect()
