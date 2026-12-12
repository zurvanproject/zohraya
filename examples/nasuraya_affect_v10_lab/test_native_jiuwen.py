"""Actual native Jiuwen + V10 integrated repeated test, no persistent SDK store."""
import argparse,json,logging,tempfile
from pathlib import Path
from importlib.metadata import version
from test_integration_v10 import integrate
from jiuwen_adapter import JiuwenCards
SEEDS=(6701,6907,7103,7309,7537,7741)

def run(out):
    logging.disable(logging.CRITICAL)
    rows=[]
    for seed in SEEDS:
        for case in ('healthy','stopped','stale'):
            with tempfile.TemporaryDirectory() as d:
                rows.append(integrate(Path(d),seed,case,native=JiuwenCards()))
    assert all(r['native_jiuwen_used'] and not r['authority'] for r in rows)
    out.write_text(json.dumps({'software':version('JiuwenMemory'),
         'backend':JiuwenCards.backend,'runs':len(rows),'seeds':SEEDS,
         'all_native_roundtrips_isolation_and_revision_assertions_passed':True,'rows':rows,
         'scope':'synthetic, no raw telemetry, no network, in-process SDK, no persistent SDK restart guarantee'},
         sort_keys=True,ensure_ascii=False,allow_nan=False,indent=2)+'\n')
    print(len(rows),'actual integrated Jiuwen add/search runs with scope isolation and revision projections, offline.')
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--out',type=Path,default=Path('jiuwen_v10_results.json'));run(a.parse_args().out)
