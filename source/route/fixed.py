# Fixed copper in board coordinates, with module net names: the routed LPDDR4 block (ddr.lane.routed.json, made
# with the RK3566 at the origin), the ground stitching vias of its layer changes and the reserved escape stubs.
# Output: fixed.json {traces: [{pts, layer, w, net}], vias: [{x, y, d, hole, net}]}
import json, os
D = os.path.dirname(os.path.abspath(__file__))
net = json.load(open(D + "/../design/netlist.json"))
pins = {c["ref"]: c["pins"] for c in net["components"]}
RK = (15.2, -19.0)
traces, vias, dropped = [], [], []
def add(t, name):
    r = t["route"]
    cur, layer = [], r[0].get("layer")
    def flush():
        if len(cur) > 1:
            traces.append({"pts": [{"x": round(p["x"] + RK[0], 5), "y": round(p["y"] + RK[1], 5)} for p in cur], "layer": layer, "w": cur[0].get("width", 0.11), "net": name})
    for p in r:
        if p["route_type"] == "via":
            flush(); cur = []
            vias.append({"x": round(p["x"] + RK[0], 5), "y": round(p["y"] + RK[1], 5), "d": p.get("via_diameter", 0.25), "hole": p.get("via_hole_diameter", 0.15), "net": name})
            layer = p["to_layer"]
            continue
        if p["layer"] != layer:
            flush(); cur = []; layer = p["layer"]
        # a segment takes the width of its start point; where that changes (a neck-down), a new run starts at the
        # shared point so the copper stays continuous
        if len(cur) > 1 and cur[-1].get("width", 0.11) != cur[0].get("width", 0.11):
            last = cur[-1]; flush(); cur = [last]
        cur.append(p)
    flush()
for t in json.load(open(D + "/ddr.lane.routed.json"))["traces"]:
    if t["connection_name"].startswith("power_"):
        continue  # the router's copy of the supplied power fanout; the fanout itself is read below
    add(t, "DDR_" + t["connection_name"])
# (the supplied power fanout, power.fanout.json, was made for the RAM position of the v22 block; since the in-spec
# block the supply and ground balls get their vias from fanout_bga.py and their remaining drops from route.ts)
# ground vias beside DDR layer changes (ddr_return.py: return-path stitching), board coordinates
if os.path.exists(D + "/ddr_return_vias.json"):
    vias += [dict(v) for v in json.load(open(D + "/ddr_return_vias.json"))]
# escape stubs reserved before the DDR solve (ddr_reserve.py) are fixed copper of their nets
if os.path.exists(D + "/escape_stubs.json"):
    st = json.load(open(D + "/escape_stubs.json"))
    traces += [dict(t) for t in st["traces"]]; vias += [dict(v) for v in st["vias"]]
json.dump({"traces": traces, "vias": vias}, open(D + "/fixed.json", "w"))
print("traces", len(traces), "vias", len(vias), "dropped", dropped)
