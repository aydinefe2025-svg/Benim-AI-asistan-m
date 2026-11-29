import unittest
import numpy as np
from common_loss_calibrated import fit,predict

class CalibratedTest(unittest.TestCase):
    def test_twenty_percent_and_normal(self):
        g=np.full(400,800.); p=np.full(400,1600.)
        b=fit(g,p,p)
        self.assertEqual(predict(b,np.full(4,800.),np.array([1600.,1280.,0.,1280.]),np.array([1600.,1280.,0.,1600.])).tolist(),['NO_COMMON_LOW','COMMON_LOW','COMMON_LOW','NO_COMMON_LOW'])
    def test_unavailable(self):
        g=np.full(400,800.);p=np.full(400,1600.);b=fit(g,p,p)
        self.assertEqual(predict(b,np.array([100.,900.,800.,800.]),np.array([0.,0.,-1.,np.nan]),np.zeros(4)).tolist(),['UNAVAILABLE']*4)
if __name__=='__main__':unittest.main()
