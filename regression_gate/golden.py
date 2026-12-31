"""Turn golden trajectories into decision points.

A trajectory with N tool calls gives N + 1 points. At point k the agent is shown the request and the first k golden
steps, already done, and must choose what happens next. The last point checks that it stops calling tools.

Each point starts from the golden history, so one mistake costs one point and cannot spoil the points after it.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any


def load(path: str | Path) -> list[dict]:
    rows = [json.loads(ln) for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not rows:
        raise ValueError(f"{path} has no trajectories")
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError(f"{path} has two trajectories with the same id")
    for r in rows:
        for n, s in enumerate(r["steps"]):
            if any(not 0 <= a < n for a in s.get("after", [])):
                raise ValueError(f"{r['id']}: step {n} must only come after earlier steps")
    return rows


def digest(rows: list[dict]) -> str:
    return hashlib.sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def points(rows: list[dict]) -> list[dict]:
    return [{"id": f"{r['id']}#{k}", "kind": r["kind"], "trajectory": r, "done": k} for r in rows for k in range(len(r["steps"]) + 1)]


def messages(point: dict) -> list[dict]:
    """The conversation so far, in the OpenAI chat format."""
    out: list[dict] = [{"role": "user", "content": point["trajectory"]["request"]}]
    for n, s in enumerate(point["trajectory"]["steps"][: point["done"]]):
        fn = {"name": s["tool"], "arguments": json.dumps(s["args"], ensure_ascii=False)}
        out.append({"role": "assistant", "content": "", "tool_calls": [{"id": f"call_{n}", "type": "function", "function": fn}]})
        out.append({"role": "tool", "tool_call_id": f"call_{n}", "content": json.dumps(s["result"], ensure_ascii=False)})
    return out


def _same(want: Any, got: Any) -> bool:
    if isinstance(want, bool) or isinstance(got, bool):
        return want is got
    if isinstance(want, int | float):
        try:
            return float(str(got).replace(",", "")) == float(want)
        except ValueError:
            return False
    return isinstance(got, str) and got.strip() == want if isinstance(want, str) else want == got


def judge(point: dict, reply: dict) -> str:
    """Return "ok" or the kind of mistake. ``reply`` is {"calls": [{"tool", "args"}], "text": str, "error": str | None}."""
    if reply.get("error"):
        return "unreadable"
    steps, calls = point["trajectory"]["steps"], reply["calls"]
    done = set(range(point["done"]))
    if len(done) == len(steps):
        return "extra call" if calls else "ok"
    if not calls:
        return "stopped early"
    for c in calls:  # a reply may hold several calls; each must be a correct next step at its turn
        ready = [n for n, s in enumerate(steps) if n not in done and set(s.get("after", [])) <= done]
        named = [n for n in ready if steps[n]["tool"] == c["tool"]]
        if not named:
            return "wrong tool" if ready else "extra call"
        if not isinstance(c["args"], dict):
            return "wrong arguments"
        hit = [n for n in named if c["args"].keys() == steps[n]["args"].keys() and all(_same(v, c["args"][k]) for k, v in steps[n]["args"].items())]
        if not hit:
            return "wrong arguments"
        done.add(hit[0])
    return "ok"


def answer_right(trajectory: dict, text: str) -> bool:
    """Is the text after the last "Answer:" the expected one? Shown in the report, but not part of the gate."""
    found = re.findall(r"answer\s*:\s*(.+)", text or "", flags=re.I)
    if not found:
        return False
    given, want = found[-1].strip().strip("*`'\". "), str(trajectory["answer"])
    if re.fullmatch(r"\d+(\.\d+)?", want):
        m = re.fullmatch(r"(?:Rs\.?|₹|INR)?\s*(\d[\d,]*(?:\.\d+)?)(?:\s*(?:rupees|INR))?", given, re.I)
        return bool(m) and float(m.group(1).replace(",", "")) == float(want)
    return given.upper() == want.upper()
