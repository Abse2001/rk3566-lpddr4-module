import copy
import unittest
from geometry_inputs import apply_pad_moves, apply_placement_moves, translate_via_attachment
from rendered_pads import verify_pad_correspondence

class PlacementPropagation(unittest.TestCase):
    def setUp(self):
        self.pads={'pads':[dict(ref='C127',net=n,layer='bottom',shape='rect',x=19.4549,y=y,w=.4,h=.46) for n,y in [('VCCIO_SD',-16.7149),('GND',-16.0549)]], 'footprintVias':[]}
        self.copper={'_component_moves':{'C127':{'dx':-.03,'dy':0}}}
    def test_rigid_land_and_build_placement_translation(self):
        before=copy.deepcopy(self.pads);out=apply_pad_moves(self.pads,self.copper)
        placement=apply_placement_moves({'C127':dict(x=19.4549,y=-16.3849,rot=270,layer='bottom')},self.copper)
        self.assertEqual(self.pads,before)
        for old,new in zip(before['pads'],out['pads']):
            self.assertAlmostEqual(new['x']-old['x'],placement['C127']['x']-19.4549)
            self.assertEqual({k:new[k] for k in ['y','w','h','net','layer']},{k:old[k] for k in ['y','w','h','net','layer']})
        self.assertEqual(placement['C127']['rot'],270)
    def test_abstract_pad_move_without_rendered_move_is_rejected(self):
        moved=apply_pad_moves(self.pads,self.copper)['pads']
        with self.assertRaises(AssertionError):verify_pad_correspondence(moved,self.pads['pads'])
        self.assertEqual(verify_pad_correspondence(moved,moved)['pads'],2)
    def test_nonlocal_or_chip_moves_are_rejected(self):
        for moves in [{'U1':{'dx':.01,'dy':0}},{'C127':{'dx':.251,'dy':0}},{'C127':{'dx':float('nan'),'dy':0}}]:
            with self.assertRaises(AssertionError):apply_pad_moves(self.pads,{'_component_moves':moves})
    def test_rounded_power_wire_end_follows_via(self):
        via=dict(net='VCC_1V8',x=18.375993,y=-37.85)
        wire=dict(net='VCC_1V8',pts=[dict(x=18.05,y=-37.85),dict(x=18.375993,y=-37.8494938)])
        foreign=dict(net='GND',pts=[dict(x=18.375993,y=-37.85)])
        c=dict(traces=[wire,foreign],vias=[via]);foreign_before=copy.deepcopy(foreign)
        offset=wire['pts'][-1]['y']-via['y']
        affected=translate_via_attachment(c,via,-.005,-.000012)
        self.assertEqual(len(affected),1)
        self.assertAlmostEqual(wire['pts'][-1]['x'],via['x'])
        self.assertAlmostEqual(wire['pts'][-1]['y']-via['y'],offset)
        self.assertEqual(foreign,foreign_before)
        self.assertEqual(wire['pts'][0],dict(x=18.05,y=-37.85))

if __name__=='__main__':unittest.main()
