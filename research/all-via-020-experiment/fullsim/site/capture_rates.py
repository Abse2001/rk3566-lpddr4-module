"""Eye of the worst RAM data line at each sweep rate and ODT (for the speed animation). Writes rates.json."""
import os as _os
HERE = _os.path.dirname(_os.path.abspath(__file__)); FS = _os.path.dirname(HERE)
OUT = _os.environ.get('SITE_OUT', _os.path.join(HERE, 'out')); _os.makedirs(OUT, exist_ok=True)
import json
src = open(_os.path.join(HERE, 'capture.py')).read()
exec(src[:src.index('eyes = []')])
sw = json.load(open(_os.path.join(OUT, 'sweep.json')))
out = []
for odt in (40, 60):
    RA.DDR_SET['odt'] = float(odt)
    for rate in (2112, 2400, 2666, 2800, 3120, 3200, 3733, 4266):
        rs = [r for r in sw if r['iface'].split('|')[1] == str(rate) and r['iface'].split('|')[2] == str(odt)]
        w = min(rs, key=lambda r: r['mask_margin_mV']); d = w['iface'].split('|')[3]
        mask = RA.M_DQ if rate <= 3733 else dict(h=0.120, w_ui=0.25, jitter_ui=0.10)
        io = dict(RA.ddr_io(d, 'DQ'))[w['corner']]
        j = dict(iface=f'LPDDR4X DQ {d}', label=w['label'], corner=w['corner'], io=io, rate=rate, mask=mask,
                 legs=[(w['label'], 'U1', 'U2') if d == 'write' else (w['label'], 'U2', 'U1')], carrier=None, extra=None, taps=(1.0,))
        e = run(j, f'rate{rate}_odt{odt}'); e['odt'] = odt; e['dir'] = d
        assert abs(e['result']['mask_margin_mV'] - w['mask_margin_mV']) < 0.5, (e['result']['mask_margin_mV'], w['mask_margin_mV'])
        out.append(e)
json.dump(out, open(_os.path.join(OUT, 'rates.json'), 'w'), separators=(',', ':'))
