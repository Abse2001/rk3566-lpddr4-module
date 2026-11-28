#!/bin/bash
# finish.sh <router copper> <workdir>: the router's copper as it is (duplicates dropped), planes, design check, DC audit
set -e; SRC=$1; F=$2; cd "$(dirname "$0")/.."; mkdir -p $F
python3 - "$SRC" "$F" <<'PY'
import json,sys
src,F=sys.argv[1],sys.argv[2]; cu=json.load(open(src))
kt=lambda t:(t['net'],t['layer'],t['w'],tuple((round(p['x'],4),round(p['y'],4)) for p in t['pts']))
T,st=[],set()
for t in cu['traces']:
    k=kt(t)
    if k in st or len(t['pts'])<2: continue
    st.add(k); T.append(t)
V,sv=[],set()
for v in cu['vias']:
    k=(v['net'],round(v['x'],4),round(v['y'],4))
    if k in sv: continue
    sv.add(k); V.append(v)
json.dump({'traces':T,'vias':V},open(F+'/copper.json','w'))
rt=json.load(open('route/final/routes.json'))
for n in set(rt['nets'])|{t['net'] for t in T}: rt['nets'][n]={'segs':[dict(t) for t in T if t['net']==n],'vias':[dict(v) for v in V if v['net']==n]}
json.dump(rt,open(F+'/routes.json','w')); print('traces',len(T),'vias',len(V))
PY
(cd route && COPPER=../$F/copper.json PLANES_OUT=../$F/planes.json python3 planes.py > ../$F/planes.txt 2>&1; grep -E "^V" ../$F/planes.txt | cut -c1-100)
set +e; COPPER=$F/copper.json PLANES=$F/planes.json python3 check.py > $F/check.txt 2>&1; echo "check exit $?"
grep -E "^DRC|^Connect|^Reference|^Differential|   open" $F/check.txt | cut -c1-200
grep -A6 "^DRC" $F/check.txt | grep "^   (" | head -8
costdown/dc.sh $F
