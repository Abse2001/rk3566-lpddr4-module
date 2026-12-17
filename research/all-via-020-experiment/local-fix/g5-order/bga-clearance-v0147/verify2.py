# independent all-layer check of only the copper that changed, before vs after, plus connectivity of moved items
import json,sys,collections
from shapely.geometry import Point,LineString,Polygon
from shapely.strtree import STRtree
from shapely import affinity
L6=['top','inner1','inner2','inner3','inner4','bottom']
def build(path):
    cj=json.load(open(path))
    sc={x['source_component_id']:x['name'] for x in cj if x['type']=='source_component'}
    cm={x['pcb_component_id']:sc.get(x['source_component_id']) for x in cj if x['type']=='pcb_component'}
    nn={x['source_net_id']:x['name'] for x in cj if x['type']=='source_net'}
    kn={x.get('subcircuit_connectivity_map_key'):x['name'] for x in cj if x['type']=='source_net'}
    stn={};spn={}
    for x in cj:
        if x['type']=='source_trace':
            n=[nn[i] for i in x.get('connected_source_net_ids',[]) if i in nn]; n=n[0] if n else kn.get(x.get('subcircuit_connectivity_map_key'))
            stn[x['source_trace_id']]=n
            for p in x.get('connected_source_port_ids',[]):
                if n: spn[p]=n
    pk={x['pcb_port_id']:spn.get(x['source_port_id']) for x in cj if x['type']=='pcb_port'}
    O=[]
    for e in cj:
        t=e['type']
        if t=='pcb_trace':
            n=stn.get(e.get('source_trace_id'))
            for k,(a,b) in enumerate(zip(e['route'],e['route'][1:])):
                g=LineString([(a['x'],a['y']),(b['x'],b['y'])]) if (a['x'],a['y'])!=(b['x'],b['y']) else Point(a['x'],a['y'])
                O.append(dict(g=g,r=a['width']/2,net=n,kind='trace',layers={a['layer']},id=(e['pcb_trace_id'],round(a['x'],5),round(a['y'],5),round(b['x'],5),round(b['y'],5))))
        elif t=='pcb_via':
            O.append(dict(g=Point(e['x'],e['y']),r=e['outer_diameter']/2,hole=e['hole_diameter']/2,net=(kn.get(e.get('subcircuit_connectivity_map_key')) if e.get('subcircuit_connectivity_map_key') else None) or stn.get(e.get('source_trace_id')),kind='via',layers=set(e.get('layers') or L6),id=(e['pcb_via_id'],round(e['x'],6),round(e['y'],6))))
        elif t=='pcb_hole':
            O.append(dict(g=Point(e['x'],e['y']),r=0,hole=(e.get('hole_diameter') or 0)/2,net=None,kind='npth',layers=set(),id=(e['pcb_hole_id'],)))
        elif t=='pcb_smtpad':
            if e['shape']=='circle': g=Point(e['x'],e['y']); r=e['radius']
            elif e['shape'] in('rect','rotated_rect'):
                w,h=e['width']/2,e['height']/2; g=Polygon([(e['x']-w,e['y']-h),(e['x']+w,e['y']-h),(e['x']+w,e['y']+h),(e['x']-w,e['y']+h)]); r=0
                if e['shape']=='rotated_rect': g=affinity.rotate(g,e.get('ccw_rotation',0),origin=(e['x'],e['y']))
            else:
                w,h=e['width'],e['height']; r=min(w,h)/2
                g=LineString([(e['x']-w/2+r,e['y']),(e['x']+w/2-r,e['y'])]) if w>=h else LineString([(e['x'],e['y']-h/2+r),(e['x'],e['y']+h/2-r)])
                if e['shape']=='rotated_pill': g=affinity.rotate(g,e.get('ccw_rotation',0),origin=(e['x'],e['y']))
            O.append(dict(g=g,r=r,net=pk.get(e.get('pcb_port_id')),kind='pad',comp=cm.get(e.get('pcb_component_id')),layers={e['layer']},id=(e['pcb_smtpad_id'],)))
        elif t=='pcb_copper_pour':
            b=e['brep_shape']; b=json.loads(b) if isinstance(b,str) else b; ring=lambda q:[(v['x'],v['y']) for v in q['vertices']]
            O.append(dict(g=Polygon(ring(b['outer_ring']),[ring(q) for q in b.get('inner_rings',[])]).buffer(0),r=0,net=nn.get(e.get('source_net_id')),kind='pour',layers={e['layer']},id=(e['pcb_copper_pour_id'],)))
    return cj,O
def mins(O,idx):
    tree=STRtree([o['g'] for o in O]); res={}
    for i in idx:
        o=O[i]; m=dict(cu=9,hole=9,hh=9)
        for j in tree.query(o['g'].buffer(1.0)):
            if j==i: continue
            q=O[j]; d=o['g'].distance(q['g'])
            if 'hole' in o and 'hole' in q: m['hh']=min(m['hh'],d-o['hole']-q['hole'])
            if o['net'] and q['net']==o['net']: continue
            if o['layers']&q['layers']: m['cu']=min(m['cu'],d-o['r']-q['r'])
            if 'hole' in q and o['kind']!='npth': m['hole']=min(m['hole'],d-o['r']-q['hole'])
            if 'hole' in o and q['kind'] not in ('npth',): m['hole']=min(m['hole'],d-q['r']-o['hole'])
        res[o['id']]=m
    return res
cA,A=build(sys.argv[1]); cB,B=build(sys.argv[2])
ida={o['id'] for o in A}; idb={o['id'] for o in B}
newB=[i for i,o in enumerate(B) if o['id'] not in ida]; goneA=[i for i,o in enumerate(A) if o['id'] not in idb]
print('changed items: before',len(goneA),'after',len(newB))
ma=mins(A,goneA); mb=mins(B,newB)
def agg(m,key): return min((v[key] for v in m.values()),default=9)
for key,rule in (('cu',0.1),('hole',0.2),('hh',0.2)):
    print(f'  {key:4s}: changed copper min before {agg(ma,key):.4f}  after {agg(mb,key):.4f}  | after, under rule {rule}: {sum(v[key]<rule-1e-4 for v in mb.values())}')
# per-layer list of after-violations
bad=[(k,v) for k,v in mb.items() if v['cu']<0.1-1e-4 or v['hole']<0.2-1e-4 or v['hh']<0.2-1e-4]
for k,v in bad[:15]: print('   ',k[0],{a:round(b,4) for a,b in v.items()})
# connectivity: every trace end must still touch same-net copper as before (pad, via, or other trace)
def touches(cj,O):
    tree=STRtree([o['g'] for o in O]); out={}
    for e in cj:
        if e['type']!='pcb_trace': continue
        for end in (e['route'][0],e['route'][-1]):
            p=Point(end['x'],end['y']); L=end['layer']; hit=0
            for j in tree.query(p.buffer(0.01)):
                q=O[j]
                if q['kind'] in('pad','via') and L in q['layers'] and q['g'].distance(p)<=q['r']+1e-6: hit+=1
                if q['kind']=='trace' and L in q['layers'] and q['id'][0]!=e['pcb_trace_id'] and q['g'].distance(p)<1e-4: hit+=1
            out[(e['pcb_trace_id'],end is e['route'][0])]=hit>0
    return out
ta,tb=touches(cA,A),touches(cB,B)
print('trace ends attached before',sum(ta.values()),'after',sum(tb.values()),' newly loose:',[k for k in ta if ta[k] and not tb.get(k)][:10])
