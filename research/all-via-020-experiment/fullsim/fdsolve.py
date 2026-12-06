"""Frequency-domain nodal solver for the netlists engine.py builds.

Transmission lines are exact (telegrapher solution) with loss that follows frequency:
R(f) = sqrt(Rdc^2 + Rac(f)^2) with skin depth and Hammerstad roughness, G(f) = 2 pi f C tan(delta).
The time response comes from the inverse FFT of the source slope times H(f), integrated.
Netlist subset: R, L (n), C (p), I/V step sources (PWL 0 0 t0 0 t1 A), XLINE a b Lp Cp len layer width carrier.
"""
import math, re
import numpy as np
import field2d
from channel import CARRIER_STACK

UNIT = {'n': 1e-9, 'p': 1e-12, 'u': 1e-6, 'm': 1e-3, 'f': 1e-15, 'k': 1e3}
def val(s):
    m = re.match(r'^([-+0-9.eE]+)([a-zA-Z]*)$', s)
    x = float(m.group(1)); u = m.group(2).lower()
    return x * UNIT.get(u[:1], 1.0) if u else x

def r_of_f(layer, w, f, carrier):
    st = CARRIER_STACK if carrier else field2d.STACK[layer]
    t = st['t'] * 1e-3; W = w * 1e-3; h = st['below'][0][0] * 1e-3
    rdc = field2d.RHO_CU / (W * t)
    f = np.maximum(f, 1.0)
    rs = np.sqrt(np.pi * f * field2d.MU0 * field2d.RHO_CU); delta = np.sqrt(field2d.RHO_CU / (np.pi * f * field2d.MU0))
    K = 1 + 2 / np.pi * np.arctan(1.4 * (field2d.ROUGH_RMS / delta) ** 2)
    if st['above'] is None: rac = K * rs * (1 / W + 1 / (W + 6 * h))
    else: rac = K * rs * (1 / (2 * W) + 1 / (W + 6 * h))
    return np.sqrt(rdc ** 2 + rac ** 2)

def solve(lines, probes, tstop, dt=1.0, fmax=100e9):
    nodes = {}
    def nid(n):
        if n == '0': return -1
        if n not in nodes: nodes[n] = len(nodes)
        return nodes[n]
    lumped = []; xl = []; srcs = []; t0 = t1 = None
    for ln in lines:
        p = ln.split()
        if not p or p[0].startswith('*') or p[0].startswith('.'): continue
        k = p[0][0].upper()
        if p[0] == 'XLINE':
            a, b = nid(p[1]), nid(p[2]); xl.append((a, b, float(p[3]), float(p[4]), float(p[5]), p[6], float(p[7]), p[8] == '1'))
        elif k in 'RLC':
            lumped.append((k, nid(p[1]), nid(p[2]), val(p[3])))
        elif k in 'VI':
            pw = [val(x) for x in re.search(r'PWL\((.*)\)', ln).group(1).split()]
            ta, tb, amp = pw[2], pw[4], pw[5]
            t0, t1 = ta * 1e12, tb * 1e12
            if k == 'V': srcs.append(('V', nid(p[1]), amp))
            else: srcs.append(('I', nid(p[2]), amp))   # I 0 n : current into n
        else: raise ValueError('unsupported element ' + ln)
    n = len(nodes)
    N = 1 << int(math.ceil(math.log2(tstop / dt)))
    f = np.fft.rfftfreq(N, dt * 1e-12); fk = f.copy(); fk[0] = 1e5
    use = f <= fmax; F = fk[use]; w = 2 * np.pi * F; nf = len(F)
    GB = 1e4
    V = np.zeros((nf, n), complex)
    CH = max(8, int(2e7 // max(n * n, 1)))
    for s0 in range(0, nf, CH):
        ww = w[s0:s0 + CH]; FF = F[s0:s0 + CH]; m = len(ww)
        Y = np.zeros((m, n, n), complex); J = np.zeros((m, n), complex)
        def stamp(a, b, y):
            if a >= 0: Y[:, a, a] += y
            if b >= 0: Y[:, b, b] += y
            if a >= 0 and b >= 0: Y[:, a, b] -= y; Y[:, b, a] -= y
        for k, a, b, v in lumped:
            if k == 'R': stamp(a, b, np.full(m, 1 / max(v, 1e-6), complex))
            elif k == 'L': stamp(a, b, 1 / (1j * ww * max(v, 1e-15)))
            else: stamp(a, b, 1j * ww * v)
        for a, b, Lp, Cp, lm, layer, wid, car in xl:
            R = r_of_f(layer, wid, FF, car); G = ww * Cp * field2d.TAN_D
            Z = R + 1j * ww * Lp; Yp = G + 1j * ww * Cp
            gam = np.sqrt(Z * Yp); Zc = np.sqrt(Z / Yp); gl = gam * lm
            y11 = 1 / (Zc * np.tanh(gl)); y12 = -1 / (Zc * np.sinh(gl))
            if a >= 0: Y[:, a, a] += y11
            if b >= 0: Y[:, b, b] += y11
            if a >= 0 and b >= 0: Y[:, a, b] += y12; Y[:, b, a] += y12
        for kind, nd, amp in srcs:
            if kind == 'V': Y[:, nd, nd] += GB; J[:, nd] += GB * amp
            else: J[:, nd] += amp
        V[s0:s0 + m] = np.linalg.solve(Y, J[..., None])[..., 0]
    # source slope: unit ramp from t0 to t1 -> rectangular pulse of area 1
    t = np.arange(N) * dt
    slope = np.where((t >= t0) & (t < t1), 1.0 / (t1 - t0), 0.0)
    S = np.fft.rfft(slope)
    taper = np.ones(len(f)); fu = f[use]
    taper_u = np.where(fu > 0.7 * fmax, 0.5 * (1 + np.cos(np.pi * (fu - 0.7 * fmax) / (0.3 * fmax))), 1.0)
    out = []
    for pr in probes:
        H = np.zeros(len(f), complex); H[use] = V[:, nodes[pr]] * taper_u
        dy = np.fft.irfft(H * S, n=N)
        out.append(np.cumsum(dy) * dt)
    m = int(tstop / dt)
    return t[:m], np.stack(out, 1)[:m]
