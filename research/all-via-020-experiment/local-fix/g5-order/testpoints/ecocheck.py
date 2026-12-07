import json,collections,sys
from shapely.geometry import Point,LineString,Polygon,box
from shapely.ops import unary_union
from shapely import affinity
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
        elif ns: print('multi-net trace',t['source_trace_id'],ns)
pp2n={e['pcb_port_id']:sp2n.get(e['source_port_id']) for e in cj if e['type']=='pcb_port'}
LAY=['top','inner1','inner2','inner3','inner4','bottom']
old={L:collections.defaultdict(list) for L in LAY}; new={L:[] for L in LAY}
isnew=lambda e:any('_eco' in str(v) for k,v in e.items() if k.endswith('_id'))
holes=[]
for e in cj:
    t=e['type']; items=[]
    if t=='pcb_trace':
        n=st2n.get(e.get('source_trace_id')) or net.get(e.get('source_net_id')); r=e['route']
        for a,b in zip(r,r[1:]):
            if a.get('route_type')=='wire' and b.get('route_type')=='wire' and a['layer']==b['layer']:
                items.append((a['layer'],n,LineString([(a['x'],a['y']),(b['x'],b['y'])]).buffer(a['width']/2,16)))
    elif t=='pcb_via':
        n=st2n.get(e.get('source_trace_id')) or net.get(e.get('source_net_id'))
        for L in e.get('layers',LAY): items.append((L,n,Point(e['x'],e['y']).buffer(e['outer_diameter']/2,32)))
        holes.append((e['x'],e['y'],e['hole_diameter'],n,isnew(e)))
    elif t=='pcb_plated_hole':
        holes.append((e['x'],e['y'],e.get('hole_diameter',e.get('hole_width',0.3)),'PTH',False))
    elif t=='pcb_hole':
        holes.append((e['x'],e['y'],e.get('hole_diameter',0.3),'NPTH',False))
    elif t=='pcb_smtpad':
        n=pp2n.get(e.get('pcb_port_id')); s=e['shape']
        if s=='circle': g=Point(e['x'],e['y']).buffer(e['radius'],32)
        else:
            g=box(e['x']-e['width']/2,e['y']-e['height']/2,e['x']+e['width']/2,e['y']+e['height']/2)
            if e.get('ccw_rotation'): g=affinity.rotate(g,e['ccw_rotation'],origin=(e['x'],e['y']))
        items.append((e['layer'],n,g))
    elif t=='pcb_copper_pour':
        b=e['brep_shape']; g=Polygon([(v['x'],v['y']) for v in b['outer_ring']['vertices']],[[(v['x'],v['y']) for v in r['vertices']] for r in b.get('inner_rings',[])]).buffer(0)
        items.append((e['layer'],net[e['source_net_id']],g))
    for L,n,g in items:
        (new[L].append((n,g,e.get('pcb_via_id') or e.get('pcb_smtpad_id') or e.get('pcb_trace_id'))) if isnew(e) else old[L][n].append(g))
U={L:{n:unary_union(v) for n,v in d.items()} for L,d in old.items()}
bad=0; minc=9
for L in LAY:
    for n,g,i in new[L]:
        assert n, i
        for m,u in U[L].items():
            if m==n: continue
            d=g.distance(u); minc=min(minc,d)
            if d<0.1-1e-6: print('CLEARANCE',L,i,n,'vs',m,round(d,4)); bad+=1
        for n2,g2,i2 in new[L]:
            if n2!=n and g.distance(g2)<0.1-1e-6: print('NEW-NEW',L,i,i2,round(g.distance(g2),4)); bad+=1
        if L in('top','bottom') or n=='GND' or True:
            pass
# connectivity: every new net-group on top must touch existing same-net copper (any layer via vias)
for L in LAY:
    for n,g,i in new[L]:
        if n in U[L] and g.intersects(U[L][n]): print('  touches',L,n,i)
# hole to copper (other nets), new holes vs everything, old holes vs new copper
minh=9
for x,y,hd,n,nw in holes:
    h=Point(x,y).buffer(hd/2,32)
    for L in LAY:
        if nw:
            for m,u in U[L].items():
                if m!=n:
                    d=h.distance(u); minh=min(minh,d)
                    if d<0.2-1e-6: print('HOLE',L,(x,y),n,'vs',m,round(d,4)); bad+=1
        for n2,g2,i2 in new[L]:
            if n2!=n:
                d=h.distance(g2); minh=min(minh,d)
                if d<0.2-1e-6: print('HOLE2',L,(x,y),n,'vs new',n2,i2,round(d,4)); bad+=1
# board edge
for L in LAY:
    for n,g,i in new[L]:
        b=g.bounds
        if b[0]<-19.7 or b[2]>19.7 or b[1]<-27.2 or b[3]>27.2: print('EDGE',L,i,b); bad+=1
print('violations',bad,'min copper clr',round(minc,4),'min hole clr',round(minh,4))
