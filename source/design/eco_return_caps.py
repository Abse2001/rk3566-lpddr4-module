# Return-path capacitors for the LPDDR4 block (route/ddr_return.py: a DDR via between an outer layer and inner3 needs
# a VCC_DDR-to-ground capacitor within 5 mm, at most 4 such vias per capacitor). Adds 100 nF 0201 parts between
# VCC_DDR and GND until every such via is served or no more fit:
#   1. the capacitors the solver's problem already carries (route/ddr.input.json, C_RETURN_VCC_DDR_*), at their
#      positions, where they are legal on the whole board,
#   2. then one at a time next to the largest group of vias still without one.
# A position is legal as in costdown/place_new.py: JLCPCB SMD spacing to every part on its side, no courtyard overlap,
# pads CLR mm from all fixed copper and pads on its side (vias count on both sides), inside the board, off the holes.
# No existing part moves. The parts are the netlist's C(VCC_DDR, GND) "return" entries (netlist.py N_RETURN): run
# this with DRY=1 to see how many fit, set N_RETURN, run netlist.py, then run this to write placement.json.
import json, math, os, sys
from shapely.geometry import box, Point, LineString
from shapely.ops import unary_union
from shapely.affinity import rotate as srot, translate
S = os.path.dirname(os.path.abspath(__file__)) + "/.."; RK = (15.2, -19.0)
net = json.load(open(S + "/design/netlist.json")); fp = json.load(open(S + "/design/footprints.json"))
place = json.load(open(S + "/design/placement.json"))
P = json.load(open(S + "/design/pads.json")); pads, fvias = P["pads"], P["footprintVias"]
# COPPER=copper.json ISLAND=planes.json KEEP=C152,C153: a later pass on a routed board. The capacitors named in KEEP
# stay; the others are placed again clear of all routed copper, and pin 1 must take a via inside the VCC_DDR island
# of planes.json (under the SoC the inner2 plane belongs to other rails, and a capacitor there cannot reach VCC_DDR).
# SITES=file.json records the via site found for each pad of the newly placed parts.
fx = json.load(open(os.environ.get("COPPER", S + "/route/fixed.json"))); bv = json.load(open(S + "/route/bga_vias.json"))
comps = {c["ref"]: c for c in net["components"]}
ROLE = "C_100N_0201"; CLR = float(os.environ.get("CLR", 0.2)); REACH, PER_CAP = 5.0, 4
BOARD = box(-3.5, -51.5, 36.5, 3.5).buffer(-0.3)
HOLES = unary_union([Point(h).buffer(2.6) for h in [(0, 0), (33, 0), (0, -48), (33, -48)]])  # screw heads, as place.py
KIND = {"RK3566": "BGA", "LPDDR4": "BGA", "EMMC": "BGA", "BUCK_CPU": "BGA", "RK809": "QFN", "BUCK_3V3": "SOT",
        "NMOS_DUAL": "SOT", "DF40_HEADER": "CONN", "LDO_VDDQ": "SOT"}
JLC = {("chip", "chip"): 0.15, ("chip", "BGA"): 1.0, ("chip", "QFN"): 1.0, ("chip", "SOT"): 0.2, ("BGA", "BGA"): 2.0,
       ("BGA", "QFN"): 1.5, ("BGA", "SOT"): 1.0, ("QFN", "SOT"): 1.0, ("QFN", "QFN"): 1.0, ("SOT", "SOT"): 0.2}
jlc = lambda a, b: JLC.get((a, b), JLC.get((b, a), 0.3))
BODY_OUT = {"RK3566": (7.8, 7.25), "LPDDR4": (7.5, 5.0), "EMMC": (5.75, 6.5), "RK809": (3.6, 3.6)}
BODY_EXT = {"RK809": (3.6, 3.6), "BUCK_CPU": (1.0, 0.8), "BUCK_3V3": (1.45, 0.8), "NMOS_DUAL": (1.0, 0.625),
            "XTAL_24M": (1.25, 1.0), "XTAL_32K": (1.6, 0.75), "L_470N": (1.25, 1.0), "L_CPU": (1.25, 1.0),
            "L_3V3": (2.0, 2.0), "LDO_VDDQ": (1.5, 0.85)}
