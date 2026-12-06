"""Conservative local-clearance feasibility search; never mutates board inputs."""
from pathlib import Path
import os,json,math,hashlib
from collections import defaultdict,Counter
from shapely.geometry import Point,LineString,Polygon,box
from shapely.ops import unary_union
from shapely.strtree import STRtree
R=Path(__file__).resolve().parents[2];O=Path(__file__).resolve().parent
P=R/'research/hdmi-eco/si';cu=json.loads((P/'updated-copper.json').read_text());pads=json.loads((R/'source/design/pads.json').read_text());planes=json.loads((P/'updated-planes.json').read_text())
fast=lambda n:bool(n) and n.startswith(('DDR_','MIPI_','HDMI_TX_D','HDMI_TX_CLK','PCIE','USB_','EMMC_','CM4_SD_'))
traces=cu['traces'];vias=cu['vias'];layers=['top','inner1','inner2','inner3','inner4','bottom']
items=[]
for i,t in enumerate(traces):
 for a,b in zip(t['pts'],t['pts'][1:]):items.append((t['layer'],t['net'],LineString([(a['x'],a['y']),(b['x'],b['y'])]).buffer(t['w']/2,8),'trace',i))
for i,p in enumerate(pads['pads']):
 g=Point(p['x'],p['y']).buffer(p['w']/2,24) if p['shape']=='circle' else box(p['x']-p['w']/2,p['y']-p['h']/2,p['x']+p['w']/2,p['y']+p['h']/2)
 items.append((p['layer'],p['net'],g,'pad',i))
allvias=vias+[dict(v,net='GND') for v in pads['footprintVias']]
for i,v in enumerate(allvias):
 for l in layers:items.append((l,v['net'],Point(v['x'],v['y']).buffer(v['d']/2,24),'via',i))
