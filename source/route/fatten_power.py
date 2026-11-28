# Widens the traces of supply / switch-node nets in place (no re-route): every segment of such a net becomes its
# own trace, as wide as its target width (from the net's current, IPC-2221 10 C rise) or as wide as the copper
# around it allows (GAP to every other-net trace, via, pad and plane on that layer), whichever is smaller, in 0.02 mm
# steps. The centre line stays where it is, so connectivity and the rest of the board are unchanged.
# Usage: COPPER=final/copper.json ROUTES=final/routes.json python3 fatten_power.py   (rewrites both)
import json, os, math, collections
from shapely.geometry import Point, LineString, box, Polygon
from shapely.ops import unary_union
from shapely.strtree import STRtree
D = os.path.dirname(os.path.abspath(__file__))
CP, RP = os.environ["COPPER"], os.environ["ROUTES"]
cu, rt = json.load(open(CP)), json.load(open(RP))
P = json.load(open(D + "/../design/pads.json")); pads, fvias = P["pads"], P["footprintVias"]
GAP, STEP = 0.1, 0.02
SLIDE, SLIDE_MIN, slid = float(os.environ.get("SLIDE", 0.8)), 1.0, 0
import re
FAST = re.compile(r"^(HDMI_TX_[CD]|MIPI_|PCIE20_|USB_OTG0_D|EMMC_|CM4_SD_|DDR_)")
REF_OF = {"inner1": ("top",), "inner4": ("bottom", "inner3")}  # ground layer -> layers whose fast traces it references. inner2 is the supply layer: a supply trace already there cuts its island whatever its width, so widening it adds no gap under a fast trace
CUR = {"VCC5V0_SYS": 2.5, "VCC3V3_SYS": 2.0, "VCC_1V8": 0.8, "VCC_3V3": 0.6, "VCC3V3_PMU": 0.2, "VCCA_1V8": 0.3, "VCCA1V8_PMU": 0.2,
       "VDDA_0V9": 0.3, "VDDA0V9_PMU": 0.1, "VCCIO_SD": 0.3, "VCC3V3_SD": 0.5, "VCCIO6": 0.1, "VCCIO_ACODEC": 0.1, "VCCA1V8_IMAGE": 0.1,
       "VDDA0V9_IMAGE": 0.1, "SW1": 2.5, "SW2": 2.0, "SW3": 1.5, "SW4": 1.0, "SW5": 1.5, "SW_CPU": 3.0, "SW_3V3": 2.5}
def i_max(w, outer):
    a = w / 0.0254 * (1.378 if outer else 0.669)
    return 0.048 * 10 ** 0.44 * a ** 0.725  # external curve for inner layers too (IPC-2152), as si/power_dc.py
def w_need(amps, outer):
    w = 0.1
    while i_max(w, outer) < amps and w < 3: w += 0.02
    return round(w, 2)
padg = lambda p: Point(p["x"], p["y"]).buffer(p["w"] / 2, 16) if p["shape"] == "circle" else box(p["x"] - p["w"] / 2, p["y"] - p["h"] / 2, p["x"] + p["w"] / 2, p["y"] + p["h"] / 2)
plane_geo = []
if os.environ.get("PLANES") and os.path.exists(os.environ["PLANES"]):
    for q in json.load(open(os.environ["PLANES"])):
        plane_geo.append((q["layer"], q["net"], Polygon([(a["x"], a["y"]) for a in q["outer"]], [[(a["x"], a["y"]) for a in h] for h in q["holes"]]).buffer(0)))
B = P["board"]; EDGE = 0.3 - GAP  # copper stays 0.3 mm from the board edge and the mounting holes (GAP is added by the test)
edge_geo = [box(B["x0"] - 5, B["y0"] - 5, B["x0"] + EDGE, B["y1"] + 5), box(B["x1"] - EDGE, B["y0"] - 5, B["x1"] + 5, B["y1"] + 5),
            box(B["x0"] - 5, B["y0"] - 5, B["x1"] + 5, B["y0"] + EDGE), box(B["x0"] - 5, B["y1"] - EDGE, B["x1"] + 5, B["y1"] + 5)]
edge_geo += [Point(h).buffer(1.35 + EDGE) for h in ((0, 0), (33, 0), (0, -48), (33, -48))]
def obstacles(layer, net):
    g = [padg(p) for p in pads if p["layer"] == layer and p["net"] != net] + edge_geo
    g += [LineString([(q["x"], q["y"]) for q in t["pts"]]).buffer(t["w"] / 2) for t in cu["traces"] if t["layer"] == layer and t["net"] != net and len(t["pts"]) > 1]
    g += [Point(v["x"], v["y"]).buffer(v["d"] / 2) for v in cu["vias"] + [dict(v, net="GND") for v in fvias] if v["net"] != net]
    # the return path of fast traces on the next layer (check.py / rules_check R1): no widening into w/2 + 3h around
    # them (the GAP added on top only makes it stricter); an existing trace there stays as it is
    for t in cu["traces"]:
        if t["layer"] in REF_OF.get(layer, ()) and FAST.match(t["net"]) and len(t["pts"]) > 1:
            g.append(LineString([(q["x"], q["y"]) for q in t["pts"]]).buffer(t["w"] / 2 + 3 * 0.0764 - GAP))
    return STRtree(g), g
