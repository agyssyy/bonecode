# boneCODE

> **opencode's twin.**

Multi-provider terminal AI agent. **Python** for the TUI and runtime, **JavaScript** only for the tool layer. No Rust, no external dependencies (stdlib only), flat palette (navy / sky / light / lime) — no gradients, no rounded cards.

```
┌────────────────────────────┐
│ boneCODE  opencode's twin. │
└────────────────────────────┘
```

## Features

- **5 providers** behind one interface: Qwen, DeepSeek, Claude, ChatGPT, Kimi.
- **Terminal TUI** (default on a tty): opencode-like layout with header stats
  (model / provider / session / uptime), sidebar (you / tools / plan), chat log
  and an input box. Falls back to the classic line UI when stdin is not a tty
  (`cli.py --models`, pipes, etc.). Streaming SSE + slash commands still work.
- **Live models**: model lists come only from the provider endpoint (login required). Without login, a built-in list is shown — no third-party catalogue.
- **Qwen without login**: chats through Playwright's Chromium to get past the `x5secdata` WAF, with retries.
- **Playwright is optional**: set `QWEN_TOKEN` and Qwen chats over plain HTTP — no browser needed.
- **Ctrl-C always exits**, even mid-request.
- Works in any shell: bash, zsh, sh, mksh, Termux.

## Install

```sh
git clone https://github.com/agyssyy/bonecode.git
cd bonecode
chmod +x bonecode
```

Requires Python 3.9+.

For anonymous Qwen (no token) you also need Playwright and its Chromium:

```sh
pip install playwright
playwright install chromium
```

Playwright downloads its own Chromium — nothing is hardcoded. Set `CHROME_PATH` to point at a different browser if you want. If you don't want to install Playwright at all, set `QWEN_TOKEN` and Qwen uses plain HTTP instead.

## Run

```sh
export QWEN_TOKEN=...          # optional; see the provider table
./bonecode                     # terminal TUI
./bonecode "hello"             # one-shot
./bonecode --provider claude --model claude-sonnet-4-5
./bonecode --models            # model list for the active provider
./bonecode --provider qwen --models
```

Override the base URL: `QWEN_BASE_URL=http://127.0.0.1:8080 ./bonecode`.

## TUI commands

| Command | What it does |
|---|---|
| `/provider <id>` | switch provider |
| `/model <id>` | switch model |
| `/models [id]` | fetch the live model list |
| `/providers` | list providers |
| `/login [id]` | login status + required token env |
| `/clear` | clear history |
| `/help` | help |
| `/quit` | exit |

## Providers

| id | base | chat path | auth | default models |
|---|---|---|---|---|
| `qwen` | `chat.qwen.ai` | `/api/v2/chat/completions` | Bearer `QWEN_TOKEN` / anon (browser) | `qwen3.7-plus`, `qwen3.8-max` |
| `deepseek` | `chat.deepseek.com` | `/api/v0/chat/completion` | Bearer `DEEPSEEK_TOKEN` | `deepseek-chat`, `deepseek-reasoner` |
| `claude` | `api.anthropic.com` | `/v1/messages` | `x-api-key` `CLAUDE_TOKEN` | `claude-sonnet-4-5`, `claude-opus-4-5`, `claude-haiku-4-5` |
| `chatgpt` | `chatgpt.com` | `/backend-api/conversation` | Bearer `CHATGPT_TOKEN` | `gpt-5`, `gpt-5.6-luna`, `gpt-4o` |
| `kimi` | `www.kimi.com` | gRPC-web `ChatService/Chat` | Bearer `KIMI_TOKEN` | `kimi-k2.5`, `kimi-k2.5-thinking` |

Providers with `login_required` reply **"login required"** with a hint when the token env is empty. Check with `/login`.

## Layout

