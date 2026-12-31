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
KIND = {"lost_card": "Lost card", "fraud_dispute": "Payment they did not make", "fee_refund": "Fee refund, allowed", "fee_refund_denied": "Fee refund, not allowed",
        "transfer": "Transfer", "transfer_short": "Transfer, not enough money", "address_change": "Change of address", "balance_check": "Balance check"}
DO = {"verify_identity": "confirm the customer's identity", "get_cards": "list the customer's cards", "get_account": "look up the account balance",
      "list_transactions": "list the account's transactions", "check_refund_policy": "check the refund policy", "check_document": "check the document",
      "block_card": "block a card", "issue_replacement": "order a new card", "raise_dispute": "dispute a payment", "refund_fee": "refund the fee",
      "transfer": "move the money", "update_address": "change the address"}
ROWS = golden.load(ROOT / "golden" / "trajectories.jsonl")
POINTS = {p["id"]: p for p in golden.points(ROWS)}
PULLS = json.loads((ROOT / "site" / "pulls.json").read_text(encoding="utf-8"))
BEST = json.loads((ROOT / "results" / "baseline.json").read_text(encoding="utf-8"))
REPLIES = {p["n"]: json.loads((ROOT / "results" / "pulls" / f"{p['n']}.json").read_text(encoding="utf-8")) for p in PULLS}


def pc(ok: int, n: int) -> str:
    return f"{100 * ok / n:.1f}%"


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


def examples(new: dict, d: dict, replies: dict) -> str:
    """One newly broken decision from each of the request types that lost the most."""
    lost: dict[str, list[str]] = {}
    for i in d["broken"]:
        lost.setdefault(POINTS[i]["kind"], []).append(i)
    out, seen = [], set()
    for _, ids in sorted(lost.items(), key=lambda kv: -len(kv[1])):
        p = POINTS[ids[0]]
        story = (should(p), did(replies[ids[0]]))
        if story in seen or len(out) == 3:
            continue
        seen.add(story)
        ask = p["trajectory"]["request"].split(" My customer ID")[0]
        so_far = f"After {p['done']} correct step{'s' if p['done'] != 1 else ''}" if p["done"] else "At the first step"
        out.append(f'<div class="eg"><p>“{escape(ask)}”</p><p class="muted">{so_far}, the agent should {should(p)}.</p><p><b>Instead it {did(replies[ids[0]])}.</b></p></div>')
    return "".join(out)


def panel(p: dict, new: dict, d: dict, first: bool) -> str:
    word, cls = ("Can merge", "pass") if d["passed"] else ("Merge blocked", "stop")
    diff = "".join(f'<li class="{"del" if ln[0] == "-" else "add"}">{escape(ln[1:].strip())}</li>' for ln in p["diff"])
    rows = "".join(
        f'<tr{" class=worse" if ok < BEST["by_kind"][k][0] else ""}><th scope="row">{KIND[k]}</th><td class="n">{BEST["by_kind"][k][0]} of {n}</td><td class="n">{ok} of {n}</td></tr>'
        for k, (ok, n) in new["by_kind"].items())
    eg = examples(new, d, REPLIES[p["n"]])
    broke = f'<h3>Steps it used to get right</h3>{eg}' if eg else "<h3>Nothing got worse</h3><p>Every step that was right before is still right.</p>"
    return f"""<div class="panel wrap" data-n="{p['n']}"{'' if first else ' hidden'}>
<div><p class="verdict num {cls}">{word}</p><p>{escape(p['plain'])}</p>
<div class="scores"><div><span class="num">{pc(BEST['correct'], BEST['total'])}</span>right steps before</div><div><span class="num">{pc(new['correct'], new['total'])}</span>right steps after</div></div>
<h3>The change</h3><ul class="diff">{diff}</ul><p><a href="{REPO}/pull/{p['n']}">See pull request {p['n']} on GitHub</a></p></div>
<div><table class="rows"><thead><tr><th scope="col">Right steps by request</th><th scope="col" class="n">Before</th><th scope="col" class="n">After</th></tr></thead><tbody>{rows}</tbody></table>
<div style="margin-top:36px">{broke}</div></div></div>"""


