#!/usr/bin/env python3
"""Force-fetch live model lists per provider and write them into providers.json.

Order: endpoint probes (every candidate path/method) -> models.dev catalogue ->
builtin list. Only valid JSON with model ids is accepted, so a blocked endpoint
never wipes the list.

Usage: python3 scripts/fetch_models.py [provider ...]
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "agent"))

from model_catalog import fetch  # noqa: E402

REG = os.path.join(ROOT, "agent", "providers.json")


def main():
    reg = json.load(open(REG, encoding="utf-8"))
    targets = sys.argv[1:] or list(reg["providers"])
    changed = []
    for name in targets:
        p = reg["providers"].get(name)
        if not p:
            print(f"{name}: unknown provider")
            continue
        token = os.environ.get(p.get("token_env", ""), "")
        res = fetch(name, p, token)
        items = res["items"]
        if items and items != p.get("models"):
            p["models"] = items
            changed.append(name)
        print(f"{name}: {len(items)} models ({res['source']})")
        for mid in items[:12]:
            print(f"  - {mid}")
        if res.get("error"):
            print(f"  ! {res['error']}")
    if changed:
        json.dump(reg, open(REG, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
        print("updated:", ", ".join(changed))
    else:
        print("no changes written")


if __name__ == "__main__":
    main()
