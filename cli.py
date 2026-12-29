#!/usr/bin/env python3
"""bonecode terminal UI: Python frontend, flat colours, no gradients.

Run: ./bonecode  [--provider NAME] [--model ID]
     ./bonecode "one shot prompt"
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
AGENT = os.path.join(ROOT, "agent")
sys.path.insert(0, AGENT)

from model_catalog import fetch as fetch_catalog  # noqa: E402

REGISTRY = json.load(open(os.path.join(AGENT, "providers.json"), encoding="utf-8"))
PROVIDERS = REGISTRY["providers"]

# flat ANSI palette (navy / sky / light / lime), 256-colour safe
E = "\x1b["
RESET = E + "0m"
BOLD = E + "1m"
DIM = E + "38;5;245m"
SKY = E + "38;5;117m"
LIME = E + "38;5;191m"
LIGHT = E + "38;5;153m"
WHITE = E + "38;5;255m"
RED = E + "38;5;203m"


def provider_id():
    return STATE["provider"]


def provider(name=None):
    return PROVIDERS[name or STATE["provider"]]


def base(name=None):
    return os.environ.get("QWEN_BASE_URL", provider(name)["base"]).rstrip("/")


def token(name=None):
    return os.environ.get(provider(name)["token_env"], "")


def headers(name=None, stream=False):
    p = provider(name)
    h = {
        "Content-Type": "application/json",
        "Accept": "text/event-stream" if stream else "application/json",
        "X-Client-Version": "2.11.0",
        "X-Platform": "android",
        "X-Request-Id": os.urandom(8).hex(),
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
    return "HTTP %s: %s" % (e.code, e.read()[:300].decode("utf-8", "replace"))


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


def parse_event(ev):
    choice = (ev.get("choices") or [{}])[0]
    delta = choice.get("delta") or choice.get("message") or {}
    piece = delta.get("content") or ev.get("response") or ""
    if not piece and ev.get("type") == "content_block_delta":
        piece = (ev.get("delta") or {}).get("text", "")
    return piece


def build_body(messages, chat_id):
    p = provider()
    body = {"model": STATE["model"], "stream": True, "messages": messages}
    if chat_id:
        body["chat_id"] = chat_id
    if p["stream"] == "anthropic":
        body["max_tokens"] = 4096
        body.pop("chat_id", None)
    return body


STATE = {
    "provider": REGISTRY.get("default", "qwen"),
    "model": "",
    "chat_id": None,
    "messages": [],
}


def prompt_line():
    return f"{SKY}{STATE['provider']}{RESET}/{LIME}{STATE['model']}{RESET}> "


def ask(text):
    STATE["messages"].append({"role": "user", "content": text})
    p = provider()
    if p.get("login_required") and not token():
        print(f"{RED}login dulu{RESET} — {p.get('login_hint') or ('isi ' + p['token_env'])}")
        return
    if STATE["provider"] == "qwen":
        from qwen_browser import ask as qwen_ask
        print(f"{LIME}{STATE['model']}{RESET} ", end="", flush=True)
        try:
            answer = qwen_ask(text, STATE["model"])
        except Exception as e:
            print(f"{RED}error{RESET} {e}")
            return
        print(answer or f"{RED}(kosong){RESET}")
        if answer:
            STATE["messages"].append({"role": "assistant", "content": answer})
        return
    body = build_body(STATE["messages"], STATE["chat_id"])
    try:
        req = urllib.request.Request(
            base() + provider()["chat_path"],
            data=json.dumps(body).encode(),
            headers=headers(stream=True),
            method="POST",
        )
        resp = urllib.request.urlopen(req, timeout=120)
    except urllib.error.HTTPError as e:
        print(f"{RED}error{RESET} {http_error(e)}")
        return
    except Exception as e:
        print(f"{RED}error{RESET} {e}")
        return

    ctype = (resp.headers.get("Content-Type") or "").lower()
    if "text/event-stream" not in ctype:
        raw = resp.read()[:300].decode("utf-8", "replace")
        print(f"{RED}error{RESET} non-stream response ({ctype or 'none'}): {raw}")
        return

    sys.stdout.write(f"{LIME}{STATE['model']}{RESET} ")
    sys.stdout.flush()
    acc = []
    try:
        for ev in sse(resp):
            if isinstance(ev.get("chat_id"), str) and not STATE["chat_id"]:
                STATE["chat_id"] = ev["chat_id"]
            piece = parse_event(ev)
            if piece:
                acc.append(piece)
                sys.stdout.write(piece)
                sys.stdout.flush()
    except KeyboardInterrupt:
        print("\n" + DIM + "[dihentikan]" + RESET)
        return
    except Exception as e:
        print(f"\n{RED}error{RESET} {e}")
        return
    print()
    answer = "".join(acc)
    if answer:
        STATE["messages"].append({"role": "assistant", "content": answer})


def cmd_models(arg=None):
    name = arg or STATE["provider"]
    if name not in PROVIDERS:
        print(f"{RED}provider tidak dikenal:{RESET} {name}")
        return
    res = fetch_catalog(name, PROVIDERS[name], token(name))
    print(f"{DIM}sumber:{RESET} {res['source']}")
    for mid in res["items"]:
        mark = f"{LIME}*{RESET}" if mid == STATE["model"] else " "
        print(f" {mark} {mid}")
    if res.get("error"):
        print(f"{DIM}! {res['error']}{RESET}")


def cmd_providers():
    for key, p in PROVIDERS.items():
        cur = f"{LIME}*{RESET}" if key == STATE["provider"] else " "
        print(f" {cur} {key:<10} {p['label']:<10} {len(p['models'])} model")


def slash(line):
    parts = line[1:].split()
    if not parts:
        return
    opt = parts[0].lower()
    arg = parts[1] if len(parts) > 1 else None
    if opt in ("quit", "exit", "q"):
        STATE["quit"] = True
    elif opt in ("help", "?"):
        print(
            f"{DIM}perintah:{RESET} /provider <id>  /model <id>  /models [id]  "
            "/providers  /login [id]  /clear  /quit"
        )
    elif opt == "providers":
        cmd_providers()
    elif opt == "models":
        cmd_models(arg)
    elif opt == "login":
        name = arg or STATE["provider"]
        if name not in PROVIDERS:
            print(f"{RED}provider tidak dikenal:{RESET} {name}")
            return
        pr = PROVIDERS[name]
        state = f"{LIME}sudah login{RESET}" if not pr.get("login_required") or token(name) else f"{RED}belum login{RESET}"
        print(f"{DIM}provider:{RESET} {name}  {state}")
        print(f"{DIM}token env:{RESET} {pr['token_env']}")
        if pr.get("login_hint"):
            print(f"{DIM}hint:{RESET} {pr['login_hint']}")
        if not pr.get("login_required"):
            print(f"{DIM}tidak butuh login (anon/browser){RESET}")
    elif opt == "provider" and arg:
        if arg not in PROVIDERS:
            print(f"{RED}provider tidak dikenal:{RESET} {arg}")
            return
        STATE["provider"] = arg
        STATE["model"] = PROVIDERS[arg]["models"][0]
        STATE["messages"] = []
        STATE["chat_id"] = None
        print(f"{DIM}provider ->{RESET} {arg}  {DIM}model ->{RESET} {STATE['model']}")
    elif opt == "model" and arg:
        STATE["model"] = arg
        print(f"{DIM}model ->{RESET} {arg}")
    elif opt == "clear":
        STATE["messages"] = []
        STATE["chat_id"] = None
        print(f"{DIM}riwayat dibersihkan{RESET}")
    else:
        print(f"{RED}perintah tidak dikenal:{RESET} /{opt}")


def main():
    ap = argparse.ArgumentParser(prog="bonecode", add_help=True)
    ap.add_argument("prompt", nargs="*")
    ap.add_argument("--provider")
    ap.add_argument("--model")
    ap.add_argument("--models", action="store_true")
    args = ap.parse_args()

    if args.provider:
        if args.provider not in PROVIDERS:
            print(f"provider tidak dikenal: {args.provider}", file=sys.stderr)
            sys.exit(2)
        STATE["provider"] = args.provider
    STATE["model"] = (
        args.model
        or os.environ.get("QWEN_MODEL")
        or PROVIDERS[STATE["provider"]]["models"][0]
    )
    if args.models:
        cmd_models()
        return

    if args.prompt:
        ask(" ".join(args.prompt))
        return

    print(
        f"{BOLD}{SKY}┌───────────────────────────┐{RESET}\n"
        f"{BOLD}{SKY}│ {WHITE}boneCODE{RESET} {DIM}opencode's twin.{RESET}{SKY} │{RESET}\n"
        f"{BOLD}{SKY}└───────────────────────────┘{RESET}"
    )
    print(
        f"{DIM}·{RESET} {STATE['provider']} {DIM}/{RESET} "
        f"{LIME}{STATE['model']}{RESET} {DIM}· /help untuk perintah{RESET}"
    )
    while True:
        try:
            line = input(prompt_line()).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            continue
        if line.startswith("/"):
            slash(line)
            if STATE.get("quit"):
                break
            continue
        ask(line)


if __name__ == "__main__":
    main()
