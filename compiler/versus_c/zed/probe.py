"""Recheck the excluded scalar branch and stress the eligible invoice, without timing."""

from pathlib import Path
from random import Random
import tempfile

from compare import Extended, HOST, compile_one, extended
from kernels import edge_inputs, model


def probe(root, task, mode):
    folder = root / (task + "_" + mode)
    kernel = extended(task).kernels[mode]
    compile_one(folder, "gcc", kernel, False, HOST)
    exe = folder / "app"
    assert Extended.invoke(exe, [])[0] == []
    xs = edge_inputs()
    ys = Extended.invoke(exe, xs)[0]
    bad = [(x, y, model(task, x)) for x, y in zip(xs, ys) if model(task, x) != y]
    print(task, mode, "errors", len(bad), "/", len(xs), "first (x, got, expected)", bad[:1])
    if task == "branch" and mode == "zed":
        x = 2**64 - 17
        print("single", x, Extended.invoke(exe, [x])[0][0], "expected", model(task, x))
        return not bad
    assert not bad
    if task == "invoice":
        rng = Random(91845)
        for _ in range(10):
            xs = [rng.getrandbits(64) for _ in range(30000)]
            assert Extended.invoke(exe, xs)[0] == [model(task, x) for x in xs]
        print("extra 300000 OK")
    return True


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions enabled")
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        for mode in extended("branch").kernels:
            if mode != "zed":
                probe(root, "branch", mode)
        probe(root, "invoice", "zed")
        if not probe(root, "branch", "zed"):
            raise SystemExit("branch excluded")
