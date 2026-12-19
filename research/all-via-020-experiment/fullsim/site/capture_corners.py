"""Corner slider for the main eye viewer: each interface's worst line at all three corners (strong/light, typical,
weak/heavy). For RAM data, also the ODT 40 worst line. Writes corners.json."""
import os as _os
HERE = _os.path.dirname(_os.path.abspath(__file__)); FS = _os.path.dirname(HERE)
OUT = _os.environ.get('SITE_OUT', _os.path.join(HERE, 'out')); _os.makedirs(OUT, exist_ok=True)
import json
src = open(_os.path.join(HERE, 'capture.py')).read()
exec(src[:src.index('eyes = []')])
E3 = json.load(open(_os.path.join(OUT, 'eyes.json')))
def slim(e, **k):
    e['segs'] = [[round(v, 1) for v in s] for s in e['segs']]; e['rails'] = [[round(v, 1) for v in s] for s in e['rails']]
    e.pop('step', None); e.update(k); return e
out = []
for iface, w in worst.items():
    for c in ('strong_light', 'typ', 'weak_heavy'):
        e = run(find(iface, w['label'], c), 'corner')
        if c == w['corner']: assert abs(e['result']['mask_margin_mV'] - w['mask_margin_mV']) < 0.5
        out.append(slim(e, odt=60))
RA.DDR_SET['odt'] = 40.0
for iface in ('LPDDR4X DQ write', 'LPDDR4X DQ read'):
    d = 'write' if 'write' in iface else 'read'; io = dict(RA.ddr_io(d, 'DQ'))
    w4 = next(e for e in E3 if e['tag'] == 'odt40' and e['iface'] == iface)
    for c in ('strong_light', 'typ', 'weak_heavy'):
        j = dict(find(iface, w4['label'], c)); j['io'] = io[c]
        e = run(j, 'corner')
        if c == w4['corner']: assert abs(e['result']['mask_margin_mV'] - w4['result']['mask_margin_mV']) < 0.5
        out.append(slim(e, odt=40))
json.dump(out, open(_os.path.join(OUT, 'corners.json'), 'w'), separators=(',', ':'))
print('eyes', len(out))
