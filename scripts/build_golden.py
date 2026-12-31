"""Write golden/trajectories.jsonl from Stepgrade's 48 bank requests and their hand-written correct runs.

    pip install -e ".[golden]" && python scripts/build_golden.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from stepgrade.bank import apply
from stepgrade.grader import grade, record
from stepgrade.tasks import build_tasks

OUT = Path(__file__).resolve().parents[1] / "golden" / "trajectories.jsonl"


def build() -> str:
    lines = []
    for t in build_tasks(6):
        run = record(t["state"], [(p["tool"], p["args"]) for p in t["plan"]], t["answer"])
        if not grade(t, run)["passed"]:
            raise SystemExit(f"{t['id']}: the golden run does not pass Stepgrade")
        state, steps = t["state"], []
        for p in t["plan"]:
            state, result = apply(state, p["tool"], p["args"])
            steps.append({"tool": p["tool"], "args": p["args"], "after": p["after"], "result": result})
        ask = f"{t['message']}\n\nFinish with 'Answer: ' followed by {t['answer_format']}."
        lines.append(json.dumps({"id": t["id"], "kind": t["kind"], "request": ask, "steps": steps, "answer": t["answer"]}, ensure_ascii=False))
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    text = build()
    if "--check" in sys.argv:
        raise SystemExit(0 if OUT.read_text(encoding="utf-8") == text else "golden/trajectories.jsonl is out of date")
    OUT.write_text(text, encoding="utf-8")
    print(f"{len(text.splitlines())} trajectories")
