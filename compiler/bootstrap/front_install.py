"""Acceptance of the installed prefix guard against the frozen #400 results."""
from argparse import ArgumentParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import array_install_fail
import dual_accept
import dual_archive
from dual_check import matrices
from dual_cost import extra as original
from front_audit import SAVED
from front_cost import extra
import loan_install
import loan_install_archive


def reissue(kits, jobs):
    # Check both #397 and #400 witnesses on every installation.
    base = loan_install.probes
    errors = [(raw, new, []) for group in (original(), extra())
              for name, (raw, _, new) in group.items() if name != "write"]

    def combined(shrink):
        return [*base(shrink), *errors]

    with patch.object(loan_install, "probes", combined):
        loan_install.audit(matrices(SAVED)[1], kits, jobs)


def archive(root, kits, revision):
    # Use the standard archive installer, not a staged source replacement.
    # The additional group has four moves, a refusal and a left-only case.
    with patch.multiple(dual_archive, DATA=SAVED, extra=extra), patch.multiple(
            loan_install_archive, references=dual_archive.references, groups=dual_archive.groups):
        loan_install_archive.verify(root, kits, revision)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    cmd = p.add_mutually_exclusive_group()
    cmd.add_argument("--reissue", type=Path, metavar="KITS")
    cmd.add_argument("--verify", type=Path, metavar="MATRIX")
    cmd.add_argument("--negative", type=Path, metavar="KITS")
    cmd.add_argument("--archive", nargs=2, metavar=("KITS", "REVISION"))
    p.add_argument("--jobs", type=int, choices=range(1, 5), default=1)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    with TemporaryDirectory() as work:
        root = Path(work)
        if args.reissue:
            reissue(args.reissue.resolve(strict=True), args.jobs)
        elif args.verify:
            loan_install.validate(matrices(SAVED)[1], json.loads(args.verify.read_bytes()))
        elif args.negative:
            kits = args.negative.resolve(strict=True)
            array_install_fail.verify(root, kits / "B-plain", kits / "B", front=True)
        elif args.archive:
            archive(root, Path(args.archive[0]).resolve(strict=True), args.archive[1])
        else:
            dual_accept.run(root, front=True)
