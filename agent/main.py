#!/usr/bin/env python3
"""bonecode runtime: line-JSON bridge between the Rust TUI and multiple providers.

Transport (stdin/stdout, one JSON object per line):
  in : {"type":"prompt","text":"..","model":"..","provider":".."} | {"type":"models","provider":".."} |
       {"type":"set_model","model":".."} | {"type":"set_provider","provider":".."} |
       {"type":"tools"} | {"type":"call_tool","name":"..","args":{..}} | {"type":"quit"}
  out: {"type":"delta","text":".."} {"type":"done","chat_id":".."} |
       {"type":"error","msg":".."} {"type":"status","text":".."} |
       {"type":"models","items":[..]} {"type":"tool","name":"..","out":".."}

Env: QWEN_BASE_URL, QWEN_TOKEN, QWEN_MODEL, QWEN_DEVICE_ID, QWEN_NODE
     DEEPSEEK_TOKEN, CLAUDE_TOKEN, CHATGPT_TOKEN, KIMI_TOKEN
"""
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from model_catalog import fetch as fetch_catalog
REGISTRY = json.load(open(os.path.join(HERE, "providers.json"), encoding="utf-8"))
PROVIDERS = REGISTRY["providers"]
NODE = os.environ.get("QWEN_NODE", "node")
TOOLS_JS = os.path.join(HERE, "tools.js")
MAX_STEPS = 8

STATE = {
    "provider": os.environ.get("QWEN_PROVIDER", REGISTRY.get("default", "qwen")),
    "model": os.environ.get("QWEN_MODEL", ""),
    "chat_id": None,
    "messages": [],
}


