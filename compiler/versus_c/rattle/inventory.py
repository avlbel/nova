"""Count physical lines in the published demo trees without running upstream code."""
from collections import Counter
import csv
from pathlib import Path
import subprocess as sp
import sys
import tarfile

from compare import REV


def count(repo):
    fields = ("rt", "rs", "specs", "proofs", "lemmas", "other_antt")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("demo", *fields))
    for demo in ("exprc", "zlib", "ray_tracer"):
        totals = Counter()
        with sp.Popen(["git", "archive", REV, "rattle/examples/"+demo],
                      cwd=repo, stdout=sp.PIPE) as git:
            with tarfile.open(fileobj=git.stdout, mode="r|") as archive:
                for member in archive:
                    p = Path(member.name)
                    if not member.isfile() or p.suffix not in (".rt", ".rs", ".antt"):
                        continue
                    key = p.suffix[1:]
                    if key == "antt":
                        key = next((name for name in ("specs", "proofs", "lemmas")
                                    if name in p.parts), "other_antt")
                    totals[key] += len(archive.extractfile(member).read().splitlines())
            git.stdout.read()
            if git.wait():
                raise SystemExit("cannot read pinned demo")
        writer.writerow((demo, *(totals[name] for name in fields)))


if __name__ == "__main__":
    count(sys.argv[1])
