"""Offline handoff consistency checks. No application or provider calls."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


def require(condition, message):
    if not condition:
        raise ValueError(message)


for path in ["README.md", "AGENTS.md", "prompts/README.md", "docs/STATUS.md"]:
    require(read(path).strip(), path)
for link in re.findall(r"\]\(([^)]+)\)", read("README.md")):
    if link.startswith(("http://", "https://")):
        continue
    require((ROOT / link.replace("%20", " ")).is_file(), link)
for folder in [
    "api",
    "domain",
    "services",
    "providers/fake",
    "providers/sarvam",
    "storage",
    "worker",
]:
    require((ROOT / "src/book_adalat" / folder).is_dir(), folder)
for folder in ["unit", "integration", "contract", "e2e", "fixtures", "live"]:
    require((ROOT / "tests" / folder).is_dir(), folder)
for i in range(7):
    require(f"## B{i} " in read("docs/BUILD.md"), f"B{i}")
for sample in [
    json.loads(read("samples/trial.json")),
    json.loads(read("docs/API.md").split("```json")[-1].split("```")[0]),
]:
    lines = {row["id"]: row["text"] for row in sample["evidence"]}
    require(len(lines) == len(sample["evidence"]), "duplicate line")
    charge = sample["charge"]
    require(lines[charge["line_id"]] == charge["quote"], "charge citation")
    if "verdict" in sample:
        v = sample["verdict"]
        require(lines[v["missed_id"]] == v["missed_quote"], "verdict citation")
        require(sum(v[k] for k in ("relevance", "evidence", "reasoning")) == v["total"], "score")
rows = json.loads(read("eval/defences.json"))
require([r["id"] for r in rows] == list(range(1, 16)), "evaluation IDs")
require(len({r["text"] for r in rows}) == 15, "duplicate defence")
for row in rows:
    require(0 <= row["min"] <= row["max"] <= 10, row["id"])
require("SARVAM_API_KEY=\n" in read(".env.example"), "example key")
cards = json.loads(read("samples/quick.json"))
require(len({card["id"] for card in cards}) == len(cards) >= 6, "starter IDs")
require({card["locale"] for card in cards} == {"en-IN", "hi-IN"}, "starter locales")
for card in cards:
    require(all(card[field].strip() for field in ("text", "question", "check")), card["id"])
    require(card["line_id"] == "L1" and len(card["text"]) >= 40, "starter evidence")
    require(card["mode"] != "fiction" or card["subject"] in card["text"], "fiction")
for route in ("POST /cases/quick", "POST C/answer"):
    require(route in read("docs/API.md") and route in read("docs/BUILD.md"), route)
for rubric in ("reflection_v1", "passage_v1"):
    require(rubric in read("docs/API.md") and rubric in read("prompts/README.md"), rubric)
print("PASS: starter cards, routes and rubrics")
print("PASS: handoff links, folders, milestones, citations, example score and 15 bands")
