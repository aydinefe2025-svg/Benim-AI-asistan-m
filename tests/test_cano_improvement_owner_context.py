import unittest
from core.cano_autonomous_improvement import generate_lesson_candidate
class Capture:
    def __init__(self): self.calls=0
    def chat(self,model,system,prompt):
        self.calls+=1
        self.prompt=prompt
        return "Use the requested evidence convention and preserve uncertainty."
class ContextTest(unittest.TestCase):
    def test_owner_task_is_available_without_benchmark_answers(self):
        c=Capture()
        review={"task":"Synthetic owner convention: use UNKNOWN for unavailable measurements.","critique":"The response should be more precise.","revision":"No measurement was available."}
        generate_lesson_candidate(review,client=c,model="fixture")
        self.assertEqual(c.calls,1)
        self.assertIn(review["task"],c.prompt)
        self.assertIn(review["critique"],c.prompt)
        self.assertIn(review["revision"],c.prompt)
    def test_sensitive_owner_task_rejected_before_provider(self):
        c=Capture()
        review={"task":"Synthetic token gsk_"+"a"*24,"critique":"Review evidence.","revision":"No measurement."}
        with self.assertRaises(ValueError):
            generate_lesson_candidate(review,client=c,model="fixture")
        self.assertEqual(c.calls,0)
if __name__=="__main__":unittest.main()
