import geometry as G
from geometry import *
from collections import Counter
import hashlib
O=R/'research/hdmi-eco';old=json.loads((O/'baseline-board-data.json').read_text());new=json.loads((O/'eco-routed.json').read_text());parts=json.loads((O/'added-components.json').read_text())
key=lambda x:json.dumps(x,sort_keys=True,separators=(',',':'))
oldtr=Counter(key(t['route']) for t in old['traces']);newtr=Counter(key(t['route']) for t in new['traces'])
removed=[t for t in old['traces'] if newtr[key(t['route'])]<oldtr[key(t['route'])]]
assert Counter(t['net'] for t in removed)==Counter({'HDMI_CEC':1,'SW1':1,'FB1':1,'VCC_3V3':2,'CM4_GPIO14':1}),[(t['net']) for t in removed]
protected=lambda n:n.startswith(('DDR_','MIPI_','HDMI_TX_D','HDMI_TX_CLK','PCIE','USB_','EMMC_','CM4_SD_'))
protected_old=[t for t in old['traces'] if protected(t['net'])]
assert all(newtr[key(t['route'])]>=oldtr[key(t['route'])] for t in protected_old)
oldvia=Counter(key({k:v for k,v in q.items() if k!='net'}) for q in old['vias']);newvia=Counter(key({k:v for k,v in q.items() if k!='net'}) for q in new['vias'])
missing_vias=[v for v in old['vias'] if newvia[key({k:q for k,q in v.items() if k!='net'})]<oldvia[key({k:q for k,q in v.items() if k!='net'})]]
assert len(missing_vias)==1 and missing_vias[0]['net']=='VCC_3V3' and math.dist(world(missing_vias[0]),(13.659,-32.754))<1e-6,missing_vias
G.D=new
G.P=json.loads((O/'si/baseline-pads.json').read_text())['pads']
for p in G.P:
 if p['ref']=='J2' and p['names'] and p['names'][0]=='51':p['net']='HDMI_CEC_PORT'
fixed=G.items();added=[]
for p in parts:
 for q in p['pads']:added.append(('top',q['net'],box(*q['bounds']),p['ref']+'.'+q['pin']))
for t in new['traces']:
 if key(t['route']) in oldtr:continue
 for a,b in zip(t['route'],t['route'][1:]):
  if a['layer']==b['layer']:added.append((a['layer'],t['net'],LineString([world(a),world(b)]).buffer(a['width']/2,quad_segs=8),'new trace'))
for v in new['vias']:
 if key({k:q for k,q in v.items() if k!='net'}) in oldvia:continue
 for l in ['top','inner1','inner2','inner3','inner4','bottom']:added.append((l,v['net'],Point(world(v)).buffer(v['d']/2,quad_segs=16),'new via'))
errors=[]
for layer in ['top','inner1','inner2','inner3','inner4','bottom']:
 objects=[i for i in fixed if i[0]==layer]+[i for i in added if i[0]==layer]
 tree=STRtree([i[2] for i in objects])
 for a in [i for i in added if i[0]==layer]:
  for j in tree.query(a[2].buffer(.1)):
   b=objects[int(j)]
   if a[1]==b[1]:continue
   gap=a[2].distance(b[2])
   if gap<.1-1e-6:errors.append((layer,a[1],a[3],b[1],b[3],round(gap,6)))