def climb(cls: str, w: int, h: int, size: int) -> str:
    """Illustration: a score that falls 1.5 points at each merge, against the lowest score that may merge."""
    top, unit = size * 2.4, (h - size * 3.4) / 7.5
    pts = [(20 + n * (w - 40) / 5, top + 1.5 * n * unit) for n in range(6)]
    line = top + 2 * unit
    dots = "".join(f'<circle cx="{a:.0f}" cy="{b:.0f}" r="{size // 2}" fill="{"#1c56d9" if n < 2 else "#c8281a"}"/>' for n, (a, b) in enumerate(pts))
    path = " ".join(f"{a:.0f},{b:.0f}" for a, b in pts)
    return f"""<svg class="{cls}" viewBox="0 0 {w} {h}" role="img" aria-label="Six merges, each 1.5 points worse than the one before. From the third on, the score is more than 2 points below the best and the merge is blocked."><path d="M10 {line:.0f}H{w - 10}" stroke="#c8281a" stroke-width="3" stroke-dasharray="10 8"/><polyline fill="none" stroke="#10204d" stroke-width="3" points="{path}"/>{dots}<g fill="#10204d" font-size="{size}" font-weight="650"><text x="10" y="{size + 2}">Best score: 95%</text><text x="{w - 10}" y="{line - size * .6:.0f}" text-anchor="end">Lowest allowed: 93%</text><text x="10" y="{h - size * .5:.0f}">Red: blocked</text></g></svg>"""


def build() -> str:
    scored = {p["n"]: gate.score(ROWS, REPLIES[p["n"]]) for p in PULLS}
    verdicts = {n: gate.decide(BEST, s) for n, s in scored.items()}
    first = next(p for p in PULLS if not verdicts[p["n"]]["passed"])
    tabs = "".join(
        f'<button type="button" data-n="{p["n"]}" data-pass="{int(verdicts[p["n"]]["passed"])}" aria-pressed="{"true" if p is first else "false"}"><span>{escape(p["title"])}</span>'
        f'<b class="res {"pass" if verdicts[p["n"]]["passed"] else "stop"}">{"Can merge" if verdicts[p["n"]]["passed"] else "Blocked"}</b></button>' for p in PULLS)
    most = max(max(BEST["correct"] - s["correct"], 0) for s in scored.values()) or 1
    out = ""
    for p in PULLS:
        lost, ok = BEST["correct"] - scored[p["n"]]["correct"], verdicts[p["n"]]["passed"]
        change = f"{abs(100 * lost / BEST['total']):.1f} points {'lower' if lost > 0 else 'higher'}" if lost else "no change"
        out += (f'<li class="{"" if ok else "stop"}" data-lost="{lost}" data-total="{BEST["total"]}"><div class="lab"><span>{escape(p["title"])}</span><span>{change}</span></div>'
                f'<div class="track"><div class="fill" style="width:{100 * max(lost, 0) / most:.1f}%"></div></div><b class="res {"pass" if ok else "stop"}">{"Can merge" if ok else "Blocked"}</b></li>')
    blocked = sum(not v["passed"] for v in verdicts.values())
    fill = {
        "TAG": escape(first["title"]), "TABS": tabs, "PANELS": "".join(panel(p, scored[p["n"]], verdicts[p["n"]], p is first) for p in PULLS), "OUT": out, "CLIMB": climb("wide", 1100, 330, 21) + climb("tall", 360, 330, 17),
        "BLOCKED": str(blocked), "PULLS": str(len(PULLS)), "TRAJ": str(len(ROWS)), "POINTS": str(BEST["total"]), "REPO": REPO, "BEST": pc(BEST["correct"], BEST["total"]),
    }
    html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    for k, v in fill.items():
        html = html.replace("{{" + k + "}}", v)
    if "{{" in html.replace("${{", ""):
        raise SystemExit("site/index.html has a place that was not filled")
    return html


if __name__ == "__main__":
    page, dest = build(), ROOT / "web" / "index.html"
    if "--check" in sys.argv:
        raise SystemExit(0 if dest.read_text(encoding="utf-8") == page else "web/index.html is out of date: run scripts/build_site.py")
    dest.write_text(page, encoding="utf-8")
    print(f"{len(page) // 1024} KB")
