"""ECO: add test points, power LED + resistor. Only adds copper/parts; existing traces and vias untouched.
Inner-layer pours of other nets get a round clearance hole around each new via."""
import json,sys,math,os
from shapely.geometry import Polygon,Point
src_path,out_path=sys.argv[1],sys.argv[2]
cj=json.load(open(src_path))
netid={e['name']:e['source_net_id'] for e in cj if e['type']=='source_net'}
VH,VP=0.3,0.5          # new via hole / pad
TPD=1.0                # test pad diameter (standard 1.0 mm)
TW=0.2                 # stub width
YROW=-24.75
new=[]; k=[0]
def nid(p): k[0]+=1; return f"{p}_eco{k[0]}"
netid_new={}
def net(n):
    if n in netid: return netid[n]
    if n not in netid_new:
        i='source_net_eco_'+n.lower(); netid_new[n]=i
        new.append({"type":"source_net","source_net_id":i,"name":n,"member_source_group_ids":[],"is_ground":False,"is_power":False,"is_positive_voltage_source":False,"subcircuit_id":"subcircuit_source_group_1"})
    return netid_new[n]
def strace(port,n):
    i=nid('source_trace'); new.append({"type":"source_trace","source_trace_id":i,"connected_source_port_ids":[port] if port else [],"connected_source_net_ids":[net(n)],"subcircuit_id":"subcircuit_source_group_1","display_name":f"eco to net.{n}"}); return i
vias=[]
def via(x,y,n):
    st=strace(None,n); vias.append((x,y,n))
    new.append({"type":"pcb_via","pcb_via_id":nid('pcb_via'),"x":x,"y":y,"hole_diameter":VH,"outer_diameter":VP,"layers":["top","inner1","inner2","inner3","inner4","bottom"],"from_layer":"top","to_layer":"bottom","subcircuit_id":"subcircuit_source_group_1","source_trace_id":st})
def wire(pts,n,w=TW):
    st=strace(None,n)
    new.append({"type":"pcb_trace","pcb_trace_id":nid('pcb_trace'),"source_trace_id":st,"route":[{"route_type":"wire","width":w,"layer":"top","x":x,"y":y} for x,y in pts],"subcircuit_id":"subcircuit_source_group_1"})
def component(name,ftype,extra,cx,cy,w,h,rot=0):
    sc=nid('source_component'); pc=nid('pcb_component')
    new.append({"type":"source_component","source_component_id":sc,"ftype":ftype,"name":name,"source_group_id":"source_group_0",**extra})
    new.append({"type":"pcb_component","pcb_component_id":pc,"center":{"x":cx,"y":cy},"width":w,"height":h,"layer":"top","rotation":rot,"source_component_id":sc,"subcircuit_id":"subcircuit_source_group_1","do_not_place":False,"obstructs_within_bounds":True,"is_allowed_to_be_off_board":False})
    return sc,pc
def pad(sc,pc,pin,hints,n,x,y,shape,w=None,h=None,r=None,paste=True,mask_open=True):
    sp=nid('source_port'); pp=nid('pcb_port'); pd=nid('pcb_smtpad')
    new.append({"type":"source_port","source_port_id":sp,"name":f"pin{pin}","pin_number":pin,"port_hints":hints,"source_component_id":sc,"subcircuit_id":"subcircuit_source_group_1"})
    new.append({"type":"pcb_port","pcb_port_id":pp,"pcb_component_id":pc,"layers":["top"],"subcircuit_id":"subcircuit_source_group_1","x":x,"y":y,"source_port_id":sp})
    e={"type":"pcb_smtpad","pcb_smtpad_id":pd,"pcb_component_id":pc,"pcb_port_id":pp,"layer":"top","shape":shape,"port_hints":[str(pin)],"is_covered_with_solder_mask":False,"x":x,"y":y,"subcircuit_id":"subcircuit_source_group_1"}
    if shape=='circle': e["radius"]=r
    else: e["width"]=w; e["height"]=h
    new.append(e)
    if paste:
        new.append({"type":"pcb_solder_paste","pcb_solder_paste_id":nid('pcb_solder_paste'),"layer":"top","shape":"rect","width":round(w*0.7,4),"height":round(h*0.7,4),"x":x,"y":y,"pcb_component_id":pc,"pcb_smtpad_id":pd,"subcircuit_id":"subcircuit_source_group_1"})
    strace(sp,n)
