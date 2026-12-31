import copy
import json
from pathlib import Path

import pytest

from regression_gate import gate, golden
from regression_gate.__main__ import main
from regression_gate.replay import key, load_agent, parse, replay, request

ROOT = Path(__file__).resolve().parents[1]
ROWS = golden.load(ROOT / "golden" / "trajectories.jsonl")
POINTS = golden.points(ROWS)
AGENT = load_agent(ROOT / "agent")


def say(*calls, text=""):
    return {"calls": [{"tool": t, "args": a} for t, a in calls], "text": text, "error": None}


def perfect(p):
    t = p["trajectory"]
    if p["done"] == len(t["steps"]):
        return say(text=f"Done.\nAnswer: {t['answer']}")
    s = t["steps"][p["done"]]
    return say((s["tool"], s["args"]))


def replies(wrong=()):
    """A perfect agent, except that it stays silent or calls a made-up tool at the given points."""
    return {p["id"]: say(("nonsense", {})) if p["id"] in wrong else perfect(p) for p in POINTS}


def at(point_id):
    return next(p for p in POINTS if p["id"] == point_id)


# ---------------------------------------------------------------- the golden set

def test_every_golden_step_is_a_decision_plus_one_to_stop():
    assert len(ROWS) == 48 and len(POINTS) == 210 == sum(len(r["steps"]) + 1 for r in ROWS)


def test_messages_show_only_the_steps_already_done():
    p = at("fraud_dispute-00#2")
    roles = [m["role"] for m in golden.messages(p)]
    assert roles == ["user", "assistant", "tool", "assistant", "tool"]


def test_load_rejects_duplicates_and_impossible_order(tmp_path):
    f = tmp_path / "g.jsonl"
    f.write_text(json.dumps(ROWS[0]) + "\n" + json.dumps(ROWS[0]) + "\n")
    with pytest.raises(ValueError, match="same id"):
        golden.load(f)
    bad = copy.deepcopy(ROWS[0])
    bad["steps"][0]["after"] = [2]
    f.write_text(json.dumps(bad) + "\n")
    with pytest.raises(ValueError, match="earlier steps"):
        golden.load(f)
    f.write_text("")
    with pytest.raises(ValueError, match="no trajectories"):
        golden.load(f)


# ---------------------------------------------------------------- judging one decision

def test_golden_replies_are_all_right():
    assert all(golden.judge(p, perfect(p)) == "ok" for p in POINTS)


def test_independent_steps_may_come_in_either_order():
    p = at("fraud_dispute-00#1")  # identity is confirmed; cards and transactions can be looked up in any order
    steps = p["trajectory"]["steps"]
    assert golden.judge(p, say((steps[1]["tool"], steps[1]["args"]))) == "ok"
    assert golden.judge(p, say((steps[2]["tool"], steps[2]["args"]))) == "ok"
    assert golden.judge(p, say((steps[4]["tool"], steps[4]["args"]))) == "wrong tool"  # dispute before the block


def test_several_calls_in_one_reply_are_checked_in_turn():
    p = at("lost_card-00#0")
    s = p["trajectory"]["steps"]
    pair = [(x["tool"], x["args"]) for x in s]
    assert golden.judge(p, say(pair[0], pair[1])) == "ok"
    assert golden.judge(p, say(pair[1], pair[0])) == "wrong tool"
    assert golden.judge(p, say(*pair, pair[-1])) == "extra call"


@pytest.mark.parametrize("change, verdict", [
    ({"amount": "PLUS1"}, "wrong arguments"), ({"note": "hi"}, "wrong arguments"), ({"amount": "TEXT"}, "ok"), ({"amount": True}, "wrong arguments"),
])
def test_arguments(change, verdict):
    p = at("transfer-00#2")
    s = p["trajectory"]["steps"][2]
    args = {**s["args"], **change}
    args["amount"] = {"PLUS1": s["args"]["amount"] + 1, "TEXT": f"{s['args']['amount']:,}"}.get(args["amount"], args["amount"])
    assert golden.judge(p, say((s["tool"], args))) == verdict


def test_arguments_that_are_not_an_object_do_not_crash():
    assert golden.judge(at("lost_card-00#0"), say(("verify_identity", ["CU1070"]))) == "wrong arguments"


def test_stopping():
    assert golden.judge(at("lost_card-00#0"), say(text="Answer: 5")) == "stopped early"
    assert golden.judge(at("lost_card-00#4"), say(("block_card", {"card_id": "CARD271"}))) == "extra call"
    assert golden.judge(at("lost_card-00#0"), {"calls": [], "text": "", "error": "bad"}) == "unreadable"


def test_answers():
    t = {"answer": "1200"}
    assert golden.answer_right(t, "Answer: Rs 1,200.") and golden.answer_right(t, "**Answer: 1200**")
    assert not golden.answer_right(t, "Answer: 1201") and not golden.answer_right(t, "1200") and not golden.answer_right(t, None)


# ---------------------------------------------------------------- the decision

def scored(n_wrong):
    return gate.score(ROWS, replies({p["id"] for p in POINTS[:n_wrong]}))


def test_same_score_passes_and_improvement_passes():
    assert gate.decide(scored(10), scored(10))["passed"]
    assert gate.decide(scored(10), scored(3))["passed"]


