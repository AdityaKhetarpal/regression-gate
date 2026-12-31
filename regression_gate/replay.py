"""Ask the agent for its next step at every decision point.

The agent is three files: ``prompt.md``, ``tools.json`` and ``model.json``. Each request to the model is hashed together
with the model file and the engine version. A request whose hash is already in the recordings is answered from there, so
a change that does not touch the agent replays in seconds, and any change that does reaches the real model.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from .golden import messages

ENGINE = "b13866"
ENGINE_SHA = "d08b17a5361a6588b59d56caddc4d4677d2cb86c7857328612577e095db7e243"
ENGINE_URL = f"https://github.com/ggml-org/llama.cpp/releases/download/{ENGINE}/llama-{ENGINE}-bin-ubuntu-x64.tar.gz"
# llama.cpp picks different maths code for each processor, and the rounding can change a word. One build that every
# GitHub runner supports keeps the answers the same on all of them.
CPU_BUILD = "haswell"
CACHE = Path(os.environ.get("REGRESSION_GATE_CACHE", Path.home() / ".cache" / "regression-gate"))
MODEL_HOSTS = {"huggingface.co"}


def load_agent(folder: str | Path) -> dict:
    folder = Path(folder)
    model = json.loads((folder / "model.json").read_text(encoding="utf-8"))
    if urlparse(model["url"]).scheme != "https" or urlparse(model["url"]).hostname not in MODEL_HOSTS:
        raise ValueError(f"model url must be on {sorted(MODEL_HOSTS)}")
    return {"prompt": (folder / "prompt.md").read_text(encoding="utf-8").strip(),
            "tools": json.loads((folder / "tools.json").read_text(encoding="utf-8")), "model": model}


def request(agent: dict, point: dict) -> dict:
    return {
        "messages": [{"role": "system", "content": agent["prompt"]}, *messages(point)],
        "tools": [{"type": "function", "function": t} for t in agent["tools"]],
        "temperature": 0, "top_k": 1, "seed": 0, "max_tokens": agent["model"].get("max_tokens", 256),
        "chat_template_kwargs": {"enable_thinking": False},
    }


def key(agent: dict, body: dict) -> str:
    # The order of tools and arguments is part of the prompt, so keys are not sorted.
    raw = json.dumps([ENGINE, CPU_BUILD, agent["model"]["sha256"], body], ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def load_recordings(path: str | Path | None) -> dict[str, dict]:
    if not path or not Path(path).is_file():
        return {}
    rows = (json.loads(ln) for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln.strip())
    return {r["key"]: r["reply"] for r in rows}


def save_recordings(path: str | Path, recs: dict[str, dict]) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text("".join(json.dumps({"key": k, "reply": recs[k]}, ensure_ascii=False) + "\n" for k in sorted(recs)), encoding="utf-8")


def _download(url: str, sha: str, dest: Path) -> Path:
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_suffix(".part")
        for attempt in (1, 2, 3):
            try:
                with urllib.request.urlopen(url, timeout=60) as r, part.open("wb") as f:
                    shutil.copyfileobj(r, f, 1 << 20)
                break
            except OSError:
                if attempt == 3:
                    raise
                time.sleep(20 * attempt)
        part.rename(dest)
    h = hashlib.sha256()
    with dest.open("rb") as f:
        while chunk := f.read(1 << 22):
            h.update(chunk)
    if h.hexdigest() != sha:
        dest.unlink()
        raise ValueError(f"{url} does not have the expected checksum")
    return dest


def parse(message: dict) -> dict:
    calls = []
    for c in message.get("tool_calls") or []:
        try:
            calls.append({"tool": c["function"]["name"], "args": json.loads(c["function"]["arguments"] or "{}")})
        except (json.JSONDecodeError, KeyError, TypeError):
            return {"calls": [], "text": str(c)[:500], "error": "The tool call was not valid JSON."}
    text = message.get("content") or ""
    if not calls and "<tool_call>" in text:
        return {"calls": [], "text": text, "error": "The tool call was not valid JSON."}
    return {"calls": calls, "text": text, "error": None}


class Server:
    """llama.cpp's server running the agent's model on this machine."""

    def __init__(self, model: dict, port: int = 8099, threads: int | None = None):
        home = CACHE / f"llama-{ENGINE}"
        if not (home / "ready").exists():
            tar = _download(ENGINE_URL, ENGINE_SHA, CACHE / f"{ENGINE}.tgz")
            with tarfile.open(tar) as t:
                t.extractall(CACHE, filter="data")
            for lib in home.glob("libggml-cpu-*.so"):
                if lib.name != f"libggml-cpu-{CPU_BUILD}.so":
                    lib.unlink()
            (home / "ready").touch()
        gguf = _download(model["url"], model["sha256"], CACHE / f"{model['sha256'][:16]}.gguf")
        self.url = f"http://127.0.0.1:{port}"
        self.log = (CACHE / f"server-{port}.log").open("w")
        self.proc = subprocess.Popen(
            [str(home / "llama-server"), "-m", str(gguf), "--jinja", "--port", str(port), "-c", "8192", "-np", "1", "-t", str(threads or os.cpu_count() or 4)],
            stdout=self.log, stderr=self.log, env={**os.environ, "LD_LIBRARY_PATH": str(home)})
        for _ in range(300):
            if self.proc.poll() is not None:
                raise RuntimeError(f"llama-server stopped; see {self.log.name}")
            try:
                urllib.request.urlopen(f"{self.url}/health", timeout=2).close()
                return
            except (urllib.error.URLError, OSError):
                time.sleep(1)
        self.close()
        raise RuntimeError("llama-server did not start")

    def ask(self, body: dict) -> dict:
        req = urllib.request.Request(f"{self.url}/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=900) as r:
                return parse(json.load(r)["choices"][0]["message"])
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")
            if e.code == 500 and "pars" in detail.lower():  # the model wrote a tool call the server cannot read
                return {"calls": [], "text": detail[:500], "error": "The tool call was not valid JSON."}
            raise RuntimeError(f"llama-server refused the request: {detail[:300]}") from e

    def close(self) -> None:
        self.proc.terminate()
        self.proc.wait(timeout=30)
        self.log.close()


def replay(agent: dict, pts: list[dict], recordings: dict[str, dict], server=Server, log=print) -> tuple[dict[str, dict], dict[str, dict]]:
    """Return ({point id: reply}, the recordings that were used or made)."""
    todo = [(p, body, key(agent, body)) for p in pts for body in [request(agent, p)]]
    used = {k: recordings[k] for _, _, k in todo if k in recordings}
    missing = [(p, b, k) for p, b, k in todo if k not in used]
    log(f"{len(todo)} decisions: {len(todo) - len(missing)} from recordings, {len(missing)} for the model")
    if missing:
        s = server(agent["model"])
        try:
            for n, (p, body, k) in enumerate(missing, 1):
                t0 = time.time()
                used[k] = s.ask(body)
                log(f"[{n}/{len(missing)}] {p['id']} {time.time() - t0:.1f}s", flush=True)
        finally:
            s.close()
    return {p["id"]: used[k] for p, _, k in todo}, used
