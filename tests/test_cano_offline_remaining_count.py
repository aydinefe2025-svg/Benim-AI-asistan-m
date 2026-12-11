"""Model-free Turkish count arithmetic, including hundreds."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from core.cano_remaining_count import remaining_count

def task(total, missing, noun="dosyanın", result="dosya"):
    return f"{total} {noun} {missing} eksik. Mevcut {result} sayısını yalnızca sayı olarak yaz."

# Construct canonical test phrases from integer place values, independently
# of the production parser. The oracle is ordinary integer subtraction.
def spelled(n, part=False):
    cardinal = ("sıfır","bir","iki","üç","dört","beş","altı","yedi","sekiz","dokuz")
    suffix = ("sıfırı","biri","ikisi","üçü","dördü","beşi","altısı","yedisi","sekizi","dokuzu")
    tens = ("","on","yirmi","otuz","kırk","elli","altmış","yetmiş","seksen","doksan")
    tens_part = ("","onu","yirmisi","otuzu","kırkı","ellisi","altmışı","yetmişi","sekseni","doksanı")
    h, rest = divmod(n,100)
    t,u = divmod(rest,10)
    words=[]
    if h:
        if h>1:
            words.append(cardinal[h])
        words.append("yüzü" if part and not rest else "yüz")
    if t:
        words.append(tens_part[t] if part and not u else tens[t])
    if u or not n:
        words.append((suffix if part else cardinal)[u])
    return " ".join(words)

class OfflineHundredsTests(unittest.TestCase):
    def test_every_hundred_range_value_both_positions(self):
        for n in range(100,1000):
            self.assertEqual(remaining_count(task(spelled(n),"biri")),n-1,n)
            self.assertEqual(remaining_count(task("999",spelled(n,True))),999-n,n)
    def test_previous_range_and_digits(self):
        for n in range(100):
            self.assertEqual(remaining_count(task(spelled(n),"sıfırı")),n)
            self.assertEqual(remaining_count(task("100",spelled(n,True))),100-n)
        self.assertEqual(remaining_count(task("123456789","123'ü")),123456666)
    def test_noncanonical_or_inconsistent_tasks_abstain(self):
        for total,missing in (("bir yüz","biri"),("sıfır yüz","biri"),
            ("yüz sıfır","biri"),("yüz on sıfır","biri"),("yüz yüz","biri"),
            ("bin","biri"),("yüz","yüz biri"),("iki yüz","iki yüz"),
            ("yüz","bir yüzü"),("yüz","yüz sıfırı")):
            self.assertIsNone(remaining_count(task(total,missing)),(total,missing))
        self.assertIsNone(remaining_count(task("iki yüz","yüzü",result="belge")))
        self.assertIsNone(remaining_count(task("iki yüz","yüzü")+" başka bir talimat"))
    def test_real_agent_routes_without_provider_and_benchmark_excludes(self):
        from core.agent_colony import AgentColony
        from core.benchmark_harness import BenchmarkCase,reject_deterministic_memory_cases
        class NoProvider:
            def chat(self,*args,**kwargs):
                raise AssertionError("provider must not be called")
        prompt=task("dokuz yüz doksan dokuz","iki yüz otuz dördü")
        with TemporaryDirectory() as tmp:
            colony=AgentColony(Path(tmp)/"fixture.sqlite3")
            agent=colony.create_founder("fixture","synthetic")
            before=Path(colony.path).read_bytes()
            result=colony.run(agent,prompt,client=NoProvider(),model="fixture")
            self.assertEqual(result["output"],"765")
            self.assertIs(result["model_called"],False)
            self.assertEqual(result["execution_mode"],"deterministic_arithmetic")
            self.assertEqual(Path(colony.path).read_bytes(),before)
        with self.assertRaisesRegex(ValueError,"deterministic arithmetic"):
            reject_deterministic_memory_cases((BenchmarkCase("fixture",prompt,"765"),))