def outline(role, pl):
    bx = fp[role]["padBox"]; body = BODY_OUT.get(role)
    cy = {"BUCK_CPU": [-1.25, -1.05, 1.25, 1.05]}.get(role) or fp[role].get("court") or [bx[0] - .15, bx[1] - .15, bx[2] + .15, bx[3] + .15]
    g = box(min(cy[0], bx[0] - .1), min(cy[1], bx[1] - .1), max(cy[2], bx[2] + .1), max(cy[3], bx[3] + .1))
    if body: g = g.union(box(-body[0], -body[1], body[0], body[1])).envelope
    return translate(srot(g, pl.get("rot", 0), origin=(0, 0)), pl["x"], pl["y"])
def extent(role, pl):
    g = box(*fp[role]["padBox"]); body = BODY_EXT.get(role)
    if body: g = g.union(box(-body[0], -body[1], body[0], body[1]))
    return translate(srot(g, pl.get("rot", 0), origin=(0, 0)), pl["x"], pl["y"])
def padgeoms(role, pl):
    out = []
    for p in fp[role]["pads"]:
        x = -p["x"] if pl["layer"] == "bottom" else p["x"]
        g = box(x - p["w"] / 2, p["y"] - p["h"] / 2, x + p["w"] / 2, p["y"] + p["h"] / 2)
        out.append(translate(srot(g, pl.get("rot", 0), origin=(0, 0)), pl["x"], pl["y"]))
    return out
KEEP = [r for r in os.environ.get("KEEP", "").split(",") if r]
ret = [c["ref"] for c in net["components"] if c.get("group") == "return" and c["ref"] not in KEEP]
ISL = None
if os.environ.get("ISLAND"):
    from shapely.geometry import Polygon
    ISL = unary_union([Polygon([(a["x"], a["y"]) for a in q["outer"]], [[(a["x"], a["y"]) for a in h] for h in q["holes"]]).buffer(0)
                       for q in json.load(open(os.environ["ISLAND"])) if q["layer"] == "inner2" and q["net"] == "VCC_DDR"]).buffer(-0.325)
for r in ret: place.pop(r, None)  # placed again below
cop = {"top": [], "bottom": []}
for p in pads:
    if p["ref"] in ret: continue
    cop[p["layer"]].append(Point(p["x"], p["y"]).buffer(p["w"] / 2, 12) if p["shape"] == "circle" else box(p["x"] - p["w"] / 2, p["y"] - p["h"] / 2, p["x"] + p["w"] / 2, p["y"] + p["h"] / 2))
for t in fx["traces"]:
    if t["layer"] in cop: cop[t["layer"]].append(LineString([(q["x"], q["y"]) for q in t["pts"]]).buffer(t["w"] / 2))
for v in fx["vias"] + bv + fvias:
    g = Point(v["x"], v["y"]).buffer(v["d"] / 2, 12); cop["top"].append(g); cop["bottom"].append(g)
cop = {k: unary_union(v) for k, v in cop.items()}
# routed vias of a pad's own net may sit in or next to that pad (a plane drop already there): per-net copper
own = {n: {l: unary_union([Point(v["x"], v["y"]).buffer(v["d"] / 2, 12) for v in fx["vias"] if v["net"] == n]) for l in ("top", "bottom")} for n in ("VCC_DDR", "GND")} if os.environ.get("COPPER") else None
occ = {"top": [], "bottom": []}; ext = {"top": [], "bottom": []}
for r, pl in place.items():
    if r not in comps: continue
    role = comps[r]["role"]; o = outline(role, pl)
    if r in ("J1", "J2"): o = box(pl["x"] - 2.0, pl["y"] - 11.1, pl["x"] + 2.0, pl["y"] + 11.1)
    occ[pl["layer"]].append(o); ext[pl["layer"]].append((KIND.get(role, "chip"), extent(role, pl)))
