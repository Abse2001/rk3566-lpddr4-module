from pathlib import Path
import json,math
E=Path(__file__).resolve().parent;cu=json.loads((E/'clearance-final/copper.json').read_text());changes=[]
# Make near-centre endpoints exactly canonical. This repairs a 25 nm rounding seam introduced by the length tuner.
for t in cu['traces']:
 for end in [0,-1]:
  q=t['pts'][end]
  vs=[v for v in cu['vias'] if v['net']==t['net'] and 0<math.dist((q['x'],q['y']),(v['x'],v['y']))<.00006]
  if vs:
   v=min(vs,key=lambda v:math.dist((q['x'],q['y']),(v['x'],v['y'])));changes.append(dict(kind='endpoint canonicalization',net=t['net'],before=q.copy(),after=dict(x=v['x'],y=v['y'])));t['pts'][end]=dict(x=v['x'],y=v['y'])
def move(net,x,y,dx,dy):
 v=min([v for v in cu['vias'] if v['net']==net],key=lambda v:math.dist((x,y),(v['x'],v['y'])));old=(v['x'],v['y']);v['x']+=dx;v['y']+=dy
 for t in cu['traces']:
  if t['net']!=net:continue
  for end in [0,-1]:
   q=t['pts'][end]
   if math.dist((q['x'],q['y']),old)<.000001:t['pts'][end]=dict(x=v['x'],y=v['y'])
 changes.append(dict(kind='local via endpoint move',net=net,before=old,after=[v['x'],v['y']]))
move('HDMI_TX_D1N',34.75,-31.9,-.025,0)
move('MIPI_DSI_TX1_D2N',32.162218,-35.1255,.006,0)
# The D8 ESD land already touches the CLK-N via annulus at its corner. Give it an explicit short top connection.
v=min([v for v in cu['vias'] if v['net']=='HDMI_TX_CLKN'],key=lambda v:math.dist((34.8,-34.3),(v['x'],v['y'])))
t=dict(net='HDMI_TX_CLKN',layer='top',w=.1,pts=[dict(x=v['x'],y=v['y']),dict(x=35.,y=-34.57)],_si_fix='explicit D8 via-to-land connection');cu['traces'].append(t);changes.append(dict(kind='robust explicit ESD connection',trace=t))
(E/'copper-si-fix-a.json').write_text(json.dumps(cu)+'\n');(E/'si-fix-a-changes.json').write_text(json.dumps(changes,indent=2)+'\n');print('Applied',len(changes),'isolated local edits')
