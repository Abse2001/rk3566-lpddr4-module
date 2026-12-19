"""Slider data: (1) RAM drive Ron x ODT grid at 3120 MT/s: worst over all 72 data-line runs (weak, heavy corner) and the
eye of the tightest line; (2) HDMI 1.4 source termination sweep: worst over 3 lanes x 3 corners, eye of the worst.
Writes tune.json."""
import os as _os
HERE = _os.path.dirname(_os.path.abspath(__file__)); FS = _os.path.dirname(HERE)
OUT = _os.environ.get('SITE_OUT', _os.path.join(HERE, 'out')); _os.makedirs(OUT, exist_ok=True)
import json, os, concurrent.futures
src = open(_os.path.join(HERE, 'capture.py')).read()
exec(src[:src.index('eyes = []')])
OUT = _os.path.join(OUT, 'tune.json')
RONS, ODTS = (34, 40, 48), (40, 48, 60, 80, 120)
LINES = [f'DDR_DQ{i}_{c}' for c in 'ab' for i in range(16)] + [f'DDR_DMI{i}_{c}' for c in 'ab' for i in range(2)]
def ddr_job(ron, odt, d, n):
    RA.DDR_SET['ron'] = float(ron); RA.DDR_SET['odt'] = float(odt)
    io = dict(RA.ddr_io(d, 'DQ'))['weak_heavy']
    return dict(iface=f'LPDDR4X DQ {d}', label=n, corner='weak_heavy', io=io, rate=3120, mask=RA.M_DQ,
                legs=[(n, 'U1', 'U2') if d == 'write' else (n, 'U2', 'U1')], carrier=None, extra=None, taps=(1.0,))
RS = [25, 37.5, 50, 75, 100, 150, 300, None]   # None: no source termination
def hdmi_job(rs, lane, corner):
    if rs is None: io = dict(RA.hdmi_io(3400))[corner]
    else:
        os.environ['HDMI_RS'] = str(rs); io = dict(RA.hdmi_io(3400, True))[corner]
    return dict(iface='HDMI 1.4 3.4 Gb/s (TP1)', label=lane, corner=corner, io=io, rate=3400, mask=RA.M_HDMI14,
                legs=[(lane + 'P', 'U1', 'J2'), (lane + 'N', 'U1', 'J2')], carrier=dict(cu=RA.CARR, src='Module1', dst='J22'), extra=None, taps=(1.0,))
jobs = []
for ron in RONS:
    for odt in ODTS:
        for d in ('write', 'read'):
            for n in LINES: jobs.append(('ddr', (ron, odt, d, n), ddr_job(ron, odt, d, n)))
for rs in RS:
    for lane in ('HDMI_TX_D0', 'HDMI_TX_D1', 'HDMI_TX_D2'):
        for c in ('typ', 'weak_heavy', 'strong_light'): jobs.append(('hdmi', (rs, lane, c), hdmi_job(rs, lane, c)))
print(len(jobs), 'jobs', flush=True)
with concurrent.futures.ProcessPoolExecutor(4, initializer=RA.init) as ex:
    res = list(ex.map(RA.work, [j[2] for j in jobs], chunksize=8))
assert not [r for r in res if 'error' in r], [r for r in res if 'error' in r][:1]
ddr, hdmi = {}, {}
for (kind, key, j), r in zip(jobs, res):
    if kind == 'ddr':
        k = key[:2]; cur = ddr.get(k)
        if cur is None or r['mask_margin_mV'] < cur[0]: ddr[k] = (r['mask_margin_mV'], key[2], key[3], j)
    else:
        k = key[0]; cur = hdmi.get(k)
        if cur is None or r['mask_margin_mV'] < cur[0]: hdmi[k] = (r['mask_margin_mV'], key[1], key[2], j)
out = dict(ddr=[], hdmi=[])
for ron in RONS:
    for odt in ODTS:
        m, d, n, j = ddr[(ron, odt)]
        e = run(j, f'ron{ron}_odt{odt}'); assert abs(e['result']['mask_margin_mV'] - m) < 0.5
        out['ddr'].append(dict(ron=ron, odt=odt, worst=round(m, 1), dir=d, **e))
for rs in RS:
    m, lane, c, j = hdmi[rs]
    e = run(j, f'rs{rs}'); assert abs(e['result']['mask_margin_mV'] - m) < 0.5
    out['hdmi'].append(dict(rs=rs, worst=round(m, 1), **e))
json.dump(out, open(OUT, 'w'), separators=(',', ':'))
for x in out['ddr']: print('Ron', x['ron'], 'ODT', x['odt'], x['worst'], x['label'], x['dir'])
for x in out['hdmi']: print('Rs', x['rs'], x['worst'], x['label'], x['corner'])
