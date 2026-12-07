"""External numerical acceptance against NIST StRD observed reference data.

The values below are transcribed in original order from the public NIST
ASCII files, not generated from their certified results. The expected
means and sample standard deviations were independently published by NIST.
This is a numerical reproduction, not a new physical experiment.
"""
from decimal import Decimal
import hashlib
import socket
import unittest
from unittest.mock import patch

from core.cano_measurement_csv import summarize_measurements

# https://www.itl.nist.gov/div898/strd/univ/data/Mavro.dat
MAVRO = """2.00180 2.00170 2.00180 2.00190 2.00180 2.00170 2.00150 2.00140 2.00150 2.00150
2.00170 2.00180 2.00180 2.00190 2.00190 2.00210 2.00200 2.00160 2.00140 2.00130
2.00130 2.00150 2.00150 2.00160 2.00150 2.00140 2.00130 2.00140 2.00150 2.00140
2.00150 2.00160 2.00150 2.00160 2.00190 2.00200 2.00200 2.00210 2.00220 2.00230
2.00240 2.00250 2.00270 2.00260 2.00260 2.00260 2.00270 2.00260 2.00250 2.00240"""

# https://www.itl.nist.gov/div898/strd/univ/data/Michelso.dat
MICHELSO = """299.85 299.74 299.90 300.07 299.93 299.85 299.95 299.98 299.98 299.88
300.00 299.98 299.93 299.65 299.76 299.81 300.00 300.00 299.96 299.96
299.96 299.94 299.96 299.94 299.88 299.80 299.85 299.88 299.90 299.84
299.83 299.79 299.81 299.88 299.88 299.83 299.80 299.79 299.76 299.80
299.88 299.88 299.88 299.86 299.72 299.72 299.62 299.86 299.97 299.95
299.88 299.91 299.85 299.87 299.84 299.84 299.85 299.84 299.84 299.84
299.89 299.81 299.81 299.82 299.80 299.77 299.76 299.74 299.75 299.76
299.91 299.92 299.89 299.86 299.88 299.72 299.84 299.85 299.85 299.78
299.89 299.84 299.78 299.81 299.76 299.81 299.79 299.81 299.82 299.85
299.87 299.87 299.81 299.74 299.81 299.94 299.95 299.80 299.81 299.87"""

CASES = (
    ("Mavro", MAVRO, "transmittance", 50, "2.00185600000000", "0.000429123454003053"),
    ("Michelso", MICHELSO, "Mm/s", 100, "299.852400000000", "0.0790105478190518"),
)

def csv_bytes(values, unit):
    return ("value,unit\n" + "\n".join(v + "," + unit for v in values) + "\n").encode("ascii")

class NistMeasurementAcceptance(unittest.TestCase):
    def test_observed_data_reproduce_published_mean_and_sample_sd(self):
        quantum = Decimal("0.000000000001")
        for name, series, unit, count, mean, sd in CASES:
            with self.subTest(dataset=name), patch.object(socket, "socket", side_effect=AssertionError("network")):
                raw = csv_bytes(series.split(), unit)
                receipt = summarize_measurements(raw)
                self.assertEqual(receipt["count"], count)
                self.assertEqual(Decimal(receipt["mean"]), Decimal(mean).quantize(quantum))
                self.assertEqual(Decimal(receipt["sample_stddev"]), Decimal(sd).quantize(quantum))
                self.assertEqual(receipt["input_sha256"], hashlib.sha256(raw).hexdigest())
                self.assertEqual(receipt["provider_calls"], 0)
                print("NIST_REFERENCE_PASS", name, count, receipt["mean"], receipt["sample_stddev"],
                      receipt["input_sha256"], flush=True)

    def test_corrupted_observation_does_not_match_external_reference(self):
        for name, series, unit, count, mean, sd in CASES:
            with self.subTest(dataset=name):
                values = series.split()
                original = csv_bytes(values, unit)
                values[0] = str(Decimal(values[0]) + Decimal("0.1"))
                altered = csv_bytes(values, unit)
                receipt = summarize_measurements(altered)
                self.assertEqual(receipt["count"], count)
                self.assertNotEqual(Decimal(receipt["mean"]), Decimal(mean))
                self.assertNotEqual(receipt["input_sha256"], hashlib.sha256(original).hexdigest())