for i,p in enumerate(planes):items.append((p['layer'],p['net'],Polygon([(v['x'],v['y']) for v in p['outer']], [[(v['x'],v['y']) for v in h] for h in p['holes']]).buffer(0),'pour',i))
guard=unary_union([x[2].buffer(.8) for x in items if fast(x[1])])
by={l:[x for x in items if x[0]==l] for l in layers};trees={l:STRtree([x[2] for x in its]) for l,its in by.items()}
rows=json.loads((R/'research/hdmi-eco/release-audit/via-clearance.json').read_text())['rows'];rows=[x for x in rows if x['published_rule_applies']];affected=sorted({x['via_index'] for x in rows})
classification=[];candidates=[]
for vi in affected:
 v=allvias[vi];point=Point(v['x'],v['y']);disk=point.buffer(v['d']/2);own=[x for x in rows if x['via_index']==vi]
 category='protected_signal_via' if fast(v['net']) else 'inside_protected_0p8mm_guard' if disk.intersects(guard) else 'footprint_via' if vi>=len(vias) else 'outside_guard_requires_local_search'
 classification.append(dict(via_index=vi,net=v['net'],x=v['x'],y=v['y'],category=category,comparison_count=len(own)))
 if category!='outside_guard_requires_local_search':continue
 # Only endpoint-connected traces can be displaced without creating a new tee.
 attach=[];interior=False
 for ti,t in enumerate(traces):
  if t['net']!=v['net']:continue
  line=LineString([(q['x'],q['y']) for q in t['pts']])
  if line.distance(point)>v['d']/2+t['w']/2+1e-6:continue
  ends=[j for j in [0,len(t['pts'])-1] if math.dist((t['pts'][j]['x'],t['pts'][j]['y']),(v['x'],v['y']))<1e-5]
  if not ends:interior=True;break
  if fast(t['net']):interior=True;break
  attach.append((ti,ends))
 if interior:
  classification[-1]['search_result']='not_simple_endpoint_move';continue
 attached={i for i,_ in attach};options=[]
 for radius in [.06,.08,.10,.125,.15,.20,.25]:
  if options:break
  for angle in range(0,360,15):
   xy=(round(v['x']+radius*math.cos(math.radians(angle)),6),round(v['y']+radius*math.sin(math.radians(angle)),6));q=Point(xy);newdisk=q.buffer(v['d']/2,24);swept=LineString([(v['x'],v['y']),xy]).buffer(v['d']/2+.205)
   if swept.intersects(guard):continue
   if not box(-3.25,-51.25,36.25,3.25).contains(newdisk):continue
   if any(Point(h).distance(newdisk)<1.60 for h in [(0,0),(33,0),(0,-48),(33,-48)]):continue
   changed=[];safe=True;minclear=99.
   for ti,ends in attach:
    t=traces[ti];pts=[dict(p) for p in t['pts']]
    for end in ends:pts[end]={'x':xy[0],'y':xy[1]}
    new=LineString([(p['x'],p['y']) for p in pts]).buffer(t['w']/2,8);old=LineString([(p['x'],p['y']) for p in t['pts']]).buffer(t['w']/2,8)
    if old.symmetric_difference(new).intersects(guard):safe=False;break
    changed.append((ti,t['layer'],new,pts))
   if not safe:continue
   hole=q.buffer(v['hole']/2,24)
   # Foreign planes may gain a local antipad; all other copper stays fixed.
   plane_edits=[]
   for l in layers:
    for j in trees[l].query(newdisk.buffer(.25)):
     it=by[l][j]
     if it[1]==v['net'] or(it[3]=='via' and it[4]==vi) or(it[3]=='trace' and it[4] in attached):continue
     if it[3]=='pour':
      if hole.distance(it[2])<.2001:
       if not l.startswith('inner'):safe=False;break
       plane_edits.append(it[4])
      continue
     gap=hole.distance(it[2]);minclear=min(minclear,gap)
     if gap<.2001 or newdisk.distance(it[2])<.1001:safe=False;break
     if it[3]=='via' and q.distance(Point(allvias[it[4]]['x'],allvias[it[4]]['y']))-(v['hole']+allvias[it[4]]['hole'])/2<.2001:safe=False;break
    if not safe:break
   if not safe:continue
   # Check displaced short connections against all fixed copper and drilled holes.
   for ti,l,new,pts in changed:
    for j in trees[l].query(new.buffer(.25)):
     it=by[l][j]
     if it[1]==v['net'] or(it[3]=='via' and it[4]==vi) or(it[3]=='trace' and it[4] in attached):continue
     if new.distance(it[2])<.1001:safe=False;break
     if it[3]=='via':
      vv=allvias[it[4]]
      if Point(vv['x'],vv['y']).buffer(vv['hole']/2,24).distance(new)<.2001:safe=False;break
    if not safe:break
   if safe:options.append(dict(x=xy[0],y=xy[1],move_mm=math.dist(xy,(v['x'],v['y'])),attached_trace_indices=sorted(attached),plane_antipads=sorted(set(plane_edits)),min_foreign_hole_copper_gap_mm=minclear,trace_endpoint_updates=[dict(trace_index=ti,pts=pts) for ti,l,new,pts in changed]))
 if options:
  candidate=dict(via_index=vi,net=v['net'],original={'x':v['x'],'y':v['y']},candidate=options[0],status='isolated geometric candidate; not applied or electrically signed off')
  candidates.append(candidate);classification[-1]['search_result']='isolated_candidate_found'
 else:classification[-1]['search_result']='no_simple_move_within_0p25mm'
summary={'affected_vias':len(affected),'classes':dict(Counter(x['category'] for x in classification)),'outside_guard_search':dict(Counter(x.get('search_result') for x in classification if x['category']=='outside_guard_requires_local_search')),'isolated_candidates':len(candidates),'geometry_changed':False,'guard_mm':.8,'protected_trace_objects':sum(fast(t['net']) for t in traces),'note':'Independent local candidates only; mutual interactions, full-board connectivity, power/thermal and SI require verification before implementation. No zero-SI-impact guarantee.'}
(O/'assessment.json').write_text(json.dumps(dict(summary=summary,classification=classification,candidates=candidates),indent=2)+'\n');print(json.dumps(summary,indent=2));print('candidate nets',dict(Counter(c['net'] for c in candidates)))
