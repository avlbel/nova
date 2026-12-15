"""Median milliseconds per program, plus paired reductions by round."""
import csv
from statistics import median, quantiles

data = list(csv.DictReader(open("timing.csv")))
for width in ("32", "4096"):
    for link in ("shared", "local"):
        print(width, link)
        times = {}
        for r in data:
            if (r['width'], r['link']) == (width, link):
                times.setdefault(r['mode'], {})[r['trial'], int(r['round'])] = int(r['ns']) / 1e6
        for mode, series in times.items():
            assert len(series) == 30
            print(mode, *(round(median(series[t,i] for i in range(15)), 3) for t in "12"))
        for a,b in [('old','inline'),('old','allinline'),('twice','once'),('once','fields'),('fields','opt')]:
            ratios = [100*(1-times[b][k]/v) for k,v in times[a].items()]
            print(a, b, [round(q,1) for q in quantiles(ratios,n=4)])
