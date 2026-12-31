#!/usr/bin/env python3
"""boneCODE full-screen TUI (opencode-like layout), works on mobile and desktop.

Layout:
  ┌ header ──────────────────────────────┐
  │ Open source AI coding agent          │
  │ Model: qwen3.7-plus · Provider: qwen │
  └──────────────────────────────────────┘
  sidebar │ chat log
  (you / plan / tools) │ (messages)
  ───────────────────────────────────────
  input box  "Ask anything..."
"""
import json
import os
import select
import shutil
import subprocess
import sys
import termios
import time
import tty

ROOT = os.path.dirname(os.path.abspath(__file__))
AGENT = os.path.join(ROOT, "agent")
sys.path.insert(0, AGENT)

from model_catalog import fetch as fetch_catalog  # noqa: E402

REGISTRY = json.load(open(os.path.join(AGENT, "providers.json"), encoding="utf-8"))
PROVIDERS = REGISTRY["providers"]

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
BG = E + "48;5;17m"


def size():
    try:
        c = shutil.get_terminal_size((80, 24))
        return c.columns, c.lines
    except Exception:
        return 80, 24


class App:
    def __init__(self):
        self.provider = REGISTRY.get("default", "qwen")
        self.model = PROVIDERS[self.provider]["models"][0]
        self.messages = []          # [(role, text)]
        self.input = ""
        self.scroll = 0
        self.busy = False
        self.status = "idle"
        self.tok_per_s = 0.0
        self.tokens = 0
        self.tools_used = []
        self.plan = []
        self.session = os.urandom(4).hex()
        self.started = time.time()
        self.buf = ""

    # --- data -------------------------------------------------------
    def p(self):
        return PROVIDERS[self.provider]

    def logged(self):
        pr = self.p()
        return (not pr.get("login_required")) or bool(os.environ.get(pr["token_env"], ""))

    def model_list(self):
        return self.p()["models"]

    def refresh_models(self):
        name = self.provider
        res = fetch_catalog(name, self.p(), os.environ.get(self.p()["token_env"], ""))
        self.p()["models"] = res["items"]
        if self.model not in self.p()["models"]:
            self.model = self.p()["models"][0]
        self.status = f"models: {res['source']}"

    # --- rendering --------------------------------------------------
    def wrap(self, text, width):
        out = []
        for para in text.split("\n"):
            cur = ""
            for ch in para:
                cur += ch
                if len(cur) >= width:
                    out.append(cur)
                    cur = ""
            out.append(cur)
        return out or [""]

    def render(self, out):
        w, h = size()
        wide = w >= 96
        side_w = 22 if wide else 0
        main_w = w - side_w - 1

        buf = [E + "H" + E + "2J"]

        # header
        hdr = (f"{BOLD}{SKY}boneCODE{RESET} {DIM}opencode's twin.{RESET}"
               f" {DIM}·{RESET} {WHITE}{self.provider}{RESET}{DIM}/{RESET}{LIME}{self.model}{RESET}")
        buf.append(E + "2K" + hdr + "\r\n")
        sub = (f"{DIM}Model: {self.model} · Provider: {self.provider} · "
               f"Session: {self.session} · {int(time.time() - self.started)}s{RESET}")
        buf.append(E + "2K" + sub[:w] + "\r\n")
        buf.append(E + "2K" + DIM + "─" * w + RESET + "\r\n")

        body_h = max(3, h - 6)
        lines = self.build_main(main_w, body_h)
        for i in range(body_h):
            row = lines[i] if i < len(lines) else ""
            if wide:
                left = self.sidebar_row(i, side_w)
                buf.append(E + "2K" + left + " " + row[:main_w] + "\r\n")
            else:
                buf.append(E + "2K" + row[:w] + "\r\n")

        # input box
        buf.append(E + "2K" + DIM + "─" * w + RESET + "\r\n")
        ph = self.input or "Ask anything..."
        clr = WHITE if self.input else DIM
        buf.append(E + "2K" + f"{SKY}┌{RESET} {clr}{ph}{RESET}"
                   f"{SKY} ┐{RESET}  {DIM}{self.status}{RESET}\r\n")
        buf.append(E + "2K" + f"{DIM}Ctrl+C quit · Enter send · PgUp/PgDn scroll{RESET}")
        out.write("".join(buf))
        out.flush()

    def sidebar_row(self, i, width):
        w = width
        def pad(s, c=""):
            s = s[:w]
            return (c + s + RESET).ljust(w) if c else s.ljust(w)
        if i == 0:
            return pad("YOU", BOLD + SKY)
        if i == 1:
            last = next((t for role, t in reversed(self.messages) if role == "user"), "-")
            return pad(" " + last.replace("\n", " ")[: w - 2], WHITE)
        if i == 3:
            return pad("TOOLS", BOLD + SKY)
        if 4 <= i < 4 + min(5, len(self.tools_used)):
            return pad(" " + self.tools_used[i - 4][: w - 2], LIME)
        if i == 9:
            return pad("PLAN", BOLD + SKY)
        if 10 <= i < 10 + min(6, len(self.plan)):
            return pad(" " + self.plan[i - 10][: w - 2], DIM)
        return " " * w

    def build_main(self, w, h):
        lines = []
        for role, text in self.messages:
            if role == "user":
                lines.append(f"{SKY}You:{RESET} {WHITE}{text[:w - 6]}{RESET}")
                lines += [" " + l[:w - 2] for l in self.wrap(text, w - 6)][1:]
            elif role == "assistant":
                lines.append(f"{LIME}boneCODE:{RESET}")
                lines += [" " + l for l in self.wrap(text, w - 2)]
            else:
                lines.append(f"{RED}{text[:w]}{RESET}")
            lines.append("")
        if self.plan:
            lines.append(f"{DIM}Plan{RESET}")
            lines += [f" {YELLOW}›{RESET} {p}" for p in self.plan]
            lines.append("")
        lines = lines[-h:] if len(lines) > h else lines
        return lines

    # --- interaction ------------------------------------------------
    def submit(self, text):
        text = text.strip()
        if not text or self.busy:
            return
        if text.startswith("/"):
            self.command(text)
            return
        self.messages.append(("user", text))
        self.busy = True
        self.status = "thinking…"
        self.plan = ["Thinking…"]
        self.render(sys.stdout)
        t0 = time.time()
        answer = self.run_ask(text)
        dt = max(0.001, time.time() - t0)
        self.tokens += len(text.split()) + len(answer.split())
        self.tok_per_s = self.tokens / dt
        self.messages.append(("assistant", answer or "(empty)"))
        self.plan = []
        self.busy = False
        self.status = f"{self.tok_per_s:.1f} tok/s · {self.tokens} tokens"

    def run_ask(self, text):
        """Run the chat request through agent code in cli.py."""
        try:
            import cli as core
        except Exception as e:
            return f"error: {e}"
        core.STATE["provider"] = self.provider
        core.STATE["model"] = self.model
        core.STATE["messages"] = [{"role": r, "content": t} for r, t in self.messages]
        # capture stdout from core.ask
        import io
        old = sys.stdout
        buf = io.StringIO()
        sys.stdout = buf
        try:
            core.ask(text)
        finally:
            sys.stdout = old
        out = buf.getvalue()
        # strip ANSI
        import re as _re
        out = _re.sub(r"\x1b\[[0-9;]*m", "", out)
        return out.strip() or ""

    def command(self, text):
        if text in ("/quit", "/exit"):
            raise SystemExit
        if text == "/models":
            self.refresh_models()
            return
        if text == "/providers":
            self.messages.append(("system", "providers: " + ", ".join(PROVIDERS)))
            return
        try:
            import cli as core
            core.slash(text)
        except Exception as e:
            self.status = str(e)

    def key_event(self, ch):
        if ch in ("\r", "\n"):
            self.submit(self.input)
            self.input = ""
        elif ch in ("\x7f", "\b"):
            self.input = self.input[:-1]
        elif ch == "\x1b":
            return
        elif ch >= " ":
            self.input += ch


def main():
    app = App()
    if not sys.stdin.isatty():
        # non-tty fallback: delegate to the classic line UI
        import cli
        raise SystemExit(cli.main())
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    tty.setraw(fd)
    out = sys.stdout
    try:
        while True:
            app.render(out)
            r, _, _ = select.select([fd], [], [], 0.2)
            if not r:
                continue
            data = os.read(fd, 1024).decode("utf-8", "ignore")
            if not data:
                break
            for ch in data:
                if ch == "\x03":
                    return
                if ch == "\x1b":
                    continue
                app.key_event(ch)
            app.render(out)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        print("\n" + DIM + "bye." + RESET)


if __name__ == "__main__":
    main()
