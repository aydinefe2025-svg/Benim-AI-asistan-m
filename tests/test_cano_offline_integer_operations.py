"""End-to-end local integer operation routing against a real SQLite colony."""
import unittest
import random
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from core.agent_colony import AgentColony
from core.benchmark_harness import BenchmarkCase, reject_deterministic_memory_cases

def prompt(expression):
    return expression + " işleminin sonucunu yalnızca tam sayı olarak yaz."

class Provider:
    def __init__(self):
        self.calls=0
    def chat(self,*args,**kwargs):
        self.calls+=1
        return "fixture fallback"

class OfflineIntegerTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.colony=AgentColony(Path(tmp.name)/"fixture.sqlite3")
        self.agent=self.colony.create_founder("fixture","synthetic")
        self.client=Provider()

    def solve(self,expression,expected):
        original=Path(self.colony.path).read_bytes()
        result=self.colony.run(self.agent,prompt(expression),client=self.client,model="fixture")
        self.assertEqual(result["output"],str(expected),expression)
        self.assertEqual(result.get("execution_mode"),"deterministic_arithmetic")
        self.assertIs(result.get("model_called"),False)
        self.assertEqual(self.client.calls,0)
        self.assertEqual(Path(self.colony.path).read_bytes(),original)

    def test_four_operations_and_exact_signed_division(self):
        for expression,expected in (
            ("14 + 17",31),("9 - 18",-9),("-12 × -5",60),
            ("-17 + 7",-10),("15 * 0",0),("0 / -7",0),
            ("-48 ÷ 6",-8),("72 / -9",-8),("999999999 * 999999999",999999998000000001)):
            with self.subTest(expression=expression):
                self.solve(expression,expected)

    def test_seeded_exact_integer_oracle(self):
        rng=random.Random(137)
        for _ in range(100):
            a,b=(rng.randint(-1000,1000) for _ in range(2))
            for symbol,answer in (("+",a+b),("-",a-b),("*",a*b)):
                self.solve(f"{a} {symbol} {b}",answer)
            divisor=b or 1
            quotient=Fraction(a*divisor,divisor)
            self.solve(f"{a*divisor} / {divisor}",quotient.numerator)

    def test_unsupported_tasks_are_not_claimed_as_local_results(self):
        expressions=("9 / 0","7 / 2","1 + 2 * 3","2 ** 5","(2 + 3)",
                     "1000000000 + 1","1.5 + 2","12,3 + 2","1e3 + 5","x + 2")
        for expression in expressions:
            with self.subTest(expression=expression):
                result=self.colony.run(self.agent,prompt(expression),client=self.client,model="fixture")
                self.assertEqual(result["output"],"fixture fallback")
                self.assertNotEqual(result.get("execution_mode"),"deterministic_arithmetic")
        self.assertEqual(self.client.calls,len(expressions))

    def test_new_local_arithmetic_never_contaminates_memory_score(self):
        for expression in ("2 + 3","4 - 9","2 × 9","18 ÷ 3"):
            with self.subTest(expression=expression):
                with self.assertRaisesRegex(ValueError,"deterministic arithmetic"):
                    reject_deterministic_memory_cases((BenchmarkCase("fixture",prompt(expression),"5"),))
        self.assertEqual(self.client.calls,0)
