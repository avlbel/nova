"""Re-use the eight installed layouts per seed, substituting only the private source stage."""
from argparse import ArgumentParser
import json
from pathlib import Path
from unittest.mock import patch

from dual_stage import stage
import receiver_matrix


def emit(kits, folder, jobs, plain):
    # receiver_matrix controls the installed array profile. The plain
    # profile uses the same sources and options without --array-shrink.
    build = receiver_matrix.build
    def run(*args, installed_shrink):
        assert installed_shrink is True
        return build(*args,installed_shrink=not plain)
    with patch.object(receiver_matrix,"stage",stage), patch.object(receiver_matrix,"build",run):
        return receiver_matrix.run(kits,folder,jobs)


if __name__=="__main__":
    p=ArgumentParser()
    p.add_argument("seeds",type=Path)
    p.add_argument("folder",type=Path)
    p.add_argument("--jobs",type=int,choices=(1,2,3,4),default=1)
    p.add_argument("--plain",action="store_true")
    args=p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    print(json.dumps(emit(args.seeds.resolve(),args.folder.resolve(),args.jobs,args.plain),
                     sort_keys=True,indent=1))
