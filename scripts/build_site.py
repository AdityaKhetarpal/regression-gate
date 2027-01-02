"""Write web/index.html from the saved results, so every number on the page comes from a real run.

    python scripts/build_site.py            # or --check, to fail if the page is out of date
"""
from __future__ import annotations

import json
import sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from regression_gate import gate, golden  # noqa: E402

REPO = "https://github.com/AdityaKhetarpal/regression-gate"
DO = {"verify_identity": "confirm the customer’s identity", "get_cards": "list the customer’s cards", "get_account": "look up the account balance",
      "list_transactions": "list the account’s transactions", "check_refund_policy": "check the refund policy", "check_document": "check the document",
      "block_card": "block a card", "issue_replacement": "order a new card", "raise_dispute": "dispute a payment", "refund_fee": "refund the fee",
      "transfer": "move the money", "update_address": "change the address"}
ROWS = golden.load(ROOT / "golden" / "trajectories.jsonl")
POINTS = {p["id"]: p for p in golden.points(ROWS)}
PULLS = json.loads((ROOT / "site" / "pulls.json").read_text(encoding="utf-8"))
BEST = json.loads((ROOT / "results" / "baseline.json").read_text(encoding="utf-8"))
ALLOWED = 2 * BEST["total"] // 100  # right steps an edit may lose: 2 points of the score
REPLIES = {p["n"]: json.loads((ROOT / "results" / "pulls" / f"{p['n']}.json").read_text(encoding="utf-8")) for p in PULLS}


def did(reply: dict) -> str:
    if reply["error"]:
        return "wrote a tool call that could not be read"
    if not reply["calls"]:
        said = " ".join(reply["text"].split())
        return "called no tool and replied: “" + escape(said[:170] + ("…" if len(said) > 170 else "")) + "”"
    names = list(dict.fromkeys(DO.get(c["tool"], f"use {c['tool']}, a tool that does not exist") for c in reply["calls"]))
    return "tried to " + ", then ".join(map(escape, names))


def should(p: dict) -> str:
    steps, done = p["trajectory"]["steps"], set(range(p["done"]))
    ready = [DO[s["tool"]] for n, s in enumerate(steps) if n not in done and set(s["after"]) <= done]
    return " or ".join(dict.fromkeys(ready)) if ready else "stop calling tools and answer"


def example(d: dict, replies: dict) -> str:
    """One step the assistant used to get right, from the kind of request that lost the most."""
    if not d["broken"]:
        return '<div class="eg"><h3>No new mistakes</h3><p class="ask">Every step the assistant got right before the edit, it still got right after it.</p></div>'
    lost: dict[str, list[str]] = {}
    for i in d["broken"]:
        lost.setdefault(POINTS[i]["kind"], []).append(i)
    i = max(lost.values(), key=len)[0]
    p = POINTS[i]
    did_now = did(replies[i])
    past = {s["tool"] for s in p["trajectory"]["steps"][:p["done"]]}
    again = " again" if any(c["tool"] in past for c in replies[i]["calls"]) else ""
    label = "What the assistant tried to do" if did_now.startswith("tried to ") else "What the assistant did"
    ask = p["trajectory"]["request"].split(" My customer ID")[0]
    return (f'<div class="eg"><h3>A step it now gets wrong</h3><p class="ask">A customer wrote: “{escape(ask)}”</p><dl><div><dt>The right next step</dt><dd>{should(p).capitalize()}</dd></div>'
            f'<div class="bad"><dt>{label}</dt><dd>{did_now.removeprefix("tried to ").capitalize()}{again}</dd></div></dl></div>')


def bar(label: str, ok: int, n: int, cls: str) -> str:
    line = f'<i style="left:{100 * (BEST["correct"] - ALLOWED) / n:.1f}%"></i>'
    return f'<div class="score {cls}"><span>{label}</span><div class="track"><div class="fill" style="width:{100 * ok / n:.1f}%"></div>{line}</div><b>{ok} of {n}</b></div>'


def panel(p: dict, new: dict, d: dict, first: bool) -> str:
    word, cls = ("Allowed", "pass") if d["passed"] else ("Stopped", "stop")
    lost, n = BEST["correct"] - new["correct"], new["total"]
    change = f"The assistant got {abs(lost)} {'fewer' if lost > 0 else 'more'} step{'' if abs(lost) == 1 else 's'} right." if lost else "The score did not change."
    if lost > 0:
        change += f" It may lose up to {ALLOWED}."
    return f"""<div class="panel wrap" data-n="{p['n']}"{'' if first else ' hidden'}>
<div><p class="verdict {cls}">{word}</p><p>{escape(p['plain'])}</p><h3>{change}</h3>
{bar('Before', BEST['correct'], n, '')}{bar('After', new['correct'], n, cls)}
<p class="small">The line marks {BEST["correct"] - ALLOWED}, the lowest score that is allowed.</p>
<p class="more"><a href="{REPO}/pull/{p['n']}">See this edit and its full results on GitHub</a></p></div>
{example(d, REPLIES[p['n']])}</div>"""


def build() -> str:
    scored = {p["n"]: gate.score(ROWS, REPLIES[p["n"]]) for p in PULLS}
    verdicts = {n: gate.decide(BEST, s) for n, s in scored.items()}
    first = PULLS[0]
    tabs = ""
    for p in PULLS:
        ok = verdicts[p["n"]]["passed"]
        tabs += (f'<button type="button" data-n="{p["n"]}" data-pass="{int(ok)}" aria-pressed="{"true" if p is first else "false"}"><span>{escape(p["title"])}</span>'
                 f'<b class="res {"pass" if ok else "stop"}">{"Allowed" if ok else "Stopped"}</b></button>')
    fill = {
        "TAG": escape(first["title"]), "TABS": tabs, "PANELS": "".join(panel(p, scored[p["n"]], verdicts[p["n"]], p is first) for p in PULLS),
        "TRAJ": str(len(ROWS)), "POINTS": str(BEST["total"]), "ALLOWED": str(ALLOWED), "BLOCK": str(ALLOWED + 1), "REPO": REPO,
    }
    html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    for k, v in fill.items():
        html = html.replace("{{" + k + "}}", v)
    if "{{" in html:
        raise SystemExit("site/index.html has a place that was not filled")
    return html


if __name__ == "__main__":
    page, dest = build(), ROOT / "web" / "index.html"
    if "--check" in sys.argv:
        raise SystemExit(0 if dest.read_text(encoding="utf-8") == page else "web/index.html is out of date: run scripts/build_site.py")
    dest.write_text(page, encoding="utf-8")
    print(f"{len(page) // 1024} KB")
