"""Extract factual HDMI0 copper/ports from the official CM4IO KiCad design.

This is a circuit-model input, not an electromagnetic extraction.
"""
import re,json,math,zipfile,hashlib,sys
from pathlib import Path
R=Path(__file__).resolve().parents[2];OUT=R/'research/hdmi-eco/validation'
def children(node,key):return [q for q in node if isinstance(q,list) and q and q[0]==key]
def one(node,key,default=None):
    a=children(node,key);return a[0][1:] if a else default
def parse(text):
    stack=[];root=None
    for m in re.finditer(r'\(|\)|"(?:\\.|[^"\\])*"|[^\s()]+',text):
        s=m[0]
        if s=='(':
            a=[]
            if stack:stack[-1].append(a)
            else:root=a
            stack.append(a)
        elif s==')':stack.pop()
        else:stack[-1].append(json.loads(s,strict=False) if s.startswith('"') else s)
    assert not stack
    return root
def extract(archive):
    raw=zipfile.ZipFile(archive).read('CM4IOv5.kicad_pcb');root=parse(raw.decode())
    nets={int(q[1]):q[2] for q in children(root,'net')}
    wanted={k:v for k,v in nets.items() if re.search(r'/HDMI0_(?:D[012]|CK)_[PN]$',v)}
    canon=lambda n:re.sub(r'^.*/HDMI0_', 'HDMI_TX_',wanted[n]).replace('CK_','CLK').replace('_P','P').replace('_N','N')
    layer={'F.Cu':'top','B.Cu':'bottom','In1.Cu':'inner1','In2.Cu':'inner2'}
    xy=lambda p:{'x':float(p[0]),'y':-float(p[1])}
    traces=[];vias=[];pads=[]
    for a in children(root,'segment'):
        n=int(one(a,'net')[0])
        if n in wanted:traces.append({'net':canon(n),'layer':layer[one(a,'layer')[0]],'w':float(one(a,'width')[0]),'pts':[xy(one(a,'start')),xy(one(a,'end'))]})
    assert not children(root,'arc'), 'Arc support required before using this board'
    for a in children(root,'via'):
        n=int(one(a,'net')[0])
        if n in wanted:
            assert one(a,'layers')==['F.Cu','B.Cu']
            vias.append(dict(xy(one(a,'at')),net=canon(n),d=float(one(a,'size')[0]),hole=float(one(a,'drill')[0])))
    for fp in children(root,'footprint'):
        pos=one(fp,'at');ox,oy=float(pos[0]),float(pos[1]);angle=float(pos[2]) if len(pos)>2 else 0
        ref=next((q[2] for q in children(fp,'fp_text') if q[1]=='reference'),'?')
        value=next((q[2] for q in children(fp,'fp_text') if q[1]=='value'),'')
        for p in children(fp,'pad'):
            n=one(p,'net')
            if not n or int(n[0]) not in wanted:continue
            at=one(p,'at');x,y=float(at[0]),float(at[1]);a=math.radians(angle)
            # KiCad uses clockwise positive footprint rotations in its screen frame.
            x,y=ox+x*math.cos(a)+y*math.sin(a),oy-x*math.sin(a)+y*math.cos(a)
            wh=one(p,'size');w,h=map(float,wh);rot=float(at[2]) if len(at)>2 else 0
            if round(rot)%180==90:w,h=h,w
            ls=one(p,'layers');l='top' if 'F.Cu' in ls else 'bottom'
            pads.append({'ref':ref,'value':value,'footprint':fp[1],'names':[p[1]],'net':canon(int(n[0])),
                         'x':x,'y':-y,'w':w,'h':h,'shape':'rect','layer':l,'rotation':rot})
    out={'source_url':'https://datasheets.raspberrypi.com/cm4io/CM4IO-KiCAD.zip',
         'attribution':'Raspberry Pi Ltd, CM4IOv5 KiCad reference design; HDMI0 geometry only',
         'kicad_sha256':hashlib.sha256(raw).hexdigest(),'traces':traces,'vias':vias,'pads':pads,
         'z':{'top':0,'inner1':.125,'inner2':1.42,'bottom':1.545},'stackup':{'outer_h_mm':.09,'er':4.5,'tan_delta':.02},
         'limits':'Connector electrical models, mutual coupling and field-solver extraction are not included.'}
    OUT.mkdir(exist_ok=True);(OUT/'carrier-hdmi.json').write_text(json.dumps(out,indent=2)+'\n')
    print('Carrier HDMI0:',len(traces),'segments,',len(vias),'vias,',len(pads),'pads')
    print([(p['ref'],p['value'],p['names'][0],p['net']) for p in pads])
    return out
if __name__=='__main__':extract(sys.argv[1])