# a pad must be able to take a via of its net: a site whose centre is on the pad and that clears all other-net fixed
# copper and pads by VIA_CLR on every layer (the plane drop the router will make)
VIA_CLR = 0.13
from shapely.strtree import STRtree
_L = ["top", "inner1", "inner2", "inner3", "inner4", "bottom"]
_cu = {l: [] for l in _L}
for p in pads:
    if p["ref"] in ret: continue
    _cu[p["layer"]].append((Point(p["x"], p["y"]).buffer(p["w"] / 2, 12) if p["shape"] == "circle" else box(p["x"] - p["w"] / 2, p["y"] - p["h"] / 2, p["x"] + p["w"] / 2, p["y"] + p["h"] / 2), p["net"]))
for t in fx["traces"]: _cu[t["layer"]].append((LineString([(q["x"], q["y"]) for q in t["pts"]]).buffer(t["w"] / 2), t["net"]))
for v in fx["vias"] + bv + [dict(v, net="GND") for v in fvias]:
    for l in _L: _cu[l].append((Point(v["x"], v["y"]).buffer(v["d"] / 2, 12), v["net"]))
_tr = {l: STRtree([g for g, _ in _cu[l]]) for l in _L}
def via_site(padg, netname):
    x0, y0, x1, y1 = padg.bounds
    for i in range(int((x1 - x0) / 0.05) + 1):
        for j in range(int((y1 - y0) / 0.05) + 1):
            c = Point(x0 + i * 0.05, y0 + j * 0.05); g = c.buffer(0.125, 12)
            if netname == "VCC_DDR" and ISL is not None and not ISL.contains(c): continue
            if all(_cu[l][k][1] == netname or _cu[l][k][0].distance(g) >= VIA_CLR for l in _L for k in _tr[l].query(g.buffer(VIA_CLR))): return (round(c.x, 4), round(c.y, 4))
    return None
def legal(pl):
    o = outline(ROLE, pl); lay = pl["layer"]
    if not BOARD.contains(o) or o.intersects(HOLES): return False
    if any(o.intersects(o2) for o2 in occ[lay]): return False
    e = extent(ROLE, pl)
    if any(e.distance(e2) < jlc("chip", k2) - 1e-6 for k2, e2 in ext[lay]): return False
    pg = padgeoms(ROLE, pl)  # pin 1 = VCC_DDR, pin 2 = GND
    if own is None:
        if not all(cop[lay].distance(g) >= CLR for g in pg): return False
    elif not all(copx[n][lay].distance(g) >= CLR for g, n in zip(pg, ("VCC_DDR", "GND"))): return False
    a = via_site(pg[0], "VCC_DDR"); b = a and via_site(pg[1], "GND")
    if a and b: pl["_sites"] = [a, b]
    return bool(a and b)
copx = {n: {l: cop[l].difference(own[n][l].buffer(0.001)) for l in ("top", "bottom")} for n in ("VCC_DDR", "GND")} if own else None
def take(pl):
    occ[pl["layer"]].append(outline(ROLE, pl)); ext[pl["layer"]].append(("chip", extent(ROLE, pl)))
    u = unary_union(padgeoms(ROLE, pl)); cop[pl["layer"]] = cop[pl["layer"]].union(u)
    if copx:
        for n in copx: copx[n][pl["layer"]] = copx[n][pl["layer"]].union(u)
# the DDR vias that change to/from inner3 (board coordinates)
R = json.load(open(S + "/route/ddr.lane.routed.json"))
matched = {n for g in R.get("buses", []) + R.get("differentialPairs", []) for n in g["connectionNames"]}
dem = [(p["x"] + RK[0], p["y"] + RK[1]) for t in R["traces"] if t["connection_name"] in matched for p in t["route"]
       if p["route_type"] == "via" and "inner3" in (p["from_layer"], p["to_layer"])]
caps = [(pl["x"], pl["y"]) for r, pl in place.items() if r in comps and len(comps[r]["pins"]) == 2 and set(comps[r]["pins"].values()) == {"VCC_DDR", "GND"}]
def uncapped(caps):
    served = {k: [] for k in range(len(caps))}
    opts = [[k for k, c in enumerate(caps) if math.hypot(c[0] - d[0], c[1] - d[1]) <= REACH] for d in dem]
    def assign(i, tried):
        for k in opts[i]:
            if k in tried: continue
            tried.add(k)
            if len(served[k]) < PER_CAP: served[k].append(i); return True
            for j, e in enumerate(served[k]):
                if assign(e, tried): served[k][j] = i; return True
        return False
    return [dem[i] for i in range(len(dem)) if not assign(i, set())]
