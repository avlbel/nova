"""Recheck the installed profiles on both archived corpora and the new runtime oracles."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from candidate_accept import matrix, standalone
from series_replay import HERE


def replay(kits,trial,first,jobs):
    saved = HERE/"pair-results"
    with TemporaryDirectory() as work:
        root = Path(work)
        combined = root/"combined"
        standalone(kits,combined,matrix())
        for name in ("probe","A","A-plain"):
            shutil.copytree(trial/name,combined/name)
        worklist = [("diagnostics.jsonl","pair_check.py",combined),
                    ("limits.txt","pair_limits.py",first,combined)]
        for kind in ("current","owner","counter"):
            worklist.append((kind+".txt","pair_archive.py",combined,kind))
        for mode,side in (("plain","B-plain"),("other","B")):
            for profile in ("owner","counter"):
                for test in ("frames","values"):
                    worklist.append((f"{profile}-{mode}-{test}.txt",f"pair_{test}.py",
                                     combined/side/(profile+"-gcc"),combined/side/(profile+"-clang")))

        def one(case):
            output,script,*args = case
            proc = sp.run([sys.executable,"-BS",script,*args],cwd=HERE,capture_output=True,timeout=1800)
            assert not proc.returncode and not proc.stderr,(output,proc.stderr[-500:])
            assert proc.stdout==(saved/output).read_bytes(),output
            return output,len(proc.stdout),sha256(proc.stdout).hexdigest()

        with ThreadPoolExecutor(max_workers=jobs) as pool:
            for row in pool.map(one,worklist):
                print(*row,flush=True)


if __name__=="__main__":
    p = ArgumentParser()
    p.add_argument("kits",type=Path)
    p.add_argument("trial",type=Path)
    p.add_argument("first",type=Path)
    p.add_argument("--jobs",type=int,choices=range(1,5),default=3)
    a = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    replay(a.kits.resolve(),a.trial.resolve(),a.first.resolve(),a.jobs)
