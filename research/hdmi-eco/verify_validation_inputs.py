"""Fail closed if simulations no longer represent the reviewed circuit source."""
from pathlib import Path
import json,re,hashlib,collections
R=Path(__file__).resolve().parents[2];P=R/'research/hdmi-eco';O=P/'validation'
def verify():
    expected=json.loads((P/'si/circuit-package-manifest.json').read_text())
    for n,h in expected.items():assert hashlib.sha256((R/n).read_bytes()).hexdigest()==h,('Board/build source changed; re-extract and review model inputs:',n)
    d=json.loads((P/'eco-routed.json').read_text());counts={}
    for kind in ['ports','traces','vias','pours']:
        actual=[]
        for p in sorted((R/'board-data').glob(kind+'-*.ts'),key=lambda p:int(p.stem.split('-')[-1])):
            m=re.search(r'JSON.parse\(("(?:\\.|[^"\\])*")\)',p.read_text());assert m,p
            actual+=json.loads(json.loads(m[1]))
        normalize=lambda q:{k:v for k,v in q.items() if k!='st'}
        counter=lambda q:collections.Counter(json.dumps(normalize(x),sort_keys=True) for x in q)
        assert counter(actual)==counter(d[kind]),('board-data differs from simulated ECO',kind)
        counts[kind]=len(actual)
    out={'result':'PASS','board_dependency_hashes_verified':len(expected),'copper_fixture_matches_actual_board_data':counts,'scope':'This guard freezes the board/build sources represented by these models. It is not an electrical signoff.'}
    O.mkdir(exist_ok=True);(O/'input-verification.json').write_text(json.dumps(out,indent=2)+'\n');print(out)
    return out
if __name__=='__main__':verify()