def silk_text(t,x,y,size=0.8,rot=0,pc=None):
    e={"type":"pcb_silkscreen_text","pcb_silkscreen_text_id":nid('pcb_silkscreen_text'),"anchor_alignment":"center","anchor_position":{"x":x,"y":y},"font":"tscircuit2024","font_size":size,"layer":"top","text":t,"ccw_rotation":rot}
    if pc: e["pcb_component_id"]=pc
    new.append(e)
def silk_path(pts,w=0.15,pc=None):
    e={"type":"pcb_silkscreen_path","pcb_silkscreen_path_id":nid('pcb_silkscreen_path'),"layer":"top","route":[{"x":x,"y":y} for x,y in pts],"stroke_width":w}
    if pc: e["pcb_component_id"]=pc
    new.append(e)
TPN=[0]
def testpoint(n,x,y,label,stub=None,with_via=True,lab_xy=None):
    TPN[0]+=1; name=f"TP{TPN[0]}"
    sc,pc=component(name,"simple_test_point",{"footprint_variant":"pad","pad_diameter":TPD,"do_not_place":True},x,y,TPD,TPD)
    pad(sc,pc,1,["pin1","1"],n,x,y,"circle",r=TPD/2,paste=False)
    if with_via: via(x,y,n)
    if stub: wire([(x,y),stub],n)
    lx,ly=lab_xy if lab_xy else (x,y-1.25)
    silk_text(label,lx,ly,0.8,pc=pc)
    return name
P=2.54; a=-6.1
TPS={}
TPS['5V']   =testpoint('VCC5V0_SYS',a,      YROW,'5V', stub=(-8.3,-23.9),with_via=False)
TPS['GND1'] =testpoint('GND',       a+P,    YROW,'GND')
TPS['1V1']  =testpoint('VCC_DDR',   a+2*P,  YROW,'1V1')
TPS['GND2'] =testpoint('GND',       a+3*P,  YROW,'GND')
TPS['NPU']  =testpoint('VDD_NPU',   a+5*P,  YROW,'NPU')
TPS['3V3']  =testpoint('VCC_3V3',   a+6*P,  YROW,'3V3', stub=(10.0,-23.4),with_via=False,lab_xy=(8.0,-24.95))
for _e in new:
    if _e['type']=='pcb_silkscreen_text' and _e['text']=='3V3': _e['ccw_rotation']=90; _e['font_size']=0.7
x3=a+6*P
import os
if not os.environ.get('NOLED'):
    # power LED chain: 3V3 TP -> R49 (1k 0402, in the row) -> D9 (0603, below R49) -> GND via-in-pad
    # placed >= 3.2 mm from the bottom-right mounting hole (screw head on top, standoff below)
    RX,RY=10.6,-24.8; LX,LY=10.3,-25.9
    sc,pc=component("R49","simple_resistor",{"resistance":1000,"display_resistance":"1k\u03a9","supplier_part_numbers":{"jlcpcb":["C11702"]},"are_pins_interchangeable":True},RX,RY,1.56,0.64)
    pad(sc,pc,1,["pin1","1"],'VCC_3V3',RX-0.51,RY,'rect',w=0.54,h=0.64)
    pad(sc,pc,2,["pin2","2"],'LED_PWR_A',RX+0.51,RY,'rect',w=0.54,h=0.64)
    wire([(x3,YROW),(RX-0.51,RY)],'VCC_3V3',0.25)
    sc2,pc2=component("D9","simple_led",{"color":"red","supplier_part_numbers":{"jlcpcb":["C2286"]},"manufacturer_part_number":"KT-0603R"},LX,LY,2.45,0.95)
    pad(sc2,pc2,1,["pin1","1","cathode","neg"],'GND',LX-0.825,LY,'rect',w=0.8,h=0.95)
    pad(sc2,pc2,2,["pin2","2","anode","pos"],'LED_PWR_A',LX+0.825,LY,'rect',w=0.8,h=0.95)
    wire([(RX+0.51,RY),(LX+0.825,LY)],'LED_PWR_A',0.25)
    via(LX-0.825,LY,'GND')   # filled via-in-pad under the cathode
    cxp=LX-0.825
    silk_path([(cxp-0.4,LY-0.7),(cxp+0.4,LY-0.7)],0.15,pc=pc2)   # cathode bar below the cathode pad
    silk_text("PWR",12.65,LY,0.8,pc=pc2)
