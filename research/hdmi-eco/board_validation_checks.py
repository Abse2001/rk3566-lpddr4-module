"""Independent static, material-sensitivity and numerical scope checks."""
import json,math,sys,zipfile,hashlib,re
from pathlib import Path
import numpy as np
from carrier_extract import parse,one,children
R=Path(__file__).resolve().parents[2];O=R/'research/hdmi-eco/validation';IN=R/'research/hdmi-eco/si'
def run(archive):
    root=parse(zipfile.ZipFile(archive).read('CM4IOv5.kicad_pcb').decode())
    fp=next(fp for fp in children(root,'footprint') if any(q[1:3]==['reference','Module1'] for q in children(fp,'fp_text')))
    pos=one(fp,'at');ox,oy=float(pos[0]),float(pos[1]);a=math.radians(float(pos[2]) if len(pos)>2 else 0)
    xy=lambda at:(ox+float(at[0])*math.cos(a)+float(at[1])*math.sin(a),-oy+float(at[0])*math.sin(a)-float(at[1])*math.cos(a))
    carrier={p[1]:xy(one(p,'at')) for p in children(fp,'pad') if p[1].isdigit()}
    pads=json.loads((IN/'updated-pads.json').read_text())['pads'];module={}
    for p in pads:
        if p['ref'] in ['J1','J2'] and p['names'] and p['names'][0].isdigit():module[str(int(p['names'][0])+(100 if p['ref']=='J2' else 0))]=(p['x'],p['y'])
    common=sorted(set(module)&set(carrier),key=int);assert len(common)==200,len(common)
    x=np.array([module[k] for k in common]);y=np.array([carrier[k] for k in common]);xc=x-x.mean(0);yc=y-y.mean(0)
    u,s,vt=np.linalg.svd(xc.T@yc);rot=u@vt;shift=y.mean(0)-x.mean(0)@rot
    residual=x@rot+shift-y;error=np.linalg.norm(residual,axis=1)
    # Plug and receptacle solder tails are NOT at identical lateral coordinates.
    # Compare their mating axes and longitudinal pin grids, and report row offsets.
    groups={};center_errors=[];pitch_errors=[]
    for conn in [0,1]:
        inds=[i for i,k in enumerate(common) if (int(k)-1)//100==conn]
        center_errors.append(float(np.linalg.norm(np.mean(residual[inds],axis=0))))
        for parity in [0,1]:
            ix=[i for i in inds if int(common[i])%2==parity]
            bias=residual[ix].mean(0);local=np.linalg.norm(residual[ix]-bias,axis=1)
            pitch_errors.append(float(local.max()));groups[f'connector_{conn+1}_parity_{parity}']={'mean_solder_tail_offset_mm':bias.tolist(),'max_pitch_grid_residual_mm':float(local.max())}
    assert max(center_errors)<.01 and max(pitch_errors)<.01,(center_errors,pitch_errors)
    mechanical={'source':'Official CM4IOv5 Module1 footprint','matched_numbered_pads':200,'connector_axis_result':'PASS','max_connector_axis_error_mm':max(center_errors),'max_longitudinal_grid_residual_mm':max(pitch_errors),'solder_tail_center_difference_mm':float(error.max()),'row_offsets':groups,'transform':rot.tolist(),'translation':shift.tolist(),'limits':'Module plug and carrier receptacle solder-pad row spacings differ (2.71 vs 3.08 mm). Their pad centers must not be compared as identical land patterns. Mating height, housing tolerances, retention, board warpage and assembly clearance still require supplier/CAD or hardware confirmation.'}
    (O/'carrier-pad-fit.json').write_text(json.dumps(mechanical,indent=2)+'\n')
    nl=json.loads((R/'source/design/netlist.json').read_text());by={c['ref']:c for c in nl['components']}
    def reference(net,value,rail):
        rr=[c for c in nl['components'] if c['ref'].startswith('R') and set(c['pins'].values())=={net,rail} and c.get('value')==value]
        assert len(rr)==1,(net,value,rail)
        return {'net':net,'resistor':rr[0]['ref'],'value':value,'rail':rail,'role':rr[0]['role'],'result':'PASS topology/value'}
    refs=[reference('DDR_RZQ','120R','VCC_DDR'),reference('LPDDR4_ZQ0','240R','VCC0V6_DDR')]
    (O/'ddr-calibration-references.json').write_text(json.dumps({'checks':refs,'limits':'Checks declared netlist values/topology, not resistor measurement or calibrated PHY behavior.'},indent=2)+'\n')
    model=json.loads((IN/'ddr-board-precision.json').read_text());tm=json.loads((R/'source/route/ddr_timing.json').read_text());z={'top':0,'inner1':.111,'inner2':.227,'inner3':.975,'inner4':1.090,'bottom':1.181}
    parts={}
    for t in model['traces']:
        n=t['connection_name'];oo=ii=0
        for p,q in zip(t['route'],t['route'][1:]):
            if p['route_type']==q['route_type']=='wire' and p['layer']==q['layer']:
                le=math.hypot(q['x']-p['x'],q['y']-p['y']);w='0.09' if p.get('width',.11)<.1 else '0.11';outer=p['layer'] in ['top','bottom'];td=le*tm['ps_per_mm'][('outer' if outer else 'inner3')+'_'+w]
                if outer:oo+=td
                else:ii+=td
            if q['route_type']=='via':ii+=abs(z[q['from_layer']]-z[q['to_layer']])*tm['ps_per_mm']['inner3_0.11']*1.2
        old=parts.get(n,(0,0));parts[n]=(old[0]+oo,old[1]+ii)
    rows=[];fast=tm['ps_per_mm']['outer_0.11'];limit=500*.0254*fast
    for er in [4.2,4.36,4.5,4.6]:
        delay={n:a+b*math.sqrt(er/4.36) for n,(a,b) in parts.items()}
        for ch in ['a','b']:
            ck=(delay['CK_t_'+ch]+delay['CK_c_'+ch])/2
            ca=[f'CA{i}_{ch}' for i in range(6)]+[f'{n}_{ch}' for n in ['CS0','CKE0','ODT']]
            n=max(ca,key=lambda n:abs(delay[n]-ck));worst=abs(delay[n]-ck)
            rows.append({'assumed_inner_Er':er,'channel':ch,'worst_net':n,'CA_to_CK_ps':worst,'limit_ps':limit,'result':'PASS' if worst<=limit else 'FAIL sensitivity corner'})
    (O/'material-sensitivity.json').write_text(json.dumps({'classification':'Dk sensitivity, not guaranteed manufacturing tolerance. Outer model held fixed; inner/barrel delay scaled with sqrt(Er).','results':rows},indent=2)+'\n')
    print('Carrier mating axes:',mechanical['max_connector_axis_error_mm'],'mm maximum center error; longitudinal grid residual:',mechanical['max_longitudinal_grid_residual_mm'])
    print('Calibration references:',refs)
    print('Material sensitivity:',rows)
if __name__=='__main__':run(sys.argv[1])
