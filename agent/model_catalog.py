#!/usr/bin/env python3
"""Shared model-list fetcher: forced endpoint probe, then public catalogue fallback."""
import json
import os
import tempfile
import time
import urllib.error
import urllib.request

UA = "okhttp/4.12.0"
CACHE = os.path.join(tempfile.gettempdir(), "models.dev.json")
CACHE_TTL = 24 * 3600
MODELS_DEV = "https://models.dev/api.json"

CATALOG = {
    "qwen": ("alibaba", "qwen"),
    "deepseek": ("deepseek", "deepseek"),
    "claude": ("anthropic", "claude"),
    "chatgpt": ("openai", "gpt"),
    "kimi": ("moonshotai", "kimi"),
}

SKIP = ("embed", "tts", "audio", "image", "realtime", "moderation", "whisper",
        "dall-e", "sora", "veo", "asr", "ocr", "transcribe", "speech", "bge", "rerank",
        "healthcare", "daybreak")

# provider -> candidate (path, method) probes, tried in order
CANDIDATES = {
    "qwen": [("/api/v2/models/", "GET"), ("/api/v2/models", "GET"), ("/v1/models", "GET")],
    "deepseek": [("/v1/models", "GET"), ("/models", "GET"), ("/api/v0/models", "GET"),
                 ("/api/v0/models", "POST")],
    "claude": [("/v1/models", "GET"), ("/models", "GET")],
    "chatgpt": [("/backend-api/models", "GET"), ("/v1/models", "GET"), ("/models", "GET")],
    "kimi": [("/kimi.gateway.config.v1.ConfigService/GetAvailableModels", "POST"),
             ("/kimi.gateway.config.v1.ConfigService/GetAvailableModels", "GET"),
             ("/v1/models", "GET"), ("/api/v1/models", "GET")],
}


def extract_ids(payload):
    rows = payload
    for _ in range(2):
        if isinstance(rows, dict):
            for key in ("data", "models", "list", "items"):
                if key in rows:
                    rows = rows[key]
                    break
    if not isinstance(rows, list):
        return []
    out = []
    for m in rows:
        if isinstance(m, dict):
            mid = m.get("id") or m.get("model") or m.get("name") or m.get("model_id")
            if mid:
                out.append(str(mid))
        elif isinstance(m, str):
            out.append(m)
    return out


def _probe(url, token, auth, method="GET"):
    h = {"User-Agent": UA, "Accept": "application/json",
         "X-Platform": "android", "X-Client-Version": "2.11.0",
         "X-Request-Id": os.urandom(8).hex()}
    if token:
        if auth == "bearer":
            h["Authorization"] = "Bearer " + token
        else:
            h["x-api-key"] = token
    data = b"{}" if method == "POST" else None
    if data:
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        resp = urllib.request.urlopen(req, timeout=15)
        raw = resp.read()
        ctype = (resp.headers.get("Content-Type") or "").lower()
    except urllib.error.HTTPError as e:
        return None, f"HTTP {e.code}"
    except Exception as e:
        return None, str(e)
    if "json" not in ctype:
        return None, f"non-json ({ctype})"
    try:
        ids = extract_ids(json.loads(raw))
    except Exception as e:
        return None, f"bad json: {e}"
    if not ids:
        return None, "no ids"
    return ids, None


def catalog():
    try:
        if os.path.exists(CACHE) and time.time() - os.path.getmtime(CACHE) < CACHE_TTL:
            return json.load(open(CACHE, encoding="utf-8"))
    except Exception:
        pass
    try:
        raw = urllib.request.urlopen(urllib.request.Request(MODELS_DEV, headers={"User-Agent": UA}), timeout=40).read()
        data = json.loads(raw)
        with open(CACHE, "wb") as f:
            f.write(raw)
        return data
    except Exception:
        return {}


def catalog_ids(cat, name):
    """Model ids for one provider, newest release first, deprecated dropped."""
    spec = CATALOG.get(name)
    if not spec or not cat:
        return []
    key, needle = spec
    models = (cat.get(key) or {}).get("models") or {}
    if not isinstance(models, dict):
        return []
    rows = []
    for mid, meta in models.items():
        low = (str(mid) + " " + str((meta or {}).get("id", ""))).lower()
        if needle not in low or any(s in low for s in SKIP):
            continue
        if (meta or {}).get("status") == "deprecated":
            continue
        rows.append(((meta or {}).get("release_date") or "", str(mid)))
    rows.sort(key=lambda r: (r[0], r[1]), reverse=True)
    return [mid for _, mid in rows]


def fetch(name, p, token=""):
    """Force model list: live probes first, models.dev catalogue second, builtin last."""
    base = os.environ.get("QWEN_BASE_URL") or p["base"]
    base = base.rstrip("/")
    errors = []
    probes = []
    if p.get("models_path"):
        probes.append((p["models_path"], "GET"))
    probes += CANDIDATES.get(name, [])
    seen = set()
    for path, method in probes:
        key = (path, method)
        if key in seen:
            continue
        seen.add(key)
        ids, err = _probe(base + path, token, p.get("auth", "bearer"), method)
        if ids:
            return {"items": ids, "source": f"{method} {path}"}
        errors.append(f"{method} {path}: {err}")
    ids = catalog_ids(catalog(), name)
    if ids:
        return {"items": ids, "source": "models.dev"}
    return {"items": list(p.get("models") or []), "source": "builtin",
            "error": "; ".join(errors[:3])}
