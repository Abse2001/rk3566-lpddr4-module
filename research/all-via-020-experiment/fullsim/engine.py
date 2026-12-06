"""Whole-board signal-integrity screen with pass/fail against published interface limits.

Per net (or pair) and per I/O corner:
  channel  = every copper piece of the net from the board file (branches, via barrels and stubs kept),
             lines from the 2D field solver, lossy (skin + roughness + loss tangent at Nyquist) LTRA lines,
             pairs use odd-mode values where P and N run together
  I/O      = spec-range driver/receiver values (impedance, edge rate, pad/package C and L)
  eye      = worst-case pattern eye from the pulse response (peak-distortion analysis), so no pattern
             is luckier than the one simulated
  crosstalk= every same-layer parallel run of another switching net, coupling from the field solver,
             worst-case aligned and taken off the eye
  verdict  = eye compared with the interface's receiver mask (height x width after jitter allowance)
"""
import json, math, os, re, subprocess, tempfile, collections, sys
import numpy as np
from shapely.geometry import LineString
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import field2d
from channel import Channel, CARRIER_STACK

SOLVER = os.environ.get('SOLVER', 'fd')   # 'fd' exact lossy lines (default), 'spice' ngspice RLGC ladder at Nyquist
def nyq(rate_mbps): return rate_mbps * 1e6 / 2

# ----------------------------------------------------------------------------------------- channel to SPICE
class Leg:
    def __init__(self, cu, pads, net, prefix, partner=None, carrier=False):
        self.ch = Channel(cu, pads, net, prefix, carrier)
        self.net = net; self.carrier = carrier; self.prefix = prefix
        self.partner_segs = []
        if partner:
            for t in cu['traces']:
                if t['net'] == partner:
                    for a, b in zip(t['pts'], t['pts'][1:]):
                        self.partner_segs.append((t['layer'], t['w'], a['x'], a['y'], b['x'], b['y']))
    def _wire(self, e):
        """(z0, ps per mm) for a wire edge, odd-mode where the partner leg runs alongside"""
        layer, w = e['layer'], e['width']
        cs = CARRIER_STACK if self.carrier else None
        lay = 'top' if self.carrier else layer
        s = field2d.single(lay, w, carrier=cs)
        if not self.partner_segs: return s['z0'], s['ps_mm']
        L = 0; zt = 0; tt = 0
        for (x0, y0, x1, y1) in e['segs']:
            seg = LineString([(x0, y0), (x1, y1)]); ln = seg.length
            if ln < 1e-9: continue
            gap = None
            for (pl, pw, a0, b0, a1, b1) in self.partner_segs:
                if pl != layer: continue
                o = LineString([(a0, b0), (a1, b1)])
                if o.length < 1e-9: continue
                d = seg.interpolate(0.5, normalized=True).distance(o) - (w + pw) / 2
                ang = abs(math.atan2(y1 - y0, x1 - x0) - math.atan2(b1 - b0, a1 - a0)) % math.pi
                if min(ang, math.pi - ang) < 0.3 and (gap is None or d < gap): gap = d
            if gap is not None and gap < 0.4:
                g = max(0.05, round(gap / 0.025) * 0.025)
                p = field2d.pair(lay, w, g, carrier=cs); z, ps = p['zodd'], p['odd_ps_mm']
            else: z, ps = s['z0'], s['ps_mm']
            L += ln; zt += z * ln * ps; tt += ln * ps
        if L == 0: return s['z0'], s['ps_mm']
        return zt / tt, tt / L
    def spice(self, f_nyq, via_cap=0.3):
        out = []; P = self.prefix
        for i, e in enumerate(self.ch.edges):
            a, b = e['a'], e['b']; lab = f"{P}{i}"
            if e['kind'] == 'wire':
                z, ps = self._wire(e); td = e['length'] * ps
            else:
                z, td = e['z0'], e['td']
            if e['kind'] == 'wire' and td >= 3 and SOLVER == 'fd':
                lm = e['length'] * 1e-3; tds = td * 1e-12
                out.append(f"XLINE {a} {b} {z * tds / lm:.6g} {tds / (z * lm):.6g} {lm:.6g} {'top' if self.carrier else e['layer']} {e['width']} {int(self.carrier)}")
            elif e['kind'] == 'wire' and td >= 3:
                lm = e['length'] * 1e-3; tds = td * 1e-12
                Lp = z * tds / lm; Cp = tds / (z * lm)
                r, g = field2d.rlgc('top' if self.carrier else e['layer'], e['width'], f_nyq, Cp,
                                    carrier=CARRIER_STACK if self.carrier else None)
                # RLGC ladder, sections of at most 2 ps so the line stays distributed for 25 ps edges
                N = max(2, int(math.ceil(td / 2.0)))
                R_, L_, C_, G_ = r * lm / N, Lp * lm / N, Cp * lm / N, g * lm / N
                prev = a
                for q in range(N):
                    nx = b if q == N - 1 else f"{lab}_{q}"
                    out += [f"R{lab}_{q} {prev} {lab}_r{q} {R_:.6g}", f"L{lab}_{q} {lab}_r{q} {nx} {L_ * 1e9:.6g}n",
                            f"C{lab}_{q} {nx} 0 {C_ * 1e12:.6g}p"]
                    if G_ > 0: out.append(f"G{lab}_{q} {nx} 0 {nx} 0 {G_:.6g}")
                    prev = nx
            else:
                mid = lab + 'm'; ll = max(z * td * .001, 1e-6); cc = max(td / z / 2, 1e-9)
                out += [f"R{lab} {a} {mid} .001", f"L{lab} {mid} {b} {ll:.6g}n", f"C{lab}a {a} 0 {cc:.6g}p", f"C{lab}b {b} 0 {cc:.6g}p"]
        for i, ns in enumerate(self.ch.via_nodes):
            for j, n in enumerate(ns): out.append(f"C{P}vp{i}_{j} {n} 0 {via_cap / len(ns):.6g}p")
        return out
    def node(self, ref): return self.ch.pads[ref]
    def delay(self, a, b): return self.ch.main_path(a, b)['propagation_ps']

