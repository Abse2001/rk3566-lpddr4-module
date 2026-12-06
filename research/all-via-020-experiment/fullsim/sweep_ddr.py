"""Sweep LPDDR4X drive/ODT register settings on the weakest DQ nets (weak_heavy corner, +/-10 % ZQ tolerance)."""
import json, os, sys, itertools, concurrent.futures
D = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, D)
import lock, engine
LK = lock.check(sys.argv[1])
CU = json.load(open(LK['files']['copper']['path'])); PADS = json.load(open(LK['files']['pads']['path']))['pads']
NETS = ['DDR_DMI1_a', 'DDR_DQ8_a', 'DDR_DQ14_a', 'DDR_DQ11_a', 'DDR_DQ15_a', 'DDR_DMI0_a']
if os.environ.get('ALL'): NETS = [f'DDR_DQ{i}_{c}' for c in 'ab' for i in range(16)] + [f'DDR_DMI{i}_{c}' for c in 'ab' for i in range(2)]
M = dict(h=0.140, w_ui=0.22, jitter_ui=0.10)
if int(os.environ.get('RATE', 3120)) > 3733: M = dict(h=0.120, w_ui=0.25, jitter_ui=0.10)   # 4266 bin
XT = None
RATE = int(os.environ.get('RATE', 3120))
def init():
    global XT; os.environ['FIELD_RO'] = '1'; XT = engine.Xtalk(CU)
def one(a):
    ron, odt, d, n = a
    io = dict(ron=ron * 1.1, vamp=0.285 * (ron * 1.1 + odt * 0.9) / (odt * 0.9), tr=70, cpad_tx=2.0 if d == 'write' else 2.3, lpkg=0.8, lpkg_rx=0.8,
              cin=2.3 if d == 'write' else 2.0, rterm=odt * 0.9, gamma_src=abs(ron * 1.1 - 45) / (ron * 1.1 + 45) + 0.05)
    s, e = ('U1', 'U2') if d == 'write' else ('U2', 'U1')
    r = engine.run_link(CU, PADS, [(n, s, e)], io, RATE, M, XT)
    return ron, odt, d, n, r['mask_margin_mV']
RONS = (40,) if os.environ.get('QUICK') else (34, 40, 48); ODTS = (40, 60) if os.environ.get('QUICK') else (40, 48, 60, 80, 120)
jobs = [(r, o, d, n) for r in RONS for o in ODTS for d in ('write', 'read') for n in NETS]
with concurrent.futures.ProcessPoolExecutor(4, initializer=init) as ex: res = list(ex.map(one, jobs))
worst = {}
for ron, odt, d, n, m in res: worst[(ron, odt, d)] = min(worst.get((ron, odt, d), 1e9), m)
import collections
if os.environ.get('ALL'):
    pn = collections.defaultdict(lambda: 1e9)
    for ron, odt, d, n, m in res: pn[n] = min(pn[n], m)
    print(sorted(((round(v), k) for k, v in pn.items())))
for ron in RONS:
    print(f'Ron {ron}: ' + '  '.join(f"ODT {o}: W {worst[(ron, o, 'write')]:+.0f} R {worst[(ron, o, 'read')]:+.0f}" for o in ODTS))
json.dump([list(x) for x in res], open(os.path.join(D, 'results', sys.argv[1] + f'-ddr-sweep-{RATE}.json'), 'w'))
