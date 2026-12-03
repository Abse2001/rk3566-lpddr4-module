# Return paths at the layer changes of the LPDDR4 block, on the board (Rockchip RK356x design guide, layer changes;
# the same rules as the solver-side validator, ReturnPathRules):
#   - every DDR signal via has a ground via within STITCH mm (30 mil, centre to centre): top, inner3 and bottom all
#     keep ground as a reference (inner1 under top, inner4 between inner3 and bottom),
#   - a via between an outer layer and inner3 also changes to/from the VCC_DDR plane (inner2 above inner3): it needs
#     a VCC_DDR-to-ground capacitor within REACH mm, and one capacitor serves at most PER_CAP such vias.
# Ground vias: every GND via of COPPER (default: fixed.json + bga_vias.json, the fixed copper before routing).
# Capacitors: the two-pin parts between VCC_DDR and GND in the netlist, at their placement.
# ADD=1 (before routing, on fixed.json + bga_vias.json): puts a ground via beside each DDR via that has none, where
# one fits: 0.1 mm from all other copper on every layer (pads, DDR traces and vias, via-in-pad), drilled hole 0.2 mm
# from other copper where possible (never below 0.15 mm), holes 0.2 mm apart, 0.3 mm from the board edge. One via
# may serve several DDR vias. Output: ddr_return_vias.json (board coordinates), merged by fixed.py.
# Usage: [COPPER=final/copper.json] [ADD=1] python3 ddr_return.py      exit 1 when a via lacks its return path
import json, math, os, sys
D = os.path.dirname(os.path.abspath(__file__)); RK = (15.2, -19.0)
STITCH, PER_CAP, REACH = 0.762, 4, 5.0
REF = {"top": {"GND"}, "inner3": {"VCC_DDR", "GND"}, "bottom": {"GND"}}
R = json.load(open(D + "/ddr.lane.routed.json"))
matched = {n for g in R.get("buses", []) + R.get("differentialPairs", []) for n in g["connectionNames"]}
if os.environ.get("COPPER"): gv = [v for v in json.load(open(os.environ["COPPER"]))["vias"] if v["net"] == "GND"]
else:
    gv = [v for v in json.load(open(D + "/fixed.json"))["vias"] if v["net"] == "GND"]
    if os.path.exists(D + "/bga_vias.json"): gv += [v for v in json.load(open(D + "/bga_vias.json")) if v["net"] == "GND"]
net = json.load(open(D + "/../design/netlist.json")); pl = json.load(open(D + "/../design/placement.json"))
caps = [(c["ref"], pl[c["ref"]]["x"], pl[c["ref"]]["y"]) for c in net["components"]
        if len(c["pins"]) == 2 and set(c["pins"].values()) == {"VCC_DDR", "GND"} and c["ref"] in pl]
unstitched, demands, nvia = [], [], 0
for t in R["traces"]:
    n = t["connection_name"]
    if n not in matched: continue
    for p in t["route"]:
        if p["route_type"] != "via": continue
        nvia += 1; x, y = p["x"] + RK[0], p["y"] + RK[1]
        a, b = REF[p["from_layer"]], REF[p["to_layer"]]
        if "GND" in a & b and not any(math.hypot(v["x"] - x, v["y"] - y) <= STITCH + 1e-6 for v in gv):
            unstitched.append((n, x, y, min((math.hypot(v["x"] - x, v["y"] - y) for v in gv), default=99)))
        if a != b: demands.append((n, x, y, [k for k, (r, cx, cy) in enumerate(caps) if math.hypot(cx - x, cy - y) <= REACH]))