# Added pads must connect, through real layer copper and via barrels, to an original component pad.
connectivity=[]
power_connectivity=[]
for net in sorted(set(q['net'] for p in parts for q in p['pads'] if q['net'])|{'SW1','FB1','VCC_3V3'}):
 nodes=[]
 for layer in ['top','inner1','inner2','inner3','inner4','bottom']:
  gs=[i[2] for i in fixed+added if i[0]==layer and i[1]==net]
  if not gs:continue
  cu=unary_union(gs).buffer(1e-7)
  nodes.extend((layer,c) for c in getattr(cu,'geoms',[cu]))
 parent=list(range(len(nodes)))
 def root(i):
  while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
  return i
 for v in new['vias']:
  if v['net']!=net:continue
  point=Point(world(v));hit=[i for i,(l,g) in enumerate(nodes) if g.intersects(point)]
  for i in hit[1:]:parent[root(i)]=root(hit[0])
 anchorroots=set()
 for pad in G.P:
  if pad['net']!=net:continue
  gp=Point(pad['x'],pad['y']).buffer(pad['w']/2) if pad['shape']=='circle' else box(pad['x']-pad['w']/2,pad['y']-pad['h']/2,pad['x']+pad['w']/2,pad['y']+pad['h']/2)
  anchorroots.update(root(i) for i,(layer,g) in enumerate(nodes) if layer==pad['layer'] and g.intersects(gp))
 for p in parts:
  for q in p['pads']:
   if q['net']!=net:continue
   pad=box(*q['bounds']);hit=[i for i,(layer,g) in enumerate(nodes) if layer=='top' and g.intersects(pad)]
   ok=bool(hit) and any(root(i) in anchorroots for i in hit)
   connectivity.append({'pad':p['ref']+'.'+q['pin'],'net':net,'connected':ok})
 if net in {'SW1','FB1','VCC_3V3'}:
  roots_by_pad=[]
  for pad in G.P:
   if pad['net']!=net:continue
   gp=Point(pad['x'],pad['y']).buffer(pad['w']/2) if pad['shape']=='circle' else box(pad['x']-pad['w']/2,pad['y']-pad['h']/2,pad['x']+pad['w']/2,pad['y']+pad['h']/2)
   roots_by_pad.append({root(i) for i,(layer,g) in enumerate(nodes) if layer==pad['layer'] and g.intersects(gp)})
  common=set.intersection(*roots_by_pad)
  assert common,(net,'power pads disconnected')
  power_connectivity.append({'net':net,'original_pads':len(roots_by_pad),'connected':True})
assert all(c['connected'] for c in connectivity),[c for c in connectivity if not c['connected']]
# Verify that fill changes cannot remove reference copper under or immediately beside existing fast traces.
reference=[]
for layer in ['inner1','inner2','inner4']:
 before=unary_union([Polygon([world(q) for q in p['outline']]).buffer(0) for p in old['pours'] if p['layer']==layer])
 after=unary_union([Polygon([world(q) for q in p['outline']]).buffer(0) for p in new['pours'] if p['layer']==layer])
 delta=before.symmetric_difference(after)
 guard=unary_union([LineString([world(q) for q in t['route']]).buffer(.8) for t in protected_old])
 area=delta.intersection(guard).area
 reference.append({'layer':layer,'changed_area_within_0_8mm_of_protected_routes_mm2':area})
 assert area<1e-7,(layer,area)
report={'protected_trace_objects_unchanged':len(protected_old),'removed_existing_trace_nets':[t['net'] for t in removed],'original_via_geometries_unchanged':len(old['vias'])-len(missing_vias),'relocated_original_vias':len(missing_vias),'new_vias':len(new['vias'])-len(old['vias']),'new_component_count':len(parts),'incremental_clearance_errors':errors,'added_pad_connectivity':connectivity,'power_connectivity':power_connectivity,'reference_checks':reference,'protected_route_sha256':hashlib.sha256(key([t['route'] for t in protected_old]).encode()).hexdigest()}
(O/'verification.json').write_text(json.dumps(report,indent=2))
print('Protected trace objects unchanged:',len(protected_old),'original vias unchanged:',len(old['vias'])-len(missing_vias),'one authorized power via relocated')
print('Added pad connectivity:',len(connectivity),'passed; incremental clearance errors:',len(errors))
for e in errors[:20]:print(e)
assert not errors
print('Reference copper unchanged within 0.8 mm of all protected routes')
