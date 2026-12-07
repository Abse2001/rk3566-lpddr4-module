import sys; sys.path.insert(0,'.')
from geom2 import geom
from shapely.geometry import box
B,N='exp-base/','exp-eco/'
sb,sn=geom(B+'F_SilkScreen.gbr'),geom(N+'F_SilkScreen.gbr')
m=geom(N+'F_Mask.gbr')
new=sn.difference(sb.buffer(0.01)); gone=sb.difference(sn.buffer(0.01))
print('new silk area %.3f, removed silk area %.3f (moved brand text)'%(new.area,gone.area))
print('new silk on mask openings %.5f mm2; min gap %.3f mm'%(new.intersection(m).area,new.distance(m)))
# overlap of new silk with other existing silk (excluding itself)
print('new silk overlapping old silk %.4f mm2'%new.intersection(sb).area)
b=new.bounds; print('new silk bounds',[round(v,2) for v in b],' inside board' if b[0]>-19.85 and b[2]<19.85 and b[1]<27.35 and b[3]<27.35 and b[1]>-27.35 else ' OUTSIDE')
# per-blob min gap report
for g in getattr(new,'geoms',[new]):
    d=g.distance(m)
    if d<0.15: c=g.centroid; print('  close to pad: (%.2f,%.2f) gap %.3f'%(c.x,c.y,d))
mb=geom(B+'F_Mask.gbr'); newm=m.difference(mb.buffer(0.001))
print('OLD silk vs NEW openings: min gap %.3f'%sb.distance(newm))
for g in getattr(newm,'geoms',[newm]):
    d=g.distance(sb)
    if d<0.15: c=g.centroid; print('  old silk near new opening (%.2f,%.2f) gap %.3f'%(c.x,c.y,d))
