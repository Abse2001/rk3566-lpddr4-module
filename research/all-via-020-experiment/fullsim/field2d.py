"""2D electrostatic field solver for PCB cross-sections (finite differences).

Gives per-unit-length C and L matrices for one or two traces on a layer of the
JLC06121H-1080A 1.2 mm stackup, and from them Z0, delay, odd/even mode values
and crosstalk coefficients. Conductor and dielectric loss are added with the
usual skin-depth / loss-tangent estimates. Results are cached on disk.
"""
import json, math, os
from functools import lru_cache
import numpy as np
from scipy.sparse import lil_matrix, csr_matrix
from scipy.sparse.linalg import spsolve

E0 = 8.8541878128e-12; MU0 = 4e-7 * math.pi; C_LIGHT = 299792458.0
RHO_CU = 1.72e-8          # ohm m
ROUGH_RMS = 1.0e-6        # m, ED copper (assumed)
TAN_D = 0.02              # FR-4 prepreg/core loss tangent near 1-5 GHz (assumed)
MASK_T, MASK_ER = 0.015, 3.8   # solder mask on outer layers
# layer: (trace copper thickness mm, dielectric below [(h, er)...] down to plane, dielectric above up to plane or None=air)
STACK = {
    'top':    dict(t=0.035,  below=[(0.0764, 3.91)], above=None),
    'bottom': dict(t=0.035,  below=[(0.0764, 3.91)], above=None),
    'inner1': dict(t=0.0152, below=[(0.1, 4.36)], above=[(0.0764, 3.91)]),
    'inner4': dict(t=0.0152, below=[(0.1, 4.36)], above=[(0.0764, 3.91)]),
    'inner3': dict(t=0.0152, below=[(0.1, 4.36)], above=[(0.7328, 4.35)]),
    'inner2': dict(t=0.0152, below=[(0.1, 4.36)], above=[(0.7328, 4.35)]),
}
CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'field-cache.json')
_cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}

def _solve(layer, widths, gap, er_on=True, carrier=None):
    st = STACK[layer] if carrier is None else carrier
    t = st['t']; dy = 0.0025
    hb = sum(h for h, _ in st['below'])
    if st['above'] is None: ha = 1.2; top_plane = False
    else: ha = sum(h for h, _ in st['above']); top_plane = True
    span = sum(widths) + gap * (len(widths) - 1)
    X = span / 2 + 6 * max(hb, 0.08) + 0.4
    dx = min(0.005, min(widths) / 12, (gap / 6) if gap else 1)
    nx = int(2 * X / dx) + 1; ny = int((hb + ha) / dy) + 1
    xs = np.linspace(-X, X, nx); ys = np.linspace(-hb, ha, ny)
    eps = np.ones((ny, nx))
    if er_on:
        y0 = -hb
        for h, er in reversed(st['below']):
            eps[(ys >= y0 - 1e-12) & (ys < y0 + h - 1e-12), :] = er; y0 += h
        if top_plane:
            y0 = 0.0
            for h, er in st['above']:
                eps[(ys >= y0 - 1e-12) & (ys <= y0 + h + 1e-12), :] = er; y0 += h
        else:
            # trace sits in air with solder mask conformal coating approximated as a slab of mask thickness above trace top
            eps[(ys >= 0) & (ys <= t + MASK_T), :] = MASK_ER
    cond = np.full((ny, nx), -1, int)  # -1 free, 0 ground, k>=1 trace k
    cond[0, :] = 0
    if top_plane: cond[-1, :] = 0
    cond[:, 0] = 0; cond[:, -1] = 0
    if not top_plane: cond[-1, :] = 0  # far air boundary
    x = -span / 2
    for k, w in enumerate(widths):
        m = (xs >= x - 1e-12) & (xs <= x + w + 1e-12); n = (ys >= -1e-12) & (ys <= t + 1e-12)
        cond[np.ix_(n, m)] = k + 1; x += w + gap
    nc = len(widths)
    N = ny * nx; I = np.arange(N).reshape(ny, nx)
    freem = (cond < 0).ravel(); fidx = -np.ones(N, int); fidx[freem] = np.arange(freem.sum())
    rows = []; cols = []; vals = []; diag = np.zeros(N); B = np.zeros((N, nc))
    for sl_a, sl_b, d in (((slice(0, -1), slice(None)), (slice(1, None), slice(None)), dy),
                          ((slice(None), slice(0, -1)), (slice(None), slice(1, None)), dx)):
        ia = I[sl_a].ravel(); ib = I[sl_b].ravel()
        e = 0.5 * (eps[sl_a].ravel() + eps[sl_b].ravel()) / (d * d)
        for p, q in ((ia, ib), (ib, ia)):
            fp = freem[p]; p2, q2, e2 = p[fp], q[fp], e[fp]
            np.add.at(diag, p2, e2)
            cq = cond.ravel()[q2]
            m = cq < 0; rows.append(fidx[p2[m]]); cols.append(fidx[q2[m]]); vals.append(-e2[m])
            for k in range(nc):
                mk = cq == k + 1; np.add.at(B[:, k], p2[mk], e2[mk])
    nf = freem.sum()
    rows.append(np.arange(nf)); cols.append(np.arange(nf)); vals.append(diag[freem])
    from scipy.sparse import coo_matrix
    A = coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(nf, nf)).tocsc()
    from scipy.sparse.linalg import splu
    lu = splu(A)
    Cm = np.zeros((nc, nc)); cf = cond.ravel()
    for k in range(nc):
        v = lu.solve(B[freem, k]); V = np.zeros(N); V[freem] = v; V[cf == k + 1] = 1.0
        for q in range(nc):
            Q = 0.0
            for sl_a, sl_b, d, area in (((slice(0, -1), slice(None)), (slice(1, None), slice(None)), dy, dx),
                                        ((slice(None), slice(0, -1)), (slice(None), slice(1, None)), dx, dy)):
                ia = I[sl_a].ravel(); ib = I[sl_b].ravel(); e = 0.5 * (eps[sl_a].ravel() + eps[sl_b].ravel())
                ina = cf[ia] == q + 1; inb = cf[ib] == q + 1
                m1 = ina & ~inb; Q += np.sum(e[m1] * (V[ia[m1]] - V[ib[m1]])) / d * area
                m2 = inb & ~ina; Q += np.sum(e[m2] * (V[ib[m2]] - V[ia[m2]])) / d * area
            Cm[q, k] = Q * E0
    return Cm

