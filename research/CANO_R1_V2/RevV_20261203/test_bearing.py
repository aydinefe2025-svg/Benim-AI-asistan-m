from __future__ import annotations
import json, tempfile, unittest
from pathlib import Path
import cadquery as cq
import trimesh
import revV_bearing_carriage as b

class BearingFixtureTests(unittest.TestCase):
 def test_bearing_dimensions(self):self.assertEqual((b.BEARING_ID,b.BEARING_OD,b.BEARING_WIDTH),(5,16,5))
 def test_seat_clearance(self):self.assertAlmostEqual((b.SEAT_BORE_DIAMETER-b.BEARING_OD)/2,.1)
 def test_yaw_outer_lip_not_vanish(self):
  p=b.build_yaw_plate().val()
  self.assertTrue(p.isInside(cq.Vector(7,0,8.5)))
  self.assertFalse(p.isInside(cq.Vector(7,0,11.5)))
 def test_yaw_center_bore_open(self):
  p=b.build_yaw_plate().val()
  for z in (.5,8.9,9.1,13.9):self.assertFalse(p.isInside(cq.Vector(0,0,z)))
 def test_both_bearing_pockets_share_plane(self):
  self.assertEqual(b.bearing_report()['coaxial_yaw_and_motor_bearing_seat_z_interval_mm'],[9.0,14.0])
  self.assertAlmostEqual(b.build_yaw_plate().val().BoundingBox().zmax,14.0)
 def test_motor_bearing_seat(self):
  p=b.sliding_carriage().val()
  self.assertFalse(p.isInside(cq.Vector(7,0,4)))
  self.assertTrue(p.isInside(cq.Vector(7,0,.5)))
 def test_M3_carriage_clearances(self):
  p=b.sliding_carriage().val()
  for x in b.M3_BOLTS_X:self.assertFalse(p.isInside(cq.Vector(x,0,4)))
 def test_plate_two_screw_slots(self):
  c=b.pitch_geometry()['center_distance_exact_mm'];p=b.build_yaw_plate().val()
  for x in b.M3_BOLTS_X:
   for y in (-c-1.4,-c,-c+1.4):self.assertFalse(p.isInside(cq.Vector(x,y,3.5)))
 def test_carriage_web_on_screws(self):self.assertGreater(b.CARRIAGE_W/2-(max(b.M3_BOLTS_X)+b.M3_CLEARANCE_D/2),3)
 def test_bearing_positive(self):self.assertGreater(b.annulus_bearing_envelope().val().Volume(),0)
 def test_no_oem_mount_claim(self):self.assertFalse(b.bearing_report()['motor_spline_pattern_or_servo_mount_present'])
 def test_no_belt_tension_cert(self):self.assertFalse(b.bearing_report()['motor_carriage_clamp_force_calculated'])
 def test_no_robot_power(self):self.assertFalse(b.bearing_report()['robot_power_up_allowed'])
 def test_pocket_3d_scene(self):
  with tempfile.TemporaryDirectory() as t:
   out=Path(t);b.export(out)
   self.assertEqual(len(trimesh.load(out/'BENCH_625_SLIDER_FIT_ASSEMBLY_4_MESHES.glb',force='scene').geometry),4)
   for p in out.glob('*.step'):
    obj=cq.importers.importStep(str(p))
    self.assertEqual(len(obj.solids().vals()),1)
    self.assertGreater(obj.val().Volume(),0)
 def test_proto_seats_are_3d_closed(self):
  with tempfile.TemporaryDirectory() as t:
   out=Path(t);b.export(out)
   for p in out.glob('*.stl'):self.assertTrue(trimesh.load_mesh(p).is_watertight)

if __name__=='__main__':unittest.main()

class ExactBooleanFitTests(unittest.TestCase):
 def test_yaw_bearing_envelope_not_in_plate_solid(self):
  e=b.annulus_bearing_envelope().translate((0,0,9))
  overlap=b.build_yaw_plate().intersect(e).val().Volume()
  self.assertLess(abs(overlap),1e-5)
 def test_carriage_bearing_envelope_not_in_carriage_solid(self):
  e=b.annulus_bearing_envelope().translate((0,0,2))
  overlap=b.sliding_carriage().intersect(e).val().Volume()
  self.assertLess(abs(overlap),1e-5)
 def test_carriage_slide_and_base_no_solid_overlap(self):
  c=b.pitch_geometry()['center_distance_exact_mm']
  a=b.build_yaw_plate()
  for off in (-1.5,0.0,1.5):
   carriage=b.sliding_carriage().translate((0,-c+off,7))
   self.assertLess(abs(a.intersect(carriage).val().Volume()),1e-5)