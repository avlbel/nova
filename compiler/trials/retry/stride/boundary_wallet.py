"""Original external client, including empty and truncated arrays in batch."""
from pathlib import Path
from tempfile import TemporaryDirectory

from protocol import ARMS, CC, source, speed
import edge


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    files = speed.inputs()
    expected = None
    with TemporaryDirectory() as work:
        for name in ARMS[2:]:
            text,_ = source("batch", files, 0, name)
            for cc in CC:
                for san in (False,True):
                    res = edge.run(Path(work), text, cc, san)
                    if expected is None:
                        expected = res
                    assert expected == res
                    print(name,cc,san,*res[1:3],flush=True)
