"""Linear RLGC nodal solver for the extracted circuit graph.

Analytical uniform-line admittance, with assumed wideband conductor/dielectric
loss. This is a circuit approximation, not a coupled EM/device extraction.
"""
import math,collections
import numpy as np
from scipy.sparse import csc_matrix
from scipy.sparse.linalg import spsolve
from topology_channel import Channel

class Network:
    def __init__(self,m,c,corner,side,port_mode=False,reference=False):
        self.m,self.c,self.corner,self.reference=m,c,corner,reference
        self.edges=m.edges+c.edges;self.nodes={}
        def node(n):
            if n not in self.nodes:self.nodes[n]=len(self.nodes)
            return self.nodes[n]
        for e in self.edges:node(e['a']);node(e['b'])
        for n in list(m.pads.values())+list(c.pads.values()):node(n)
        self.node=node;self.tx=node(m.pads['U1']);self.rx=node(c.pads['J22'])
        self.ma=node(m.pads['J2']);self.cb=node(c.pads['Module1'])
        self.port_mode=port_mode;self.driver=node('driver') if not port_mode else self.tx
        self.extra_caps=[]
        for ch in [m,c]:
            cap=corner.get('via_cap',.3) if ch is m else corner.get('secondary_via_cap',.3)
            for ns in ch.via_nodes:
                for n in ns:self.extra_caps.append((node(n),cap/len(ns)*1e-12))
        self.esd=[node(n) for ref,n in m.pads.items() if ref.startswith('D')]
        self.side=side
    def solve(self,f):
        f=max(float(f),.01);omega=2*math.pi*f;w=1j*omega;n=len(self.nodes)
        # Matrix has fixed sparsity but is reassembled here for clarity/auditability.
        rows=[];cols=[];data=[]
        def shunt(a,y):rows.append(a);cols.append(a);data.append(y)
        def series(a,b,y):
            shunt(a,y);shunt(b,y);rows.extend([a,b]);cols.extend([b,a]);data.extend([-y,-y])
        co=self.corner;scale=co.get('delay_scale',1)
        for e in self.edges:
            a,b=self.nodes[e['a']],self.nodes[e['b']];td=e['td']*1e-12*scale;z=e['z0'];le=e['length']
            if self.reference:
                if e['kind']=='wire' and e['td']>=5:
                    theta=w*td;ys=1/z/np.sinh(theta);yg=1/z*np.tanh(theta/2)
                    series(a,b,ys);shunt(a,yg);shunt(b,yg)
                else:
                    series(a,b,1/(.001+w*z*td));shunt(a,w*td/z/2);shunt(b,w*td/z/2)
                continue
            ll=z*td;cc=td/z
            if e['kind']=='via':
                rr=1.72e-5*le/(math.pi*.15*.018)
            else:
                width=e.get('width',.25);thick=.035 if e.get('layer','top') in ['top','bottom'] else .0152
                rdc=1.72e-5*le/(width*thick)
                delta=1000*math.sqrt(1.72e-8/(math.pi*4*math.pi*1e-7*f))
                rac=max(rdc,1.72e-5*le/(2*delta*(width+thick)))
                rr=rdc+(rac-rdc)*(1+1j)*co.get('loss_scale',1)
            zs=rr+w*ll;yy=w*cc+omega*cc*co.get('tan_delta',.02)
            gamma=np.sqrt(zs*yy);yz=np.sqrt(yy/zs)
            if abs(gamma)<1e-3:
                series(a,b,1/zs);shunt(a,yy/2);shunt(b,yy/2)
            else:
                ys=yz/np.sinh(gamma);yg=yz*np.tanh(gamma/2)
                series(a,b,ys);shunt(a,yg);shunt(b,yg)
        for a,cap in self.extra_caps:shunt(a,w*cap)
        conn_l=0 if self.reference else co.get('connector_L',.3)*1e-9
        series_z=.03+w*conn_l
        if co.get('series_cap_nF'):series_z+=1/(w*co['series_cap_nF']*1e-9)
        series(self.ma,self.cb,1/series_z)
        if not self.reference:
            for a in [self.ma,self.cb]:shunt(a,w*co.get('connector_C',.2)*1e-12/2)
        for a in self.esd:
            cap=co['C'][self.side]*1e-12;lg=co['Lg']*1e-9
            if cap:shunt(a,1/(1/(w*cap)+1+w*lg))
            shunt(a,w*co.get('pad_C',.05)*1e-12)
        rhs=np.zeros(n,dtype=complex)
        if self.port_mode:
            port_z=co.get('port_impedance',50)
            shunt(self.tx,1/port_z);shunt(self.rx,1/port_z);rhs[self.tx]=1/port_z
        else:
            shunt(self.driver,1/1000);series(self.driver,self.tx,1/(w*.5e-9+.001))
            shunt(self.tx,w*.3e-12);shunt(self.rx,1/50+w*co.get('receiver_C',.5)*1e-12)
            rhs[self.driver]=-1
        mat=csc_matrix((data,(rows,cols)),shape=(n,n));v=spsolve(mat,rhs)
        assert np.isfinite(v).all(),(self.m.net,f,'nonfinite solution')
        if self.port_mode:return 2*v[self.rx],2*v[self.tx]-1
        return v[self.rx]