def test_four_of_210_passes_and_five_blocks():
    assert gate.decide(scored(0), scored(4))["passed"]  # 1.9 points
    d = gate.decide(scored(0), scored(5))  # 2.4 points
    assert not d["passed"] and len(d["broken"]) == 5


def test_a_drop_of_exactly_the_limit_passes():
    best, new = scored(0), scored(0)
    best.update(correct=71, total=100)
    new.update(correct=69, total=100)
    assert gate.decide(best, new)["passed"]
    new.update(correct=689, total=1000)
    assert not gate.decide(best, new)["passed"]


def test_unfinished_replay_is_blocked():
    r = replies()
    r.pop(POINTS[-1]["id"])
    d = gate.decide(scored(0), gate.score(ROWS, r))
    assert not d["passed"] and "did not finish" in d["reason"]
    assert not gate.decide(None, gate.score(ROWS, {}))["passed"]


def test_a_different_golden_set_is_blocked():
    assert not gate.decide({**scored(0), "golden": "other"}, scored(0))["passed"]


def test_losing_one_request_type_warns():
    bad = {p["id"] for p in POINTS if p["kind"] == "transfer_short" and p["done"] == 1 and p["id"] < "transfer_short-04"}
    d = gate.decide(scored(0), gate.score(ROWS, replies(bad)))
    assert d["passed"] and [w["kind"] for w in d["warnings"]] == ["transfer_short"]


def test_small_drops_cannot_add_up():
    """Three merges in a row each lose 4 decisions. Against the last score each one passes; against the best score the second is blocked."""
    best, last, outcomes = scored(0), scored(0), []
    for wrong in (4, 8, 12):
        new = scored(wrong)
        outcomes.append((gate.decide(last, new)["passed"], gate.decide(best, new)["passed"]))
        last = new
        if gate.better(best, new):
            best = new
    assert outcomes == [(True, True), (True, False), (True, False)]


# ---------------------------------------------------------------- recordings

class Model:
    asked: list = []

    def __init__(self, model):
        pass

    def ask(self, body):
        self.asked.append(body)
        return say(text="hello")

    def close(self):
        pass


def test_a_second_replay_needs_no_model():
    Model.asked = []
    pts = POINTS[:6]
    first, recs = replay(AGENT, pts, {}, server=Model, log=lambda *a, **k: None)
    assert len(Model.asked) == 6
    second, _ = replay(AGENT, pts, recs, server=None, log=lambda *a, **k: None)
    assert first == second


@pytest.mark.parametrize("edit", [
    lambda a: a.update(prompt=a["prompt"] + " "), lambda a: a["tools"].reverse(), lambda a: a["model"].update(sha256="0"),
    lambda a: a["model"].update(max_tokens=9), lambda a: a["tools"][0].update(description="x"),
])
def test_any_change_to_the_agent_reaches_the_model(edit):
    changed = copy.deepcopy(AGENT)
    edit(changed)
    assert key(AGENT, request(AGENT, POINTS[0])) != key(changed, request(changed, POINTS[0]))


def test_model_must_come_from_an_allowed_host(tmp_path):
    for f in ("prompt.md", "tools.json", "model.json"):
        (tmp_path / f).write_text((ROOT / "agent" / f).read_text())
    m = json.loads((tmp_path / "model.json").read_text())
    (tmp_path / "model.json").write_text(json.dumps({**m, "url": "https://huggingface.co.example.com/x.gguf"}))
    with pytest.raises(ValueError, match="must be on"):
        load_agent(tmp_path)


def test_parse():
    good = {"tool_calls": [{"function": {"name": "a", "arguments": "{\"x\": 1}"}}]}
    assert parse(good)["calls"] == [{"tool": "a", "args": {"x": 1}}]
    assert parse({"tool_calls": [{"function": {"name": "a", "arguments": "{x"}}]})["error"]
    assert parse({"content": "<tool_call>{oops"})["error"]
    assert parse({"content": None}) == {"calls": [], "text": "", "error": None}


# ---------------------------------------------------------------- the command line

def test_check_and_promote(tmp_path):
    def check(wrong):
        (tmp_path / "replies-0of1.json").write_text(json.dumps(replies({p["id"] for p in POINTS[:wrong]})))
        return main(["check", "--golden", str(ROOT / "golden/trajectories.jsonl"), "--replies", str(tmp_path), "--baseline", str(tmp_path / "best.json"),
                     "--score", str(tmp_path / "score.json"), "--comment", str(tmp_path / "c.md")])

    def promote(*extra, code=0):
        assert code == main(["promote", "--score", str(tmp_path / "score.json"), "--baseline", str(tmp_path / "best.json"), "--history", str(tmp_path / "h.jsonl"), "--commit", "abc", *extra])
        return json.loads((tmp_path / "best.json").read_text())["correct"]

    assert check(2) == 0 and promote() == 208
    assert check(5) == 0 and promote() == 208  # allowed, but the baseline stays at the best score
    assert check(7) == 1 and "merge blocked" in (tmp_path / "c.md").read_text()
    assert promote(code=1) == 208  # main itself is too low: keep the baseline and report it
    assert promote("--accept-lower", "cheaper model") == 203
    assert json.loads((tmp_path / "h.jsonl").read_text().splitlines()[-1])["accepted_because"] == "cheaper model"
