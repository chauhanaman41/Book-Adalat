"""A private, offline reading exercise. No model, storage or network required."""

import argparse
import json
import random
import sys
from pathlib import Path


def main():
    path = Path(__file__).resolve().parents[1] / "samples" / "quick.json"
    cards = json.loads(path.read_text(encoding="utf-8"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--card", choices=[card["id"] for card in cards])
    parser.add_argument("--language", choices=["en", "hi"], default="en")
    args = parser.parse_args()
    if args.card:
        cards = [card for card in cards if card["id"] == args.card]
    else:
        cards = [card for card in cards if card["locale"].startswith(args.language)]
        random.shuffle(cards)
    print("Book Adalat | Offline self-check | No AI grading or saved answers")
    for index, card in enumerate(cards):
        print("\n" + card["text"] + "\n\n" + card["question"])
        input("Answer in your own words, then press Enter to compare. ")
        print("\nOne possible answer:", card["check"])
        if index + 1 < len(cards) and input("\nAnother case? [y/N] ").lower() != "y":
            break


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print()
