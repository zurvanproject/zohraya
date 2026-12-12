"""Optional read-only retrieval of documented context; no runtime connection.
Atlas descriptions are references, not executable policies or empirical evidence.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3


def context(db_path):
    p=Path(db_path).resolve(strict=True)
    before=hashlib.sha256(p.read_bytes()).hexdigest()
    db=sqlite3.connect(p.as_uri()+'?mode=ro', uri=True)
    try:
        db.execute('PRAGMA query_only=ON')
        ids=('Z10','Z19','Z20','Z22','C10','R032')
        found={}
        for ident in ids:
            if ident.startswith('R'):
                row=db.execute('SELECT record FROM edges WHERE id=?',(ident,)).fetchone()
            else:
                row=db.execute('SELECT record FROM nodes WHERE id=?',(ident,)).fetchone()
            if row is None:
                raise ValueError(f'missing reference: {ident}')
            found[ident]=json.loads(row[0])
        r=found['R032']
        if (r['from'],r['to'])!=('Z20','Z19'):
            raise ValueError('unexpected relation direction')
        if r['status']!='proposed_mapping':
            raise ValueError('unexpected relation status')
    finally:
        db.close()
    after=hashlib.sha256(p.read_bytes()).hexdigest()
    if before!=after:
        raise ValueError('atlas database changed during read')
    return {'scope':'documentary_context_only','database_sha256':before,'records':found,'database_unchanged':True,'runtime_connected':False}

if __name__=='__main__':
    ap=argparse.ArgumentParser(); ap.add_argument('atlas_db'); a=ap.parse_args()
    print(json.dumps(context(a.atlas_db),ensure_ascii=False,indent=2))
