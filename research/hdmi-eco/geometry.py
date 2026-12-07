import json,sys,math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'.python-deps'))
from shapely.geometry import Point,LineString,box,Polygon
from shapely.ops import unary_union
from shapely.strtree import STRtree
R=Path(__file__).resolve().parents[2]
D=json.loads((R/'research/hdmi-eco/baseline-board-data.json').read_text())
P=json.loads((R/'source/design/pads.json').read_text())['pads']
def world(p):return (p['x']+16.5,p['y']-24)
def items():
 out=[]
 for p in P:
  g=Point(p['x'],p['y']).buffer(p['w']/2) if p['shape']=='circle' else box(p['x']-p['w']/2,p['y']-p['h']/2,p['x']+p['w']/2,p['y']+p['h']/2)
  out.append((p['layer'],p['net'],g,'pad:'+p['ref']))
 for t in D['traces']:
  for a,b in zip(t['route'],t['route'][1:]):
   if a.get('layer')!=b.get('layer'):continue
   out.append((a['layer'],t['net'],LineString([world(a),world(b)]).buffer(max(a['width'],b['width'])/2),'trace'))
 for v in D['vias']:
  g=Point(world(v)).buffer(v['d']/2)
  for l in ['top','inner1','inner2','inner3','inner4','bottom']:out.append((l,v['net'],g,'via'))
 for p in D['pours']:
  g=Polygon([world(q) for q in p['outline']]).buffer(0)
  out.append((p['layer'],p['net'],g,'pour'))
 return out
ITEMS=items()
TOP=[i for i in ITEMS if i[0]=='top'];TREE=STRtree([i[2] for i in TOP])
def conflicts(g,net,gap=.1):
 return [(TOP[int(j)][1],TOP[int(j)][3],round(g.distance(TOP[int(j)][2]),4)) for j in TREE.query(g.buffer(gap)) if TOP[int(j)][1]!=net and g.distance(TOP[int(j)][2])<gap-1e-6]
def esd_pads(x,y):
 # Manufacturer recommended DFN2510 land pattern, rotated +90 degrees.
 out=[]
 for pin,dy in [(1,1),(2,.5),(4,-.5),(5,-1),(10,1),(9,.5),(7,-.5),(6,-1)]:
  dx=-.4 if pin<6 else .4
  out.append((pin,box(x+dx-.3,y+dy-.1,x+dx+.3,y+dy+.1)))
 out.append((3,box(x-.7,y-.2,x+.7,y+.2)))
 return out
if __name__=='__main__':
 nets={1:'HDMI_TX_D2P',2:'HDMI_TX_D2N',3:'GND',4:'HDMI_TX_D1P',5:'HDMI_TX_D1N',6:None,7:None,9:None,10:None}
 for x,y in [(35.3,-31.1),(33.5,-30.6),(35.3,-33.9)]:
  print(x,y,[(pin,conflicts(g,nets[pin])) for pin,g in esd_pads(x,y) if conflicts(g,nets[pin])])
