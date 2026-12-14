from pathlib import Path
import sys
import tempfile
from proto import lower

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build import build

for layout in ("dense", "pool"):
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        src = d/"queue.nova"
        src.write_text(lower(Path("queue.nova").read_text(), layout))
        f = build(src, d)
        for args, expected in [((0,2,1),0), ((8,73,3),329959583),
                               ((50,91,5),466781076), ((100,12,2),55658890)]:
            if f(*args) != expected:
                raise SystemExit(f"wrong output: {args}, expected {expected}")
print("PASS")
