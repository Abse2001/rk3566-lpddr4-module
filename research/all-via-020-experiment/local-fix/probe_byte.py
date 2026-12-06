"""Shortest feasible path per byte-1 net with the byte's long traces ripped up (each net alone)."""
import json, math, sys
sys.path.insert(0, '.'); import route1
cu = json.load(open('copper-g5.json')); P = json.load(open('../spec-hardening/github-handoff-final/pads.json'))
NETS = ['DDR_DQ10_a','DDR_DQ11_a','DDR_DQ12_a','DDR_DQ13_a','DDR_DQ14_a','DDR_DQ15_a','DDR_DMI1_a','DDR_DQS1_t_a','DDR_DQS1_c_a']
def tl(t): return sum(math.dist((a['x'],a['y']),(b['x'],b['y'])) for a,b in zip(t['pts'],t['pts'][1:]))
def plen(p): return sum(math.dist(p[i],p[i+1]) for i in range(len(p)-1)) if p else None
drop_t = {i for i,t in enumerate(cu['traces']) if t['net'] in NETS and tl(t) > 1.2}
for n in NETS:
    pa = [p for p in P['pads'] if p['net']==n and p['ref']=='U1'][0]; pb = [p for p in P['pads'] if p['net']==n and p['ref']=='U2'][0]
    A=(pa['x'],pa['y']); B=(pb['x'],pb['y'])
    vi = [i for i,v in enumerate(cu['vias']) if v['net']==n]
    va = min(vi, key=lambda i: math.dist((cu['vias'][i]['x'],cu['vias'][i]['y']),A)) if vi else None; vb = min(vi, key=lambda i: math.dist((cu['vias'][i]['x'],cu['vias'][i]['y']),B)) if vi else None
    out = {}
    out['top pad-pad'] = plen(route1.route(cu, P, n, 'top', 0.11, A, B, drop_traces=drop_t|{i for i,t in enumerate(cu['traces']) if t['net']==n}, drop_vias=set(vi), res=0.01, pad=4.0))
    if vi:
        da = math.dist((cu['vias'][va]['x'],cu['vias'][va]['y']),A); db = math.dist((cu['vias'][vb]['x'],cu['vias'][vb]['y']),B)
        for L in ('inner3','bottom'):
            p = route1.route(cu, P, n, L, 0.11, (cu['vias'][va]['x'],cu['vias'][va]['y']), (cu['vias'][vb]['x'],cu['vias'][vb]['y']), drop_traces=drop_t, res=0.01, pad=4.0)
            out[f'{L} via-via (+stubs {da+db:.1f})'] = round(plen(p)+da+db,1) if p else None
    print(f"{n:13s} straight {math.dist(A,B):.1f} now {sum(tl(t) for t in cu['traces'] if t['net']==n):.1f} ->", {k:(round(v,1) if v else v) for k,v in out.items()}, flush=True)
