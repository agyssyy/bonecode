#!/usr/bin/env python3
"""bonecode terminal UI: Python frontend, flat colours, no gradients.

Run: ./bonecode  [--provider NAME] [--model ID]
     ./bonecode "one shot prompt"
"""
import argparse
import json
import os
import platform
import shutil
import signal
import sys
import urllib.error
import urllib.request

# Termux: Node reports process.platform="android". Playwright's driver crashes in
# computeDefaultCacheDirectory() before it ever looks at the platform override,
# so point it at a fixed browser dir (that path skips the platform check) and set
# both env vars before Playwright spawns its Node driver.
# Only Linux/Android needs this. On Windows/macOS a forced "ubuntu" value would
# make Playwright look for the wrong browser build.
if platform.system().lower() == "linux":
    if not os.environ.get("PLAYWRIGHT_HOST_PLATFORM_OVERRIDE"):
        _arch = platform.machine().lower()
        _suffix = "-arm64" if _arch in ("aarch64", "arm64") else "-x64"
        os.environ["PLAYWRIGHT_HOST_PLATFORM_OVERRIDE"] = "ubuntu24.04" + _suffix
    if not os.environ.get("PLAYWRIGHT_BROWSERS_PATH"):
        _cache = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
        _dir = os.path.join(_cache, "ms-playwright")
        if os.path.isdir(_dir):
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = _dir
def _node_usable(path):
    """Node >= 20 AND reporting a desktop platform (Termux node says 'android')."""
    import subprocess
    if not path:
        return False
    try:
        v = subprocess.run([path, "-v"], capture_output=True, text=True, timeout=5).stdout.strip()
        if int(v.lstrip("v").split(".")[0]) < 20:
            return False
        plat = subprocess.run(
            [path, "-e", "process.stdout.write(process.platform)"],
            capture_output=True, text=True, timeout=5).stdout.strip()
        return plat in ("linux", "darwin", "win32")
    except Exception:
        return False


# A node exported by Termux (~/.bashrc) reports platform "android" and crashes the
# Playwright driver even inside proot; reject it and fall back to a usable node.
_cur = os.environ.get("PLAYWRIGHT_NODEJS_PATH")
if _cur and not _node_usable(_cur):
    os.environ.pop("PLAYWRIGHT_NODEJS_PATH", None)
if not os.environ.get("PLAYWRIGHT_NODEJS_PATH"):
    for _cand in (shutil.which("node"), "/usr/bin/node", "/usr/local/bin/node"):
        if _node_usable(_cand):
            os.environ["PLAYWRIGHT_NODEJS_PATH"] = _cand
            break

ROOT = os.path.dirname(os.path.abspath(__file__))
AGENT = os.path.join(ROOT, "agent")
# bundled playwright goes first when present (pydeps/)
PYDEPS = os.path.join(ROOT, "pydeps")


def _prepare_bundled_node():
    """Unpack driver/node.gz (git-safe, <100 MB) to driver/node on first run."""
    driver = os.path.join(PYDEPS, "playwright", "driver")
    name = "node.exe" if os.name == "nt" else "node"
    target = os.path.join(driver, name)
    if os.path.isfile(target):
        return
    src = os.path.join(driver, name + ".gz")
    if not os.path.isfile(src):
        return
    import gzip
    with gzip.open(src, "rb") as f, open(target, "wb") as out:
        shutil.copyfileobj(f, out)
    try:
        os.chmod(target, 0o755)
    except OSError:
        pass


_prepare_bundled_node()
if os.path.isdir(PYDEPS):
    sys.path.insert(0, PYDEPS)
sys.path.insert(0, AGENT)

from model_catalog import fetch as fetch_catalog  # noqa: E402

REGISTRY = json.load(open(os.path.join(AGENT, "providers.json"), encoding="utf-8"))
PROVIDERS = REGISTRY["providers"]

# flat ANSI palette (navy / sky / light / lime)
E = "\x1b["
RESET = E + "0m"
BOLD = E + "1m"
DIM = E + "38;5;245m"
SKY = E + "38;5;117m"
LIME = E + "38;5;191m"
LIGHT = E + "38;5;153m"
WHITE = E + "38;5;255m"
RED = E + "38;5;203m"
YELLOW = E + "38;5;221m"

WIDTH = 78


def line(ch="─", color=DIM):
    return f"{color}{ch * WIDTH}{RESET}"


def provider(name=None):
    return PROVIDERS[name or STATE["provider"]]


