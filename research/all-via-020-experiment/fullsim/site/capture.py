"""Rerun the worst-case link of every interface on the locked module board (g5) and keep its step response,
then fold a PRBS-7 pattern built from that response into an eye diagram for the demo page."""
import os as _os
HERE = _os.path.dirname(_os.path.abspath(__file__)); FS = _os.path.dirname(HERE)
OUT = _os.environ.get('SITE_OUT', _os.path.join(HERE, 'out')); _os.makedirs(OUT, exist_ok=True)
import sys, os, json, copy, math
import numpy as np
sys.path.insert(0, FS); os.chdir(FS)
sys.argv = ['run_all.py', 'g5v0147']
import engine
import run_all as RA
CAP = {}
_pda = engine.pda
def pda(t, s, UI, taps=(1.0,), *a, **k):
    CAP['t'], CAP['s'], CAP['UI'], CAP['taps'] = t, s, UI, taps
    return _pda(t, s, UI, taps, *a, **k)
engine.pda = pda
RA.init(); os.environ.pop('FIELD_RO', None)
g5 = json.load(open(_os.path.join(OUT, 'screen.json')))['results']
worst = {}
for r in g5:
    if 'error' in r: continue
    if r['iface'] not in worst or r['mask_margin_mV'] < worst[r['iface']]['mask_margin_mV']: worst[r['iface']] = r
def find(iface, label, corner, jobs=RA.JOBS):
    return next(j for j in jobs if j['iface'] == iface and j['label'] == label and j['corner'] == corner)

def prbs7(n):
    s = 0x7f; out = []
    for _ in range(n):
        b = ((s >> 6) ^ (s >> 5)) & 1; s = ((s << 1) | b) & 0x7f; out.append(b)
    return out

