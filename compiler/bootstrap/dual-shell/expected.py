"""Extract pre-existing fingerprints only. Does not read the candidate collector."""
from itertools import product
import json
from pathlib import Path
import sys

for family in ('plain','shrink'):
    matrix=json.loads((Path(sys.argv[1])/(family+'.json')).read_text())
    for name in ('owner','counter'):
        for e,c in product('01',repeat=2):
            pair='e'+e+'c'+c
            for file,packing in [('generator.nova','0'),('check.nova','01')]:
                rows=[matrix[name+'-'+cc][pair+'p'+p][file] for cc in ('clang','gcc') for p in packing]
                if not all(r==rows[0] for r in rows):
                    raise ValueError((family,name,pair,file,rows))
                print(rows[0][1]+'  '+family+'-'+name+'-'+pair+'-'+file)
