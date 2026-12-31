"""Score a replay and decide whether the change may merge."""
from __future__ import annotations

from collections import Counter
from decimal import Decimal
from fractions import Fraction

from .golden import answer_right, digest, judge, points


def score(rows: list[dict], replies: dict[str, dict]) -> dict:
    """Judge every reply. A decision with no reply counts as wrong, so a half-finished run can never pass."""
    pts = points(rows)
    verdicts = {p["id"]: judge(p, replies[p["id"]]) if p["id"] in replies else "no reply" for p in pts}
    kinds: dict[str, list[int]] = {}
    for p in pts:
        k = kinds.setdefault(p["kind"], [0, 0])
        k[0] += verdicts[p["id"]] == "ok"
        k[1] += 1
    ends = [p for p in pts if p["done"] == len(p["trajectory"]["steps"])]
    return {
        "golden": digest(rows), "correct": sum(v == "ok" for v in verdicts.values()), "total": len(pts), "by_kind": kinds,
        "answers": [sum(answer_right(p["trajectory"], replies[p["id"]]["text"]) for p in ends if p["id"] in replies), len(ends)],
        "mistakes": dict(sorted(Counter(v for v in verdicts.values() if v != "ok").items())), "verdicts": verdicts,
    }


def pct(correct: int, total: int) -> Fraction:
    return Fraction(100 * correct, total)


def decide(best: dict | None, new: dict, max_drop: str | float = "2", warn_kind_drop: str | float = "10") -> dict:
    """Compare a score with the best one so far. The drop is in percentage points and must be *more* than the limit to block.

    Exact fractions are used, so a drop of exactly 2 points is never rounded to the wrong side.
    """
    limit, warn = Fraction(Decimal(str(max_drop))), Fraction(Decimal(str(warn_kind_drop)))
    out: dict = {"limit": float(limit), "drop": None, "broken": [], "fixed": [], "warnings": [], "reason": ""}
    if not new["total"]:
        return {**out, "passed": False, "reason": "Nothing was replayed."}
    if new["mistakes"].get("no reply"):
        return {**out, "passed": False, "reason": f"{new['mistakes']['no reply']} decisions have no reply. The replay did not finish."}
    if best is None:
        return {**out, "passed": True, "reason": "There is no baseline yet, so there is nothing to compare with."}
    if best["golden"] != new["golden"]:
        return {**out, "passed": False, "reason": "The baseline was scored on a different golden set. Score the main branch again first."}
    drop = pct(best["correct"], best["total"]) - pct(new["correct"], new["total"])
    out["drop"] = round(float(drop), 2)
    out["broken"] = [i for i, v in new["verdicts"].items() if v != "ok" and best["verdicts"][i] == "ok"]
    out["fixed"] = [i for i, v in new["verdicts"].items() if v == "ok" and best["verdicts"][i] != "ok"]
    for kind, (ok, n) in new["by_kind"].items():
        d = pct(*best["by_kind"][kind]) - pct(ok, n)
        if d > warn:
            out["warnings"].append({"kind": kind, "drop": round(float(d), 1)})
    out["passed"] = drop <= limit
    was, now = (f"{float(pct(s['correct'], s['total'])):.1f}%" for s in (best, new))
    word = f"fell by {float(drop):.1f} points" if drop > 0 else f"rose by {-float(drop):.1f} points" if drop < 0 else "did not change"
    out["reason"] = f"Tool-call accuracy {word} ({was} to {now}). The limit is a {float(limit):g}-point drop."
    return out


def better(best: dict | None, new: dict) -> bool:
    """The baseline only moves up. Otherwise many small drops, each under the limit, could add up unnoticed."""
    return best is None or best["golden"] != new["golden"] or new["correct"] > best["correct"]


def markdown(d: dict, new: dict, best: dict | None) -> str:
    out = [f"## {'✅ Regression gate: passed' if d['passed'] else '⛔ Regression gate: merge blocked'}", "", d["reason"], ""]
    if best and d["drop"] is not None:
        out += ["| Request type | Best | This change |", "|---|---:|---:|"]
        for kind, (ok, n) in new["by_kind"].items():
            b = best["by_kind"][kind][0]
            out.append(f"| {kind.replace('_', ' ')} | {b}/{n} | {'**' if ok < b else ''}{ok}/{n}{'**' if ok < b else ''} |")
        out += [f"| **All tool-call decisions** | **{best['correct']}/{best['total']}** | **{new['correct']}/{new['total']}** |",
                f"| Final answers, given correct steps (not gated) | {best['answers'][0]}/{best['answers'][1]} | {new['answers'][0]}/{new['answers'][1]} |", ""]
    for w in d["warnings"]:
        out.append(f"⚠️ **{w['kind'].replace('_', ' ')}** fell by {w['drop']} points.{' This does not block the merge, but look at it.' if d['passed'] else ''}")
    if d["broken"]:
        out += ["", f"<details><summary>{len(d['broken'])} decisions that were right before and are wrong now</summary>", "", "| Decision | Mistake |", "|---|---|"]
        out += [f"| `{i}` | {new['verdicts'][i]} |" for i in d["broken"][:60]]
        out += ["", "</details>"]
    if d["fixed"]:
        out += ["", f"{len(d['fixed'])} decisions that were wrong before are right now."]
    return "\n".join(out).rstrip() + "\n"