if os.environ.get("ADD"):
    from shapely.geometry import Point, LineString, box
    from shapely.strtree import STRtree
    P = json.load(open(D + "/../design/pads.json")); fx = json.load(open(D + "/fixed.json"))
    bv = json.load(open(D + "/bga_vias.json")) if os.path.exists(D + "/bga_vias.json") else []
    old = json.load(open(D + "/ddr_return_vias.json")) if os.path.exists(D + "/ddr_return_vias.json") else []
    key = lambda v: (round(v["x"], 4), round(v["y"], 4))
    LAY = ["top", "inner1", "inner2", "inner3", "inner4", "bottom"]
    cu = {l: [] for l in LAY}; holes = []  # other-net copper per layer; every drilled hole
    for p in P["pads"]:
        if p["net"] == "GND": continue
        cu[p["layer"]].append(Point(p["x"], p["y"]).buffer(p["w"] / 2, 16) if p["shape"] == "circle" else box(p["x"] - p["w"] / 2, p["y"] - p["h"] / 2, p["x"] + p["w"] / 2, p["y"] + p["h"] / 2))
    for t in fx["traces"]:
        if t["net"] != "GND": cu[t["layer"]].append(LineString([(q["x"], q["y"]) for q in t["pts"]]).buffer(t["w"] / 2, 8))
    for v in fx["vias"] + bv + P["footprintVias"]:
        holes.append((v["x"], v["y"]))
        if v.get("net", "GND") != "GND":
            for l in LAY: cu[l].append(Point(v["x"], v["y"]).buffer(v["d"] / 2, 16))
    trees = {l: STRtree(cu[l]) for l in LAY}
    B = P["board"]; MH = [(0, 0), (33, 0), (0, -48), (33, -48)]
    def clearance(x, y):
        """smallest distance from a 0.25 mm via at (x, y) to other-net copper on any layer; -1 where it cannot go"""
        if not (B["x0"] + 0.425 <= x <= B["x1"] - 0.425 and B["y0"] + 0.425 <= y <= B["y1"] - 0.425): return -1
        if any(math.hypot(x - hx, y - hy) < 1.35 + 0.3 + 0.125 for hx, hy in MH): return -1
        if any(math.hypot(x - hx, y - hy) < 0.35 - 1e-6 for hx, hy in holes): return -1
        g = Point(x, y).buffer(0.125, 16); m = 9.0
        for l in LAY:
            for k in trees[l].query(g.buffer(0.16)):
                m = min(m, cu[l][k].distance(g))
                if m < 0.1 + 1e-4: return -1
        return m
    todo = [(x, y) for n, x, y, d in unstitched]; added = []
    cand = {}
    for x, y in todo:
        for i in range(-30, 31):
            for j in range(-30, 31):
                cx, cy = round(x + i * 0.025, 4), round(y + j * 0.025, 4)
                if math.hypot(cx - x, cy - y) <= STITCH - 0.001 and (cx, cy) not in cand: cand[(cx, cy)] = None
    while todo:
        best = None
        for (cx, cy) in cand:
            cov = [q for q in todo if math.hypot(q[0] - cx, q[1] - cy) <= STITCH - 0.001]
            if not cov: continue
            if cand[(cx, cy)] is None: cand[(cx, cy)] = clearance(cx, cy)
            c = cand[(cx, cy)]
            if c < 0: continue
            # most DDR vias served first, then the hole rule (0.15 mm copper gap = 0.2 mm from the hole), then nearest
            k = (len(cov), min(c, 0.15), -min(math.hypot(q[0] - cx, q[1] - cy) for q in cov))
            if best is None or k > best[0]: best = (k, cx, cy, cov)
        if not best: break
        _, cx, cy, cov = best
        added.append({"x": cx, "y": cy, "d": 0.25, "hole": 0.15, "net": "GND"}); holes.append((cx, cy))
        for kxy in list(cand):
            if math.hypot(kxy[0] - cx, kxy[1] - cy) < 0.35: cand[kxy] = -1
        todo = [q for q in todo if q not in cov]
    allv = {key(v): v for v in old + added}
    json.dump(list(allv.values()), open(D + "/ddr_return_vias.json", "w"), indent=0)
    print(f"ADD: {len(added)} ground vias added ({len(allv)} in ddr_return_vias.json), {sum(1 for v in added if cand.get(key(v), 0) is not None)} placed; DDR vias still without one: {len(todo)}")
    for x, y in todo:
        near = min((math.hypot(i * 0.025, j * 0.025) for i in range(-80, 81) for j in range(-80, 81)
                    if STITCH - 0.001 < math.hypot(i * 0.025, j * 0.025) <= 2.0 and clearance(round(x + i * 0.025, 4), round(y + j * 0.025, 4)) >= 0), default=None)
        print(f"   no room within {STITCH} mm of the DDR via at board ({x:.3f}, {y:.3f}) = RK3566 + ({x - RK[0]:.2f}, {y - RK[1]:.2f}); nearest site that fits: {near if near is None else round(near, 2)} mm (not added)")
    unstitched = [u for u in unstitched if (u[1], u[2]) in todo]
# each capacitor serves up to PER_CAP layer changes within reach: assignment by augmenting paths
served = {k: [] for k in range(len(caps))}
def assign(d, tried):
    for k in d[3]:
        if k in tried: continue
        tried.add(k)
        if len(served[k]) < PER_CAP: served[k].append(d); return True
        for i, e in enumerate(served[k]):
            if assign(e, tried): served[k][i] = d; return True
    return False
uncapped = [d for d in demands if not assign(d, set())]
print(f"{nvia} DDR signal vias; ground vias considered {len(gv)}; VCC_DDR capacitors {len(caps)}; layer changes to/from inner3: {len(demands)}")
print(f"without a ground via within {STITCH} mm: {len(unstitched)}")
for n, x, y, d in unstitched: print(f"   DDR_{n} via at board ({x:.3f}, {y:.3f}) = RK3566 + ({x - RK[0]:.2f}, {y - RK[1]:.2f}): nearest ground via {d:.2f} mm")
print(f"without a VCC_DDR capacitor left within {REACH} mm ({PER_CAP} vias per capacitor): {len(uncapped)}")
for n, x, y, o in uncapped: print(f"   DDR_{n} via at board ({x:.3f}, {y:.3f}) = RK3566 + ({x - RK[0]:.2f}, {y - RK[1]:.2f}): {len(o)} capacitors in reach, all taken")
if os.environ.get("JSON_OUT"): json.dump({"unstitched": unstitched, "uncapped": [d[:3] for d in uncapped], "demands": [d[:3] for d in demands], "caps": caps}, open(os.environ["JSON_OUT"], "w"))
sys.exit(1 if unstitched or uncapped else 0)
