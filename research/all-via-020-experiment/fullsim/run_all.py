"""Run the whole-board SI screen on a locked board.  python3 run_all.py <lock name> [workers]
Writes results/<name>.json and prints one PASS/FAIL line per interface."""
import json, os, sys, time, math, concurrent.futures, traceback
# one maths-library thread per worker; otherwise workers x BLAS threads swamp the CPU (minutes -> 30+ min)
for _v in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'): os.environ.setdefault(_v, '1')
D = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, D)
import lock, engine, field2d

NAME = sys.argv[1]; WORKERS = int(sys.argv[2]) if len(sys.argv) > 2 else 4
LK = lock.check(NAME)
CU = json.load(open(LK['files']['copper']['path'])); PADS = json.load(open(LK['files']['pads']['path']))['pads']
CARR = json.load(open(LK['files']['carrier_hdmi']['path']))

# ------------------------------------------------------------------ spec limits (sources in SOURCES.md)
DDR_SET = dict(ron=float(os.environ.get('DDR_RON', 40)), odt=float(os.environ.get('DDR_ODT', 60)), odt_ca=float(os.environ.get('DDR_ODT_CA', 60)))  # assumed register settings; +/-10 % after ZQ calibration
# RAM pin capacitance (typ, max, min) incl. package. K4U6E3S4AA is one 16 Gb die (both channels):
# die values per JEDEC/Micron LPDDR4X single die (CIO 0.7-1.3 pF, CI/CCK 0.5-0.9 pF) plus 0.3-1.0 pF package.
CIO_DQ = (1.6, 2.3, 1.0); CI_CA = (1.3, 1.9, 0.8)
DDR_RATE = int(os.environ.get('DDR_RATE', 3120))
# DDR_RATE: RK356x maximum is 1560 MHz (3120 MT/s, Rockchip rk3568_ddr_1560MHz loader); RAM part is rated 4266 MT/s
M_DQ = dict(h=0.140, w_ui=0.22, jitter_ui=0.10)     # JEDEC LPDDR4X DQ Rx mask, 3200 bin
M_CA = dict(h=0.175, w_ui=0.30, jitter_ui=0.10)     # JEDEC LPDDR4X CA Rx mask, 3200 bin
M_HDMI14 = dict(h=0.400, w_ui=0.70, jitter_ui=0.10, shape='diamond')  # HDMI TP1 source eye, Rbit <= 3.4 Gbps
def hdmi20_mask(r):
    g = r / 1000; return dict(h=(-19.66 * g * g + 106.74 * g + 209.58) / 1000, w_ui=-0.0332 * g * g + 0.2312 * g + 0.1998, jitter_ui=0.10, shape='diamond')
M_DPHY = dict(h=0.140, w_ui=0.30, jitter_ui=0.10)    # D-PHY HS-RX: +/-70 mV threshold, 0.15 UI setup + 0.15 UI hold
M_PCIE = dict(h=0.120, w_ui=0.40, jitter_ui=0.10, shape='diamond')    # PCIe 2.0 RX eye 120 mV / 0.40 UI
M_REFCLK = dict(h=0.300, w_ui=0.50, jitter_ui=0.0)   # HCSL +/-150 mV
M_USB = dict(h=0.600, w_ui=0.25, jitter_ui=0.0)      # USB 2.0 HS Template 1: +/-300 mV from 37.5 to 62.5 % UI (template includes jitter)
def cmos(vccq, vih_f, vil_f, w_ui): return dict(absolute=(vil_f * vccq, vih_f * vccq, 0.0), w_ui=w_ui, jitter_ui=0.10)

# ------------------------------------------------------------------ I/O corners
def ddr_io(direction, kind):
    out = []
    RON, ODT = DDR_SET['ron'], DDR_SET['odt_ca' if kind in ('CA', 'CK', 'CS') else 'odt']
    for c, (ron, odt, cin, cpad, tr, voh) in {'typ': (RON, ODT, None, None, 45, 0.33), 'weak_heavy': (RON * 1.1, ODT * 0.9, 'max', 'max', 70, 0.285),
                                              'strong_light': (RON * 0.9, ODT * 1.1, 'min', 'min', 25, 0.36)}.items():
        if kind in ('CA', 'CK', 'CS'):
            cin_r = {'CA': CI_CA, 'CK': CI_CA, 'CS': CI_CA}[kind]
        else: cin_r = CIO_DQ
        ctrl_c = (1.5, 2.0, 1.0)
        pick = lambda r: r[0] if c == 'typ' else (r[1] if c == 'weak_heavy' else r[2])
        if direction == 'write': cin_v, cpad_v = pick(cin_r), pick(ctrl_c)
        else: cin_v, cpad_v = pick(ctrl_c), pick(cin_r)
        out.append((c, dict(ron=ron, vamp=voh * (ron + odt) / odt, tr=tr, cpad_tx=cpad_v, lpkg=0.8, lpkg_rx=0.8, cin=cin_v, rterm=odt,
                            gamma_src=abs(ron - 45) / (ron + 45) + 0.05)))
    return out

