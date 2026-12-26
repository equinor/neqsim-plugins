"""Check Step 0 routing against the prompt set in fixtures/routing_prompts.json (offline)."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "plugins/neqsim/skills/neqsim"
PROMPTS = json.loads((ROOT / "tests/fixtures/routing_prompts.json").read_text())["prompts"]


def route(prompt):
    result = subprocess.run(
        [sys.executable, "-I", "-S", str(SKILL / "scripts/route.py"), prompt, "--json", "--no-receipt"],
        text=True,
        capture_output=True,
    )
    if result.returncode:
        return None
    ids = set()
    output = json.loads(result.stdout)
    # Only selected workflows get a read command. Candidates are
    # discovery hints and cannot satisfy a specialist handoff.
    selected = [item for item in output["workflows"] if item["role"] == "selected"]
    for item in selected:
        ids.add(item["id"])
        ids.update(skill["id"] for skill in item["required_skills"])
    return ids


class RoutingPrompts(unittest.TestCase):
    def test_study_prompts(self):
        for case in (p for p in PROMPTS if p["class"] == "study"):
            with self.subTest(case["id"]):
                ids = route(case["prompt"])
                self.assertIsNotNone(ids, "no route")
                met = set(case["expect"]) <= ids and not (set(case["forbid"]) & ids)
                if case["status"] == "known_gap":
                    if met:
                        print(f"\n{case['id']}: known gap now met. Mark it `pass`.", file=sys.stderr)
                    continue
                self.assertTrue(
                    met,
                    f"expected {case['expect']}, forbidden {case['forbid']}, got {sorted(ids)}",
                )

    def test_exempt_prompts_do_not_crash(self):
        # Step 0 tells Claude to skip these. Routing them must still not fail loudly.
        for case in (p for p in PROMPTS if p["class"] == "exempt"):
            with self.subTest(case["id"]):
                route(case["prompt"])


if __name__ == "__main__":
    unittest.main()
