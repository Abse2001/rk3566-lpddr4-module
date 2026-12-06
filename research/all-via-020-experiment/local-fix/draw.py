import json, sys, math
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Rectangle
cu = json.load(open(sys.argv[1])); P = json.load(open(sys.argv[2])); out = sys.argv[3]; pts = [tuple(map(float, a.split(","))) for a in sys.argv[4:]]
COL = {"top": "#d62728", "inner1": "#999999", "inner2": "#bcbd22", "inner3": "#1f77b4", "inner4": "#7f7f7f", "bottom": "#2ca02c"}
R = 0.9; n = len(pts); fig, axs = plt.subplots(2, (n + 1) // 2, figsize=(5 * ((n + 1) // 2), 10))
for ax, (cx, cy) in zip(axs.flat, pts):
    vi = min(range(len(cu["vias"])), key=lambda i: math.hypot(cu["vias"][i]["x"] - cx, cu["vias"][i]["y"] - cy)); V = cu["vias"][vi]
    near = lambda x, y: abs(x - cx) < R + .3 and abs(y - cy) < R + .3
    for p in P["pads"]:
        if not near(p["x"], p["y"]) or p["layer"] not in ("top", "bottom"): continue
        a = .55 if p["layer"] == "top" else .3; c = "#ff9896" if p["layer"] == "top" else "#98df8a"
        if p["shape"] == "circle": ax.add_patch(Circle((p["x"], p["y"]), p["w"] / 2, color=c, alpha=a))
        else: ax.add_patch(Rectangle((p["x"] - p["w"] / 2, p["y"] - p["h"] / 2), p["w"], p["h"], color=c, alpha=a))
        ax.text(p["x"], p["y"], (p["net"] or "NC")[:10], fontsize=5, ha="center")
    for t in cu["traces"]:
        xs = [q["x"] for q in t["pts"]]; ys = [q["y"] for q in t["pts"]]
        if not any(near(x, y) for x, y in zip(xs, ys)): continue
        ax.plot(xs, ys, color=COL[t["layer"]], lw=t["w"] * 72 / (2 * R + .6) * 5, alpha=.8 if t["net"] == V["net"] else .45, solid_capstyle="round")
    for v in cu["vias"] + [dict(x=f["x"], y=f["y"], d=f["d"], hole=f["hole"], net="GND") for f in P["footprintVias"]]:
        if not near(v["x"], v["y"]): continue
        ax.add_patch(Circle((v["x"], v["y"]), v["d"] / 2, color="#ff7f0e" if v is V else "#555", alpha=.8))
        ax.add_patch(Circle((v["x"], v["y"]), v["hole"] / 2, color="white"))
        ax.add_patch(Circle((v["x"], v["y"]), v["hole"] / 2 + .2, fill=False, ls=":", lw=.6, color="k"))
    ax.set_xlim(cx - R, cx + R); ax.set_ylim(cy - R, cy + R); ax.set_aspect("equal"); ax.set_title(f"via {V.get('_orig_via_index')} {V['net']}", fontsize=9)
fig.text(.01, .01, "red top, green bottom, blue inner3, olive inner2; pads pale; orange = failing via; dotted = 0.2 mm hole keep-out")
plt.tight_layout(); plt.savefig(out, dpi=110)
