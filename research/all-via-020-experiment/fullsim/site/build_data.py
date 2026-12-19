import os as _os
HERE = _os.path.dirname(_os.path.abspath(__file__)); FS = _os.path.dirname(HERE)
OUT = _os.environ.get('SITE_OUT', _os.path.join(HERE, 'out')); _os.makedirs(OUT, exist_ok=True)
import json, collections, os
D = OUT
sc = json.load(open(f'{D}/screen.json')); sw = json.load(open(f'{D}/sweep.json'))
res = sc['results']
OFF = 'HDMI 1.4 3.4 Gb/s (TP1)'
NAME = {OFF: 'HDMI 1.4, 3.4 Gb/s, termination off', 'HDMI 1.4 3.4 Gb/s (TP1), TX source termination on': 'HDMI 1.4, 3.4 Gb/s, termination on',
        'HDMI 2.0 5.94 Gb/s (TP2_EQ mask at TP1)': 'HDMI 2.0, 5.94 Gb/s'}
def legnets(j):
    out = []
    for n in j: out += n if isinstance(n, list) else [n]
    return out
import sys; sys.path.insert(0, FS)
os.chdir(FS); sys.argv = ['x', 'g5v0147']
import run_all as RA
nets_of = {(j['iface'], j['label']): legnets([l[0] for l in j['legs']]) for j in RA.JOBS}
ends_of = {(j['iface'], j['label']): [j['legs'][0][1], j['legs'][0][2]] for j in RA.JOBS}
mask_h = {j['iface']: (j['mask'].get('h', 0) * 1000 or (j['mask']['absolute'][1] - j['mask']['absolute'][0]) * 1000) for j in RA.JOBS}
# sweep at 3120, ODT 40: per net, per direction
s40 = collections.defaultdict(list)
for r in sw:
    _, rate, odt, d = r['iface'].split('|')
    if rate == '3120' and odt == '40': s40[(d, r['label'])].append((r['corner'], r['mask_margin_mV']))
ifaces = list(dict.fromkeys(r['iface'] for r in res))
summary, links = [], []
net60 = {}; net40 = {}
for i in ifaces:
    rs = [r for r in res if r['iface'] == i]
    w = min(rs, key=lambda r: r['mask_margin_mV'])
    m60 = w['mask_margin_mV']; m40 = m60
    labels = list(dict.fromkeys(r['label'] for r in rs))
    if i.startswith('LPDDR4X DQ '):
        d = 'write' if 'write' in i else 'read'
        m40 = min(m for l in labels for c, m in s40[(d, l)])
    summary.append(dict(iface=NAME.get(i, i), key=i, lines=len(labels), worst=w['label'], corner=w['corner'], m60=round(m60, 1), m40=round(m40, 1),
                        maskh=mask_h[i], pass40=bool(m40 >= 0), alt=i == OFF))
    for l in labels:
        lr = [r for r in rs if r['label'] == l]
        nets = nets_of[(i, l)]
        typ = next((r for r in lr if r['corner'] == 'typ'), lr[0])
        e = dict(iface=NAME.get(i, i), key=i, nets=nets, src=ends_of[(i, l)][0], dst=ends_of[(i, l)][1], r=[[r['corner'], round(r['mask_margin_mV'], 1)] for r in lr],
                 delay=' / '.join(str(x) for x in typ.get('delay_ps', [])), aggr=[[a, b] for a, b in typ.get('top_aggressors', [])[:3]])
        if i.startswith('LPDDR4X DQ '):
            e['r40'] = [[c, round(m, 1)] for c, m in s40[('write' if 'write' in i else 'read', l)]]
        links.append(e)
        if i == OFF: continue
        for n in nets:
            net60[n] = min(net60.get(n, 1e9), min(m for _, m in e['r']))
            if 'r40' in e: net40[n] = min(net40.get(n, 1e9), min(m for _, m in e['r40']))
# DQ nets at ODT 40 also carry the other DDR links? DQ nets only appear in DQ links, so net40 is complete for them.
rates = sorted({int(r['iface'].split('|')[1]) for r in sw})
worst = {'40': {}, '60': {}}; fails = {'40': {}, '60': {}}
for o in ('40', '60'):
    for rt in rates:
        rr = [r for r in sw if r['iface'].split('|')[1] == str(rt) and r['iface'].split('|')[2] == o]
        worst[o][rt] = round(min(r['mask_margin_mV'] for r in rr), 1)
        bad = {(r['iface'].split('|')[3], r['label']) for r in rr if r['mask_margin_mV'] < 0}
        fails[o][rt] = len(bad)