def eye(t, s, UI, taps, absolute):
    dt = t[1] - t[0]; n = int(round(UI / dt))
    p = s - np.concatenate([np.zeros(n), s[:-n]])
    if len(taps) > 1:
        pe = np.zeros_like(p)
        for k, c in enumerate(taps): pe += c * np.concatenate([np.zeros(k * n), p[:len(p) - k * n]])
        p = pe
    k0 = int(np.argmax(np.abs(p)))
    plen = min(len(p) - k0 + 3 * n, 40 * n)
    pp = p[max(0, k0 - 3 * n): max(0, k0 - 3 * n) + plen]
    bits = prbs7(127 + 60)
    L = len(bits) * n + len(pp)
    v = np.zeros(L)
    for i, b in enumerate(bits):
        if b: v[i * n: i * n + len(pp)] += pp
    final = s[-1]
    base = 0.0 if absolute else final / 2      # differential / Vref-trained: show around the eye centre
    v = v - base
    # fold: 2-UI windows centred on the eye, after the pattern has settled
    pts = 32; segs = []
    start = 40 * n
    # find centre phase = phase of max opening
    folded = np.array([v[start + k * n: start + k * n + n] for k in range(120) if start + k * n + n <= len(v) - len(pp)])
    if absolute: opening = folded[folded.mean(1) > final / 2].min(0) - folded[folded.mean(1) <= final / 2].max(0)
    else: opening = folded[folded.mean(1) > 0].min(0) - folded[folded.mean(1) <= 0].max(0)
    ph = int(np.argmax(opening))
    for k in range(120):
        a = start + k * n + ph - n
        if a < 0 or a + 2 * n > len(v) - len(pp): continue
        w = v[a: a + 2 * n + 1]
        idx = np.linspace(0, 2 * n, 2 * pts + 1).round().astype(int)
        segs.append([round(float(w[i]) * 1000, 1) for i in idx])
    # worst-case rails over one UI (same construction as engine.pda), indexed by offset from the pulse peak
    K = np.arange(-3, int((len(p) - k0) / n) - 1)
    phs = np.arange(k0 - n // 2, k0 - n // 2 + n)
    idx2 = phs[:, None] + K[None, :] * n
    vals = np.where((idx2 >= 0) & (idx2 < len(p)), p[np.clip(idx2, 0, len(p) - 1)], 0.0)
    i0 = list(K).index(0); main = vals[:, i0]; oth = vals.copy(); oth[:, i0] = 0
    ones = main + np.minimum(oth, 0).sum(1) - XT_NOW[0]; zeros = np.maximum(oth, 0).sum(1) + XT_NOW[0]
    # window sample m sits at offset ((ph + m) mod n) after the peak of some bit (pp starts 3 UI before the peak)
    rails = [[], []]
    for i in np.linspace(0, 2 * n, 2 * pts + 1).round().astype(int):
        o = (ph + i) % n; o = o if o < n / 2 else o - n; j = int(o + n // 2)
        j = min(max(j, 0), n - 1)
        rails[0].append(round(float(ones[j] - base) * 1000, 1)); rails[1].append(round(float(zeros[j] - base) * 1000, 1))
    # step response for display, 0..min(len, 12 UI after the edge)
    k1 = int(np.argmax(np.abs(s) > 0.02 * abs(final)))
    a = max(0, k1 - n); b = min(len(s), k1 + 10 * n)
    idx = np.linspace(a, b - 1, 160).round().astype(int)
    step = dict(t_ps=[round(float(t[i] - t[a]), 1) for i in idx], v_mV=[round(float(s[i]) * 1000, 1) for i in idx])
    return dict(segs=segs[:80], rails=rails, step=step, final_mV=round(float(final) * 1000, 1), base_mV=round(base * 1000, 1))

def run(j, tag):
    r = engine.run_link(RA.CU, RA.PADS, j['legs'], j['io'], j['rate'], j['mask'], RA.XT, j['carrier'], j['extra'], j['taps'])
    XT_NOW[0] = r['xtalk_mV'] / 1000
    e = eye(CAP['t'], CAP['s'], CAP['UI'], CAP['taps'], j['mask'].get('absolute'))
    m = j['mask']
    out = dict(tag=tag, iface=j['iface'], label=j['label'], corner=j['corner'], rate=j['rate'], UI_ps=round(CAP['UI'], 2),
               mask=dict(h_mV=m.get('h', 0) * 1000, w_ui=m.get('w_ui', 0), jitter_ui=m.get('jitter_ui', 0), shape=m.get('shape', 'rect'),
                         absolute=[x * 1000 for x in m['absolute']] if m.get('absolute') else None),
               result={k: r[k] for k in r if k in ('height_mV', 'width_UI', 'mask_margin_mV', 'pass_', 'swing_mV', 'xtalk_mV', 'delay_ps', 'top_aggressors', 'overshoot_mV', 'undershoot_mV')}, **e)
    print(f"{tag:28s} {j['label']:18s} {j['corner']:12s} margin {r['mask_margin_mV']:+7.1f}", flush=True)
    return out

XT_NOW = [0.0]
eyes = []
for iface, w in worst.items():
    eyes.append(run(find(iface, w['label'], w['corner']), 'worst'))
# HDMI 1.4: the failing lane with and without the SoC's source termination
h = worst['HDMI 1.4 3.4 Gb/s (TP1)']
eyes.append(run(find('HDMI 1.4 3.4 Gb/s (TP1)', h['label'], h['corner']), 'hdmi_off'))
eyes.append(run(find('HDMI 1.4 3.4 Gb/s (TP1), TX source termination on', h['label'], h['corner']), 'hdmi_on'))
# RAM data at ODT 40: the same line as the ODT 60 worst (comparison), and the worst line at ODT 40 (from the sweep)
sw = json.load(open(_os.path.join(OUT, 'sweep.json')))
RA.DDR_SET['odt'] = 40.0
for iface in ('LPDDR4X DQ write', 'LPDDR4X DQ read'):
    dirn = 'write' if 'write' in iface else 'read'
    io = dict(RA.ddr_io(dirn, 'DQ'))
    w = worst[iface]
    j = dict(find(iface, w['label'], w['corner'])); j['io'] = io[w['corner']]
    eyes.append(run(j, 'odt40cmp'))
    w4 = min((r for r in sw if r['iface'] == f'sweep|3120|40|{dirn}'), key=lambda r: r['mask_margin_mV'])
    j = dict(find(iface, w4['label'], w4['corner'])); j['io'] = io[w4['corner']]
    eyes.append(run(j, 'odt40'))
json.dump(eyes, open(sys.argv_out if hasattr(sys, 'argv_out') else _os.path.join(OUT, 'eyes.json'), 'w'), separators=(',', ':'))
