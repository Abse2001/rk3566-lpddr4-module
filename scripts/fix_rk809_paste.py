#!/usr/bin/env python3
"""Add the missing solder-paste openings for the RK809-5 (U-PMIC) perimeter leads.

tscircuit's Gerber export (circuit-json-to-gerber 0.0.119/0.0.120) writes the RK809-5's 68 pill-shaped
lead pads (0.15 x 0.74 mm, 0.35 mm pitch) to F_Cu and F_Mask but leaves them out of F_Paste, so the
stencil would have no apertures on any perimeter lead and the PMIC would not solder.

This script finds every 0.15 x 0.74 mm lead pad flashed on F_Cu (pill or rect: these are the only pads
of that size on the board) and adds a 0.15 x 0.70 mm obround paste opening at each one that has no
paste flash yet. Full pad width with a slightly shortened length is the usual choice for 0.35 mm pitch
QFN leads; the board's general 70 % paste ratio would give 0.105 mm wide apertures, too narrow for
reliable paste release. The exposed pad keeps its existing 3.85 mm square opening.

Idempotent. Works on a Gerber directory or a .zip of one.

  python3 scripts/fix_rk809_paste.py fab/gerbers
  python3 scripts/fix_rk809_paste.py research/all-via-020-experiment/local-fix/g5-order/gerbers-g5.zip
"""
import io, re, sys, zipfile
from pathlib import Path

LEAD = (0.15, 0.74)          # copper lead pad (mm)
PASTE = (0.15, 0.70)         # paste opening (mm)
TOL = 0.005


def parse(text):
    dec = int(re.search(r"%FSLAX\d(\d)Y", text).group(1))
    aps = {}
    for m in re.finditer(r"%ADD(\d+)([A-Z]+),([\d.X]+)\*%", text):
        aps[int(m.group(1))] = (m.group(2), [float(v) for v in m.group(3).split("X")])
    flashes, cur = [], None
    for tok in re.split(r"\*\s*", text):
        t = tok.strip()
        m = re.match(r"^D(\d+)$", t)
        if m and int(m.group(1)) >= 10:
            cur = int(m.group(1))
            continue
        m = re.match(r"^(?:G0?1)?X(-?\d+)Y(-?\d+)D0?3$", t)
        if m:
            flashes.append((int(m.group(1)), int(m.group(2)), aps.get(cur)))
    return dec, aps, flashes


def is_lead(ap):
    if not ap or ap[0] not in ("O", "R") or len(ap[1]) < 2:
        return None
    w, h = ap[1][:2]
    if abs(w - LEAD[0]) < TOL and abs(h - LEAD[1]) < TOL:
        return "v"            # narrow in x, long in y
    if abs(w - LEAD[1]) < TOL and abs(h - LEAD[0]) < TOL:
        return "h"
    return None


def fix(cu_text, paste_text):
    dec, _, cu = parse(cu_text)
    _, paps, pf = parse(paste_text)
    have = {(x, y) for x, y, _ in pf}
    leads = [(x, y, is_lead(a)) for x, y, a in cu if is_lead(a)]
    missing = [(x, y, o) for x, y, o in leads if (x, y) not in have]
    if not missing:
        return paste_text, len(leads), 0
    nxt = max(paps) + 1 if paps else 10
    dv, dh = nxt, nxt + 1
    # aperture definitions go in the header, after the existing ones
    defs = (f"%ADD{dv}O,{PASTE[0]:.6f}X{PASTE[1]:.6f}*%\n"
            f"%ADD{dh}O,{PASTE[1]:.6f}X{PASTE[0]:.6f}*%\n")
    last = list(re.finditer(r"%ADD\d+[^%]*\*%\n?", paste_text))[-1]
    paste_text = paste_text[:last.end()] + defs + paste_text[last.end():]
    add = ["G04 RK809-5 lead paste openings (scripts/fix_rk809_paste.py)*", "%LR0*%"]
    for o, d in (("v", dv), ("h", dh)):
        pts = [(x, y) for x, y, oo in missing if oo == o]
        if pts:
            add.append(f"D{d}*")
            add += [f"X{x}Y{y}D03*" for x, y in pts]
    i = paste_text.rfind("M02*")
    if i < 0:
        raise SystemExit("F_Paste has no M02 end marker")
    return paste_text[:i] + "\n".join(add) + "\n" + paste_text[i:], len(leads), len(missing)


def run_dir(d):
    cu, pa = d / "F_Cu.gbr", d / "F_Paste.gbr"
    new, n, k = fix(cu.read_text(), pa.read_text())
    if k:
        pa.write_text(new)
    print(f"{d}: {n} RK809 lead pads on F_Cu, {k} paste openings added")


def run_zip(z):
    with zipfile.ZipFile(z) as zf:
        items = [(i, zf.read(i.filename)) for i in zf.infolist()]
    names = {i.filename: data for i, data in items}
    cu_name = next(n for n in names if n.endswith("F_Cu.gbr"))
    pa_name = next(n for n in names if n.endswith("F_Paste.gbr"))
    new, n, k = fix(names[cu_name].decode(), names[pa_name].decode())
    if k:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as out:
            for info, data in items:
                out.writestr(info, new.encode() if info.filename == pa_name else data)
        z.write_bytes(buf.getvalue())
    print(f"{z}: {n} RK809 lead pads on F_Cu, {k} paste openings added")


for a in sys.argv[1:]:
    p = Path(a)
    run_zip(p) if p.suffix == ".zip" else run_dir(p)
