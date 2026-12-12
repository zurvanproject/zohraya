from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]
TADASH=ROOT/'runtimes'/'tadash_body'
V9=ROOT/'examples'/'nasuraya_affect_v9_lab'
ROUTES=TADASH/'base_v09'/'tadash_renal_v09'/'retained_v08'
ATLAS=ROOT/'docs'/'NASURAYA_ZURVANISM_SEMANTIC_ATLAS_V1_1.json'
for p in (V9,TADASH,ROUTES):
    if not p.is_dir():raise RuntimeError('missing source-pinned repository layout: '+p.name)
    if str(p) not in sys.path:sys.path.insert(0,str(p))
