# boneCODE

> **opencode's twin.**

Terminal AI agent multi-provider: **Python** untuk backend & TUI, **JavaScript/CSS** untuk web UI. Tanpa Rust, tanpa dependency eksternal (stdlib saja), palet rata (navy / sky / light / lime) — tanpa gradasi, tanpa kartu bulat.

```
┌───────────────────────────┐
│ boneCODE  opencode's twin.│
└───────────────────────────┘
```

## Fitur

- **5 provider** dalam satu antarmuka: Qwen, DeepSeek, Claude, ChatGPT, Kimi.
- **TUI terminal** (default) dengan streaming SSE dan perintah garis-miring.
- **Web UI** opsional (`--web`) dengan backend HTTP + SSE, frontend JS/CSS.
- **Model live**: daftar model hanya dari endpoint provider (butuh login). Tanpa login, pakai daftar bawaan — tidak ada katalog pihak ketiga.
- **Qwen tanpa login**: chat lewat Chromium (Playwright) menembus WAF `x5secdata`, retry otomatis.
- Kompatibel shell apa pun: bash, zsh, sh, mksh, Termux.

## Instalasi

```sh
git clone https://github.com/agyssyy/bonecode.git
cd bonecode
chmod +x bonecode
```

Butuh Python 3.9+. Untuk chat Qwen anonim: Playwright + Chromium
(`pip install playwright` lalu `playwright install chromium`; script juga mencari Chromium di `/root/.cache/ms-playwright`).

## Menjalankan

```sh
export QWEN_TOKEN=...          # opsional; lihat tabel provider
./bonecode                     # TUI terminal
./bonecode "halo"              # one-shot
./bonecode --provider claude --model claude-opus-5-6
./bonecode --models            # daftar model provider aktif
./bonecode --web               # web UI di http://127.0.0.1:8765
```

Ganti port/host web: `QWEN_PORT=9000 QWEN_HOST=0.0.0.0 ./bonecode --web`.

## Perintah TUI

| Perintah | Fungsi |
|---|---|
| `/provider <id>` | ganti provider |
| `/model <id>` | ganti model |
| `/models [id]` | ambil daftar model live |
| `/providers` | daftar provider |
| `/login [id]` | status login + env yang dibutuhkan |
| `/clear` | hapus riwayat |
| `/help` | bantuan |
| `/quit` | keluar |

## Provider

| id | base | chat path | auth | model default |
|---|---|---|---|---|
| `qwen` | `chat.qwen.ai` | `/api/v2/chat/completions` | Bearer `QWEN_TOKEN` / anon (browser) | `qwen3.7-plus`, `qwen3.8-max` |
| `deepseek` | `chat.deepseek.com` | `/api/v0/chat/completion` | Bearer `DEEPSEEK_TOKEN` | `deepseek-chat`, `deepseek-reasoner` |
| `claude` | `api.anthropic.com` | `/v1/messages` | `x-api-key` `CLAUDE_TOKEN` | `claude-sonnet-4-5`, `claude-opus-4-5`, `claude-haiku-4-5` |
| `chatgpt` | `chatgpt.com` | `/backend-api/conversation` | Bearer `CHATGPT_TOKEN` | `gpt-5`, `gpt-5.6-luna`, `gpt-4o` |
| `kimi` | `www.kimi.com` | gRPC-web `ChatService/Chat` | Bearer `KIMI_TOKEN` | `kimi-k2.5`, `kimi-k2.5-thinking` |

- Provider ber-`login_required` akan menjawab **"login dulu"** dengan petunjuk env yang harus diisi bila token kosong.
- Override base: `QWEN_BASE_URL=http://127.0.0.1:8080 ./bonecode`.

## Struktur

```
bonecode           launcher (TUI default, --web untuk web UI)
cli.py             TUI terminal — palet navy/sky/light/lime, flat
server.py          backend web HTTP + SSE
web/index.html     frontend web
web/style.css      CSS flat, tanpa gradasi
web/app.js         streaming SSE, ganti provider, refresh model
web/logo.svg       logo boneCODE — "opencode's twin."
agent/providers.json    registry 5 provider + path/header/login
agent/model_catalog.py  fetcher model (endpoint live → builtin)
agent/qwen_browser.py   chat Qwen via Chromium (tembus WAF)
agent/qwen_retry.py     retry loop chat Qwen
agent/main.py           runtime stdio line-JSON
agent/tools.js          tool layer Node
scripts/fetch_models.py ambil daftar model live
```

## Endpoint backend web

| Method | Path | Fungsi |
|---|---|---|
| GET | `/` | frontend |
| GET | `/app.js`, `/style.css`, `/logo.svg` | asset |
| GET | `/api/providers` | daftar provider + model |
| GET | `/api/models?provider=` | daftar model live |
| POST | `/api/chat` | SSE `{provider, model, messages}` |

Provider terkunci tanpa token menjawab `401 {"error":"login_required","hint":"..."}`.

## Fetch model

```sh
python3 scripts/fetch_models.py            # semua provider
python3 scripts/fetch_models.py qwen       # satu provider
```

Hanya probe endpoint provider. Kalau endpoint menolak (butuh login), keluar daftar bawaan dengan label `builtin`. Tidak ada katalog pihak ketiga.

## Catatan

- Chat Qwen anonim melewati WAF probabilistik — perlu beberapa percobaan (30–90 detik).
- `playwright` dibutuhkan untuk chat Qwen anon: `pip3 install --break-system-packages playwright && playwright install chromium` (atau set `BONECODE_PYTHON` ke python yang punya playwright).
- Nama model di daftar bawaan diambil dari string APK resmi, bukan dari katalog luar.
- Claude/ChatGPT/DeepSeek/Kimi butuh kredensial; tanpa itu agent meminta login.
- Semua kredensial dibaca dari environment — tidak ada token yang disimpan di repo.

## Lisensi

MIT
