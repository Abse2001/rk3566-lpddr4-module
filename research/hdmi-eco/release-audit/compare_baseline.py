from pathlib import Path
import os,json
from collections import Counter
root=Path(__file__).resolve().parents[3];os.chdir(root);out=root/'research/hdmi-eco/release-audit'
s=(root/'source/check.py').read_text().split('# ---------- DRC ----------')[0]
s=s.replace('D + "/design/pads.json"','str(root / "research/hdmi-eco/si/baseline-pads.json")')
os.environ['COPPER']=str(root/'research/hdmi-eco/si/baseline-copper.json');os.environ['PLANES']=str(root/'research/hdmi-eco/si/baseline-planes.json')
g={'__file__':str(root/'source/check.py'),'root':root};exec(s,g)
by={}
for it in g['items']:by.setdefault(it[0],[]).append(it)
keys=set();ids=set();counts=Counter()
for layer,its in by.items():
 tree=g['STRtree']([i[2] for i in its])
 for vi,v in enumerate(g['allvias']):
  h=g['Point'](v['x'],v['y']).buffer(v['hole']/2,12)
  for j in tree.query(h.buffer(.2)):
   o=its[j]
   if o[1]==v['net'] or not(layer.startswith('inner') or o[3]=='trace'):continue
   if h.distance(o[2])>=.2-1e-4:continue
   keys.add((round(v['x'],6),round(v['y'],6),v['net'],layer,o[3],o[1]));ids.add(vi);counts[layer+':'+o[3]]+=1
rows=json.loads((out/'via-clearance.json').read_text())['rows'];current={(round(r['x'],6),round(r['y'],6),r['via_net'],r['layer'],r['other_kind'],r['other_net']) for r in rows if r['published_rule_applies']}
res={'baseline_unique_affected_vias':len(ids),'baseline_raw_comparisons':sum(counts.values()),'comparison_key':'via location/net, layer, foreign object kind/net; repeated trace segments collapsed','baseline_distinct_relationships':len(keys),'current_distinct_relationships':len(current),'added_relationships':[list(k) for k in sorted(current-keys,key=str)],'removed_relationships':[list(k) for k in sorted(keys-current,key=str)]}
(out/'baseline-comparison.json').write_text(json.dumps(res,indent=2)+'\n');print({k:v for k,v in res.items() if not isinstance(v,list)});print('added',len(res['added_relationships']),'removed',len(res['removed_relationships']))
