"""Command line: python -m regression_gate {replay,check,promote}"""
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

from . import gate, golden
from .replay import load_agent, load_recordings, replay, save_recordings


def _read(path: str | None) -> dict | None:
    return json.loads(Path(path).read_text(encoding="utf-8")) if path and Path(path).exists() else None


def _write(path: str | Path, obj: dict) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="regression_gate")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("replay", help="ask the agent for its next step at every decision point")
    p.add_argument("--agent", default="agent")
    p.add_argument("--golden", default="golden/trajectories.jsonl")
    p.add_argument("--recordings", help="recorded replies to reuse")
    p.add_argument("--shard", default="0/1", help="k/n: replay every n-th trajectory, starting at k")
    p.add_argument("--out", default="out", help="folder for the replies and the recordings used")
    p = sub.add_parser("check", help="score the replies and compare them with the baseline")
    p.add_argument("--golden", default="golden/trajectories.jsonl")
    p.add_argument("--replies", default="out", help="folder with one or more replies-*.json")
    p.add_argument("--baseline", help="best score so far")
    p.add_argument("--max-drop", default="2", help="largest allowed drop, in percentage points")
    p.add_argument("--score", default="out/score.json", help="where to write the score")
    p.add_argument("--summary", default=os.environ.get("GITHUB_STEP_SUMMARY"), help="also append the report to this file")
    p.add_argument("--comment", help="also write the report to this file")
    p = sub.add_parser("promote", help="raise the baseline if this score beats it")
    p.add_argument("--score", default="out/score.json")
    p.add_argument("--baseline", required=True)
    p.add_argument("--history", required=True)
    p.add_argument("--commit", default=os.environ.get("GITHUB_SHA", ""))
    p.add_argument("--max-drop", default="2", help="exit with 1 if this score is further below the baseline than this")
    p.add_argument("--accept-lower", default="", metavar="REASON", help="lower the baseline on purpose, and record why")
    a = ap.parse_args(argv)

    if a.cmd == "replay":
        k, n = map(int, a.shard.split("/"))
        if not 0 <= k < n:
            ap.error("--shard must be k/n with 0 <= k < n")
        pts = golden.points(golden.load(a.golden)[k::n])
        replies, used = replay(load_agent(a.agent), pts, load_recordings(a.recordings))
        _write(Path(a.out) / f"replies-{k}of{n}.json", replies)
        save_recordings(Path(a.out) / f"recordings-{k}of{n}.jsonl", used)
        return 0

    if a.cmd == "check":
        replies: dict = {}
        for f in sorted(Path(a.replies).rglob("replies-*.json")):
            replies.update(_read(str(f)) or {})
        new, best = gate.score(golden.load(a.golden), replies), _read(a.baseline)
        d = gate.decide(best, new, a.max_drop)
        report = gate.markdown(d, new, best)
        _write(a.score, new)
        if a.summary:
            with open(a.summary, "a", encoding="utf-8") as f:
                f.write(report)
        if a.comment:
            Path(a.comment).write_text(report, encoding="utf-8")
        print(report)
        return 0 if d["passed"] else 1

    new, best = _read(a.score), _read(a.baseline)
    if new is None or not new["total"] or new["mistakes"].get("no reply"):
        raise SystemExit("There is no complete score to save.")
    up = gate.better(best, new)
    too_low = not up and not a.accept_lower and not gate.decide(best, new, a.max_drop)["passed"]
    if up or a.accept_lower:
        _write(a.baseline, {**new, "commit": a.commit})
    line = {"date": time.strftime("%Y-%m-%d"), "commit": a.commit, "correct": new["correct"], "total": new["total"], "golden": new["golden"],
            "baseline_moved": up or bool(a.accept_lower), "accepted_because": a.accept_lower or None}
    Path(a.history).parent.mkdir(parents=True, exist_ok=True)
    with open(a.history, "a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
    print("Baseline raised." if up else "Baseline lowered on purpose." if a.accept_lower else "Baseline kept: this score does not beat it.")
    if too_low:
        print("::error::This branch is below the limit. Revert the change, or accept the lower score with a reason.")
    return int(too_low)


if __name__ == "__main__":
    raise SystemExit(main())
