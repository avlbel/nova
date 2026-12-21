"""Connect the measured experimental binaries to the public CLI."""

import argparse
from dataclasses import dataclass
from pathlib import Path
import tempfile

import frame_calls
import frame_cold
import twins
from split_check import generate
from split_audit import ATTR
from frames import HERE, read
from versus_c.residue.kernels import build, digest
from trials.repair.native import invoke


@dataclass(frozen=True)
class Public:
    text: str
    mode: str
    bridge: str

    def generate(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "task.nova"
            path.write_text(self.text)
            return generate(path, self.mode) + self.bridge


def check(name, study, sanitize):
    root = HERE / name
    archived = {(r["case"], r["tool"], r["mode"]): r for r in read(root / "builds.csv")}
    study.replay(root)
    with tempfile.TemporaryDirectory() as work:
        driver = Path(work) / "driver.c"
        driver.write_bytes(study.driver_bytes)
        count = 0
        for key, k in study.programs():
            case, tool, mode = key
            if mode not in ("fused", "split"):
                continue
            current = Public(k.text, mode, study.cases[case].kernels["fused"].bridge)
            folder = Path(work) / "_".join(key)
            new = build(folder, tool, current, sanitize, driver=driver)
            old = archived[key]
            assert new["source"] == old["source"]
            text = (folder / "work.c").read_text()
            assert text.count(ATTR) == int(mode == "split")
            assert (
                digest(text.replace(ATTR, "static __attribute__((noinline)) ").encode())
                == old["payload"]
            )
            if not sanitize:
                for field in ("binary", "assembly", "address", "symbol"):
                    assert new[field] == old[field], (name, key, field)
            exe = folder / "app"
            config = study.cases[case]
            config.verify(exe, current)
            for xs, ys, _ in config.samples.values():
                assert invoke(exe, xs, 2)[0] == ys
                if name == "frame_cold":
                    frame_cold.first(exe, xs, ys)
            count += 1
        print(
            name, "sanitized" if sanitize else "identical binaries", count, flush=True
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--sanitize", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    for group in (twins, frame_calls, frame_cold):
        check(group.__name__, group.suite(), args.sanitize)