def base(name=None):
    return os.environ.get("QWEN_BASE_URL", provider(name)["base"]).rstrip("/")


def token(name=None):
    return os.environ.get(provider(name)["token_env"], "")


def is_logged_in(name=None):
    p = provider(name)
    if not p.get("login_required"):
        return True
    return bool(token(name))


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
        line_ = raw.decode("utf-8", "replace").strip()
        if not line_.startswith("data:"):
            continue
        data = line_[5:].strip()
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


def status_line():
    p = provider()
    auth = f"{LIME}● logged in{RESET}" if is_logged_in() else f"{YELLOW}○ not logged in{RESET}"
    return (
        f"{DIM}──{RESET} {BOLD}{SKY}boneCODE{RESET} {DIM}·{RESET} "
        f"{WHITE}{p['label']}{RESET} {DIM}·{RESET} {LIME}{STATE['model']}{RESET} "
        f"{DIM}·{RESET} {auth} {DIM}·{RESET} {DIM}/help{RESET}"
    )


def prompt_line():
    p = provider()
    mark = f"{LIME}▸{RESET}" if is_logged_in() else f"{YELLOW}▸{RESET}"
    return f"{BOLD}{SKY}{p['label']}{RESET} {DIM}/{RESET} {LIME}{STATE['model']}{RESET} {mark} "


def ensure_playwright():
    try:
        import playwright.async_api  # noqa: F401
        return True
    except ImportError:
        return False


def ensure_termux_browser():
    """Termux native needs a bionic chromium (Playwright's is glibc).

    Auto-install from TUR when missing and set CHROME_PATH.
    """
    try:
        from termux import ensure_browser
    except ImportError:
        return None
    return ensure_browser(auto=True)


def ask(text):
    STATE["messages"].append({"role": "user", "content": text})
    p = provider()
    if p.get("login_required") and not token():
        print(f"  {YELLOW}login required{RESET} — {p.get('login_hint') or ('isi ' + p['token_env'])}")
        print(f"  {DIM}check: /login {STATE['provider']}{RESET}")
        return
    if STATE["provider"] == "qwen" and not token():
        if not ensure_playwright():
            print(f"  {YELLOW}no QWEN_TOKEN and Playwright is not installed.{RESET}")
            print(f"  {DIM}either set QWEN_TOKEN (plain HTTP) or run: pip3 install playwright && playwright install chromium{RESET}")
            return
        try:
            ensure_termux_browser()
        except Exception as e:
            print(f"  {DIM}termux browser check: {e}{RESET}")
        from qwen_browser import ask as qwen_ask
        print(f"  {LIME}▸ {STATE['model']}{RESET} ", end="", flush=True)
        try:
            answer = qwen_ask(text, STATE["model"])
        except Exception as e:
            print(f"\n  {RED}error{RESET} {e}")
            return
        print(answer if answer else f"{RED}(empty){RESET}")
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
        print(f"  {RED}error{RESET} {http_error(e)}")
        return
    except Exception as e:
        print(f"  {RED}error{RESET} {e}")
        return

    ctype = (resp.headers.get("Content-Type") or "").lower()
    if "text/event-stream" not in ctype:
        raw = resp.read()[:300].decode("utf-8", "replace")
        print(f"  {RED}error{RESET} non-stream response ({ctype or 'none'}): {raw}")
        return

    sys.stdout.write(f"  {LIME}▸ {STATE['model']}{RESET} ")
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
        print("\n" + DIM + "[stopped]" + RESET)
        return
    except Exception as e:
        print(f"\n  {RED}error{RESET} {e}")
        return
    print()
    answer = "".join(acc)
    if answer:
        STATE["messages"].append({"role": "assistant", "content": answer})


def cmd_models(arg=None):
    name = arg or STATE["provider"]
    if name not in PROVIDERS:
        print(f"  {RED}unknown provider:{RESET} {name}")
        return
    res = fetch_catalog(name, PROVIDERS[name], token(name))
    live = res.get("live")
    src = f"{LIME}live{RESET} {DIM}{res['source']}{RESET}" if live else f"{YELLOW}builtin{RESET} {DIM}{res['source']}{RESET}"
    print(f"  {DIM}source:{RESET} {src}")
    for i, mid in enumerate(res["items"], 1):
        mark = f"{LIME}●{RESET}" if mid == STATE["model"] else f"{DIM}○{RESET}"
        print(f"  {mark} {i:>2}. {WHITE}{mid}{RESET}")
    if res.get("error"):
        print(f"  {DIM}! {res['error']}{RESET}")


