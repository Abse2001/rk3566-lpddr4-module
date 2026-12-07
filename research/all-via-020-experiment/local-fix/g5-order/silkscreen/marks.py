import json, math, sys
from shapely.geometry import Point, box, LineString, Polygon
from shapely import affinity
from shapely.ops import unary_union
cj=json.load(open(sys.argv[1])); brand=json.load(open('brand-elements.json'))
src={e['source_component_id']:e['name'] for e in cj if e['type']=='source_component'}
comp={c['pcb_component_id']:c for c in cj if c['type']=='pcb_component' and c['source_component_id'] in src}
name={k:src[c['source_component_id']] for k,c in comp.items()}
byname={v:k for k,v in name.items()}
# nets of ports
p2s={e['pcb_port_id']:e['source_port_id'] for e in cj if e['type']=='pcb_port'}
netname={e['source_net_id']:e['name'] for e in cj if e['type']=='source_net'}
s2n={}
for t in cj:
    if t['type']=='source_trace' and t.get('connected_source_net_ids'):
        for sp in t['connected_source_port_ids']: s2n[sp]=netname[t['connected_source_net_ids'][0]]
def padgeom(p):
    s=p['shape']
    if s=='circle': return Point(p['x'],p['y']).buffer(p['radius'])
    if s in('rect','rotated_rect','rotated_pill','pill'):
        w,h=p['width'],p['height']; g=box(p['x']-w/2,p['y']-h/2,p['x']+w/2,p['y']+h/2)
        r=p.get('ccw_rotation',0)
        return affinity.rotate(g,r,origin=(p['x'],p['y'])) if r else g
    return Polygon([(q['x'],q['y']) for q in p['points']])
pads={'top':[],'bottom':[]}
for e in cj:
    if e['type']=='pcb_smtpad': pads[e['layer']].append((e,padgeom(e)))
padU={L:unary_union([g for _,g in v]) for L,v in pads.items()}
def silkgeom(e):
    if e['type']=='pcb_silkscreen_path': return LineString([(q['x'],q['y']) for q in e['route']]).buffer(e['stroke_width']/2) if len(e['route'])>1 else Point(e['route'][0]['x'],e['route'][0]['y']).buffer(0.05)
    if e['type']=='pcb_silkscreen_circle': return Point(e['center']['x'],e['center']['y']).buffer(e['radius']+e['stroke_width']/2)
    if e['type']=='pcb_silkscreen_rect': c=e['center']; return box(c['x']-e['width']/2,c['y']-e['height']/2,c['x']+e['width']/2,c['y']+e['height']/2).exterior.buffer(e['stroke_width']/2)
    if e['type']=='pcb_silkscreen_text':
        a=e['anchor_position']; s=e['font_size']; w=len(e['text'])*s*0.62; g=box(a['x']-w/2,a['y']-s/2,a['x']+w/2,a['y']+s/2)
        return affinity.rotate(g,e.get('ccw_rotation',0),origin=(a['x'],a['y']))
silk={'top':[],'bottom':[]}
for e in cj+brand:
    if e['type'].startswith('pcb_silkscreen') and e.get('layer') in silk: silk[e['layer']].append(silkgeom(e))
holes=unary_union([Point(e['x'],e['y']).buffer(e.get('hole_diameter',2.7)/2) for e in cj if e['type']=='pcb_hole'])
BOARD=box(-20+0.5,-27.5+0.5,20-0.5,27.5-0.5)
out=[]; k=0; report=[]
def compPads(pid,L): return [(p,g) for p,g in pads[L] if p.get('pcb_component_id')==pid]
def pin1(pid,L):
    for p,g in compPads(pid,L):
        if any(str(h).strip().lower() in('1','pin1','a1') for h in p.get('port_hints',[])): return p,g
def place(nm, shape_fn, L, anchor, avoid_extra=None, label='', amb=0.1):
    """shape_fn(x,y)->geometry; search positions near anchor pad; keep >=0.15 from all pads, >=0.1 from silk, closest to pin pad."""
    global k
    pid=byname[nm]; p1,g1=anchor
    others=unary_union([g for p,g in pads[L] if p is not p1])   # every other pad on this side, any part
    cx,cy=g1.centroid.x,g1.centroid.y
    silkU=unary_union(silk[L])
    best=None
    for r in [i*0.05 for i in range(4,60)]:
        for a in range(0,360,10):
            x=cx+r*math.cos(math.radians(a)); y=cy+r*math.sin(math.radians(a))
            g=shape_fn(x,y)
            if not BOARD.contains(g) or g.distance(holes)<0.3: continue
            if g.distance(padU[L])<0.15: continue
            if g.distance(silkU)<0.1: continue
            d1=g.distance(g1)
            if g.distance(others)<d1+amb: continue   # must be unambiguous: clearly nearest pin 1
            best=(x,y,g,d1); break
        if best: break
    if not best: report.append((nm,label,'NO ROOM')); return None
    x,y,g,d1=best; silk[L].append(g); report.append((nm,label,'at %.2f,%.2f (%.2f mm from pin)'%(x,y,d1)))
    return x,y
def dot(nm,L,anchor,r=0.15):
    global k
    pos=place(nm,lambda x,y:Point(x,y).buffer(r),L,anchor,label='pin-1 dot')
    if not pos:
        report.pop(); r=0.15; pos=place(nm,lambda x,y:Point(x,y).buffer(r),L,anchor,label='pin-1 dot (small)',amb=0.05)
    if pos:
        k+=1; out.append({"type":"pcb_silkscreen_circle","pcb_silkscreen_circle_id":f"pcb_silkscreen_circle_mark_{k}","pcb_component_id":byname[nm],"layer":L,"center":{"x":round(pos[0],4),"y":round(pos[1],4)},"radius":r/2,"stroke_width":r})
