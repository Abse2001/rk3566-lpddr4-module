"""2D quasi-static PEC screening; not device or full-board SI signoff.
Finite-volume div(epsilon grad V)=0. Capacitance is boundary flux.
Odd-mode Zdiff uses dielectric and vacuum solves. All dimensions in mm.
"""
import math
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import spsolve
EPS0=8.8541878128e-12;C0=299792458.
def solve(width=.11,gap=None,layer='outer',step=.005,extent=1.5,h=None,thickness=None,er=None,mask=.0152):
 if layer=='outer':h=.0764 if h is None else h;t=.035 if thickness is None else thickness;er=3.91 if er is None else er;height=h+t+.6
 else:h=.1 if h is None else h;t=.0152 if thickness is None else thickness;er=4.36 if er is None else er;upper=.748 if t==0 else .7328;height=h+t+upper;mask=0.
 centres=[0.] if gap is None else [-(width+gap)/2,(width+gap)/2];edges=[x+s*width/2 for x in centres for s in [-1,1]]
 x=np.unique(np.round(np.r_[np.arange(-extent,extent+step/2,step),edges],10));y=np.unique(np.round(np.r_[np.arange(0,height,step),height,h,h+t,h+mask,h+t+mask],10));X,Y=np.meshgrid(x,y);ny,nx=X.shape;ids=np.zeros_like(X,dtype=int)
 for k,c in enumerate(centres,1):ids[(abs(X-c)<=width/2+1e-9)&(Y>=h-1e-9)&(Y<=h+t+1e-9)]=k
 assert all(np.any(ids==k) for k in range(1,len(centres)+1))
 known=ids>0;known[0,:]=known[-1,:]=known[:,0]=known[:,-1]=True;pot=np.zeros_like(X);pot[ids==1]=1.
 if gap is not None:pot[ids==2]=-1.
 wx=np.r_[x[1]-x[0],(x[2:]-x[:-2])/2,x[-1]-x[-2]];wy=np.r_[y[1]-y[0],(y[2:]-y[:-2])/2,y[-1]-y[-2]];eps=np.ones_like(X)
 if layer=='outer':
  eps[Y<h+1e-9]=er
  if mask:
   film=(Y>=h)&(Y<=h+mask)
   for c in centres:film|=(abs(X-c)<=width/2+mask)&(Y>=h)&(Y<=h+t+mask)
   eps[film]=3.3
 else:eps[:]=er
 ui=np.full((ny,nx),-1,dtype=int);ui[~known]=np.arange(np.count_nonzero(~known));n=int((~known).sum())
 def run(e):
  ex=2*e[:,:-1]*e[:,1:]/(e[:,:-1]+e[:,1:]);ey=2*e[:-1,:]*e[1:,:]/(e[:-1,:]+e[1:,:]);ex=np.where(ids[:,:-1]>0,e[:,1:],ex);ex=np.where(ids[:,1:]>0,e[:,:-1],ex);ey=np.where(ids[:-1,:]>0,e[1:,:],ey);ey=np.where(ids[1:,:]>0,e[:-1,:],ey)
  gx=ex*wy[:,None]/np.diff(x)[None,:];gy=ey*wx[None,:]/np.diff(y)[:,None];diag=np.zeros(n);rhs=np.zeros(n);rows=[];cols=[];vals=[]
  for a,b,gg,va,vb in [(ui[:,:-1],ui[:,1:],gx,pot[:,:-1],pot[:,1:]),(ui[:-1,:],ui[1:,:],gy,pot[:-1,:],pot[1:,:])]:
   for aa,bb,vv in [(a,b,vb),(b,a,va)]:
    m=aa>=0;np.add.at(diag,aa[m],gg[m]);both=m&(bb>=0);rows.extend(aa[both]);cols.extend(bb[both]);vals.extend(-gg[both]);fixed=m&(bb<0);np.add.at(rhs,aa[fixed],gg[fixed]*vv[fixed])
  rows.extend(range(n));cols.extend(range(n));vals.extend(diag);A=coo_matrix((vals,(rows,cols)),shape=(n,n)).tocsr();v=pot.copy();v[~known]=spsolve(A,rhs);assert np.isfinite(v).all();q=0.
  for aa,bb,gg,va,vb in [(ids[:,:-1],ids[:,1:],gx,v[:,:-1],v[:,1:]),(ids[:-1,:],ids[1:,:],gy,v[:-1,:],v[1:,:])]:
   m=(aa==1)&(bb!=1);q+=float(np.sum(gg[m]*(va[m]-vb[m])));m=(bb==1)&(aa!=1);q+=float(np.sum(gg[m]*(vb[m]-va[m])))
  return EPS0*q
 c=run(eps);cv=run(np.ones_like(eps));z=1/(C0*math.sqrt(c*cv))
 return dict(model='2D quasi-static PEC nominal local section; no packages, vias, loss, dispersion or whole-board coupling',layer=layer,width_mm=width,edge_gap_mm=gap,dielectric_height_mm=h,copper_thickness_mm=t,er=er,mask_mm=mask,mesh_step_mm=step,lateral_half_extent_mm=extent,nodes=int(nx*ny),capacitance_F_per_m=c,vacuum_capacitance_F_per_m=cv,effective_er=c/cv,single_or_odd_Z_ohm=z,differential_Z_ohm=2*z if gap is not None else None)