stack = [dict(kind='cu', name='Top: signals', z='50.7 Ω · 6.06 ps/mm', t=0.035), dict(kind='d', name='1080 prepreg 0.076 mm, Er 3.91', t=0.0764),
         dict(kind='cu', name='Inner 1: ground', plane=True, t=0.0152), dict(kind='d', name='core 0.10 mm, Er 4.36', t=0.1),
         dict(kind='cu', name='Inner 2: power planes', plane=True, t=0.0152), dict(kind='d', name='2116 + core + 2116, 0.73 mm', t=0.7328),
         dict(kind='cu', name='Inner 3: signals', z='52.5 Ω · 6.96 ps/mm', t=0.0152), dict(kind='d', name='core 0.10 mm, Er 4.36', t=0.1),
         dict(kind='cu', name='Inner 4: ground', plane=True, t=0.0152), dict(kind='d', name='1080 prepreg 0.076 mm, Er 3.91', t=0.0764),
         dict(kind='cu', name='Bottom: signals', z='50.7 Ω · 6.06 ps/mm', t=0.035)]
notes = {
 'LPDDR4X DQ write': 'SoC to RAM at 3,120 MT/s. JEDEC LPDDR4X receiver mask, 140 mV × 0.22 UI.',
 'LPDDR4X DQ read': 'RAM to SoC at 3,120 MT/s. Same mask, with the SoC\'s pin capacitance at the receiver.',
 'LPDDR4X DQS write': 'Data strobe pair, SoC to RAM.', 'LPDDR4X DQS read': 'Data strobe pair, RAM to SoC.',
 'LPDDR4X CA': 'Command/address at half the data rate. CA receiver mask, 175 mV × 0.30 UI.',
 'LPDDR4X CS/CKE': 'Chip select and clock enable.', 'LPDDR4X CK': 'Differential RAM clock.',
 OFF: 'Without the SoC\'s source termination only the far end is terminated. This setting is shown for comparison; the RK3566 HDMI driver enables source termination.',
 'HDMI 1.4 3.4 Gb/s (TP1), TX source termination on': 'Includes the CM4 IO board copper from the module connector to the HDMI jack. Source eye mask at TP1.',
 'HDMI 2.0 5.94 Gb/s (TP2_EQ mask at TP1)': 'The TP2_EQ mask applies after a cable and equaliser; here it is applied at the jack, which is stricter.',
 'MIPI DSI 1.5 Gb/s (module part)': 'Display link, module copper only. D-PHY receiver ±70 mV threshold with setup and hold.',
 'MIPI CSI 1.5 Gb/s (module part)': 'Camera link, module copper only.',
 'PCIe 2.0 TX 5 GT/s (module part)': 'With the AC coupling capacitors and −3.5 dB de-emphasis. Module copper only.',
 'PCIe 2.0 RX 5 GT/s (module part)': 'Module copper only.', 'PCIe REFCLK 100 MHz HCSL': 'Reference clock, ±150 mV.',
 'USB 2.0 HS 480 Mb/s': 'USB 2.0 high-speed template 1.',
 'eMMC HS400 write': 'Fixed 1.8 V CMOS thresholds rather than a mask: the signal must be above VIH or below VIL through the sampling window.',
 'eMMC HS400 read': 'eMMC to SoC.', 'eMMC HS400 CLK': 'eMMC clock.', 'eMMC HS400 DS': 'eMMC data strobe.', 'eMMC CMD': 'Command line, both directions.',
 'SD SDR104 (module part + card load)': 'Module copper plus a lumped card and carrier load.'}
notes = {NAME.get(k, k): v for k, v in notes.items()}
run = [['Board', 'rk3566-lpddr4-module, locked by SHA-256'], ['Links', f'{len(res)} screen + {len(sw):,} sweep'], ['Wall time', f"{round(sc['seconds'] / 60)} min on 4 cores"],
       ['Circuit solver', 'frequency-domain, exact lossy lines'], ['Field solver', '2D finite differences, 210 cross-sections'], ['Spec masks', 'JEDEC, HDMI, MIPI, PCIe, USB, SD']]
labels = [['U1', 'RK3566'], ['U2', 'LPDDR4X'], ['U6', 'eMMC'], ['U3', 'RK809 PMIC'], ['J1', 'CM4 connector'], ['J2', 'CM4 connector']]
out = dict(runs=dict(screen=len(res), sweep=len(sw), seconds=sc['seconds']), summary=summary, links=links, net60=net60, net40=net40,
           sweep=dict(rates=rates, worst=worst, fails=fails), stack=stack, notes=notes, run=run, labels=labels)
json.dump(out, open(f'{D}/data.json', 'w'), separators=(',', ':'))
for s in summary: print(f"{s['iface']:45s} {s['m60']:+7.1f} {s['m40']:+7.1f} {s['worst']} {s['corner']}")
print(worst, fails)
