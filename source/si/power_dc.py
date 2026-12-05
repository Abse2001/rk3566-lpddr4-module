# DC current flow in every supply / switch-node net, from the routed copper: a resistor network of trace pieces
# (copper resistivity, 35 um outer / 17 um inner), vias (barrel 0.15 mm hole, 18 um plating, length = layer span)
# and inner2 power islands (each island one node, 1 mOhm to every via on it). The net's current enters at its
# source (converter pin / inductor pad / connector) and leaves evenly through its load pins (IC pins; capacitors
# draw no DC current). The solve gives the current in each piece and each via; they are judged against:
#   trace piece: IPC-2221 10 C rise for its width and layer; pieces shorter than NECK mm (pin necks, heat-sunk by
#                the pads at both ends) only warn
#   via:         VIA_WARN / VIA_FAIL amps per 0.15 mm via (10 C / ~30 C rise, IPC-2152-style estimate)
#   switch node: no vias at all (pulsed full inductor current, and it would radiate from the inner layers)
# Usage: COPPER=... PLANES=... python3 power_dc.py   (prints a line per net; import: run() -> list of dicts)
import json, os, math, collections, re
import numpy as np
from scipy.sparse import lil_matrix
from scipy.sparse.linalg import spsolve
from scipy.sparse import eye as sp_eye
from shapely.geometry import Point, Polygon, box, LineString
S = os.path.dirname(os.path.abspath(__file__)) + "/.."
RHO = 1.72e-5  # ohm mm
T = {"top": 0.035, "bottom": 0.035, "inner1": 0.017, "inner2": 0.017, "inner3": 0.017, "inner4": 0.017}
Z = {"top": 0, "inner1": 0.111, "inner2": 0.227, "inner3": 0.975, "inner4": 1.090, "bottom": 1.181}
VIA_WARN, VIA_FAIL, NECK = 0.6, 1.0, 1.0  # NECK: a piece this short between wider copper / pads dissipates milliwatts into them
_C = json.load(open(S + "/design/currents.json")); CUR, SHARE = _C["amps"], _C.get("share", {})  # one table for the router and this audit
def i_max(w, outer):
    a = w / 0.0254 * (1.378 if outer else 0.669)
    return 0.048 * 10 ** 0.44 * a ** 0.725  # IPC-2152: buried traces run no hotter than outer ones, so the external curve for both
