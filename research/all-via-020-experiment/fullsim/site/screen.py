"""Full screen of the locked module board (g5) with the committed engine, plus an LPDDR4X data-rate x ODT sweep.
Writes screen.json and sweep.json next to this script; the repository's results are not touched."""
import os as _os
HERE = _os.path.dirname(_os.path.abspath(__file__)); FS = _os.path.dirname(HERE)
OUT = _os.environ.get('SITE_OUT', _os.path.join(HERE, 'out')); _os.makedirs(OUT, exist_ok=True)
import sys, os, json, time, concurrent.futures
sys.path.insert(0, FS); os.chdir(FS); sys.argv = ['run_all.py', 'g5v0147']
import run_all as RA
t0 = time.time()
RA.init(); os.environ.pop('FIELD_RO', None)
jobs = list(RA.JOBS)
# sweep: every DQ/DMI line, both directions, all three corners, ODT 40/60 (Ron 40), at seven data rates
sweep = []
for rate in (2112, 2400, 2666, 2800, 3120, 3200, 3733, 4266):
    mask = RA.M_DQ if rate <= 3733 else dict(h=0.120, w_ui=0.25, jitter_ui=0.10)
    for odt in (40.0, 60.0):
        RA.DDR_SET['odt'] = odt
        for d in ('write', 'read'):
            io = RA.ddr_io(d, 'DQ')
            for ch in 'ab':
                for n in [f'DDR_DQ{i}_{ch}' for i in range(16)] + [f'DDR_DMI{i}_{ch}' for i in range(2)]:
                    for c, i in io:
                        sweep.append(dict(iface=f'sweep|{rate}|{int(odt)}|{d}', label=n, corner=c, io=i, rate=rate, mask=mask,
                                          legs=[(n, 'U1', 'U2') if d == 'write' else (n, 'U2', 'U1')], carrier=None, extra=None, taps=(1.0,)))
RA.DDR_SET['odt'] = 60.0
print(len(jobs), 'screen jobs', len(sweep), 'sweep jobs', flush=True)
with concurrent.futures.ProcessPoolExecutor(4, initializer=RA.init) as ex:
    res = list(ex.map(RA.work, jobs + sweep, chunksize=4))
err = [r for r in res if 'error' in r]
print('errors', len(err), err[:2])
json.dump(dict(seconds=round(time.time() - t0), results=res[:len(jobs)]), open(os.path.join(OUT, 'screen.json'), 'w'), default=float)
json.dump(res[len(jobs):], open(os.path.join(OUT, 'sweep.json'), 'w'), default=float)
by = {}
for r in res[:len(jobs)]: by.setdefault(r['iface'], []).append(r)
for k, rs in by.items():
    w = min(rs, key=lambda r: r.get('mask_margin_mV', -1e9))
    print(f"{'PASS' if all(r.get('pass_') for r in rs) else 'FAIL'}  {k:48s} n={len(rs):3d} worst {w['label']} {w['corner']} {w.get('mask_margin_mV', 0):+.0f} mV")
print('total', round(time.time() - t0), 's')
