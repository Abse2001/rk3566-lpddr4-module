# Prepares the finished 0.1.22 routing for eco_prepare.py when the frozen DDR block itself is replaced: writes copies
# of final/copper.json and final/routes.json without
#   - the old block (all DDR_* nets),
#   - the supplied power fanout of the old RAM position (power.fanout.json): every U2 entry, and each U1 entry whose
#     ball now has a via in its pad (bga_vias.json),
#   - the escape stub copper that fixed.py supplies again.
# Everything else stays and eco_prepare.py decides net by net what the new block, the moved parts and the new
# fixed copper still allow. Usage: python3 eco_ddr_old.py <out dir>
import json, os, sys, math
D = os.path.dirname(os.path.abspath(__file__)); OUT = sys.argv[1]; RK = (15.2, -19.0)
cu = json.load(open(D + "/final/copper.json")); rt = json.load(open(D + "/final/routes.json"))
bv = {v["ball"] for v in json.load(open(D + "/bga_vias.json"))}
net = json.load(open(D + "/../design/netlist.json")); pins = {c["ref"]: c["pins"] for c in net["components"]}
drop_v, drop_t = [], []  # (net, x, y) / (net, layer, [(x, y)])
for t in json.load(open(D + "/power.fanout.json")):
    _, ref, ball = t["connection_name"].split("_", 2)
    if not (ref == "U2" or f"{ref}.{ball}" in bv): continue
    n = pins[ref].get(ball); r = t["route"]
    for p in r:
        if p["route_type"] == "via": drop_v.append((n, p["x"] + RK[0], p["y"] + RK[1]))
    drop_t.append((n, [(p["x"] + RK[0], p["y"] + RK[1]) for p in r]))
def on_fanout(t):
    for n, pts in drop_t:
        if n == t["net"] and all(any(math.hypot(q["x"] - x, q["y"] - y) < 2e-3 for x, y in pts) for q in t["pts"]): return True
    return False
T = [t for t in cu["traces"] if not t["net"].startswith("DDR_") and not on_fanout(t)]
V = [v for v in cu["vias"] if not v["net"].startswith("DDR_") and not any(n == v["net"] and math.hypot(v["x"] - x, v["y"] - y) < 2e-3 for n, x, y in drop_v)]
print("traces", len(cu["traces"]), "->", len(T), "vias", len(cu["vias"]), "->", len(V))
os.makedirs(OUT, exist_ok=True)
json.dump({"traces": T, "vias": V}, open(OUT + "/old_copper.json", "w"))
nets = {n: {"segs": [dict(t) for t in T if t["net"] == n], "vias": [dict(v) for v in V if v["net"] == n]} for n in rt["nets"] if not n.startswith("DDR_")}
json.dump(dict(rt, nets=nets), open(OUT + "/old_routes.json", "w"))
