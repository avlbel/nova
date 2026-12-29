"""Apply the private stage to an extracted tree and rerun the installed acceptance."""
from argparse import ArgumentParser
from itertools import product
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_install_archive import extract, snapshot
from dual_check import matrices, DATA
from dual_cases import cases, L
from dual_cost import extra
import dual_stage
import loan_install_archive as installed
from loan_kits import manifest
from loan_order_oracle import message
from native_time import stamp

REV = "fba028ea0322662ddf58357637fb86b2833a014f"
PRIOR_GROUPS = installed.groups


def private_tree(revision, dest, patterns):
    extract(revision, dest, patterns)
    if "bootstrap/*.nova" not in patterns:
        return
    boot = dest/"compiler/bootstrap"
    with TemporaryDirectory() as work:
        tmp = Path(work)
        extract(revision, tmp, ["bootstrap/dual_stage.py"])
        assert (tmp/"compiler/bootstrap/dual_stage.py").read_bytes() == Path(dual_stage.__file__).read_bytes()
        with patch.object(dual_stage, "HERE", boot):
            staged = dual_stage.stage(tmp/"changed")
        for path in staged.iterdir():
            if not (boot/path.name).exists() or (boot/path.name).read_bytes() != path.read_bytes():
                assert path.name in ("owner-locals.input","owner.nova","owner_sources.sh")
                shutil.copyfile(path, boot/path.name)
    assert (boot/"owner-locals.input").is_file() and not list(boot.glob("*.py"))


def references(env, trial, data):
    refs = {}
    matrix = matrices(DATA)[1]
    for tag, family, mode in product(installed.TAGS, matrix, (installed.ORDINARY,installed.SPLIT)):
        folder = trial/family/(tag if mode == installed.ORDINARY else tag+"-"+mode)
        files = snapshot(folder,env)
        manifest(folder)
        entry = matrix[family][tag][mode]
        assert set(files) == {name for name in entry if not name.endswith((".nova",".c"))}
        for name,(bits,raw) in files.items():
            assert stamp(raw) == entry[name], (tag,family,mode,name)
            if mode == installed.SPLIT:
                assert bits == refs[tag,family,installed.ORDINARY][name][0]
        refs[tag,family,mode] = files
    return refs


def groups(root, source, data, costs):
    groups = PRIOR_GROUPS(root, source, data, costs)
    samples = extra()
    batch = dict(list(groups[installed.PLAIN][0].items())[:2])
    assert list(batch.values()) == [b"",b""]
    for name in ("length","index","later","limit","tail"):
        raw, a, b = samples[name]
        assert b and (a == b) == (name == "later")
        path = root/f"dual {name}.nova"
        path.write_bytes(raw)
        batch[path] = b
    [raw] = [raw for g,k,raw,_ in cases() if (g,k)==("mini",f"x[{L}]=0")]
    path = root/"dual left only.nova"
    path.write_bytes(raw)

    batch[path] = message(raw.decode(),raw.decode().index("&mut x,0"))
    assert len(batch) == 8
    for blocks in groups.values():
        blocks.append(batch)
    return groups


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("kits", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    with TemporaryDirectory() as work:
        with patch.multiple(installed, extract=private_tree, references=references, groups=groups):
            installed.verify(Path(work), args.kits.resolve(strict=True), REV)
