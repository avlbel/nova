"""Reissue the twenty kits from an archive plus one alternate source collector."""
from argparse import ArgumentParser
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from dual_archive import installed, groups, references, REV
from check_install_archive import extract


def tree(revision, dest, patterns):
    extract(revision,dest,patterns)
    if "bootstrap/*.nova" not in patterns:
        return
    boot = dest/"compiler/bootstrap"
    assert not list(boot.glob("*.py")) and not (boot/"owner-locals.input").exists()
    source = HERE/"owner_sources.sh"
    collector = boot/source.name
    assert collector.is_file() and collector.read_bytes()!=source.read_bytes()
    shutil.copyfile(source,collector)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("kits", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    with TemporaryDirectory() as work:
        with patch.multiple(installed, extract=tree, references=references, groups=groups):
            installed.verify(Path(work), args.kits.resolve(strict=True), REV)
