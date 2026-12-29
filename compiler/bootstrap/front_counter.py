"""Replay counter without array shrinking, authenticating the whole diagnostic and body stream."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import islice
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from dual_check import matrices, DATA, invocation
from dual_order import dumps
from front_audit import SAVED
from loan_kits import manifest
from reset_count_replay import inputs
from series_replay import HERE, batch, encoded


def run(old, new):
    # Both kits run on every file. Compare the compact replies before hashing.
    log = (HERE/"diagnostic-results/counter-replay.txt").read_text().splitlines()
    expected = [line.split() for line in log if line[:1].isdigit()]
    assert len(expected)==6
    total=accepted=0
    with TemporaryDirectory() as work:
        root=Path(work)
        for i,want in enumerate(expected):
            stream=inputs(i)
            answers,bodies=sha256(),sha256()
            count=ok=0
            while texts:=list(islice(stream,16)):
                files=[]
                for j,text in enumerate(texts):
                    path=root/str(j)
                    path.write_bytes(text.encode())
                    files.append(path)
                lines=batch([old/"check-series",new/"check-series"],root,files,brief=True)
                for text,line in zip(texts,lines,strict=True):
                    raw=text.encode()
                    msg=json.loads(line)
                    status=msg["status"]
                    err=(dumps(msg["error"])+"\n").encode() if msg["error"] else b""
                    assert status in (0,2) and encoded(status,err)==line
                    body=b""
                    if status==0:
                        before=invocation(old/"emit",raw)
                        assert before==invocation(new/"emit",raw)
                        code,body,error=before
                        assert code==0 and body and not error and not err
                        ok+=1
                    h=sha256(raw).digest()
                    diagnostic=sha256(err).digest()
                    answers.update(h+bytes([status])+diagnostic)
                    bodies.update(h+sha256(body).digest()+diagnostic)
                    count+=1
            row=[str(i),str(count),str(ok),bodies.hexdigest(),answers.hexdigest()]
            assert row==want[:3]+want[6:],row
            print(*row,flush=True)
            total+=count
            accepted+=ok
    assert (total,accepted)==(200575,5649)


if __name__=="__main__":
    p=ArgumentParser()
    p.add_argument("stock",type=Path)
    p.add_argument("prefix",type=Path)
    args=p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    for folder,saved in ((args.stock,DATA),(args.prefix,SAVED)):
        expected=matrices(saved)[1]["B-plain"]["counter-gcc"]["e0c0p0"]
        files=manifest(folder)
        assert files=={name:expected[name][1] for name in files}
    run(args.stock,args.prefix)