def hdmi_io(rate, src_term_low=False):
    out = []
    for c, (swing, rs, tr, cp, cin, cesd, lesd, lc, cc) in {
        'typ': (0.5, 50, 45 if rate > 3400 else 75, 0.8, 0.5, 0.25, 1.0, 0.5, 0.3),
        'weak_heavy': (0.4, 75, 60 if rate > 3400 else 100, 1.2, 1.0, 0.32, 2.0, 1.0, 0.4),
        'strong_light': (0.6, 37.5, 42.5 if rate > 3400 else 75, 0.6, 0.5, 0.25, 1.0, 0.3, 0.2)}.items():
        if rate <= 3400 and not src_term_low: rsrc = 10000.0; I = swing / 50
        else:
            rs = float(os.environ.get('HDMI_RS', rs)) if rate <= 3400 else rs   # per-leg source termination override
            rsrc = rs; I = swing / (rs * 50 / (rs + 50))
        out.append((c, dict(current_mode=True, iamp=I, rsrc=rsrc, tr=tr, cpad_tx=cp, lpkg=1.0, lpkg_rx=0.2, cin=cin, rterm=50,
                            c_esd=cesd, l_esd=lesd, l_conn=lc, c_conn=cc, c_jack=0.3, l_jack=0.5, gamma_src=0.3)))
    return out

def diff_thev(vdpp, ron, rt, tr, cp, cin, lpkg=0.8, diff_term=None):
    vamp = (vdpp / 2) * (ron + rt) / rt
    d = dict(ron=ron, vamp=vamp / 2 * 2, tr=tr, cpad_tx=cp, lpkg=lpkg, cin=cin, gamma_src=abs(ron - 45) / (ron + 45) + 0.05)
    if diff_term: d['diff_term'] = diff_term
    else: d['rterm'] = rt
    return d

def cmos_io(ron_r, cin_r, tr_r, vccq=1.7):
    return [(c, dict(ron=ron_r[i], vamp=vccq, tr=tr_r[i], cpad_tx=1.5, lpkg=1.0, lpkg_rx=1.0, cin=cin_r[i], rterm=None, gamma_src=0.3))
            for i, c in enumerate(('typ', 'weak_heavy', 'strong_light'))]

# ------------------------------------------------------------------ job list
JOBS = []
def job(iface, label, legs, io, rate, mask, carrier=None, extra=None, taps=(1.0,)):
    for c, i in io: JOBS.append(dict(iface=iface, label=label, corner=c, legs=legs, io=i, rate=rate, mask=mask, carrier=carrier, extra=extra, taps=taps))

for ch in 'ab':
    for n in [f'DDR_DQ{i}_{ch}' for i in range(16)] + [f'DDR_DMI{i}_{ch}' for i in range(2)]:
        job('LPDDR4X DQ write', n, [(n, 'U1', 'U2')], ddr_io('write', 'DQ'), DDR_RATE, M_DQ)
        job('LPDDR4X DQ read', n, [(n, 'U2', 'U1')], ddr_io('read', 'DQ'), DDR_RATE, M_DQ)
    for i in range(2):
        p, q = f'DDR_DQS{i}_t_{ch}', f'DDR_DQS{i}_c_{ch}'
        job('LPDDR4X DQS write', p, [(p, 'U1', 'U2'), (q, 'U1', 'U2')], ddr_io('write', 'DQ'), DDR_RATE, M_DQ)
        job('LPDDR4X DQS read', p, [(p, 'U2', 'U1'), (q, 'U2', 'U1')], ddr_io('read', 'DQ'), DDR_RATE, M_DQ)
    for n in [f'DDR_CA{i}_{ch}' for i in range(6)]:
        job('LPDDR4X CA', n, [(n, 'U1', 'U2')], ddr_io('write', 'CA'), DDR_RATE / 2, M_CA)
    for n in [f'DDR_CS0_{ch}', f'DDR_CKE0_{ch}']:
        job('LPDDR4X CS/CKE', n, [(n, 'U1', 'U2')], ddr_io('write', 'CS'), DDR_RATE / 2, M_CA)
    p, q = f'DDR_CK_t_{ch}', f'DDR_CK_c_{ch}'
    job('LPDDR4X CK', p, [(p, 'U1', 'U2'), (q, 'U1', 'U2')], ddr_io('write', 'CK'), DDR_RATE, M_CA)