def cmd_providers():
    print(f"  {'':2} {'id':<10} {'label':<10} {'login':<6} {'top model'}")
    for key, p in PROVIDERS.items():
        cur = f"{LIME}●{RESET}" if key == STATE["provider"] else f"{DIM}○{RESET}"
        auth = f"{LIME}yes{RESET}" if is_logged_in(key) else f"{YELLOW}no{RESET}"
        print(f"  {cur} {key:<10} {p['label']:<10} {auth:<14} {DIM}{p['models'][0]}{RESET}")


def slash(line_):
    parts = line_[1:].split()
    if not parts:
        return
    opt = parts[0].lower()
    arg = parts[1] if len(parts) > 1 else None
    if opt in ("quit", "exit", "q"):
        STATE["quit"] = True
    elif opt in ("help", "?"):
        print(f"  {DIM}/provider <id>   ganti provider{RESET}")
        print(f"  {DIM}/model <id>      ganti model{RESET}")
        print(f"  {DIM}/models [id]     list models (live when logged in){RESET}")
        print(f"  {DIM}/providers       daftar provider{RESET}")
        print(f"  {DIM}/login [id]      login status + token env{RESET}")
        print(f"  {DIM}/clear           clear history{RESET}")
        print(f"  {DIM}/quit            keluar{RESET}")
    elif opt == "providers":
        cmd_providers()
    elif opt == "models":
        cmd_models(arg)
    elif opt == "login":
        name = arg or STATE["provider"]
        if name not in PROVIDERS:
            print(f"  {RED}unknown provider:{RESET} {name}")
            return
        pr = PROVIDERS[name]
        state = f"{LIME}logged in{RESET}" if is_logged_in(name) else f"{YELLOW}not logged in{RESET}"
        print(f"  {DIM}provider:{RESET} {name}  {state}")
        print(f"  {DIM}token env:{RESET} {pr['token_env']}")
        if pr.get("login_hint"):
            print(f"  {DIM}hint:{RESET} {pr['login_hint']}")
        if not pr.get("login_required"):
            print(f"  {DIM}no login needed (anon/browser){RESET}")
    elif opt == "provider" and arg:
        if arg not in PROVIDERS:
            print(f"  {RED}unknown provider:{RESET} {arg}")
            return
        STATE["provider"] = arg
        STATE["model"] = PROVIDERS[arg]["models"][0]
        STATE["messages"] = []
        STATE["chat_id"] = None
        print(f"  {DIM}provider →{RESET} {arg}  {DIM}model →{RESET} {STATE['model']}")
        print(f"  {status_line()}")
    elif opt == "model" and arg:
        STATE["model"] = arg
        print(f"  {DIM}model →{RESET} {arg}")
    elif opt == "clear":
        STATE["messages"] = []
        STATE["chat_id"] = None
        print(f"  {DIM}✓ history cleared{RESET}")
    else:
        print(f"  {RED}unknown command:{RESET} /{opt}")


def banner():
    top = "─" * len(" boneCODE  opencode's twin. ")
    print()
    print(f"  {SKY}┌{top}┐{RESET}")
    print(f"  {SKY}│{RESET} {BOLD}{WHITE}boneCODE{RESET}  {DIM}opencode's twin.{RESET} {SKY}│{RESET}")
    print(f"  {SKY}└{top}┘{RESET}")
    print()


def _hard_exit(*_):
    """Ctrl-C always exits, even mid-Playwright (which swallows SIGINT)."""
    try:
        print("\n" + DIM + "bye." + RESET, flush=True)
    except Exception:
        pass
    os._exit(130)


def main():
    signal.signal(signal.SIGINT, _hard_exit)
    ap = argparse.ArgumentParser(prog="bonecode", add_help=True)
    ap.add_argument("prompt", nargs="*")
    ap.add_argument("--provider")
    ap.add_argument("--model")
    ap.add_argument("--models", action="store_true")
    args = ap.parse_args()

    if args.provider:
        if args.provider not in PROVIDERS:
            print(f"unknown provider: {args.provider}", file=sys.stderr)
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

    banner()
    print(status_line())
    print()
    while True:
        try:
            line_ = input(prompt_line()).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line_:
            continue
        if line_.startswith("/"):
            slash(line_)
            if STATE.get("quit"):
                break
            continue
        ask(line_)


if __name__ == "__main__":
    main()