```
bonecode               TUI launcher
cli.py                 terminal TUI — navy/sky/light/lime palette, flat
agent/providers.json   registry of 5 providers + paths/headers/login
agent/model_catalog.py model fetcher (live endpoint → builtin)
agent/qwen_browser.py  Qwen chat via Chromium (gets past the WAF)
agent/qwen_retry.py    retry loop for Qwen chat
agent/main.py          stdio line-JSON runtime
agent/tools.js         Node tool layer
scripts/fetch_models.py fetch live model lists
```

## Fetch models

```sh
python3 scripts/fetch_models.py            # all providers
python3 scripts/fetch_models.py qwen       # one provider
```

Order: probe the provider endpoint (a few candidate paths + methods), then fall back to the built-in list. Providers that refuse (login required) return the built-in list labelled `builtin`. There is no third-party catalogue.

## Windows / macOS / Linux

The bundle ships Node.js so Playwright runs without a system Node:

- `pydeps/playwright/driver/node.gz` (Linux/macOS) and `node.exe.gz` (Windows)
  are unpacked to `driver/node` (or `node.exe`) on first run by `cli.py`.
- Windows: run `bonecode.bat` (PowerShell or cmd). It sets `PYTHONPATH=pydeps`.
- macOS/Linux/proot: run `./bonecode`.

Chromium is still downloaded per machine:

```sh
python -m playwright install chromium
```

## Termux (Android)

`bonecode-full.zip` already carries Playwright (Python + JS driver) in `pydeps/`,
so no `pip install playwright` is needed. Two things still apply on Termux native:

1. **Chromium** — Playwright's Chromium is glibc; Termux is bionic. boneCODE looks for
   a Termux chromium first (`$PREFIX/bin/chromium-beta`, `$PREFIX/bin/chromium`,
   `$PREFIX/opt/...`, `CHROME_PATH`) and if it is missing installs it automatically
   from TUR (`pkg install tur-repo && pkg install chromium-beta`) — see
   `agent/termux.py`.
2. **Platform** — Node on Termux reports `process.platform = "android"`. Playwright's
   driver rejects that in `computeDefaultCacheDirectory()`; the launcher sets
   `PLAYWRIGHT_BROWSERS_PATH` (which bypasses that check) and
   `PLAYWRIGHT_HOST_PLATFORM_OVERRIDE=ubuntu24.04-arm64`.

Manual, if the auto steps are skipped:

```sh
export PLAYWRIGHT_HOST_PLATFORM_OVERRIDE=ubuntu24.04-arm64
export PLAYWRIGHT_BROWSERS_PATH=$HOME/.cache/ms-playwright
export PLAYWRIGHT_NODEJS_PATH=$(which node)   # Node >= 20
which chromium 2>/dev/null || (pkg install tur-repo && pkg install chromium-beta)
export CHROME_PATH=$(command -v chromium-beta || command -v chromium)
```

Or install chromium via Playwright's downloader instead (works in proot Ubuntu):

```sh
PLAYWRIGHT_HOST_PLATFORM_OVERRIDE=ubuntu24.04-arm64 \
PLAYWRIGHT_BROWSERS_PATH=$HOME/.cache/ms-playwright \
python3 -m playwright install chromium
```

Rebuild the bundle yourself:

```sh
python3 scripts/bundle.py      # creates pydeps/ from the installed playwright
```

## Notes

- Anonymous Qwen chat goes through a probabilistic WAF — it may take a few attempts (30–90 s).
- Qwen without a token needs Playwright: `pip3 install --break-system-packages playwright && playwright install chromium`. With `QWEN_TOKEN` set, plain HTTP is used and Playwright is not needed.
- Claude/ChatGPT/DeepSeek/Kimi need credentials; without them the agent asks you to log in.
- Tokens are read from the environment only — nothing is stored in the repo.
- Model names in the built-in lists come from the official APK strings, not from an outside catalogue.
- Ctrl-C always exits, including while a Qwen chat is running.

## License

MIT
