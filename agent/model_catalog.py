#!/usr/bin/env python3
"""Model list: only real endpoints (requires login/token), else builtin list.

No external catalogue (models.dev) — those ids are account-independent guesses.
"""
import json
import os
import urllib.error
import urllib.request

UA = "okhttp/4.12.0"

# provider -> candidate (path, method) probes, tried in order
CANDIDATES = {
    "qwen": [("/api/v2/models/", "GET"), ("/api/v2/models", "GET")],
    "deepseek": [("/api/v0/models", "GET")],
    "claude": [("/v1/models", "GET")],
    "chatgpt": [("/backend-api/models", "GET")],
    "kimi": [("/kimi.gateway.config.v1.ConfigService/GetAvailableModels", "POST")],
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
    h = {"User-Agent": UA, "Accept": "application/json"}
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


def fetch(name, p, token=""):
    """Live endpoint only. Returns source = endpoint path or 'builtin'."""
    base = (os.environ.get("QWEN_BASE_URL") or p["base"]).rstrip("/")
    errors = []
    probes = []
    if p.get("models_path"):
        probes.append((p["models_path"], "GET"))
    probes += CANDIDATES.get(name, [])
    seen = set()
    for path, method in probes:
        if (path, method) in seen:
            continue
        seen.add((path, method))
        ids, err = _probe(base + path, token, p.get("auth", "bearer"), method)
        if ids:
            return {"items": ids, "source": f"{method} {path}", "live": True}
        errors.append(f"{method} {path}: {err}")
    return {
        "items": list(p.get("models") or []),
        "source": "builtin (butuh login untuk daftar real)",
        "live": False,
        "error": "; ".join(errors[:2]),
    }
