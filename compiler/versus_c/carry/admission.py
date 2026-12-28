"""Summarize direct pairs. A different C base does not change the actual Nova code."""
from dataclasses import dataclass
from itertools import product
from statistics import median

import direct
from versus_c.neighbors.summary import sensitivity


@dataclass(frozen=True)
class Result:
    medians: tuple
    low: tuple
    high: tuple
    peak: int
    noise: bool

    @property
    def qualifies(self):
        return max(self.medians) <= 1.10 and self.peak <= 32768

    @property
    def challenger(self):
        """For c/base only. Does the old manual C take at least 1.10x in every cell?"""
        return min(self.medians) >= 1.10


def row(runs,cc,base,mode):
    mid,low,high = [],[],[]
    peak = 0
    noise = False
    for series,order in product(runs,direct.ORDERS):
        pairs = series.pairs[cc,base,mode,order]
        m = median(p.ratio for p in pairs)
        a,b = sensitivity(pairs)
        assert a<=m<=b
        mid.append(m)
        low.append(a)
        high.append(b)
        peak = max(peak,*(p.peak_app for p in pairs))
        noise |= (cc,base,order) in series.noise
    return Result(tuple(mid),tuple(low),tuple(high),peak,noise)


def evaluate(runs):
    assert len(runs)==2
    table = {(cc,base,mode):row(runs,cc,base,mode)
             for cc in direct.CC for base,mode in direct.COMPARISONS}
    for cc in direct.CC:
        for base in direct.BASES:
            control = table[cc,base,base]
            assert control.noise==any(not .95<=v<=1.05 for v in control.medians)
    return table


def show(table):
    print("cc base mode first_0 first_1 repeat_0 repeat_1 low_max high_max low_min high_min",
          "KiB noise budget old_c_slow")
    for (cc,base,mode),r in table.items():
        values = (*r.medians,max(r.low),max(r.high),min(r.low),min(r.high))
        print(cc,base,mode,*(f"{v:.5f}" for v in values),r.peak,int(r.noise),
              int(r.qualifies) if mode in direct.NOVA else "-",
              int(r.challenger) if mode=="c" else "-")
    for cc in direct.CC:
        for mode in direct.NOVA:
            rows = [table[cc,base,mode] for base in direct.BASES]
            print(cc,mode,"all bases",all(r.qualifies for r in rows),"controls",
                  not any(r.noise for r in rows),"worst",max(max(r.medians) for r in rows),
                  "KiB",max(r.peak for r in rows))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    show(evaluate(direct.both(direct.HERE/"first", direct.HERE/"repeat")))
