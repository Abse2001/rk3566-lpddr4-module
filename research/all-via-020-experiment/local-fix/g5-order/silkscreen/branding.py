import json, sys, numpy as np
from PIL import Image
cj=json.load(open('/workspace/rk3566-g5-publish/index.circuit.json'))
STROKE=0.15; PITCH=0.11
im=np.array(Image.open('tscircuit-logo.png').convert('RGBA')).astype(int)
fg=(im[:,:,3]>128)&(im[:,:,2]>150)&(im[:,:,0]<150); n=fg.shape[0]
els=[]; k=0
def path(pts,layer):
    global k; k+=1
    els.append({"type":"pcb_silkscreen_path","pcb_silkscreen_path_id":f"pcb_silkscreen_path_brand_{k}","pcb_component_id":"pcb_component_0","layer":layer,"route":[{"x":round(x,4),"y":round(y,4)} for x,y in pts],"stroke_width":STROKE})
def logo(cx,cy,size,layer):
    px=size/n; m=-1 if layer=='bottom' else 1   # bottom: mirror so it reads correctly from below
    y=-size/2+STROKE/2
    while y<=size/2-STROKE/2+1e-9:
        r0=max(0,int((size/2-(y+STROKE/2))/px)); r1=min(n,int((size/2-(y-STROKE/2))/px)+1)
        band=fg[r0:r1].all(axis=0); x=0
        while x<n:
            if band[x]:
                s=x
                while x<n and band[x]: x+=1
                a=-size/2+s*px+STROKE/2; b=-size/2+x*px-STROKE/2
                if b-a>=-1e-9:
                    b=max(b,a+0.01); path([(cx+m*a,cy+y),(cx+m*b,cy+y)],layer)
            else: x+=1
        y+=PITCH
def text(t,x,y,size,layer):
    global k; k+=1
    els.append({"type":"pcb_silkscreen_text","pcb_silkscreen_text_id":f"pcb_silkscreen_text_brand_{k}","anchor_alignment":"center","anchor_position":{"x":x,"y":y},"font":"tscircuit2024","font_size":size,"layer":layer,"text":t,"ccw_rotation":0,"pcb_component_id":"pcb_component_0"})
logo(15.9,-19.1,5.4,'top');     text("RK3566 COMPUTE MODULE",2.0,-25.85,1.5,'top')
logo(15.35,-18.5,6.4,'bottom'); text("RK3566 COMPUTE MODULE",1.5,-25.35,1.8,'bottom')
json.dump(els,open('brand-elements.json','w')); json.dump(cj+els,open(sys.argv[1],'w'))
print('elements',len(els))