new = []
# 1. the solver problem's own return capacitors (pin 1 = VCC_DDR below pin 2: rotation 270 on the bottom)
I = json.load(open(S + "/route/ddr.input.json")); seen = {}
for o in I["obstacles"]:
    if str(o.get("componentId", "")).startswith("C_RETURN_VCC_DDR"): seen.setdefault(o["componentId"], []).append(o)
for cid, (a, b) in ([] if KEEP else sorted(seen.items())):
    v, g = (a, b) if "VCC_DDR" in a["connectedTo"] else (b, a)
    x, y = (a["center"]["x"] + b["center"]["x"]) / 2 + RK[0], (a["center"]["y"] + b["center"]["y"]) / 2 + RK[1]
    ang = math.degrees(math.atan2(v["center"]["y"] - g["center"]["y"], v["center"]["x"] - g["center"]["x"]))
    lay = a["layers"][0]; rot = round((ang if lay == "bottom" else ang + 180) / 90) * 90 % 360  # pin 1 at +x on the bottom at rotation 0
    pl = {"x": round(x, 4), "y": round(y, 4), "rot": rot, "layer": lay}
    ok = legal(pl)
    print(f"{cid} at ({pl['x']}, {pl['y']}) rot {rot} {lay}: {'fits' if ok else 'NOT legal on the board (skipped)'}")
    if ok: take(pl); new.append(pl)
# 2. more, next to the largest group of vias still unserved
STEP = 0.1
while True:
    un = uncapped(caps + [(p["x"], p["y"]) for p in new])
    if not un: break
    grp = max(([q for q in un if math.hypot(q[0] - u[0], q[1] - u[1]) <= 4.0] for u in un), key=len)
    tx, ty = sum(q[0] for q in grp) / len(grp), sum(q[1] for q in grp) / len(grp)
    best = None; n = int(6 / STEP)
    for dx, dy in sorted(((i * STEP, j * STEP) for i in range(-n, n + 1) for j in range(-n, n + 1)), key=lambda d: math.hypot(*d)):
        x, y = tx + dx, ty + dy
        cov = sum(1 for q in un if math.hypot(q[0] - x, q[1] - y) <= REACH)
        if not cov or (best and cov <= best[0]): continue
        if best and math.hypot(dx, dy) > best[2] + 1.0: break
        for lay in ("bottom", "top"):
            for rot in (0, 90):
                pl = {"x": round(x, 3), "y": round(y, 3), "rot": rot, "layer": lay}
                if legal(pl): best = (cov, pl, math.hypot(dx, dy)); break
            if best and best[1]["x"] == round(x, 3) and best[1]["y"] == round(y, 3): break
        if best and best[0] >= min(PER_CAP, len(un)): break
    if not best: print("no legal spot for", len(un), "vias still unserved:", [(round(q[0], 2), round(q[1], 2)) for q in un]); break
    take(best[1]); new.append(best[1])
    print(f"added at ({best[1]['x']}, {best[1]['y']}) rot {best[1]['rot']} {best[1]['layer']}: {best[0]} unserved vias in reach, {len(un)} were unserved")
print("return capacitors:", len(new), "| DDR vias to/from inner3:", len(dem), "| still unserved:", len(uncapped(caps + [(p['x'], p['y']) for p in new])))
if os.environ.get("SITES"): json.dump([{"x": p["x"], "y": p["y"], "rot": p["rot"], "layer": p["layer"], "sites": p["_sites"]} for p in new], open(os.environ["SITES"], "w"))
for p in new: p.pop("_sites", None)
if os.environ.get("DRY"): sys.exit(0)
assert len(ret) == len(new), f"netlist has {len(ret)} return capacitors, {len(new)} fit: set N_RETURN in netlist.py"
for r, pl in zip(ret, new): place[r] = dict(pl, schX=0, schY=0)
json.dump(place, open(S + "/design/placement.json", "w"), indent=0)
print("placed", ret)
