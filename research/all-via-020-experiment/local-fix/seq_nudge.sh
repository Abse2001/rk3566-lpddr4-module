# $1 = target x,y for 1267
python3 - "$1" <<'PY'
import json,sys
x,y=map(float,sys.argv[1].split(","))
cu=json.load(open("local-fix/copper-m.json")); v=cu["vias"][1267]
for t in cu["traces"]:
    if t["net"]!=v["net"]: continue
    for k in (0,len(t["pts"])-1):
        if abs(t["pts"][k]["x"]-v["x"])<1e-6 and abs(t["pts"][k]["y"]-v["y"])<1e-6: t["pts"][k]={"x":x,"y":y}
v["x"],v["y"]=x,y; json.dump(cu,open("local-fix/copper-t.json","w"))
PY
P=spec-hardening/github-handoff-final/pads.json
python3 local-fix/nudge.py local-fix/copper-t.json $P local-fix/copper-t1.json 1284 0.08 | tail -2
python3 local-fix/nudge.py local-fix/copper-t1.json $P local-fix/copper-t2.json 1242 0.05 | tail -2
python3 local-fix/nudge.py local-fix/copper-t2.json $P local-fix/copper-t3.json 1267,1284,1242 0.08 | tail -2
