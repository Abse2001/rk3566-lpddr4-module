import json, sys, collections, warnings, time
warnings.filterwarnings('ignore')
from gerbonara import GerberFile, ExcellonFile
from gerbonara.utils import MM
import gerbonara.graphic_primitives as gp
from shapely.geometry import Point, LineString, Polygon, box, MultiPolygon
from shapely.ops import unary_union
from shapely.strtree import STRtree
from shapely import affinity
import math
G=sys.argv[2].rstrip('/')+'/'
cj=json.load(open(sys.argv[1]))
net={e['source_net_id']:e['name'] for e in cj if e['type']=='source_net'}
st2n={};sp2n={}
for t in cj:
    if t['type']=='source_trace' and t.get('connected_source_net_ids'):
        st2n[t['source_trace_id']]=net[t['connected_source_net_ids'][0]]
        for p in t['connected_source_port_ids']: sp2n[p]=net[t['connected_source_net_ids'][0]]
for t in cj:
    if t['type']=='source_trace' and t['source_trace_id'] not in st2n:
        ns={sp2n.get(p) for p in t.get('connected_source_port_ids',[])}-{None}
        if len(ns)==1: st2n[t['source_trace_id']]=ns.pop()
pp2n={e['pcb_port_id']:sp2n.get(e['source_port_id']) for e in cj if e['type']=='pcb_port'}
def netof(e): return st2n.get(e.get('source_trace_id')) or net.get(e.get('source_net_id')) or 'UNK'
def shp(p):
    if isinstance(p,gp.Circle): return Point(p.x,p.y).buffer(p.r,32)
    if isinstance(p,gp.Line): return LineString([(p.x1,p.y1),(p.x2,p.y2)]).buffer(p.width/2,32)
    if isinstance(p,gp.Rectangle):
        g=box(p.x-p.w/2,p.y-p.h/2,p.x+p.w/2,p.y+p.h/2)
        return affinity.rotate(g,p.rotation,origin=(p.x,p.y),use_radians=True) if p.rotation else g
    if isinstance(p,gp.Arc):
        a0=math.atan2(p.y1-p.cy,p.x1-p.cx); a1=math.atan2(p.y2-p.cy,p.x2-p.cx); r=math.hypot(p.x1-p.cx,p.y1-p.cy)
        if p.clockwise:
            while a1>a0: a1-=2*math.pi
        else:
            while a1<a0: a1+=2*math.pi
        if abs(a1-a0)<1e-9: a1=a0+(-2*math.pi if p.clockwise else 2*math.pi)
        n=max(8,int(abs(a1-a0)*r/0.01))
        pts=[(p.cx+r*math.cos(a0+(a1-a0)*k/n),p.cy+r*math.sin(a0+(a1-a0)*k/n)) for k in range(n+1)]
        return LineString(pts).buffer(p.width/2,32)
    if isinstance(p,gp.ArcPoly):
        pts=list(p.outline)
        if any(c is not None for c in p.arc_centers): raise ValueError('arc in poly')
        return Polygon(pts).buffer(0)
    raise TypeError(type(p))
def layer(fn):
    f=GerberFile.open(G+fn); acc=None; batch=[]
    for o in f.objects:
        for p in o.to_primitives(MM):
            g=shp(p)
            if p.polarity_dark: batch.append(g)
            else:
                acc=unary_union(([acc] if acc is not None else [])+batch); batch=[]; acc=acc.difference(g)
    acc=unary_union(([acc] if acc is not None else [])+batch)
    return acc
L={'top':'F_Cu.gbr','inner1':'In1_Cu.gbr','inner2':'In2_Cu.gbr','inner3':'In3_Cu.gbr','inner4':'In4_Cu.gbr','bottom':'B_Cu.gbr'}
S={l:[] for l in L}
for e in cj:
    t=e['type']
    if t=='pcb_trace':
        n=netof(e); r=e['route']
        for p,q in zip(r,r[1:]):
            if p.get('route_type')=='wire' and q.get('route_type')=='wire' and p['layer']==q['layer']: S[p['layer']].append(((p['x']+q['x'])/2,(p['y']+q['y'])/2,n,'trace'))
    elif t=='pcb_via':
        for l in e.get('layers',list(L)): S[l].append((e['x'],e['y'],netof(e),'via'))
    elif t=='pcb_smtpad': S[e['layer']].append((e['x'],e['y'],pp2n.get(e.get('pcb_port_id')) or 'NC#'+e['pcb_smtpad_id'],'pad'))
    elif t=='pcb_copper_pour':
        bb=e['brep_shape']; g=Polygon([(v['x'],v['y']) for v in bb['outer_ring']['vertices']],[[(v['x'],v['y']) for v in r['vertices']] for r in bb.get('inner_rings',[])]).buffer(0)
        for part in getattr(g,'geoms',[g]):
            if part.area>1e-4: rp=part.representative_point(); S[e['layer']].append((rp.x,rp.y,net[e['source_net_id']],'plane'))
total_short=0; report={}
for l,fn in L.items():
    t0=time.time(); g=layer(fn)
    comps=[c for c in getattr(g,'geoms',[g]) if c.area>1e-6]
    tree=STRtree(comps); nets=collections.defaultdict(set); miss=0
    for x,y,n,k in S[l]:
        hit=[i for i in tree.query(Point(x,y)) if comps[i].covers(Point(x,y))]
        if not hit: miss+=1
        for i in hit: nets[i].add(n)
    shorts=[(sorted(v),round(comps[i].representative_point().x,2),round(comps[i].representative_point().y,2)) for i,v in nets.items() if len({n for n in v if not n.startswith('NC#')}|{n for n in v if n.startswith('NC#')})>1]
    floating=sum(1 for i in range(len(comps)) if i not in nets)
    total_short+=len(shorts)
    print(f'{l:7s} {fn:11s}: {len(comps):5d} copper islands, design points not on gerber copper: {miss}, islands with no design net: {floating}, SHORTS: {len(shorts)}  ({time.time()-t0:.0f}s)',flush=True)
    for s in shorts[:10]: print('    short:',s)
d=ExcellonFile.open(G+'drill-L1-L6.drl'); holes=[(o.x,o.y,o.aperture.diameter) for o in d.objects]
dv=[(e['x'],e['y']) for e in cj if e['type']=='pcb_via']
vt=STRtree([Point(x,y) for x,y in dv]); unmatched=sum(1 for x,y,dd in holes if not len(vt.query(Point(x,y).buffer(0.01))))
print('plated drills',len(holes),'design vias',len(dv),'drills not matching a design via',unmatched,'sizes',collections.Counter(round(h[2],3) for h in holes))
print('TOTAL SHORTS',total_short)
