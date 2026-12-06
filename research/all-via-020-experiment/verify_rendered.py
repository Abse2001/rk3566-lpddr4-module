"""Compare rendered fabrication inputs to the candidate, then extract for DRC."""
from pathlib import Path
import json,collections,hashlib,sys,os
from shapely.geometry import Polygon
from shapely.ops import unary_union
from geometry_inputs import load_pads
from rendered_pads import read_rendered_pads, verify_pad_correspondence
E=Path(__file__).resolve().parent;C=E/(sys.argv[1] if len(sys.argv)>1 else 'si-fix-d');P=Path(os.environ.get('BOARD_PACKAGE','/workspace/rk3566-experimental-board'));data=json.load(open(P/'index.circuit.json'));cu=json.load(open(C/'copper.json'));planes=json.load(open(C/'planes.json'));parts=collections.defaultdict(list)
for x in data:parts[x['type']].append(x)
assert not parts['source_failed_to_create_component_error']
expected_pad_input=load_pads(E.parents[1],cu)
rendered_pad_input=dict(expected_pad_input,pads=read_rendered_pads(data))
pad_report=verify_pad_correspondence(expected_pad_input['pads'],rendered_pad_input['pads'])
names={x['source_net_id']:x['name'] for x in parts['source_net']};tracenet={x['source_trace_id']:names[x['connected_source_net_ids'][0]] for x in parts['source_trace'] if x.get('connected_source_net_ids')}
def wirekey(t):return t['net'],t['layer'],round(t['w'],9),tuple((round(p['x'],9),round(p['y'],9)) for p in t['pts'])
traces=[]
for t in parts['pcb_trace']:
 r=t['route'];assert all(q['route_type']=='wire' for q in r)
 traces.append(dict(net=tracenet[t['source_trace_id']],layer=r[0]['layer'],w=r[0]['width'],pts=[dict(x=q['x']+16.5,y=q['y']-24) for q in r]))
assert collections.Counter(map(wirekey,traces))==collections.Counter(map(wirekey,cu['traces'])),'rendered copper differs'
def viakey(v):return v['net'],*[round(v[k],9) for k in ['x','y','hole','d']]
vias=[]
for v in parts['pcb_via']:
 n=names[v['source_net_id']] if v.get('source_net_id') else tracenet.get(v.get('source_trace_id'),'GND')
 vias.append(dict(net=n,x=v['x']+16.5,y=v['y']-24,hole=v['hole_diameter'],d=v['outer_diameter']))
fp=expected_pad_input['footprintVias'];expected=cu['vias']+[dict(v,net='GND') for v in fp]
assert collections.Counter(map(viakey,vias))==collections.Counter(map(viakey,expected)),'rendered vias differ'
actualplanes=[]
for p in parts['pcb_copper_pour']:
 assert p['shape']=='brep'
 def ring(r):return [dict(x=q['x']+16.5,y=q['y']-24) for q in r['vertices']]
 b=p['brep_shape'];actualplanes.append(dict(net=names[p['source_net_id']],layer=p['layer'],outer=ring(b['outer_ring']),holes=[ring(r) for r in b['inner_rings']]))
def grouped(ps):
 out=collections.defaultdict(list)
 for p in ps:out[p['net'],p['layer']].append(Polygon([(q['x'],q['y']) for q in p['outer']], [[(q['x'],q['y']) for q in h] for h in p['holes']]).buffer(0))
 return {k:unary_union(v) for k,v in out.items()}
a,b=grouped(planes),grouped(actualplanes);assert a.keys()==b.keys();areas={str(k):a[k].symmetric_difference(b[k]).area for k in a};assert max(areas.values())<.003,areas
out=C/'rendered';out.mkdir(exist_ok=True);fpkeys=collections.Counter(viakey(dict(v,net='GND')) for v in fp);manual=[]
for v in vias:
 k=viakey(v)
 if fpkeys[k]:fpkeys[k]-=1
 else:manual.append(v)
(out/'copper.json').write_text(json.dumps(dict(traces=traces,vias=manual,_component_moves=cu.get('_component_moves',{}),_use_rendered_pad_baseline=cu.get('_use_rendered_pad_baseline',False)))+'\n');(out/'planes.json').write_text(json.dumps(actualplanes)+'\n');(out/'pads.json').write_text(json.dumps(rendered_pad_input)+'\n');report=dict(result='PASS',traces=len(traces),manual_vias=len(manual),footprint_vias=len(fp),planes=len(actualplanes),pad_correspondence=pad_report,plane_symmetric_difference_mm2=areas,circuit_json_sha256=hashlib.sha256((P/'index.circuit.json').read_bytes()).hexdigest());(C/'rendered-correspondence.json').write_text(json.dumps(report,indent=2)+'\n');print(report)