padg = lambda p: Point(p["x"], p["y"]).buffer(p["w"] / 2, 16) if p["shape"] == "circle" else box(p["x"] - p["w"] / 2, p["y"] - p["h"] / 2, p["x"] + p["w"] / 2, p["y"] + p["h"] / 2)
def run(cu, planes, pads):
    res = []
    for net, amps in CUR.items():
        ps = [p for p in pads if p["net"] == net]
        sw = net.startswith("SW")
        if sw: src = [p for p in ps if not p["ref"].startswith(("L", "C"))]; snk = [p for p in ps if p["ref"].startswith("L")]
        elif any(p["ref"].startswith("L") for p in ps): src = [p for p in ps if p["ref"].startswith("L")]; snk = [p for p in ps if p["ref"].startswith("U")]
        elif net == "VCC5V0_SYS": src = [p for p in ps if p["ref"].startswith("J")]; snk = [p for p in ps if p["ref"].startswith("U")]
        else:  # LDO / PMIC rail: the regulator is the U-part pin named like an output; loads are the other ICs' pins
            outp = [p for p in ps if p["ref"].startswith("U") and re.match(r"(LDO|VOUT|OUT|SW|BUCK|VBUCK)", p["names"][0] if p["names"] else "")]
            src = outp[:1] or [p for p in ps if p["ref"] == "U3"][:1]; snk = [p for p in ps if p["ref"].startswith(("U", "J")) and p not in src]
        snk = [p for p in snk if not re.match(r"FB", p["names"][0] if p["names"] else "")]  # feedback / sense pins draw nothing
        if not src or not snk: res.append({"net": net, "note": "no source/load pins"}); continue
        nodes = {}; edges = []  # (a, b, R, kind, info)
        nid = lambda k: nodes.setdefault(k, len(nodes))
        q = lambda x, y, l: (round(x, 3), round(y, 3), l)
        ts = [t for t in cu["traces"] if t["net"] == net and len(t["pts"]) > 1]
        vs = list({(round(v["x"], 3), round(v["y"], 3)): v for v in cu["vias"] if v["net"] == net}.values())
        # trace pieces, each split where another piece's end point lands on it (T-joins)
        segs = [(t["layer"], t["w"], (a["x"], a["y"]), (b["x"], b["y"])) for t in ts for a, b in zip(t["pts"], t["pts"][1:])]
        ends = collections.defaultdict(set); endw = {}  # end point -> widest piece ending there
        for l, w, a, b in segs:
            for e in (a, b): ends[l].add(q(*e, l)); endw[q(*e, l)] = max(endw.get(q(*e, l), 0), w)
        for v in vs:  # a via sitting in the middle of a piece splits it too
            for l in {s_[0] for s_ in segs}: ends[l].add(q(v["x"], v["y"], l))
        for l, w, a, b in segs:
            L = math.hypot(b[0] - a[0], b[1] - a[1]); cuts = [0.0, 1.0]
            if L > 1e-6:
                for k in ends[l]:
                    u = ((k[0] - a[0]) * (b[0] - a[0]) + (k[1] - a[1]) * (b[1] - a[1])) / L ** 2
                    if 1e-6 < u < 1 - 1e-6 and math.hypot(a[0] + u * (b[0] - a[0]) - k[0], a[1] + u * (b[1] - a[1]) - k[1]) < w / 2 + max(endw.get(k, 0) / 2 - 0.02, 0): cuts.append(u)  # the two coppers overlap
            cuts = sorted(set(cuts)); pt = lambda u: (a[0] + u * (b[0] - a[0]), a[1] + u * (b[1] - a[1]))
            for u0, u1 in zip(cuts, cuts[1:]):
                p0, p1 = pt(u0), pt(u1); Lp = (u1 - u0) * L
                k0 = q(*a, l) if u0 == 0 else min(ends[l], key=lambda k: math.hypot(k[0] - p0[0], k[1] - p0[1]))
                k1 = q(*b, l) if u1 == 1 else min(ends[l], key=lambda k: math.hypot(k[0] - p1[0], k[1] - p1[1]))
                edges.append((nid(k0), nid(k1), RHO * max(Lp, 1e-3) / (w * T[l]), "t", (l, w, Lp, k0[:2], k1[:2])))
        # trace points that land on a via, on a pad or on another trace's point join them
        pts_by_layer = collections.defaultdict(list)
        for k in list(nodes): pts_by_layer[k[2]].append(k)
        Rvia = RHO * 1.216 / (math.pi * 0.15 * 0.018)
        # a via is one node per layer it is attached on (trace point, pad or island); the barrel between two attached
        # layers is a resistor, and the via's current is the largest barrel current -- current passing along a
        # trace over the via stays on its layer and is not counted
        vl = collections.defaultdict(set)  # via -> attached layers
        vnode = lambda v, l: nid(("via", v["x"], v["y"], l))
        for v in vs:
            for l, ks in pts_by_layer.items():
                for k in ks:
                    if math.hypot(k[0] - v["x"], k[1] - v["y"]) < v["d"] / 2 + 1e-3: edges.append((vnode(v, l), nodes[k], 1e-4, "j", None)); vl[(v["x"], v["y"])].add(l)
        pn = {}
        for i, p in enumerate(ps):
            pn[i] = nid(("pad", i)); g = padg(p).buffer(0.01)
            hit = False
            for k in pts_by_layer.get(p["layer"], []):
                if g.contains(Point(k[0], k[1])): edges.append((pn[i], nodes[k], 1e-4, "p", None)); hit = True
            if not hit:  # copper that overlaps the pad without a point inside it (a wide trace over small pads)
                best = None
                for l, w, a, b in segs:
                    if l != p["layer"]: continue
                    sg = LineString([a, b])
                    if sg.length > 1e-6 and sg.buffer(w / 2).intersects(g):
                        for e in (a, b):
                            d = math.hypot(e[0] - p["x"], e[1] - p["y"])
                            if best is None or d < best[0]: best = (d, q(*e, l), w, l)
                if best: edges.append((pn[i], nodes[best[1]], RHO * max(best[0], 1e-3) / (best[2] * T[best[3]]), "p", None))
            for v in vs:  # a via touching the pad (in the pad, or overlapping its tip) joins it
                if g.intersects(Point(v["x"], v["y"]).buffer(v["d"] / 2 - 0.02)): edges.append((pn[i], vnode(v, p["layer"]), 1e-4, "j", None)); vl[(v["x"], v["y"])].add(p["layer"])
        # vias on an island of this net (any inner plane): island node
        for j, isl in enumerate(q2 for q2 in planes if q2["net"] == net):
            poly = Polygon([(a["x"], a["y"]) for a in isl["outer"]], [[(a["x"], a["y"]) for a in h] for h in isl["holes"]]).buffer(0)
            inode = nid(("isl", j))
            for v in vs:
                if poly.buffer(0.01).contains(Point(v["x"], v["y"])): edges.append((inode, vnode(v, isl["layer"]), 1e-3, "j", None)); vl[(v["x"], v["y"])].add(isl["layer"])
        for v in vs:
            ls = sorted(vl[(v["x"], v["y"])], key=lambda l: Z[l])
            for la, lb in zip(ls, ls[1:]):
                edges.append((vnode(v, la), vnode(v, lb), RHO * (Z[lb] - Z[la]) / (math.pi * 0.15 * 0.018), "v", (v["x"], v["y"])))
        # points within a trace on the same layer (T-joins) and overlapping endpoints
        for l, ks in pts_by_layer.items():
            grid = collections.defaultdict(list)
            for k in ks: grid[(int(k[0] / 0.05), int(k[1] / 0.05))].append(k)
            for k in ks:
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        for k2 in grid[(int(k[0] / 0.05) + dx, int(k[1] / 0.05) + dy)]:
                            if k2 > k and math.hypot(k[0] - k2[0], k[1] - k2[1]) < 0.03: edges.append((nodes[k], nodes[k2], 1e-4, "j", None))
        N = len(nodes); G = lil_matrix((N, N)); I = np.zeros(N)
        for a, b, R, *_ in edges:
            g = 1 / R; G[a, a] += g; G[b, b] += g; G[a, b] -= g; G[b, a] -= g
        si = [pn[ps.index(p)] for p in src]; li = [pn[ps.index(p)] for p in snk]
        for k in si: I[k] += amps / len(si)
        # loads: evenly over the load pins, unless SHARE gives the split between parts (then evenly over that part's pins)
        if net in SHARE:
            for ref, frac in SHARE[net].items():
                ks = [pn[ps.index(p)] for p in snk if p["ref"] == ref]
                for k in ks: I[k] -= amps * frac / len(ks)
        else:
            for k in li: I[k] -= amps / len(li)
        ground = li[0]; keep = [k for k in range(N) if k != ground]
        Gd = G.tocsr()[keep][:, keep]
        Gd = Gd + sp_eye(len(keep)) * 1e-9  # floating copper pieces (a stub of another branch) stay solvable
        V = np.zeros(N); V[keep] = spsolve(Gd.tocsc(), I[keep])
        # current per trace piece and per via (sum of its pad/trace/island links, halved: in = out)
        worst_t = []; over = []; via_i = collections.defaultdict(float)
        for a, b, R, kind, info in edges:
            i = abs(V[a] - V[b]) / R
            if kind == "t":
                layer, w, L, e0, e1 = info; cap = i_max(w, layer in ("top", "bottom"))
                if i > cap: worst_t.append((round(i, 2), round(cap, 2), w, layer, round(L, 2), "neck" if L < NECK else "run")); over.append((layer, w, e0, e1, round(float(i), 3)))
            if kind == "v": via_i[info] = max(via_i[info], i)
        # an unconnected load shows up as a huge voltage: report instead of trusting the currents
        drop = float(V[si].max() - V[li].min())
        far = [f"{ps[i]['ref']}.{ps[i]['names'][0] if ps[i]['names'] else ''}" for i in pn if abs(V[pn[i]] - V[si[0]]) > 0.5] if drop > 0.5 else []
        runs = [x for x in worst_t if x[5] == "run"]; necks = [x for x in worst_t if x[5] == "neck"]
        vmax = max(via_i.values(), default=0.0)
        runs.sort(key=lambda x: -x[0] / x[1])  # worst overload first
        r = {"net": net, "amps": amps, "vias": len(vs), "via_max_A": round(vmax, 2), "vias_over_warn": sum(1 for x in via_i.values() if x > VIA_WARN),
             "vias_over_fail": sum(1 for x in via_i.values() if x > VIA_FAIL), "runs_over": runs[:3], "necks_over": len(necks),
             "drop_mV": round(drop * 1000, 1), "sw_vias": len(vs) if sw else 0, "not_joined": far[:8],
             "over_pieces": over, "via_currents": [(k[0], k[1], round(float(x), 3)) for k, x in via_i.items()]}
        r["level"] = "FAIL" if (r["vias_over_fail"] or any(x[0] > 1.6 * x[1] for x in runs) or r["sw_vias"] or drop > 0.5) else ("WARN" if (r["vias_over_warn"] or runs or necks) else "PASS")
        res.append(r)
    return res
if __name__ == "__main__":
    cu = json.load(open(os.environ.get("COPPER", S + "/route/final/copper.json"))); pl = json.load(open(os.environ.get("PLANES", S + "/route/final/planes.json")))
    for r in run(cu, pl, json.load(open(S + "/design/pads.json"))["pads"]):
        r.pop("via_currents", None); r.pop("over_pieces", None); print(r)
