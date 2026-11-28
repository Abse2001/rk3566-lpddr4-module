# Parallel vias for supply nets: every via that carries more than VIA_OK amps (DC current solve, si/power_dc.py)
# gets extra vias next to it until each carries less, joined to the original by a short stub on every layer the
# via connects. A new via must clear all other-net copper on every layer by GAP, keep PITCH to every other via
# (hole-to-hole spacing) and its stubs must clear the other nets on their layers and stay out of the return-path
# zone of fast traces on the next layer. Up to ROUNDS passes (the currents are solved again after each).
# Usage: COPPER=... PLANES=... python3 via_parallel.py   (rewrites COPPER; prints what stays overloaded)
import json, os, sys, math, re, collections
from shapely.geometry import Point, LineString, box
from shapely.strtree import STRtree
D = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, D + "/../si"); import power_dc
CP = os.environ["COPPER"]; cu = json.load(open(CP)); pl = json.load(open(os.environ["PLANES"]))
P = json.load(open(D + "/../design/pads.json")); pads, fvias = P["pads"], P["footprintVias"]
GAP, PITCH, VD, VH, VIA_OK, ROUNDS, WSTUB = 0.1, 0.45, 0.25, 0.15, 0.6, 4, 0.25
LAYERS = ["top", "inner1", "inner2", "inner3", "inner4", "bottom"]
FAST = re.compile(r"^(HDMI_TX_[CD]|MIPI_|PCIE20_|USB_OTG0_D|EMMC_|CM4_SD_|DDR_)")
REF_OF = {"inner1": ("top",), "inner4": ("bottom", "inner3"), "inner2": ("inner3",)}
padg = lambda p: Point(p["x"], p["y"]).buffer(p["w"] / 2, 16) if p["shape"] == "circle" else box(p["x"] - p["w"] / 2, p["y"] - p["h"] / 2, p["x"] + p["w"] / 2, p["y"] + p["h"] / 2)
tg = lambda t: LineString([(q["x"], q["y"]) for q in t["pts"]]).buffer(t["w"] / 2)
def trees(net):
    out = {}
    for l in LAYERS:
        g = [tg(t) for t in cu["traces"] if t["layer"] == l and t["net"] != net and len(t["pts"]) > 1]
        g += [padg(p) for p in pads if p["layer"] == l and p["net"] != net]
        g += [Point(v["x"], v["y"]).buffer(v["d"] / 2) for v in cu["vias"] + [dict(v, net="GND") for v in fvias] if v["net"] != net]
        ref = [LineString([(q["x"], q["y"]) for q in t["pts"]]).buffer(t["w"] / 2 + 3 * 0.0764) for t in cu["traces"] if t["layer"] in REF_OF.get(l, ()) and FAST.match(t["net"]) and len(t["pts"]) > 1]
        out[l] = (STRtree(g), g, STRtree(ref) if ref else None, ref)
    return out
def clear(tr, geom, gap):
    tree, g = tr[0], tr[1]
    return all(g[i].distance(geom) >= gap - 1e-6 for i in tree.query(geom.buffer(gap + 0.01)))
def off_ref(tr, geom):
    return tr[2] is None or not any(tr[3][i].intersects(geom) for i in tr[2].query(geom))
added_total = 0; left = []
nets = [n for n in power_dc.CUR if not n.startswith("SW")]
for rnd in range(ROUNDS):
    res = {r["net"]: r for r in power_dc.run(cu, pl, pads) if "via_currents" in r}
    added = 0
    for net in nets:
        hot = [(x, y, i) for x, y, i in res.get(net, {}).get("via_currents", []) if i > VIA_OK]
        if not hot: continue
        tr = trees(net); allv = [(v["x"], v["y"]) for v in cu["vias"] + fvias]
        for x, y, i in sorted(hot, key=lambda h: -h[2]):
            disc = Point(x, y).buffer(VD / 2)
            Ls = {t["layer"] for t in cu["traces"] if t["net"] == net and len(t["pts"]) > 1 and tg(t).intersects(disc)} | {p["layer"] for p in pads if p["net"] == net and padg(p).intersects(disc)}
            if any(q["net"] == net and q["layer"] not in Ls for q in pl): Ls |= {q["layer"] for q in pl if q["net"] == net}
            want = math.ceil(i / VIA_OK) - 1; got = 0
            cands = [(x + r * math.cos(a), y + r * math.sin(a)) for r in (0.45, 0.55, 0.7) for a in [k * math.pi / 8 for k in range(16)]]
            for cx, cy in cands:
                if got >= want: break
                if any(math.hypot(cx - vx, cy - vy) < PITCH - 1e-6 for vx, vy in allv): continue
                g = Point(cx, cy).buffer(VD / 2); stub = LineString([(x, y), (cx, cy)]).buffer(WSTUB / 2)
                if not all(clear(tr[l], g, GAP) for l in LAYERS): continue
                Lst = [l for l in Ls if not any(q["net"] == net and q["layer"] == l for q in pl)]  # on its own island no stub is needed
                if not all(clear(tr[l], stub, GAP) and off_ref(tr[l], stub) for l in Lst): continue
                cu["vias"].append({"x": round(cx, 4), "y": round(cy, 4), "d": VD, "hole": VH, "net": net}); allv.append((cx, cy))
                for l in Lst: cu["traces"].append({"pts": [{"x": round(x, 4), "y": round(y, 4)}, {"x": round(cx, 4), "y": round(cy, 4)}], "layer": l, "w": WSTUB, "net": net})
                got += 1; added += 1
    added_total += added
    print(f"round {rnd}: {added} vias added", flush=True)
    if not added: break
res = power_dc.run(cu, pl, pads)
for r in res:
    if r.get("via_currents") and r["via_max_A"] > VIA_OK and not r["net"].startswith("SW"): print(f"  {r['net']}: still {sum(1 for v in r['via_currents'] if v[2] > VIA_OK)} vias over {VIA_OK} A (max {r['via_max_A']} A)")
json.dump(cu, open(CP, "w")); print("total added", added_total)
