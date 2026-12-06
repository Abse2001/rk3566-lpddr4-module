"""Evaluate an experimental copper fixture with explicit 0.20 mm factory rules."""
from pathlib import Path
import json,sys,os,io,contextlib,argparse,hashlib
from collections import Counter
from shapely.geometry import Point,Polygon,LineString,box
from shapely.ops import unary_union
from shapely.strtree import STRtree
from geometry_inputs import load_pads
R=Path(__file__).resolve().parents[2];E=Path(__file__).resolve().parent
ap=argparse.ArgumentParser();ap.add_argument('input');ap.add_argument('label');a=ap.parse_args();O=E/a.label;O.mkdir(exist_ok=True)
cu=json.loads(Path(a.input).read_text());(O/'copper.json').write_text(json.dumps(cu)+'\n');p=json.load(open(os.environ['PADS_INPUT'])) if os.environ.get('PADS_INPUT') else load_pads(R,cu);(O/'pads.json').write_text(json.dumps(p)+'\n');pls=(json.load(open(os.environ['BASE_PLANES'])) if os.environ.get('BASE_PLANES') else json.loads((E/'planes-start.json').read_text())+cu.get('_extra_pours',[]));cuts={l:[] for l in ['top','inner1','inner2','inner3','inner4','bottom']}
for t in cu['traces']:
 cuts[t['layer']].append((t['net'],LineString([(p['x'],p['y']) for p in t['pts']]).buffer(t['w']/2+.101,12)))
for v in cu['vias']+[dict(v,net='GND') for v in p['footprintVias']]:
 for l in cuts:cuts[l].append((v['net'],Point(v['x'],v['y']).buffer(max(v['hole']/2+.202,v['d']/2+.101),32)))
for v in p['pads']:
 g=Point(v['x'],v['y']).buffer(v['w']/2,24) if v['shape']=='circle' else box(v['x']-v['w']/2,v['y']-v['h']/2,v['x']+v['w']/2,v['y']+v['h']/2)
 cuts[v['layer']].append((v['net'],g.buffer(.101,12)))
for q in cu.get('_extra_pours',[]):
 cuts[q['layer']].append((q['net'],Polygon([(v['x'],v['y']) for v in q['outer']]).buffer(.101,12)))
planes=[]
for pl in pls:
 g=Polygon([(v['x'],v['y']) for v in pl['outer']], [[(v['x'],v['y']) for v in h] for h in pl['holes']]).buffer(0)
 obs=[h for n,h in cuts[pl['layer']] if n!=pl['net'] and h.intersects(g)]
 if obs:g=g.difference(unary_union(obs)).buffer(0)
 for poly in getattr(g,'geoms',[g]):
  if poly.geom_type!='Polygon' or poly.area<1e-8:continue
  planes.append({**pl,'outer':[dict(x=x,y=y) for x,y in poly.exterior.coords],'holes':[[dict(x=x,y=y) for x,y in ring.coords] for ring in poly.interiors]})
if os.environ.get('INPUT_PLANES'):planes=json.load(open(os.environ['INPUT_PLANES']))
(O/'planes.json').write_text(json.dumps(planes)+'\n')
os.environ['COPPER']=str(O/'copper.json');os.environ['PLANES']=str(O/'planes.json');os.environ['PADS']=str(O/'pads.json');g={'__file__':str(R/'source/check.py'),'__name__':'__main__'}
with contextlib.redirect_stdout(io.StringIO()) as log:
 try:exec(compile((R/'source/check.py').read_text(),g['__file__'],'exec'),g)
 except SystemExit:pass
(O/'native-check.log').write_text(log.getvalue());rows=[]
for l,its in g['by_layer'].items():
 tree=STRtree([x[2] for x in its])
 for vi,v in enumerate(g['allvias']):
  hole=Point(v['x'],v['y']).buffer(v['hole']/2,24)
  for j in tree.query(hole.buffer(.2)):
   it=its[j]
   if it[1]==v['net'] or not(l.startswith('inner') or it[3]=='trace' or os.environ.get('STRICT_OUTER_PADS')):continue
   d=hole.distance(it[2])
   if d<.2-1e-4:rows.append(dict(via_index=vi,x=v['x'],y=v['y'],via_net=v['net'],layer=l,other_kind=it[3],other_net=it[1],gap_mm=d))
base=json.loads((E/'copper-start.json').read_text());summary={'affected_vias':len({x['via_index'] for x in rows}),'applicable_comparisons':len(rows),'copper_spacing_faults':len(g['viol']),'edge_faults':len(g['edge_v']),'hole_spacing_faults':g['hole_v'],'pad_spacing_faults':g['pad_v'],'reference_trace_conflicts':len(g['ref_v']),'open_nets':g['open_nets'],'pair_skew_faults':g['pairskew_v'],'traces_changed':sum(any(t.get(k)!=base['traces'][t.get('_orig_trace_index',i)].get(k) for k in ['net','layer','w','pts']) for i,t in enumerate(cu['traces']) if t.get('_orig_trace_index',i)<len(base['traces'])),'vias_changed':sum(any(v.get(k)!=base['vias'][v.get('_orig_via_index',i)].get(k) for k in ['net','x','y','d','hole']) for i,v in enumerate(cu['vias']) if v.get('_orig_via_index',i)<len(base['vias'])),'note':'Native DRC masks unchanged; explicit candidate pad geometry supplied. Experimental layout still requires current simulation and fabrication readback.'}
(O/'evaluation.json').write_text(json.dumps(dict(summary=summary,remaining=rows,native_checker_sha256=hashlib.sha256((R/'source/check.py').read_bytes()).hexdigest(),pad_input_sha256=hashlib.sha256((O/'pads.json').read_bytes()).hexdigest()),indent=2)+'\n');print(json.dumps(summary,indent=2),flush=True)
