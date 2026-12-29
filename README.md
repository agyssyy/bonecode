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
- **Terminal TUI** with streaming SSE and slash commands.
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

## Termux (Android)

Node on Termux reports `process.platform = "android"`, which Playwright rejects
(`unsupported platform: android`). boneCODE now sets
`PLAYWRIGHT_HOST_PLATFORM_OVERRIDE=ubuntu24.04-arm64` automatically before launching
Playwright, and falls back to the full chromium binary when `chromium_headless_shell`
is missing.

Manual fallback if you run Playwright yourself:

```sh
PLAYWRIGHT_HOST_PLATFORM_OVERRIDE=ubuntu24.04-arm64 python3 -m playwright install chromium
# or use the Termux chromium build directly:
pkg install chromium
export CHROME_PATH=$(command -v chromium)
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