def coupled(layer, w, gap=None, w2=None, carrier=None):
    """per-metre C, L (nc x nc) for one trace (gap None) or two traces"""
    key = json.dumps([layer, round(w, 4), None if gap is None else round(gap, 4), None if w2 is None else round(w2, 4), carrier])
    if key in _cache: d = _cache[key]; return np.array(d['C']), np.array(d['L'])
    widths = [w] if gap is None else [w, w2 or w]
    C = _solve(layer, widths, gap or 0, True, carrier); C0 = _solve(layer, widths, gap or 0, False, carrier)
    L = MU0 * E0 * np.linalg.inv(C0)
    _cache[key] = {'C': C.tolist(), 'L': L.tolist()}
    if not os.environ.get('FIELD_RO'):
        tmp = CACHE + '.tmp'; json.dump(_cache, open(tmp, 'w')); os.replace(tmp, CACHE)
    return C, L

def single(layer, w, carrier=None):
    C, L = coupled(layer, w, carrier=carrier)
    c, l = C[0, 0], L[0, 0]
    return dict(z0=math.sqrt(l / c), ps_mm=math.sqrt(l * c) * 1e9, C=c, L=l)

def pair(layer, w, gap, carrier=None):
    C, L = coupled(layer, w, gap, carrier=carrier)
    co = C[0, 0] - C[0, 1]; lo = L[0, 0] - L[0, 1]; ce = C[0, 0] + C[0, 1]; le = L[0, 0] + L[0, 1]
    cm = -C[0, 1]; lm = L[0, 1]
    v = 1 / math.sqrt(L[0, 0] * C[0, 0])
    return dict(zodd=math.sqrt(lo / co), zeven=math.sqrt(le / ce), zdiff=2 * math.sqrt(lo / co),
                odd_ps_mm=math.sqrt(lo * co) * 1e9, even_ps_mm=math.sqrt(le * ce) * 1e9,
                kb=0.25 * (cm / C[0, 0] + lm / L[0, 0]),
                kf_s_per_m=0.5 * (cm / C[0, 0] - lm / L[0, 0]) / v,  # FEXT = kf * length * dV/dt
                Lodd=lo, Codd=co, C=C[0, 0], L=L[0, 0])

def rlgc(layer, w, f, c_per_m, ref_h=None, carrier=None):
    """series R (ohm/m) and shunt G (S/m) at frequency f for a single line of width w (mm)"""
    st = STACK[layer] if carrier is None else carrier
    t = st['t'] * 1e-3; W = w * 1e-3
    h = (ref_h or st['below'][0][0]) * 1e-3
    rdc = RHO_CU / (W * t)
    rs = math.sqrt(math.pi * f * MU0 * RHO_CU); delta = math.sqrt(RHO_CU / (math.pi * f * MU0))
    K = 1 + 2 / math.pi * math.atan(1.4 * (ROUGH_RMS / delta) ** 2)
    if st['above'] is None:   # microstrip: current on trace underside + plane spread
        rac = K * rs * (1 / W + 1 / (W + 6 * h))
    else:                     # stripline: both trace faces, plane currents
        rac = K * rs * (1 / (2 * W) + 1 / (W + 6 * h))
    r = math.hypot(rdc, rac)
    g = 2 * math.pi * f * c_per_m * TAN_D
    return r, g

if __name__ == '__main__':
    for l in ('top', 'inner3', 'inner1'):
        s = single(l, 0.11); print(l, 0.11, {k: round(v, 3) if isinstance(v, float) and v > 1e-3 else v for k, v in s.items()})
    for l, w, g in (('top', 0.11, 0.1), ('inner3', 0.11, 0.1), ('top', 0.1, 0.1)):
        p = pair(l, w, g); print(l, w, g, {k: round(v, 4) if abs(v) > 1e-4 else v for k, v in p.items()})