# ----------------------------------------------------------------------------------------- simulation
def ngspice(lines, probes, tstop, dt=1.0):
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, 'o.txt'); cir = os.path.join(d, 'c.cir')
        net = ['* fullsim'] + lines + ['.options reltol=1e-4 abstol=1e-9 trtol=1', f'.tran {dt}p {tstop:.0f}p 0 {dt}p',
               '.control', 'set wr_singlescale', 'run', 'linearize', 'wrdata ' + out + ' ' + ' '.join(f'v({p})' for p in probes), '.endc', '.end']
        open(cir, 'w').write('\n'.join(net))
        r = subprocess.run(['ngspice', '-b', cir], capture_output=True, text=True, timeout=600)
        if not os.path.exists(out): raise RuntimeError(r.stdout[-2000:] + r.stderr[-2000:])
        a = np.loadtxt(out)
    t = a[:, 0] * 1e12; v = a[:, 1:]
    tg = np.arange(0, tstop, dt)
    return tg, np.stack([np.interp(tg, t, v[:, k]) for k in range(v.shape[1])], 1)

def step_src(name, node, amp, tr2080, t0=50, neg=False):
    tr = tr2080 / 0.6
    a = -amp if neg else amp
    return f"V{name} {node} 0 PWL(0 0 {t0}p 0 {t0 + tr:.2f}p {a:.6g})"

