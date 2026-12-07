"""Supplement the ORIGINAL generic pair model with an explicit ESD shunt branch.

This is screening, not extracted board/connector/package S-parameters or compliance.
The original script serializes branch length into the main line; here original
main copper feeds a separate stub near the connector. Stub position, pad C and
ground/package L are assumptions, not measured device data.
"""
import os,sys,json,math
from pathlib import Path
R=Path(__file__).resolve().parents[2];O=R/'research/hdmi-eco/si'
os.environ['COPPER']=str(O/'baseline-copper.json')
script=R/'source/route/pair_sim.py'
sys.path.insert(0,str(script.parent))
g={'__name__':'original_pair_model','__file__':str(script)}
exec(script.read_text().split('RATE = {')[0],g)
S=g['S']; original_channel=g['channel']; lane=g['lane'];S.UI=1e6/3400
parts=json.loads((O.parent/'added-components.json').read_text())[:8]
baseline=json.loads((O.parent/'baseline-board-data.json').read_text())
updated=json.loads((O.parent/'eco-routed.json').read_text())
old={json.dumps(t['route'],sort_keys=True) for t in baseline['traces']}
branches={}
for p in parts:
    n=p['pads'][0]['net'];ts=[t for t in updated['traces'] if t['net']==n and json.dumps(t['route'],sort_keys=True) not in old]
    branches[n]=sum(math.dist((a['x'],a['y']),(b['x'],b['y'])) for t in ts for a,b in zip(t['route'],t['route'][1:]))+.175
def skew(t,v):
    def cross(x):
        th=(max(x)+min(x))/2
        return [t[k-1]+(th-x[k-1])/(x[k]-x[k-1])*(t[k]-t[k-1]) for k in range(1,len(x)) if (x[k-1]-th)*(x[k]-th)<0]
    a,b=map(cross,v)
    return sum(min(abs(x-y) for y in b) for x in a[10:60])/len(a[10:60])
results=[]
for base in ['HDMI_TX_CLK','HDMI_TX_D0','HDMI_TX_D1','HDMI_TX_D2']:
    p,n=base+'P',base+'N';S.R={'traces':lane(p)+lane(n)}
    cases=[('baseline',0,0,0),('matched_max',.32,.32,2),('P_max_N_typ',.32,.25,2),('P_typ_N_max',.25,.32,2)]
    for case,cp,cn,lg in cases:
        def channel(prefix,name,src,rx):
            lines=original_channel(prefix,name,src,rx)
            cap=cp if name==p else cn
            if cap:
                td=branches[name]*5.87
                # Electrically short branch as a pi L-C section, using the same
                # lumped-line approximation the repository uses for via barrels.
                lines += [f'L{prefix}stub {rx} {prefix}e {55*td*.001:.6f}n',
                          f'C{prefix}stub1 {rx} 0 {td/55/2:.6f}p',
                          f'C{prefix}stub2 {prefix}e 0 {td/55/2:.6f}p',
                          f'C{prefix}esd {prefix}e {prefix}cg {cap}p',
                          f'R{prefix}esd {prefix}cg {prefix}lg 1',
                          f'L{prefix}esd {prefix}lg 0 {lg}n',
                          f'C{prefix}pad {rx} 0 .05p']
            return lines
        S.channel=channel;t,v,pat=S.run([p,n],invert=(n,))
        delay=sum(td for _,td,_ in S.pieces(p))
        h,w,_=S.eye(t,[a-b for a,b in zip(v[0],v[1])],pat,delay)
        a={'pair':base,'case':case,'rate_Mbps':3400,'crossing_skew_ps':skew(t,v),'eye_height_mV':h*1000,'eye_width_ps':w,'UI_ps':S.UI,'C_p_pF':cp,'C_n_pF':cn,'assumed_Lg_nH':lg,'stub_p_mm':branches[p],'stub_n_mm':branches[n]}
        results.append(a);print(a,flush=True)
(O/'hdmi-loaded-ngspice.json').write_text(json.dumps({'status':'generic screening only; no HDMI compliance claim','assumptions':'Original repository main-line model, ESD branches near connector, estimated 55 ohm stubs, 0.05 pF pad and 2 nH ground/package inductance. Typ-to-max capacitance corners are illustrative, not a guaranteed tolerance bound.','results':results},indent=2)+'\n')
