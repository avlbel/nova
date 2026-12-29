"""Reissue the standard B4 installation and compare with frozen experiment data."""
from argparse import ArgumentParser
import json
from pathlib import Path
from unittest.mock import patch

from dual_check import matrices, DATA, FAMILIES
from dual_cost import extra
import loan_install
import receiver_matrix


def release(root, jobs):
    # Reuse the full seed workflow with the actual installed collectors.
    reference = matrices(DATA)[1]
    build = receiver_matrix.build
    for family, name in FAMILIES.items():
        def issue(*args, installed_shrink):
            assert installed_shrink is True
            return build(*args, installed_shrink=family == "B")
        with patch.object(receiver_matrix, "build", issue):
            data = receiver_matrix.run(root[0]/"B", root[1]/family, jobs, unchanged=True)
        assert data == reference[family]
        path = root[1]/name
        path.write_text(json.dumps(data, sort_keys=True, indent=1)+"\n")
        assert path.read_bytes() == (DATA/name).read_bytes()
        print(family, "32 kits as expected", flush=True)


def reissue(kits, jobs):
    probes = loan_install.probes
    errors = [(raw, new, []) for name, (raw, _, new) in extra().items() if name != "write"]

    def combined(shrink):
        return [*probes(shrink), *errors]

    with patch.object(loan_install,"probes",combined):
        loan_install.audit(matrices(DATA)[1], kits, jobs)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    action = p.add_mutually_exclusive_group(required=True)
    action.add_argument("--release", type=Path, nargs=2, metavar=("PREVIOUS","OUT"))
    action.add_argument("--reissue", type=Path, metavar="OUT")
    action.add_argument("--verify", type=Path, metavar="MATRIX")
    p.add_argument("--jobs", type=int, choices=range(1,5), default=1)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.release:
        old, new = (path.resolve() for path in args.release)
        if new.is_relative_to(DATA.parents[2]):
            p.error("use a fresh directory outside the checkout")
        new.mkdir()
        release((old,new),args.jobs)
    elif args.verify:
        loan_install.validate(matrices(DATA)[1], json.loads(args.verify.read_bytes()))
    else:
        reissue(args.reissue.resolve(strict=True),args.jobs)
