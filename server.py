#!/usr/bin/env python3
"""bonecode server: Python backend (HTTP + SSE) serving a JS/CSS frontend.

Endpoints:
  GET  /                      frontend index.html
  GET  /app.js, /style.css    frontend assets
  GET  /api/providers         provider list with model ids
  GET  /api/models?provider=  live model list for one provider
  POST /api/chat              SSE stream, body: {provider, model, messages}

Env: QWEN_TOKEN, DEEPSEEK_TOKEN, CLAUDE_TOKEN, CHATGPT_TOKEN, KIMI_TOKEN,
     QWEN_BASE_URL, QWEN_DEVICE_ID, QWEN_PORT (default 8765), QWEN_HOST
"""
import json
import os
import sys
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
AGENT = os.path.join(ROOT, "agent")
sys.path.insert(0, AGENT)
from model_catalog import fetch as fetch_catalog
REGISTRY = json.load(open(os.path.join(AGENT, "providers.json"), encoding="utf-8"))
PROVIDERS = REGISTRY["providers"]


def provider(name):
    return PROVIDERS[name]


def base(name):
    return os.environ.get("QWEN_BASE_URL", provider(name)["base"]).rstrip("/")


def token(name):
    return os.environ.get(provider(name)["token_env"], "")


def headers(name, stream=False):
    p = provider(name)
    h = {
        "Content-Type": "application/json",
        "Accept": "text/event-stream" if stream else "application/json",
        "X-Client-Version": "2.11.0",
        "X-Platform": "android",
        "X-Request-Id": os.urandom(16).hex(),
        "User-Agent": p.get("user_agent", "okhttp/4.12.0"),
    }
    t = token(name)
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


def build_body(name, stream, messages, chat_id):
    p = provider(name)
    body = {"model": messages_model(messages, name), "stream": stream, "messages": messages}
    if chat_id:
        body["chat_id"] = chat_id
    if p["stream"] == "anthropic":
        body["max_tokens"] = 4096
        body.pop("chat_id", None)
    return body


def messages_model(messages, name):
    return os.environ.get("QWEN_MODEL") or provider(name)["models"][0]


def parse_event(ev):
    choice = (ev.get("choices") or [{}])[0]
    delta = choice.get("delta") or choice.get("message") or {}
    piece = delta.get("content") or ev.get("response") or ""
    if not piece and ev.get("type") == "content_block_delta":
        piece = (ev.get("delta") or {}).get("text", "")
    return piece


def fetch_models(name):
    return fetch_catalog(name, provider(name), token(name))


class Handler(BaseHTTPRequestHandler):
    server_version = "bonecode/1.0"

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))

    def _json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _file(self, path, ctype):
        try:
            data = open(path, "rb").read()
        except OSError:
            self._json({"error": "not found"}, 404)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        qs = self.path.split("?", 1)[1] if "?" in self.path else ""
        if path == "/" or path == "/index.html":
            self._file(os.path.join(ROOT, "web", "index.html"), "text/html; charset=utf-8")
        elif path == "/app.js":
            self._file(os.path.join(ROOT, "web", "app.js"), "application/javascript; charset=utf-8")
        elif path == "/style.css":
            self._file(os.path.join(ROOT, "web", "style.css"), "text/css; charset=utf-8")
        elif path == "/logo.svg":
            self._file(os.path.join(ROOT, "web", "logo.svg"), "image/svg+xml; charset=utf-8")
        elif path == "/api/providers":
            out = {
                "default": REGISTRY.get("default", "qwen"),
                "providers": [
                    {
                        "id": k,
                        "label": v["label"],
                        "models": v["models"],
                        "stream": v["stream"],
                    }
                    for k, v in PROVIDERS.items()
                ],
            }
            self._json(out)
        elif path == "/api/models":
            name = qs.split("provider=")[1].split("&")[0] if "provider=" in qs else REGISTRY.get("default", "qwen")
            if name not in PROVIDERS:
                self._json({"error": "unknown provider"}, 404)
                return
            self._json(fetch_models(name))
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        path = self.path.split("?")[0]
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            self._json({"error": "bad json"}, 400)
            return
        if path == "/api/chat":
            self._chat(body)
        else:
            self._json({"error": "not found"}, 404)

    def _chat(self, body):
        name = body.get("provider") or REGISTRY.get("default", "qwen")
        if name not in PROVIDERS:
            self._json({"error": "unknown provider"}, 400)
            return
        messages = body.get("messages") or []
        model_id = body.get("model")
        if model_id:
            PROVIDERS[name]["models"][0] = model_id
        chat_id = body.get("chat_id")
        p = PROVIDERS[name]
        if p.get("login_required") and not token(name):
            self._json({"error": "login_required", "hint": p.get("login_hint", "login dulu")}, 401)
            return

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()

        def send(obj):
            self.wfile.write(("data: " + json.dumps(obj, ensure_ascii=False) + "\n\n").encode())
            self.wfile.flush()

        try:
            req = urllib.request.Request(
                base(name) + provider(name)["chat_path"],
                data=json.dumps(build_body(name, True, messages, chat_id)).encode(),
                headers=headers(name, True),
                method="POST",
            )
            resp = urllib.request.urlopen(req, timeout=120)
        except urllib.error.HTTPError as e:
            send({"type": "error", "msg": http_error(e)})
            return
        except Exception as e:
            send({"type": "error", "msg": str(e)})
            return

        ctype = (resp.headers.get("Content-Type") or "").lower()
        if "text/event-stream" not in ctype:
            raw = resp.read()[:400].decode("utf-8", "replace")
            send({"type": "error", "msg": f"non-stream response ({ctype or 'no content-type'}): {raw}"})
            return

        try:
            for ev in sse(resp):
                if isinstance(ev.get("chat_id"), str) and not chat_id:
                    chat_id = ev["chat_id"]
                    send({"type": "meta", "chat_id": chat_id})
                piece = parse_event(ev)
                if piece:
                    send({"type": "delta", "text": piece})
            send({"type": "done", "chat_id": chat_id or ""})
        except Exception as e:
            send({"type": "error", "msg": str(e)})


def main():
    host = os.environ.get("QWEN_HOST", "127.0.0.1")
    port = int(os.environ.get("QWEN_PORT", "8765"))
    srv = ThreadingHTTPServer((host, port), Handler)
    print(f"bonecode on http://{host}:{port}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
