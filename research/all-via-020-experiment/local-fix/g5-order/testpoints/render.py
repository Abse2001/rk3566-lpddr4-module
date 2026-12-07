import sys,json; sys.path.insert(0,'.')
from geom2 import geom
from PIL import Image, ImageDraw, ImageFont
N='exp-eco/'
cu,mk,sk=geom(N+'F_Cu.gbr'),geom(N+'F_Mask.gbr'),geom(N+'F_SilkScreen.gbr')
info=json.load(open('eco.circuit.json.info.json'))
cj=json.load(open('eco.circuit.json'))
newpads=[(e['x'],e['y']) for e in cj if e['type']=='pcb_smtpad' and '_eco' in e['pcb_smtpad_id']]
def draw(x0,y0,x1,y1,S,fn,marks=True):
    W,H=int((x1-x0)*S),int((y1-y0)*S); im=Image.new('RGB',(W,H),(20,70,45)); d=ImageDraw.Draw(im)
    T=lambda x,y:((x-x0)*S,(y1-y)*S)
    def poly(g,c,hole=None):
        for p in getattr(g,'geoms',[g]):
            if p.is_empty: continue
            d.polygon([T(*c_) for c_ in p.exterior.coords],fill=c)
            for r in p.interiors: d.polygon([T(*c_) for c_ in r.coords],fill=hole or (20,70,45))
    poly(cu,(45,110,70)); poly(cu.intersection(mk),(215,180,90)); poly(sk,(245,245,245))
    if marks:
        for x,y in newpads:
            if x0<x<x1 and y0<y<y1:
                a,b=T(x,y); r=0.9*S; d.ellipse([a-r,b-r,a+r,b+r],outline=(255,60,200),width=max(2,S//12))
    im.save(fn)
draw(-20,-27.5,20,27.5,22,'preview-top-full.png')
draw(-8.5,-27.5,17,-21.5,70,'preview-top-row.png',marks=False)
for nm,(x,y) in {'cpu':(19.15,26.7),'logic':(-10.4,-7.9),'0v6':(-17.0,13.55),'1v8':(13.15,1.65),'3v3s':(-15.0,-14.0)}.items():
    draw(x-3.5,y-3,x+3.5,y+3,70,f'preview-{nm}.png',marks=False)
