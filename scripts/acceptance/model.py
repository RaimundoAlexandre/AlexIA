"""Opt-in real model check against an existing loopback llama.cpp server only."""
import hashlib
import http.client
import json
from contextlib import closing
from pathlib import Path

from scripts.acceptance.checks import require
from scripts.acceptance.sinapse_cases import SEED

ROOT = Path(__file__).resolve().parents[2]
MODEL = ROOT / "Modelos/Geral/Qwen3-8B-Q4_K_M.gguf"
# Pinned to the model in scripts/install_local_model.ps1.
SHA256 = "d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785"
OPTIONS = {"temperature": 0, "max_tokens": 96, "seed": SEED, "stream": False,
           "model": "Qwen3-8B-GGUF", "chat_template_kwargs": {"enable_thinking": False}}


def _request(path, payload=None):
    # No proxy, redirects, remote host, server startup, downloads or personal data.
    with closing(http.client.HTTPConnection("127.0.0.1", 8081, timeout=90 if payload else 5)) as client:
        client.request("POST" if payload else "GET", path,
                       json.dumps(payload).encode() if payload else None, {"Content-Type": "application/json"})
        response = client.getresponse()
        if response.status != 200:
            raise ValueError("unexpected_status")
        data = response.read(1024*1024+1)
        if len(data) > 1024*1024:
            raise ValueError("response_limit")
        obj = json.loads(data)
        if not isinstance(obj, dict):
            raise ValueError("unexpected_response")
        return obj


def _check_server():
    props = _request("/props")
    if (not props.get("model_path") or Path(props["model_path"]).resolve() != MODEL.resolve()
            or props.get("is_sleeping") or _request("/health").get("status") != "ok"):
        raise ValueError("model_not_ready")
    return props


def preflight(enabled):
    if not MODEL.is_file():
        return {"blocked": "gguf_missing"}
    if not enabled:
        return {"blocked": "real_model_disabled"}
    try:
        digest = hashlib.sha256()
        with MODEL.open("rb") as file:
            for chunk in iter(lambda: file.read(1024*1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != SHA256:
            return {"blocked": "gguf_mismatch"}
        props = _check_server()
        return {"sha256": SHA256, "options": OPTIONS, "port": 8081,
                "context": props.get("default_generation_settings", {}).get("n_ctx"),
                "build_digest": hashlib.sha256(str(props.get("build_info")).encode()).hexdigest()}
    except (OSError, ValueError, TypeError, http.client.HTTPException):
        return {"blocked": "server_not_verified"}


def evaluate(x, metrics):
    _check_server()
    messages = [{"role": "system", "content": "Responda somente com o número inteiro, sem explicação. /no_think"},
                {"role": "user", "content": x["question"]}]
    output = _request("/v1/chat/completions", dict(OPTIONS, messages=messages))
    choice = output["choices"][0]
    usage = output["usage"]
    for key in ("prompt_tokens", "completion_tokens"):
        value = usage[key]
        if type(value) is not int or value < 1:
            raise ValueError("invalid_usage")
        metrics[key] = value
    answer = choice["message"]["content"]
    require(choice.get("finish_reason") == "stop", "incomplete")
    require(isinstance(answer, str) and answer.strip() == x["expected"], "wrong_integer")
