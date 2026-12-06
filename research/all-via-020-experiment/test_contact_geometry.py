"""Validate LP contact regions against actual copper geometry, not point bins."""
import math,unittest
from scipy.optimize import linprog
from shapely.geometry import Point,box
from contact_geometry import contact_halfplanes

class ContactGeometry(unittest.TestCase):
    def test_legacy_diagonal_gap_is_rejected(self):
        p=dict(shape='rect',w=.4,h=.46);r=.119;x,y=.319,.349
        self.assertLessEqual(x,p['w']/2+r+1e-12)
        self.assertLessEqual(y,p['h']/2+r+1e-12)
        self.assertGreater(Point(x,y).distance(box(-.2,-.23,.2,.23)),.125)
        self.assertTrue(any(nx*x+ny*y>b+1e-9 for nx,ny,b in contact_halfplanes(p,r)))
    def test_every_extreme_point_keeps_real_contact(self):
        r=.119
        for p in [dict(shape='rect',w=.4,h=.46),dict(shape='circle',w=.22,h=.22)]:
            hs=list(contact_halfplanes(p,r));A=[[x,y] for x,y,b in hs];B=[b for x,y,b in hs]
            for i in range(64):
                a=i*2*math.pi/64;s=linprog([-math.cos(a),-math.sin(a)],A_ub=A,b_ub=B,bounds=[(None,None)]*2,method='highs');self.assertTrue(s.success)
                x,y=s.x
                d=max(0,math.hypot(x,y)-p['w']/2) if p['shape']=='circle' else Point(x,y).distance(box(-p['w']/2,-p['h']/2,p['w']/2,p['h']/2))
                self.assertLessEqual(d,r+1e-8)
if __name__=='__main__':unittest.main()