new, changed, report = [], 0, collections.defaultdict(list)
grown = collections.defaultdict(list)  # (layer) -> [(net, polygon)] segments already widened: later nets keep GAP from their new width
cache = {}
for t in cu["traces"]:
    n = t["net"]
    if n not in CUR or len(t["pts"]) < 2: new.append(t); continue
    outer = t["layer"] in ("top", "bottom"); target = w_need(CUR[n], outer)
    if t["w"] >= target: new.append(t); continue
    if (t["layer"], n) not in cache: cache[(t["layer"], n)] = obstacles(t["layer"], n)
    tree, gs = cache[(t["layer"], n)]
    for a, b in zip(t["pts"], t["pts"][1:]):
        seg = LineString([(a["x"], a["y"]), (b["x"], b["y"])])
        if seg.length < 1e-6: continue
        near = [gs[i] for i in tree.query(seg.buffer(target / 2 + GAP + 0.01))]
        near += [g for nn, g in grown[t["layer"]] if nn != n and g.distance(seg) < target / 2 + GAP + 0.6]
        u = unary_union(near) if near else None
        w = t["w"]
        while w + STEP <= target + 1e-9:
            if u is not None and seg.buffer((w + STEP) / 2, cap_style=1).difference(seg.buffer(t["w"] / 2, cap_style=1)).distance(u) < GAP - 1e-6: break
            w = round(w + STEP, 3)
        if w < target - 1e-9 and seg.length >= SLIDE_MIN and u is not None and SLIDE:
            # slide: the same piece on a parallel lane up to SLIDE mm to either side, where it can be wider; two short
            # jogs (same width) join it to the old end points. Taken only if it is at least 0.1 mm wider than in place.
            (ax, ay), (bx, by) = seg.coords; nx, ny = -(by - ay) / seg.length, (bx - ax) / seg.length; best = None
            wide = unary_union(near + [gs[i] for i in tree.query(seg.buffer(SLIDE + target / 2 + GAP + 0.01))] + [g for nn, g in grown[t["layer"]] if nn != n and g.distance(seg) < SLIDE + target])
            old = seg.buffer(t["w"] / 2, cap_style=1)
            def fit(line, w0):  # widest the line can be (from w0 up), None if it does not even fit at w0
                if line.buffer(w0 / 2, cap_style=1).difference(old).distance(wide) < GAP - 1e-6: return None
                while w0 + STEP <= target + 1e-9 and line.buffer((w0 + STEP) / 2, cap_style=1).difference(old).distance(wide) >= GAP - 1e-6: w0 = round(w0 + STEP, 3)
                return w0
            for k in range(1, int(SLIDE / 0.05) + 1):
                for sgn in (1, -1):
                    o = sgn * k * 0.05; A2, B2 = (ax + nx * o, ay + ny * o), (bx + nx * o, by + ny * o)
                    w2 = fit(LineString([A2, B2]), t["w"])
                    if w2 is None or w2 < w + 0.1 or (best is not None and w2 <= best[0] + 1e-9): continue
                    j1, j2 = fit(LineString([(ax, ay), A2]), t["w"]), fit(LineString([B2, (bx, by)]), t["w"])  # the two jogs: as wide as fits, up to the lane
                    if j1 is None or j2 is None: continue
                    best = (w2, [((ax, ay), A2, min(j1, w2)), (A2, B2, w2), (B2, (bx, by), min(j2, w2))])
            if best:
                w, parts = best
                for p0, p1, wp in parts:
                    new.append({"pts": [{"x": round(p0[0], 4), "y": round(p0[1], 4)}, {"x": round(p1[0], 4), "y": round(p1[1], 4)}], "layer": t["layer"], "w": wp, "net": n})
                    grown[t["layer"]].append((n, LineString([p0, p1]).buffer(wp / 2, cap_style=1)))
                changed += 1; slid += 1
                report[n].append((round(seg.length, 2), w, target, t["layer"])); continue
        new.append({"pts": [dict(a), dict(b)], "layer": t["layer"], "w": w, "net": n})
        if w > t["w"]: grown[t["layer"]].append((n, seg.buffer(w / 2, cap_style=1)))
        if w > t["w"]: changed += 1
        report[n].append((round(seg.length, 2), w, target, t["layer"]))
cu["traces"] = new
for n in rt["nets"]:
    if n in CUR: rt["nets"][n]["segs"] = [dict(t) for t in cu["traces"] if t["net"] == n]
json.dump(cu, open(CP, "w")); json.dump(rt, open(RP, "w"))
print(f"widened {changed} segments, {slid} of them moved to a wider parallel lane")
for n, segs in report.items():
    short = [s for s in segs if s[1] < s[2]]
    worst = max((s for s in short), key=lambda s: s[0], default=None)
    print(f"{n:14s} target {segs[0][2]} mm outer / {w_need(CUR[n], False)} inner: {len(short)} of {len(segs)} segments still narrower; longest such {worst}")