for base in ['HDMI_TX_D0', 'HDMI_TX_D1', 'HDMI_TX_D2', 'HDMI_TX_CLK']:
    legs = [(base + 'P', 'U1', 'J2'), (base + 'N', 'U1', 'J2')]
    carrier = dict(cu=CARR, src='Module1', dst='J22')
    if base == 'HDMI_TX_CLK':
        job('HDMI 1.4 3.4 Gb/s (TP1)', base, legs, hdmi_io(3400), 680, M_HDMI14, carrier)        # 340 MHz clock
        job('HDMI 2.0 5.94 Gb/s (TP2_EQ mask at TP1)', base, legs, hdmi_io(5940), 297, hdmi20_mask(5940), carrier)  # 148.5 MHz
    else:
        job('HDMI 1.4 3.4 Gb/s (TP1)', base, legs, hdmi_io(3400), 3400, M_HDMI14, carrier)
        job('HDMI 1.4 3.4 Gb/s (TP1), TX source termination on', base, legs, hdmi_io(3400, True), 3400, M_HDMI14, carrier)
        job('HDMI 2.0 5.94 Gb/s (TP2_EQ mask at TP1)', base, legs, hdmi_io(5940), 5940, hdmi20_mask(5940), carrier)

dphy = [(c, diff_thev(2 * v, r, 50, tr, cp, ci, diff_term=dt)) for c, v, r, tr, cp, ci, dt in
        (('typ', 0.200, 50, 150, 1.0, 1.0, 100), ('weak_heavy', 0.140, 62.5, 230, 1.5, 1.5, 125), ('strong_light', 0.270, 40, 100, 0.7, 0.7, 80))]
for base in ['MIPI_DSI_TX1_D0', 'MIPI_DSI_TX1_D1', 'MIPI_DSI_TX1_D2', 'MIPI_DSI_TX1_D3', 'MIPI_DSI_TX1_CLK']:
    job('MIPI DSI 1.5 Gb/s (module part)', base, [(base + 'P', 'U1', 'J2'), (base + 'N', 'U1', 'J2')], dphy, 1500, M_DPHY)
for base in ['MIPI_CSI_RX_D2', 'MIPI_CSI_RX_D3', 'MIPI_CSI_RX_CLK1']:
    job('MIPI CSI 1.5 Gb/s (module part)', base, [(base + 'P', 'J2', 'U1'), (base + 'N', 'J2', 'U1')], dphy, 1500, M_DPHY)

pcie = [(c, diff_thev(v, r, 50, tr, cp, 0.6)) for c, v, r, tr, cp in (('typ', 1.0, 50, 35, 1.0), ('weak_heavy', 0.8, 60, 50, 1.3), ('strong_light', 1.2, 40, 25, 0.7))]
DE = (0.834, -0.166)   # -3.5 dB de-emphasis
job('PCIe 2.0 TX 5 GT/s (module part)', 'PCIE20_TX', [(['PCIE20_TXP', 'PCIE20_TXP_C'], 'U1', 'J2'), (['PCIE20_TXN', 'PCIE20_TXN_C'], 'U1', 'J2')],
    pcie, 5000, M_PCIE, extra=dict(series_ref=['C145'], series_ref_n=['C146']), taps=DE)
job('PCIe 2.0 RX 5 GT/s (module part)', 'PCIE20_RX', [('PCIE20_RXP', 'J2', 'U1'), ('PCIE20_RXN', 'J2', 'U1')], pcie, 5000, M_PCIE, taps=DE)
job('PCIe REFCLK 100 MHz HCSL', 'PCIE20_REFCLK', [('PCIE20_REFCLKP', 'U1', 'J2'), ('PCIE20_REFCLKN', 'U1', 'J2')],
    [(c, dict(current_mode=True, iamp=i, rsrc=50, tr=tr, cpad_tx=1.0, lpkg=1.0, cin=1.0, rterm=None, gamma_src=0.1))
     for c, i, tr in (('typ', 0.0145, 300), ('weak_heavy', 0.0125, 500), ('strong_light', 0.017, 175))], 200, M_REFCLK)
job('USB 2.0 HS 480 Mb/s', 'USB_OTG0', [('USB_OTG0_DP', 'U1', 'J2'), ('USB_OTG0_DM', 'U1', 'J2')],
    [(c, dict(current_mode=True, iamp=0.01778 * f, rsrc=45, tr=tr, cpad_tx=1.5, lpkg=1.0, cin=1.0, rterm=45, gamma_src=0.1))
     for c, f, tr in (('typ', 1.0, 400), ('weak_heavy', 0.9, 600), ('strong_light', 1.1, 330))], 480, M_USB)

# eMMC HS400 (data DDR 400 Mb/s, CLK/DS 200 MHz, CMD 200 Mb/s) at 1.8 V
emmc_w = cmos_io((33, 50, 25), (4.0, 6.0, 2.0), (300, 600, 150))
emmc_r = cmos_io((50, 66, 33), (3.0, 4.0, 2.0), (300, 600, 150))
for n in [f'EMMC_D{i}' for i in range(8)]:
    job('eMMC HS400 write', n, [(n, 'U1', 'U6')], emmc_w, 400, cmos(1.7, 0.65, 0.35, 0.32))
    job('eMMC HS400 read', n, [(n, 'U6', 'U1')], emmc_r, 400, cmos(1.7, 0.65, 0.35, 0.32))
