import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CARDS = json.loads((ROOT / "samples/quick.json").read_text(encoding="utf-8"))


def practice(*args, answer=""):
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts/practice.py"), *args],
        input=answer,
        capture_output=True,
        check=True,
        encoding="utf-8",
        timeout=5,
    ).stdout


class PracticeTest(unittest.TestCase):
    def test_reveal(self):
        for card in CARDS:
            with self.subTest(card=card["id"]):
                args = ("--card", card["id"])
                before = practice(*args)
                self.assertIn(card["question"], before)
                self.assertNotIn(card["check"], before)
                after = practice(*args, answer="private reply\n")
                self.assertIn(card["check"], after)
                self.assertNotIn("private reply", after)

    def test_language(self):
        for language in ("hi", "en"):
            output = practice("--language", language)
            self.assertTrue(
                any(
                    card["question"] in output and card["locale"].startswith(language)
                    for card in CARDS
                )
            )