def emit(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def provider():
    return PROVIDERS[STATE["provider"]]


def base():
    return os.environ.get("QWEN_BASE_URL", provider()["base"]).rstrip("/")


def model():
    return STATE["model"] or provider()["models"][0]


def token():
    return os.environ.get(provider()["token_env"], "")


def headers(stream=False):
    p = provider()
    h = {
        "Content-Type": "application/json",
        "Accept": "text/event-stream" if stream else "application/json",
        "X-Client-Version": "2.11.0",
        "X-Platform": "android",
        "X-Request-Id": os.urandom(16).hex(),
        "User-Agent": p.get("user_agent", "okhttp/4.12.0"),
    }
    t = token()
    if t:
        if p["auth"] == "bearer":
            h["Authorization"] = "Bearer " + t
        else:
            h["x-api-key"] = t
    h.update(p.get("headers", {}))
    if os.environ.get("QWEN_DEVICE_ID"):
        h["X-DeviceId"] = os.environ["QWEN_DEVICE_ID"]
    return h


def http_error(e):
    body = e.read()[:300].decode("utf-8", "replace")
    return f"HTTP {e.code}: {body}"


def sse(resp):
    for raw in resp:
        line = raw.decode("utf-8", "replace").strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            return
        if not data:
            continue
        try:
            yield json.loads(data)
        except json.JSONDecodeError:
            continue


def node_env():
    env = dict(os.environ)
    env.pop("NODE_OPTIONS", None)
    return env


def tools_schema():
    try:
        out = subprocess.run(
            [NODE, TOOLS_JS, "--schema"],
            capture_output=True, timeout=20, check=True, env=node_env(),
        )
        return json.loads(out.stdout)
    except Exception as e:
        emit({"type": "status", "text": f"tools disabled: {e}"})
        return []


def run_tool(name, args):
    out = subprocess.run(
        [NODE, TOOLS_JS, name, json.dumps(args)],
        capture_output=True, timeout=120, env=node_env(),
    )
    if out.returncode != 0:
        return (out.stderr or b"tool failed")[:2000].decode("utf-8", "replace")
    return out.stdout[:8000].decode("utf-8", "replace")


def build_body(stream, tools):
    p = provider()
    body = {"model": model(), "stream": stream, "messages": STATE["messages"]}
    if STATE["chat_id"]:
        body["chat_id"] = STATE["chat_id"]
    if tools and p["stream"] == "sse":
        body["tools"] = tools
    if p["stream"] == "anthropic":
        body["max_tokens"] = 4096
        body.pop("chat_id", None)
    return body


def parse_event(ev, out):
    """Extract text and tool calls from one streamed event, provider-shaped."""
    choice = (ev.get("choices") or [{}])[0]
    delta = choice.get("delta") or choice.get("message") or {}
    piece = delta.get("content") or ev.get("response") or ""
    if not piece and ev.get("type") == "content_block_delta":
        piece = (ev.get("delta") or {}).get("text", "")
    if piece:
        out["text"].append(piece)
        emit({"type": "delta", "text": piece})
    for tc in delta.get("tool_calls") or []:
        out["calls"].append(tc)


def run_prompt(text, model_id, provider_id):
    if provider_id and provider_id in PROVIDERS:
        STATE["provider"] = provider_id
    if model_id:
        STATE["model"] = model_id
    STATE["messages"].append({"role": "user", "content": text})
    tools = tools_schema() if provider()["stream"] == "sse" else []
    emit({"type": "status", "text": "thinking"})

    for _ in range(MAX_STEPS):
        try:
            req = urllib.request.Request(
                base() + provider()["chat_path"],
                data=json.dumps(build_body(True, tools)).encode(),
                headers=headers(True),
                method="POST",
            )
            resp = urllib.request.urlopen(req, timeout=120)
        except urllib.error.HTTPError as e:
            emit({"type": "error", "msg": http_error(e)})
            return
        except Exception as e:
            emit({"type": "error", "msg": str(e)})
            return

        ctype = (resp.headers.get("Content-Type") or "").lower()
        if "text/event-stream" not in ctype:
            raw = resp.read()[:400].decode("utf-8", "replace")
            emit({"type": "error", "msg": f"non-stream response ({ctype or 'no content-type'}): {raw}"})
            return

        out = {"text": [], "calls": []}
        try:
            for ev in sse(resp):
                if isinstance(ev.get("chat_id"), str) and not STATE["chat_id"]:
                    STATE["chat_id"] = ev["chat_id"]
                parse_event(ev, out)
        except Exception as e:
            emit({"type": "error", "msg": str(e)})
            return

        answer = "".join(out["text"])
        if answer:
            STATE["messages"].append({"role": "assistant", "content": answer})
        if not out["calls"]:
            emit({"type": "done", "chat_id": STATE["chat_id"] or ""})
            return

        for tc in out["calls"]:
            fn = tc.get("function") or {}
            name = fn.get("name") or tc.get("name") or ""
            raw_args = fn.get("arguments") or tc.get("arguments") or "{}"
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
            except json.JSONDecodeError:
                args = {}
            emit({"type": "status", "text": f"tool: {name}"})
            result = run_tool(name, args)
            emit({"type": "tool", "name": name, "out": result[:500]})
            STATE["messages"].append({
                "role": "tool",
                "tool_call_id": tc.get("id", ""),
                "name": name,
                "content": result,
            })

    emit({"type": "done", "chat_id": STATE["chat_id"] or ""})


def list_models(provider_id):
    if provider_id and provider_id in PROVIDERS:
        STATE["provider"] = provider_id
    p = provider()
    res = fetch_catalog(STATE["provider"], p, token())
    emit({"type": "models", "items": res["items"], "source": res.get("source", "")})


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = msg.get("type")
        if kind == "prompt":
            run_prompt(msg.get("text", ""), msg.get("model"), msg.get("provider"))
        elif kind == "models":
            list_models(msg.get("provider"))
        elif kind == "set_model":
            STATE["model"] = msg.get("model", "")
            emit({"type": "status", "text": "model set: " + model()})
        elif kind == "set_provider":
            if msg.get("provider") in PROVIDERS:
                STATE["provider"] = msg["provider"]
                STATE["model"] = ""
                emit({"type": "status", "text": "provider set: " + STATE["provider"]})
            else:
                emit({"type": "error", "msg": f"unknown provider: {msg.get('provider')}"})
        elif kind == "tools":
            emit({"type": "tool", "name": "schema", "out": json.dumps(tools_schema())[:500]})
        elif kind == "call_tool":
            emit({"type": "tool", "name": msg.get("name", ""), "out": run_tool(msg.get("name", ""), msg.get("args") or {})[:500]})
        elif kind == "quit":
            break


if __name__ == "__main__":
    main()