job('eMMC HS400 CLK', 'EMMC_CLK', [('EMMC_CLK', 'U1', 'U6')], emmc_w, 400, cmos(1.7, 0.65, 0.35, 0.40))
job('eMMC HS400 DS', 'EMMC_DS', [('EMMC_DS', 'U6', 'U1')], emmc_r, 400, cmos(1.7, 0.65, 0.35, 0.40))
job('eMMC CMD', 'EMMC_CMD', [('EMMC_CMD', 'U1', 'U6')], emmc_w, 200, cmos(1.7, 0.65, 0.35, 0.44))
job('eMMC CMD', 'EMMC_CMD rd', [('EMMC_CMD', 'U6', 'U1')], emmc_r, 200, cmos(1.7, 0.65, 0.35, 0.44))
# SD UHS-I SDR104 at 1.8 V, module part; card and carrier trace lumped at the connector
sd_w = cmos_io((33, 50, 25), (10.0, 12.0, 6.0), (300, 600, 150))
for n in ['CM4_SD_CLK', 'CM4_SD_CMD', 'CM4_SD_DAT0', 'CM4_SD_DAT1', 'CM4_SD_DAT2', 'CM4_SD_DAT3']:
    rate = 416 if n == 'CM4_SD_CLK' else 208
    job('SD SDR104 (module part + card load)', n, [(n, 'U1', 'J1')], sd_w, rate, cmos(1.7, 0.725, 0.25, 0.46))

# ------------------------------------------------------------------ run
def work(j):
    try:
        legs = j['legs']; extra = j['extra']
        carrier = j['carrier']
        res = engine.run_link(CU, PADS, legs, j['io'], j['rate'], j['mask'], XT, carrier, extra, j['taps'])
        return dict(iface=j['iface'], label=j['label'], corner=j['corner'], rate=j['rate'], **res)
    except Exception as e:
        return dict(iface=j['iface'], label=j['label'], corner=j['corner'], error=repr(e)[:400], trace=traceback.format_exc()[-800:])

XT = None
def init():
    global XT
    os.environ['FIELD_RO'] = '1'; XT = engine.Xtalk(CU)

if os.environ.get('ONLY'):
    JOBS[:] = [j for j in JOBS if os.environ['ONLY'] in j['iface']]; NAME = NAME + '-' + os.environ.get('TAG', 'only')
if __name__ == '__main__':
    t0 = time.time()
    # warm the field-solver cache single-process (workers only read it)
    init(); os.environ.pop('FIELD_RO')
    seen = set()
    for j in JOBS:
        key = (j['label'], json.dumps(j['legs']))
        if key in seen: continue
        seen.add(key)
        for k, (net, s, d) in enumerate(j['legs']):
            chain = net if isinstance(net, list) else [net]
            for q, nn in enumerate(chain):
                partner = j['legs'][1 - k][0] if len(j['legs']) == 2 else None
                if isinstance(partner, list): partner = partner[q]
                engine.Leg(CU, PADS, nn, 'w', partner).spice(2.5e9)
                XT.leg_noise(nn, set(), 0.1)
            if j['carrier']: engine.Leg(CARR, CARR['pads'], net, 'c', j['legs'][1 - k][0], True).spice(2.5e9)
    print(f'cache warm {time.time() - t0:.0f}s, {len(JOBS)} simulations', flush=True)
    with concurrent.futures.ProcessPoolExecutor(WORKERS, initializer=init) as ex:
        res = list(ex.map(work, JOBS, chunksize=2))
    out = dict(lock=LK, seconds=round(time.time() - t0), results=res)
    os.makedirs(os.path.join(D, 'results'), exist_ok=True)
    json.dump(out, open(os.path.join(D, 'results', NAME + '.json'), 'w'), indent=1, default=float)
    by = {}
    for r in res: by.setdefault(r['iface'], []).append(r)
    for k, rs in by.items():
        errs = [r for r in rs if 'error' in r]; ok = [r for r in rs if 'error' not in r]
        worst = min(ok, key=lambda r: r['mask_margin_mV']) if ok else None
        v = 'ERROR' if errs else ('PASS' if all(r['pass_'] for r in ok) else 'FAIL')
        print(f"{v:5s} {k:45s} n={len(rs):3d} worst {worst['label']} {worst['corner']} margin {worst['mask_margin_mV']:.0f} mV" if worst else f"{v} {k} {errs[0]['error']}")
    print(f'total {time.time() - t0:.0f}s')
