import os as _os
HERE = _os.path.dirname(_os.path.abspath(__file__)); FS = _os.path.dirname(HERE)
RES = _os.path.join(HERE, 'results'); _os.makedirs(RES, exist_ok=True)
import sys, os, json, concurrent.futures
sys.path.insert(0, FS); os.chdir(FS); sys.argv=['run_all.py','g5v0147']
import run_all as RA
RA.init(); os.environ.pop('FIELD_RO', None)
RATES=(2666,2750,2800,2850,2900,2950,3000,3050,3120)
sweep=[]
for rate in RATES:
    for odt in (40.0,60.0):
        RA.DDR_SET['odt']=odt
        for d in ('write','read'):
            io=RA.ddr_io(d,'DQ')
            for ch in 'ab':
                for n in [f'DDR_DQ{i}_{ch}' for i in range(16)]+[f'DDR_DMI{i}_{ch}' for i in range(2)]:
                    for c,i in io:
                        sweep.append(dict(iface=f'sweep|{rate}|{int(odt)}|{d}',label=n,corner=c,io=i,rate=rate,mask=RA.M_DQ,
                            legs=[(n,'U1','U2') if d=='write' else (n,'U2','U1')],carrier=None,extra=None,taps=(1.0,)))
with concurrent.futures.ProcessPoolExecutor(4, initializer=RA.init) as ex:
    res=list(ex.map(RA.work, sweep, chunksize=4))
json.dump(res, open(_os.path.join(RES, 'ram-fine-sweep.json'),'w'), default=float)
for odt in ('60','40'):
    for rate in RATES:
        rr=[r for r in res if r['iface'].split('|')[1]==str(rate) and r['iface'].split('|')[2]==odt]
        w=min(rr,key=lambda r:r['mask_margin_mV']); typ=min(r['mask_margin_mV'] for r in rr if r['corner']=='typ')
        print(f"ODT {odt} {rate} worst {w['mask_margin_mV']:6.1f} ({w['label']} {w['corner']})  typ-worst {typ:6.1f}  under40 {sum(r['mask_margin_mV']<40 for r in rr)}",flush=True)
