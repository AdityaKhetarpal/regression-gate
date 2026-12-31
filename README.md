# Regression Gate: block a pull request that makes an AI agent worse

**A small edit to an agent's prompt, tools or model can quietly break it. This GitHub Action replays golden trajectories on every pull request, and fails the check if tool-call accuracy drops by more than 2 points.**

**Live site:** https://regression-gate-ak.vercel.app

[![Tests](https://github.com/AdityaKhetarpal/regression-gate/actions/workflows/tests.yml/badge.svg)](https://github.com/AdityaKhetarpal/regression-gate/actions/workflows/tests.yml)
[![Baseline](https://github.com/AdityaKhetarpal/regression-gate/actions/workflows/baseline.yml/badge.svg)](https://github.com/AdityaKhetarpal/regression-gate/actions/workflows/baseline.yml)

The agent is Qwen3-4B, a free model, working for a mock bank with 12 tools. It runs on GitHub's free runners with no API key.

## Five real pull requests

Each one is a change that could pass a normal review. The baseline is 183 of 210 decisions right (87.1%).

| Pull request | Right decisions | Change | Gate |
|---|---:|---:|---|
| [Shorten the prompt to save tokens](https://github.com/AdityaKhetarpal/regression-gate/pull/2) | 124/210 | −28.1 points | ⛔ Blocked |
| [Switch to a smaller, cheaper model](https://github.com/AdityaKhetarpal/regression-gate/pull/4) | 156/210 | −12.9 points | ⛔ Blocked |
| [Reword the first line of the prompt](https://github.com/AdityaKhetarpal/regression-gate/pull/1) | 178/210 | −2.4 points | ⛔ Blocked |
| [Ask the agent to be quick](https://github.com/AdityaKhetarpal/regression-gate/pull/3) | 182/210 | −0.5 points | ✅ Passed |
| [Remove the tool descriptions](https://github.com/AdityaKhetarpal/regression-gate/pull/5) | 185/210 | +1.0 points | ✅ Passed |

- **Without the seven procedure rules, the agent moved money before confirming who the customer was.**
- **Two results are easy to guess wrong:** a reword that keeps the meaning was blocked, and removing every tool description did no harm.
- **The reword is a borderline block.** It changed 5 decisions. Two are real mistakes (the last four digits used as a card ID), and three are extra balance look-ups that a person might accept.

## How it works

1. **Golden trajectories.** 48 solved bank requests from [Stepgrade](https://github.com/AdityaKhetarpal/stepgrade), each with its correct tool calls and results.
2. **Decision points.** A request with 4 correct calls gives 5 points: one before each call, and one where the agent must stop. The agent sees the correct history up to that point and chooses the next step. One mistake costs one point and cannot spoil the points after it.
3. **Scoring.** The tool and its arguments must match a correct next step. Independent steps can go in any order. Code does the marking, with no AI judge.
4. **The decision.** If accuracy is more than 2 percentage points below the best score so far, the check fails. On 210 decisions, 4 lost pass and 5 lost block. The report on the pull request lists every decision that broke.

A replay with no change to the agent takes seconds, because replies are recorded. The key is a hash of the full request, the model file and the engine version, so any change to the agent reaches the real model. That takes about 10 minutes on four free runners.

## What stops it from being fooled

- **A pull request cannot mark its own work.** The scoring code, golden set, recordings and baseline come from the main side. Only `agent/` comes from the pull request.
- **Small drops cannot add up.** The baseline is the best score ever reached, not the last one. Three merges that lose 1.9 points each would all pass against the last score; here the second is blocked.
- **Lowering the baseline takes a person and a reason.** Run the Baseline workflow by hand. The reason is saved in `history.jsonl`.
- **A crash is a fail.** GitHub counts a skipped required check as passed, so the gate job always runs, and a decision with no reply counts as wrong.

## Use it in your repository

1. Write `golden/trajectories.jsonl`, one solved request per line:

   ```json
   {"id": "transfer-00", "kind": "transfer", "request": "Please move Rs 500 ...", "answer": "1200",
    "steps": [{"tool": "get_account", "args": {"account_id": "CA1"}, "after": [], "result": {"balance": 1700}}]}
   ```

   `after` lists the earlier steps (from 0) that must come first.
2. Put the agent in a folder: `prompt.md`, `tools.json`, and `model.json` with a GGUF file on Hugging Face and its SHA-256.
3. Copy [gate.yml](.github/workflows/gate.yml) and [baseline.yml](.github/workflows/baseline.yml), and replace `./trusted/replay`, `./trusted`, `./replay` and `./` with `AdityaKhetarpal/regression-gate/replay@main` and `AdityaKhetarpal/regression-gate@main`.
4. Make the check required, or a failed gate is only a red mark: **Settings → Rules → Rulesets → New ruleset → Import a ruleset**, with [.github/ruleset.json](.github/ruleset.json).

## Run it locally

Linux on x86-64, Python 3.12 or newer. The first replay downloads the model (2.5 GB).

```bash
pip install -e ".[dev,golden]"
pytest -q
python -m regression_gate replay                                    # about 20 minutes on 4 cores
python -m regression_gate check --baseline results/baseline.json    # exits with 1 if the merge should be blocked
```

## Limitations

- **It tests one step at a time**, always from a correct history. It does not test how the agent recovers from its own mistakes. Stepgrade tests whole runs.
- **The golden set is small.** There are 8 kinds of request with 6 similar examples each, so one habit often moves several decisions at once. Treat a result near the limit as a reason to look, not as proof.
- **A harmless extra look-up counts as wrong**, because it is not in the golden trajectory.
- **Different machines can give slightly different replies.** The same agent on two machines gave the same score and the same verdict on all 210 decisions, but in 1 of the 210 replies it made one call instead of two.
- **A pull request can edit the workflow file itself.** GitHub runs the workflow from the pull request, so review changes to `.github/` with care.
- **The bank and its customers are made up.**

## Layout

```
agent/             what a pull request changes: prompt.md, tools.json, model.json
golden/            48 golden trajectories
regression_gate/   replay, scoring and the decision
action.yml         the gate, as a reusable action
replay/action.yml  the replay, as a reusable action
.github/workflows  gate (pull requests), baseline (after a merge), tests, collect (copies replies for the site)
results/           the baseline and the replies from the five pull requests
site/, web/        the live site and its source
```

The `gate-data` branch holds the live baseline, the recordings and the score history.

MIT licensed. Project 6 of a 12-project series on AI evaluation. Earlier: [Goldenset](https://github.com/AdityaKhetarpal/goldenset), [Stepgrade](https://github.com/AdityaKhetarpal/stepgrade), [Faultline](https://github.com/AdityaKhetarpal/faultline).
