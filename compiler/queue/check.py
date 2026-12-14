from build import build, Path
import tempfile

with tempfile.TemporaryDirectory() as tmp:
    f = build(next(Path('.').glob('queue.*')), Path(tmp))
    for args, expected in [((0, 2, 1), 0), ((8, 73, 3), 329959583), ((50, 91, 5), 466781076), ((100, 12, 2), 55658890)]:
        actual = f(*args)
        if actual != expected:
            raise SystemExit(f"{args} returned {actual}, expected {expected}")
print("PASS")