# ----------------------------------------------------------------------------------------- eye from pulse response
def pda(t, s, UI, taps=(1.0,), mask_h=0, mask_w_ui=0, jitter_ui=0, xt=0.0, absolute=None, t0=50, shape='rect'):
    """worst-case eye from a step response s(t) (baseline 0). Returns dict.
    absolute=(vil, vih, vlow, vhigh): fixed thresholds instead of a trained Vref."""
    dt = t[1] - t[0]; n = int(round(UI / dt))
    sh = np.concatenate([np.zeros(n), s[:-n]]); p = s - sh
    if len(taps) > 1:
        pe = np.zeros_like(p)
        for k, c in enumerate(taps): pe += c * np.concatenate([np.zeros(k * n), p[:len(p) - k * n]])
        p = pe
    k0 = int(np.argmax(np.abs(p)))
    nph = n; ph = np.arange(k0 - n // 2, k0 - n // 2 + nph)
    K = np.arange(-3, int((len(p) - k0) / n) - 1)
    idx = ph[:, None] + K[None, :] * n
    valid = (idx >= 0) & (idx < len(p))
    vals = np.where(valid, p[np.clip(idx, 0, len(p) - 1)], 0.0)
    main = vals[:, list(K).index(0)]
    others = vals.copy(); others[:, list(K).index(0)] = 0
    ones = main + np.minimum(others, 0).sum(1) - xt
    zeros = np.maximum(others, 0).sum(1) + xt
    ones_best = main + np.maximum(others, 0).sum(1); zeros_best = np.minimum(others, 0).sum(1)
    final = s[-1]
    if absolute:   # single-ended thresholds, levels shifted to absolute volts
        vil, vih, vlo = absolute[0], absolute[1], absolute[2]
        o = ones + vlo; z = zeros + vlo
        okp = (o >= vih) & (z <= vil)
    W = int(math.ceil((mask_w_ui + jitter_ui) * n)); W = max(W, 1)
    best = (-1e9, None)
    for st in range(0, nph - W + 1):
        if absolute:
            m = min(np.min(o[st:st + W]) - vih, vil - np.max(z[st:st + W]))
        else:
            m = np.min(ones[st:st + W]) - np.max(zeros[st:st + W]) - mask_h
        if m > best[0]: best = (m, st)
    if shape == 'diamond' and not absolute:
        # HDMI / PCIe style mask: width at the crossing (Vref) >= w + jitter, height in the eye centre >= h
        op = ones - zeros
        w_cross = int((op > 0).sum()) / n
        c = max(1, int(0.05 * n))
        h_ctr = max(np.min(op[i:i + c]) for i in range(0, nph - c + 1))
        hm = h_ctr - mask_h; wm = w_cross - (mask_w_ui + jitter_ui)
        best = (min(hm, wm * mask_h / max(mask_w_ui, 1e-9)), None)
        return dict(height_mV=float(h_ctr * 1000), width_UI=float(w_cross), height_margin_mV=float(hm * 1000), width_margin_UI=float(wm),
                    mask_margin_mV=float(best[0] * 1000), pass_=bool(hm >= 0 and wm >= 0), swing_mV=float(final * 1000),
                    overshoot_mV=float((np.max(ones_best) - final) * 1000), undershoot_mV=float(np.min(zeros_best) * 1000), xtalk_mV=float(xt * 1000), mask='diamond')
    if absolute: width = int(okp.sum()) / n
    else:
        width = int(((ones - zeros) >= mask_h).sum()) / n
    res = dict(height_mV=float((np.max(ones - zeros)) * 1000), width_UI=float(width),
               mask_margin_mV=float(best[0] * 1000), pass_=bool(best[0] >= 0), swing_mV=float(final * 1000),
               overshoot_mV=float((np.max(ones_best) - final) * 1000), undershoot_mV=float(np.min(zeros_best) * 1000),
               xtalk_mV=float(xt * 1000))
    if absolute:
        res['high_min_V'] = float(np.max(o)); res['low_max_V'] = float(np.min(z))
    return res

# ----------------------------------------------------------------------------------------- crosstalk
# aggressor classes: (amplitude V at the line, 20-80 edge ps)
def agg_class(net):
    if net is None or net == 'GND': return None
    if re.match(r'^(VCC|VDD|VSS|VCCA|VDDA|VCCIO|SW|FB|EN_|BS_|PMIC|CPU_FB|RK\d+_VDC|VDDQ)', net): return None
    if net.startswith('DDR_'): return (0.36, 40)
    if net.startswith('HDMI_TX_D') or net.startswith('HDMI_TX_CLK'): return (0.5, 45)
    if net.startswith('MIPI_'): return (0.2, 100)
    if net.startswith('PCIE'): return (0.5, 30)
    if net.startswith('USB_OTG0_D'): return (0.4, 300)
    if net.startswith('EMMC_') or re.match(r'CM4_SD_(CLK|CMD|DAT)', net): return (1.8, 300)
    return (3.3, 1500)   # slow GPIO / control

class Xtalk:
    def __init__(self, cu):
        self.segs = collections.defaultdict(list)   # layer -> [(net, w, x0,y0,x1,y1)]
        for t in cu['traces']:
            for a, b in zip(t['pts'], t['pts'][1:]):
                if math.hypot(b['x'] - a['x'], b['y'] - a['y']) > 1e-6:
                    self.segs[t['layer']].append((t['net'], t['w'], a['x'], a['y'], b['x'], b['y']))
        self.arr = {l: np.array([s[2:] for s in v]) for l, v in self.segs.items()}
    def leg_noise(self, net, exclude, gamma_src, layer_filter=None):
        """{aggressor net: noise volts at the receiver end} for one leg"""
        res = collections.defaultdict(float)
        for layer, segs in self.segs.items():
            A = self.arr[layer]
            mine = [s for s in segs if s[0] == net]
            for (_, w, x0, y0, x1, y1) in mine:
                v = np.array([x1 - x0, y1 - y0]); L = np.linalg.norm(v); u = v / L; nrm = np.array([-u[1], u[0]])
                # candidate aggressor segments: parallel within ~17 degrees, lateral distance < 0.6 mm
                d0 = (A[:, 0:2] - [x0, y0]) @ nrm; d1 = (A[:, 2:4] - [x0, y0]) @ nrm
                q0 = (A[:, 0:2] - [x0, y0]) @ u; q1 = (A[:, 2:4] - [x0, y0]) @ u
                av = A[:, 2:4] - A[:, 0:2]; al = np.linalg.norm(av, axis=1) + 1e-12
                par = np.abs((av @ u) / al) > 0.956
                lat = np.minimum(np.abs(d0), np.abs(d1))
                ov = np.minimum(np.maximum(q0, q1), L) - np.maximum(np.minimum(q0, q1), 0)
                cand = np.where(par & (lat < 0.6) & (ov > 0.05) & (np.sign(d0) == np.sign(d1)))[0]
                for c in cand:
                    an, aw = segs[c][0], segs[c][1]
                    if an == net or an in exclude: continue
                    cl = agg_class(an)
                    if cl is None: continue
                    gap = 0.5 * (abs(d0[c]) + abs(d1[c])) - (w + aw) / 2
                    if gap < 0.04: gap = 0.04
                    g = round(gap / 0.025) * 0.025
                    if g > 0.5: continue
                    p = field2d.pair(layer, w, max(g, 0.05)); amp, tr = cl
                    ps = p['odd_ps_mm'] * 0 + 1e9 * math.sqrt(p['L'] * p['C'])
                    lc = ov[c]
                    nxt = p['kb'] * amp * min(1.0, 2 * lc * ps / tr)
                    fxt = abs(p['kf_s_per_m']) * lc * 1e-3 * amp / (tr / 0.6 * 1e-12)
                    res[an] += fxt + gamma_src * nxt
        return res

# ----------------------------------------------------------------------------------------- generic link run
def run_link(cu, pads, legs_def, io, rate, mask, xt_model=None, carrier=None, extra=None, taps=(1.0,)):
    """legs_def: list of (net, src_ref, dst_ref) [1 for single-ended, 2 for pair: P then N]
    io: dict ron, src_term (None|ohm, shunt current-mode), vamp, tr, cpad_tx, lpkg, cin, rterm, vterm_ac, diff_term
    mask: dict h (V), w_ui, jitter_ui, absolute=(vil,vih,vlow) optional"""
    UI = 1e6 / rate; fn = nyq(rate)
    lines = []; probes = []; delays = []
    pair = len(legs_def) == 2
    for k, (net, src, dst) in enumerate(legs_def):
        partner = legs_def[1 - k][0] if pair else None
        P = f"l{k}_"
        chain = net if isinstance(net, list) else [net]
        legs = []
        for j, nn in enumerate(chain):
            pn = None
            if partner: pn = (partner if isinstance(partner, str) else partner[j])
            legs.append(Leg(cu, pads, nn, f"{P}{j}_", pn))
        sref = (extra['series_ref'] if k == 0 else extra.get('series_ref_n', extra['series_ref'])) if extra else []
        for L in legs: lines += L.spice(fn)
        # series parts between chained nets (AC caps)
        for j in range(len(legs) - 1):
            ref = sref[j]
            a, b = legs[j].node(ref), legs[j + 1].node(ref)
            lines += [f"C{P}ser{j} {a} {P}sm{j} 100n", f"L{P}ser{j} {P}sm{j} {b} 0.4n"]
        s_node = legs[0].node(src); d_leg = legs[-1]; d_node = d_leg.node(dst)
        refs = [src] + (sref if len(legs) > 1 else []) + [dst]
        delays.append(sum(L.delay(refs[j], refs[j + 1]) for j, L in enumerate(legs)))
        # module ESD/stub parts
        for L in legs:
            for ref, n in L.ch.pads.items():
                if ref.startswith('D') and ref not in (src, dst):
                    lines += [f"C{P}esd{ref} {n} {P}e{ref} {io.get('c_esd', 0.3)}p", f"R{P}esd{ref} {P}e{ref} {P}g{ref} 1", f"L{P}esd{ref} {P}g{ref} 0 {io.get('l_esd', 1.0)}n"]
        # carrier continuation (HDMI)
        if carrier:
            cleg = Leg(carrier['cu'], carrier['cu']['pads'], net, f"{P}c_", partner, True)
            lines += cleg.spice(fn)
            cn = cleg.node(carrier['src'])
            lines += [f"L{P}conn {d_node} {P}cm {io['l_conn']}n", f"R{P}conn {P}cm {cn} 0.03",
                      f"C{P}conn1 {d_node} 0 {io['c_conn']}p", f"C{P}conn2 {cn} 0 {io['c_conn']}p"]
            delays[-1] += cleg.delay(carrier['src'], carrier['dst'])
            rx_in = cleg.node(carrier['dst'])
            lines += [f"C{P}jack {rx_in} 0 {io['c_jack']}p", f"L{P}jack {rx_in} {P}rx {io['l_jack']}n"]
            d_node = f"{P}rx"
        # driver
        sign = (k == 1)
        drv = f"{P}drv"
        if io.get('current_mode'):
            I = io['iamp']; tr = io['tr'] / 0.6; a = -I if sign else I
            lines += [f"I{P}s 0 {drv} PWL(0 0 50p 0 {50 + tr:.2f}p {a:.6g})", f"R{P}src {drv} 0 {io['rsrc']}"]
        else:
            lines += [step_src(f"{P}s", f"{P}v", io['vamp'], io['tr'], neg=sign), f"R{P}on {P}v {drv} {io['ron']}"]
        lines += [f"C{P}ptx {drv} 0 {io['cpad_tx']}p", f"L{P}pkg {drv} {s_node} {io['lpkg']}n"]
        # receiver
        lines += [f"L{P}rpkg {d_node} {P}r {io.get('lpkg_rx', 0.5)}n", f"C{P}rx {P}r 0 {io['cin']}p"]
        if io.get('rterm') and not io.get('diff_term'): lines.append(f"R{P}term {P}r 0 {io['rterm']}")
        probes.append(f"{P}r")
    if pair and io.get('diff_term'): lines.append(f"Rdterm l0_r l1_r {io['diff_term']}")
    tstop = max(delays) + 50 + UI * 40 + 2000
    if SOLVER == 'fd':
        import fdsolve; t, v = fdsolve.solve(lines, probes, tstop)
    else: t, v = ngspice(lines, probes, tstop)
    s = v[:, 0] - v[:, 1] if pair else v[:, 0]
    # crosstalk
    xt = 0.0; agg = {}
    if xt_model is not None:
        g = io.get('gamma_src', 0.1)
        noises = [xt_model.leg_noise(n if isinstance(n, str) else n[0], {l[0] if isinstance(l[0], str) else l[0][0] for l in legs_def}, g) for n, _, _ in legs_def]
        nets = set().union(*[set(x) for x in noises])
        for an in nets:
            if pair: val = abs(noises[0].get(an, 0) - noises[1].get(an, 0)) + 0.0
            else: val = noises[0].get(an, 0)
            agg[an] = val
        # victim swing scaling: noise computed for aggressor amplitude into a matched victim; take worst 8 aggressors (all switching at once)
        xt = sum(sorted(agg.values(), reverse=True)[:8])
    r = pda(t, s, UI, taps, mask.get('h', 0), mask.get('w_ui', 0), mask.get('jitter_ui', 0), xt, mask.get('absolute'), shape=mask.get('shape', 'rect'))
    r['delay_ps'] = [round(d, 1) for d in delays]
    r['top_aggressors'] = sorted(((k, round(v * 1000, 2)) for k, v in agg.items()), key=lambda x: -x[1])[:4]
    return r
