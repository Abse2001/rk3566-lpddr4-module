#!/bin/bash
# verify.sh <router copper> <workdir>: full verification of a candidate board (planes with ground fill, slimmed;
# design check; DC audit; pair delay; DDR timing; rule audit). Prints one block; nothing is installed.
SRC=$1; F=$2; cd "$(dirname "$0")/.."; mkdir -p $F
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
json.dump(rt,open(F+'/routes.json','w'))
PY
(cd route && COPPER=../$F/copper.json PLANES_OUT=../$F/planes.json python3 planes.py > ../$F/planes.txt 2>&1; PLANES=../$F/planes.json T=0.02 python3 slim_planes.py > /dev/null
 grep -E "^V|ground fill" ../$F/planes.txt | awk '{print "  planes:", $0}' | cut -c1-110)
COPPER=$F/copper.json PLANES=$F/planes.json python3 check.py > $F/check.txt 2>&1; echo "design check exit $?"
grep -E "^DRC|^Connect|^Reference|^Differential|   open" $F/check.txt | cut -c1-170
(cd route && COPPER=../$F/copper.json python3 pair_delay.py > ../$F/pair_delay.txt 2>&1; echo "pair delay: $(grep -c '^PASS' ../$F/pair_delay.txt) pass, $(grep -c '^FAIL' ../$F/pair_delay.txt) fail"
 COPPER=../$F/copper.json python3 ddr_timing.py > ../$F/ddr.txt 2>&1; echo "ddr: $(grep RESULT ../$F/ddr.txt | tr '\n' ' ')")
COPPER=$F/copper.json PLANES=$F/planes.json python3 si/rules_check.py > $F/rules.txt 2>&1; cut -c1-300 $F/rules.txt | grep -v "^WARN R2\|^WARN R5\|SUMMARY"
costdown/dc.sh $F | grep "^FAIL" | cut -c1-200
