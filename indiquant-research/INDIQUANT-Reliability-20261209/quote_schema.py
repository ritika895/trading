import gzip,csv,json
from pathlib import Path
p=Path.home()/'Documents'/'INDIQUANT-SSPE-Quote-Pilot-20261208'
for f in sorted(p.glob('*.gz')):
 with gzip.open(f,'rt') as z:
  print(f.name,repr(z.readline()),repr(z.readline()))
print((p/'pilot_analysis.json').read_text())