def text(nm,L,anchor,t,size=0.6,amb=0.1):
    global k
    def tg(x,y): w=len(t)*size*0.62; return box(x-w/2,y-size/2,x+w/2,y+size/2)
    pos=place(nm,tg,L,anchor,label=f'"{t}" label',amb=amb)
    if pos:
        k+=1; out.append({"type":"pcb_silkscreen_text","pcb_silkscreen_text_id":f"pcb_silkscreen_text_mark_{k}","pcb_component_id":byname[nm],"layer":L,"anchor_position":{"x":round(pos[0],4),"y":round(pos[1],4)},"anchor_alignment":"center","font":"tscircuit2024","font_size":size,"text":t,"ccw_rotation":0})
def bar(nm,L,anchor):
    """cathode/signal bar: short line parallel to the pad's long side, just outside it"""
    global k
    p,g=anchor; mn=g.minimum_rotated_rectangle; b=g.bounds; w=b[2]-b[0]; h=b[3]-b[1]
    vert = h>=w   # bar runs along the pad's longer side
    ln=max(w,h)+0.1
    shp=lambda x,y: (LineString([(x,y-ln/2),(x,y+ln/2)]) if vert else LineString([(x-ln/2,y),(x+ln/2,y)])).buffer(0.075)
    pos=place(nm,shp,L,anchor,label='polarity bar')
    if pos:
        x,y=pos; k+=1
        r=[(x,y-ln/2),(x,y+ln/2)] if vert else [(x-ln/2,y),(x+ln/2,y)]
        out.append({"type":"pcb_silkscreen_path","pcb_silkscreen_path_id":f"pcb_silkscreen_path_mark_{k}","pcb_component_id":byname[nm],"layer":L,"route":[{"x":round(a,4),"y":round(b_,4)} for a,b_ in r],"stroke_width":0.15})

def arrow(nm,L,anchor):
    """filled triangle outside the pad row, pointing at pin 1 along x"""
    global k
    p,g=anchor; cx=comp[byname[nm]]['center']['x']; s=-1 if p['x']<cx else 1   # outer side
    edge=p['x']+s*p['width']/2; tip=edge+s*0.2; base=tip+s*0.4; y=p['y']
    tri=Polygon([(tip,y),(base,y+0.2),(base,y-0.2)])
    if tri.distance(padU[L])<0.15 or not BOARD.contains(tri): report.append((nm,'arrow','NO ROOM')); return
    silk[L].append(tri); report.append((nm,'pin-1 arrow tip %.2f,%.2f'%(tip,y)))
    k+=1; out.append({"type":"pcb_silkscreen_path","pcb_silkscreen_path_id":f"pcb_silkscreen_path_mark_{k}","pcb_component_id":byname[nm],"layer":L,"route":[{"x":round(a,4),"y":round(b,4)} for a,b in [(tip+s*0.05,y),(base-s*0.05,y+0.13),(base-s*0.05,y-0.13),(tip+s*0.05,y)]],"stroke_width":0.12})
    k+=1; out.append({"type":"pcb_silkscreen_path","pcb_silkscreen_path_id":f"pcb_silkscreen_path_mark_{k}","pcb_component_id":byname[nm],"layer":L,"route":[{"x":round(tip+s*0.15,4),"y":y},{"x":round(base-s*0.05,4),"y":y}],"stroke_width":0.2})
    tx=base+s*0.4; lab=box(tx-0.25,y-0.35,tx+0.25,y+0.35)
    if BOARD.contains(lab) and lab.distance(padU[L])>=0.15 and lab.distance(unary_union(silk[L]))>=0.1:
        silk[L].append(lab); k+=1; report.append((nm,'"1" label at %.2f'%tx))
        out.append({"type":"pcb_silkscreen_text","pcb_silkscreen_text_id":f"pcb_silkscreen_text_mark_{k}","pcb_component_id":byname[nm],"layer":L,"anchor_position":{"x":round(tx,4),"y":round(y,4)},"anchor_alignment":"center","font":"tscircuit2024","font_size":0.7,"text":"1","ccw_rotation":0})
    else: report.append((nm,'"1" label: no room beside arrow, arrow only'))
for nm in ['U4','U6','U7','U8','Q2']:
    pid=byname[nm]; L=comp[pid]['layer']; dot(nm,L,pin1(pid,L),0.2 if nm!='U6' else 0.25)
for nm in ['J1','J2']:
    pid=byname[nm]; L=comp[pid]['layer']; a=pin1(pid,L); arrow(nm,L,a)
for i in range(1,9):
    nm=f'D{i}'; pid=byname[nm]; L=comp[pid]['layer']; cp=compPads(pid,L)
    nets=[(s2n.get(p2s.get(p['pcb_port_id'])),p,g) for p,g in cp]
    sig=[x for x in nets if x[0] and 'GND' not in x[0].upper()]
    if len(sig)!=1: report.append((nm,'nets',[n for n,_,_ in nets])); continue
    report.append((nm,'signal (cathode) pin',sig[0][1]['port_hints'],sig[0][0])); dot(nm,L,(sig[0][1],sig[0][2]),0.2)
for r in report: print(*r)
json.dump(out,open('mark-elements.json','w')); print(len(out),'marks')
