import os,sys,json,contextlib,io,itertools
from collections import Counter
from pathlib import Path
root=Path(__file__).resolve().parents[3];os.chdir(root)
os.environ['COPPER']=str(root/'research/hdmi-eco/si/updated-copper.json')
os.environ['PLANES']=str(root/'research/hdmi-eco/si/updated-planes.json')
out=root/'research/hdmi-eco/release-audit'
g={'__file__':str(root/'source/check.py'),'__name__':'__main__'}
with contextlib.redirect_stdout(io.StringIO()) as log:
 try:exec(compile((root/'source/check.py').read_text(),g['__file__'],'exec'),g)
 except SystemExit:pass
(out/'native-check.txt').write_text(log.getvalue())
rows=[]
for layer,its in g['by_layer'].items():
 tree=g['STRtree']([i[2] for i in its])
 for vi,v in enumerate(g['allvias']):
  h=g['Point'](v['x'],v['y']).buffer(v['hole']/2,12)
  for j in tree.query(h.buffer(.2)):
   o=its[j]
   if o[1]==v['net']:continue
   gap=h.distance(o[2])
   if gap>=.2-1e-4:continue
   applicable=layer.startswith('inner') or o[3]=='trace'
   rows.append(dict(via_index=vi,x=v['x'],y=v['y'],via_net=v['net'],layer=layer,other_kind=o[3],other_net=o[1],other_id=o[4],gap_mm=gap,published_rule_applies=applicable,ddr_to_ddr=bool(g['FIXED_DDR'](v['net']) and g['FIXED_DDR'](o[1]))))
app=[r for r in rows if r['published_rule_applies']]
summary=dict(total_comparisons_below_020=len(rows),comparisons_under_explicit_published_rules=len(app),unique_affected_vias=len({r['via_index'] for r in app}),min_gap_mm=min(r['gap_mm'] for r in app),by_layer_kind=dict(Counter(r['layer']+':'+r['other_kind'] for r in app)),ddr_to_ddr_comparisons=sum(r['ddr_to_ddr'] for r in app))
(out/'via-clearance.json').write_text(json.dumps(dict(summary=summary,rows=rows),indent=2)+'\n')
# Reuse the native body/pad geometry, apply package-size-specific current table.
import runpy
sys.argv=['source/dfm_spacing.py','index.circuit.json']
with contextlib.redirect_stdout(io.StringIO()):d=runpy.run_path('source/dfm_spacing.py')
fp={r:d['roles'].get(d['role'].get(r,''),{}).get('fp') for r,*_ in d['parts']}
def need(a,b):
 ka,kb=a[2],b[2]
 if ka==kb=='chip':
  fa,fb=fp[a[0]],fp[b[0]]
  if fa in d['BODY'] and fb in d['BODY']:
   if fa==fb=='1206':return .35
   if '1206' in (fa,fb):return .25
   if set((fa,fb)) & {'0603','0805'}:return .18
  return .15
 if ka==kb=='SOT':return .4
 if ka==kb=='QFN':return 1.
 return d['rule'](ka,kb)
viol=[]
for a,b in itertools.combinations(d['parts'],2):
 if a[1]!=b[1]:continue
 gap=a[3].distance(b[3]);lim=need(a,b)
 if gap<lim-1e-6:viol.append(dict(a=a[0],b=b[0],a_fp=fp[a[0]],b_fp=fp[b[0]],gap_mm=gap,recommended_mm=lim))
p=out/'courtyard-review.json';courtyard=json.loads(p.read_text());by={p[0]:p for p in d['parts']}
for r in courtyard['rows']:
 r['a_footprint']=fp[r['a']];r['b_footprint']=fp[r['b']];r['applied_JLC_minimum_mm']=need(by[r['a']],by[r['b']]);r['passes_JLC_table']=r['physical_body_pad_gap_mm']>=r['applied_JLC_minimum_mm']-1e-6
p.write_text(json.dumps(courtyard,indent=2)+'\n')
(out/'component-spacing.json').write_text(json.dumps(dict(violations=viol,checked_components=len(d['parts']),method='Nominal body union pad extents, same side. Official size-specific chip table; SOT/SOT 0.4 and QFN/QFN 1.0. Unlisted package classes retain native heuristic, not manufacturer approval.'),indent=2)+'\n')
print(json.dumps(summary,indent=2));print('Component spacing violations:',viol);print('Courtyard pairs passing:',sum(r['passes_JLC_table'] for r in courtyard['rows']),len(courtyard['rows']))

# Bind these measurements to the exact reviewed inputs.
import hashlib
inputs=['index.circuit.json','source/design/pads.json','research/hdmi-eco/si/updated-copper.json','research/hdmi-eco/si/updated-planes.json']
(out/'input-hashes.json').write_text(json.dumps({p:hashlib.sha256((root/p).read_bytes()).hexdigest() for p in inputs},indent=2)+'\n')
# Count actual rendered BGA pad diameters, not nominal package pitch.
cj=json.loads((root/'index.circuit.json').read_text())
sources={e['source_component_id']:e['name'] for e in cj if e['type']=='source_component'}
components={e['pcb_component_id']:sources.get(e.get('source_component_id'),'?') for e in cj if e['type']=='pcb_component'}
bga={}
for ref in ['U1','U2','U4','U6']:
 pads=[e for e in cj if e['type']=='pcb_smtpad' and components.get(e['pcb_component_id'])==ref and e['shape']=='circle']
 bga[ref]={'diameter_mm_counts':dict(Counter(round(e['radius']*2,6) for e in pads)),'pads_in_ENIG_required_range':sum(.2<=2*e['radius']<=.25 for e in pads)}
(out/'bga-finish.json').write_text(json.dumps(bga,indent=2)+'\n')
