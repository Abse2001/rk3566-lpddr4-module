"""Create and check an isolated candidate fixture, without editing the saved board."""
from pathlib import Path
import json,copy,os,contextlib,io,runpy
from shapely.geometry import Point,Polygon,LineString,mapping
from shapely.ops import unary_union
R=Path(__file__).resolve().parents[2];O=Path(__file__).resolve().parent;P=R/'research/hdmi-eco/si'
a=json.loads((O/'assessment.json').read_text());base=json.loads((P/'updated-copper.json').read_text());cu=copy.deepcopy(base);planes=json.loads((P/'updated-planes.json').read_text());before=copy.deepcopy(planes)
for c in a['candidates']:
 v=cu['vias'][c['via_index']];q=c['candidate'];v['x']=q['x'];v['y']=q['y']
 for t in q['trace_endpoint_updates']:cu['traces'][t['trace_index']]['pts']=t['pts']
 for pi in q['plane_antipads']:
  p=planes[pi];p['holes'].append([{'x':x,'y':y} for x,y in Point(q['x'],q['y']).buffer(v['hole']/2+.205,32).exterior.coords])
# Normalize any overlapping old/new antipad holes to valid polygon rings.
normalized=[]
for p in planes:
 original=Polygon([(q['x'],q['y']) for q in p['outer']]);cuts=unary_union([Polygon([(q['x'],q['y']) for q in h]) for h in p['holes']]);g=original.difference(cuts).buffer(0)
 for piece in getattr(g,'geoms',[g]):
  normalized.append({**p,'outer':[dict(x=x,y=y) for x,y in piece.exterior.coords],'holes':[[dict(x=x,y=y) for x,y in ring.coords] for ring in piece.interiors]})
planes=normalized
(O/'candidate-copper.json').write_text(json.dumps(cu)+'\n');(O/'candidate-planes.json').write_text(json.dumps(planes)+'\n')
fast=lambda n:bool(n) and n.startswith(('DDR_','MIPI_','HDMI_TX_D','HDMI_TX_CLK','PCIE','USB_','EMMC_','CM4_SD_'))
assert [t for t in base['traces'] if fast(t['net'])]==[t for t in cu['traces'] if fast(t['net'])]
assert [v for v in base['vias'] if fast(v['net'])]==[v for v in cu['vias'] if fast(v['net'])]
guard=unary_union([LineString([(p['x'],p['y']) for p in t['pts']]).buffer(t['w']/2+.8) for t in base['traces'] if fast(t['net'])]+[Point(v['x'],v['y']).buffer(v['d']/2+.8) for v in base['vias'] if fast(v['net'])])
ref=[]
for l in ['top','inner1','inner2','inner3','inner4','bottom']:
 def union(data):return unary_union([Polygon([(v['x'],v['y']) for v in p['outer']], [[(v['x'],v['y']) for v in h] for h in p['holes']]).buffer(0) for p in data if p['layer']==l])
 area=union(before).symmetric_difference(union(planes)).intersection(guard).area
 assert area<1e-8,(l,area)
 ref.append(dict(layer=l,reference_copper_changed_inside_guard_mm2=area))
os.environ['COPPER']=str(O/'candidate-copper.json');os.environ['PLANES']=str(O/'candidate-planes.json')
g={'__file__':str(R/'source/check.py'),'__name__':'__main__'}
with contextlib.redirect_stdout(io.StringIO()) as log:
 try:exec(compile((R/'source/check.py').read_text(),g['__file__'],'exec'),g)
 except SystemExit:pass
(O/'candidate-native-check.txt').write_text(log.getvalue())
# Execute the repository's unchanged DC solver on both fixtures.
power=runpy.run_path(str(R/'source/si/power_dc.py'))['run'];pads=json.loads((R/'source/design/pads.json').read_text())['pads']
oldpower=power(base,before,pads);newpower=power(cu,planes,pads)
checks={'copper_clearance_violations':len(g['viol']),'edge_violations':len(g['edge_v']),'open_nets':len(g['open_nets']),'hole_spacing_violations':g['hole_v'],'pad_spacing_violations':g['pad_v'],'reference_check_violations':len(g['ref_v']),'candidate_power_failures':[r for r in newpower if r.get('level')=='FAIL']}
# Every candidate via must now meet all 0.20 mm applicable hole rules.
from shapely.strtree import STRtree
candidateviol=[]
for layer,its in g['by_layer'].items():
 tree=STRtree([i[2] for i in its])
 for c in a['candidates']:
  v=cu['vias'][c['via_index']];hole=Point(v['x'],v['y']).buffer(v['hole']/2,24)
  for j in tree.query(hole.buffer(.2)):
   it=its[j]
   if it[1]==v['net'] or not(layer.startswith('inner') or it[3]=='trace'):continue
   gap=hole.distance(it[2])
   if gap<.2-1e-4:candidateviol.append(dict(via_index=c['via_index'],layer=layer,net=it[1],kind=it[3],gap_mm=gap))
checks['candidate_via_clearance_violations']=candidateviol
out={'checks':checks,'reference_guard':ref,'baseline_power':oldpower,'candidate_power':newpower,'protected_trace_objects_unchanged':sum(fast(t['net']) for t in base['traces']),'protected_via_objects_unchanged':sum(fast(v['net']) for v in base['vias']),'hardware_applied':False,'note':'Native HDMI chain-skew flags remain unchanged. Geometric guard and DC results do not establish unchanged coupled SI or AC PDN.'}
(O/'candidate-verification.json').write_text(json.dumps(out,indent=2)+'\n');print(json.dumps(checks,indent=2));print('reference guard area changes',ref)