# carrier power LED (CM4 pin 95, LED_nPWR, active low): 1k pull-down so it lights without firmware;
# firmware can still drive GPIO4_C1 high (off, 3.3 mA) or low (on)
PX,PY=-19.05,-11.85
sc3,pc3=component("R50","simple_resistor",{"resistance":1000,"display_resistance":"1k\u03a9","supplier_part_numbers":{"jlcpcb":["C11702"]},"are_pins_interchangeable":True},PX,PY,0.64,1.56,rot=90)
pad(sc3,pc3,1,["pin1","1"],'CM4_PI_LED_nPWR',PX,PY+0.51,'rect',w=0.64,h=0.54)
pad(sc3,pc3,2,["pin2","2"],'GND',PX,PY-0.51,'rect',w=0.64,h=0.54)
via(PX,PY-0.51,'GND')
# standalone test points
TPS['CPU']  =testpoint('VDD_CPU',   19.15,26.7,'CPU',lab_xy=(17.6,26.7))
TPS['LOGIC']=testpoint('VDD_LOGIC',-10.4,-7.9,'LOGIC',lab_xy=(-12.0,-9.95))
TPS['0V6']  =testpoint('VCC0V6_DDR',-17.0,13.55,'0V6')
TPS['1V8']  =testpoint('VCC_1V8',   13.15,1.65,'1V8',with_via=False)
TPS['3V3S'] =testpoint('VCC3V3_SYS',-16.0,-14.0,'3V3S',stub=(-14.0,-14.1),with_via=False)
# antipads: cut other-net inner pours around every new via
AP=0.4
cut=0
for e in cj:
    if e['type']!='pcb_copper_pour' or not e['layer'].startswith('inner'): continue
    b=e['brep_shape']
    poly=Polygon([(v['x'],v['y']) for v in b['outer_ring']['vertices']],[[(v['x'],v['y']) for v in r['vertices']] for r in b.get('inner_rings',[])])
    pn=e['source_net_id']; changed=False
    for x,y,n in vias:
        if netid.get(n)==pn: continue
        c=Point(x,y).buffer(AP,24)
        if poly.intersects(c):
            poly=poly.difference(c); changed=True; cut+=1
    if changed:
        if poly.geom_type=='MultiPolygon':
            gs=sorted(poly.geoms,key=lambda g:-g.area)
            if any(g.area>0.01 for g in gs[1:]): raise SystemExit(f"pour {e['pcb_copper_pour_id']} split by antipad")
            print('dropped sliver(s)',[g.area for g in gs[1:]],'from',e['pcb_copper_pour_id']); poly=gs[0]
        if poly.geom_type!='Polygon': raise SystemExit(f"pour {e['pcb_copper_pour_id']} split by antipad")
        e['brep_shape']={"outer_ring":{"vertices":[{"x":round(x,5),"y":round(y,5)} for x,y in list(poly.exterior.coords)[:-1]]},
                         "inner_rings":[{"vertices":[{"x":round(x,5),"y":round(y,5)} for x,y in list(r.coords)[:-1]]} for r in poly.interiors]}
# move the top module-name text off the test-point row
moved=0
for e in cj:
    if e['type']=='pcb_silkscreen_text' and e.get('text')=='RK3566 COMPUTE MODULE' and e['layer']=='top':
        e['anchor_position']={"x":8.2,"y":25.8}; e['font_size']=1.0; moved+=1
# nudge existing designators that now overlap new pads (silk only)
NUDGE={'pcb_silkscreen_text_206':(9.912,-23.984),'pcb_silkscreen_text_36':(-11.298,-8.301)}
for e in cj:
    if e['type']=='pcb_silkscreen_text' and e['pcb_silkscreen_text_id'] in NUDGE:
        x,y=NUDGE[e['pcb_silkscreen_text_id']]; e['anchor_position']={'x':x,'y':y}; moved+=1
json.dump(cj+new,open(out_path,'w'),separators=(',',':'))
json.dump({"tps":TPS,"vias":vias,"antipad_cuts":cut,"moved_text":moved},open(out_path+'.info.json','w'),indent=1)
print('added',len(new),'elements; vias',len(vias),'antipad cuts',cut,'moved text',moved); print(TPS)
