"""Regenerate ground clearances from current copper rather than retaining obsolete holes.
No signal trace, drill, component or power-island geometry is moved.
"""
from pathlib import Path
import json,shutil,os
from shapely.geometry import Point,LineString,Polygon
from shapely.ops import unary_union
G=Path(__file__).resolve().parent;R=G.parents[2];C=G/os.environ.get('SOURCE_CASE','ddr-checked');O=G/os.environ.get('OUTPUT_CASE','ground-refilled-raw');O.mkdir(exist_ok=True);cu=json.load(open(C/'copper.json'));old=json.load(open(C/'planes.json'));pd=json.load(open(R/'source/design/pads.json'));vs=cu['vias']+[dict(v,net='GND') for v in pd['footprintVias']];new=[p for p in old if not(p['net']=='GND' and p['layer'] in ['inner1','inner4'])];record=[]
for layer in ['inner1','inner4']:
 originals=[p for p in old if p['net']=='GND' and p['layer']==layer];main=max(originals,key=lambda p:Polygon([(v['x'],v['y']) for v in p['outer']]).area)
 # The main outer boundary is unchanged. Recreate the mechanical keepouts,
 # then carve only actual present foreign copper/hole positions.
 region=Polygon([(v['x'],v['y']) for v in main['outer']]).buffer(0)
 region=region.difference(unary_union([Point(x,y).buffer(1.35+.315,64) for x,y in [(0,0),(33,0),(0,-48),(33,-48)]]))
 cuts=[Point(v['x'],v['y']).buffer(max(v['hole']/2+.202,v['d']/2+.101),32) for v in vs if v['net']!='GND']
 cuts += [LineString([(p['x'],p['y']) for p in t['pts']]).buffer(t['w']/2+.101,12) for t in cu['traces'] if t['layer']==layer and t['net']!='GND']
 region=region.difference(unary_union(cuts)).buffer(0)
 anchors=[Point(v['x'],v['y']).buffer(v['d']/2,32) for v in vs if v['net']=='GND']+[LineString([(p['x'],p['y']) for p in t['pts']]).buffer(t['w']/2) for t in cu['traces'] if t['layer']==layer and t['net']=='GND']
 anchor=unary_union(anchors);pieces=list(getattr(region,'geoms',[region]));kept=[p for p in pieces if p.geom_type=='Polygon' and p.intersects(anchor)];dropped=[p for p in pieces if p not in kept]
 for p in kept:new.append(dict(layer=layer,net='GND',outer=[dict(x=x,y=y) for x,y in p.exterior.coords],holes=[[dict(x=x,y=y) for x,y in r.coords] for r in p.interiors]))
 before=unary_union([Polygon([(p['x'],p['y']) for p in q['outer']], [[(p['x'],p['y']) for p in h] for h in q['holes']]).buffer(0) for q in originals]);after=unary_union(kept);record.append(dict(layer=layer,added_ground_mm2=after.difference(before).area,removed_ground_mm2=before.difference(after).area,kept_pieces=len(kept),dropped_unanchored_area_mm2=sum(p.area for p in dropped)))
shutil.copy2(C/'copper.json',O/'copper.json');(O/'planes.json').write_text(json.dumps(new)+'\n');(O/'change.json').write_text(json.dumps(dict(trace_via_components_unchanged=True,clearance_mm=.202,ground_changes=record),indent=2)+'\n');print(record)
