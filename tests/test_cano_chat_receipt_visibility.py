"""CANO job receipts with inline code must remain visible in chat."""
import re
import unittest
from pathlib import Path


class ChatReceiptVisibilityTests(unittest.TestCase):
    def test_chat_receipt_with_inline_code_is_not_hidden(self):
        source = (Path(__file__).resolve().parents[1] / "app.py").read_text(
            encoding="utf-8"
        )
        css = "\n".join(re.findall(r"<style>(.*?)</style>", source, re.S))
        self.assertIn("think, .think", css)
        for selectors, declarations in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
            if re.search(r"(?:display\s*:\s*none|visibility\s*:\s*hidden)", declarations):
                self.assertNotRegex(
                    selectors,
                    r"\.stChatMessage\s+p\s*:\s*has\s*\(\s*code\s*\)",
                    "Hiding a whole paragraph containing inline code hides the CANO job receipt.",
                )


if __name__ == "__main__":
    unittest.main()
