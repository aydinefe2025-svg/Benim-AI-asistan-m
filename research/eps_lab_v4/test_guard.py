import unittest
from guard import classify
class GuardTests(unittest.TestCase):
    def test_both_low(self):
        self.assertEqual(classify([80,80],[80,80],[100,100],[100,100]),'BOTH_LOW')
    def test_target_low(self):
        self.assertEqual(classify([80,80],[100,100],[100,100],[100,100]),'TARGET_LOW')
    def test_reference_low(self):
        self.assertEqual(classify([100,100],[80,80],[100,100],[100,100]),'REFERENCE_LOW')
    def test_unavailable(self):
        self.assertEqual(classify([100,100],[100,100],[100,100],[0,100]),'UNAVAILABLE')
    def test_normal(self):
        self.assertEqual(classify([100,100],[100,100],[100,100],[100,100]),'NORMAL')
    def test_total_loss(self):
        self.assertEqual(classify([0,0],[0,0],[100,100],[100,100]),'BOTH_LOW')
if __name__=='__main__':unittest.main()
