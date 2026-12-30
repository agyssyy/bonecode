#!/usr/bin/env python3
"""Qwen chat through a real Chromium page (Playwright).

Plain HTTP to chat.qwen.ai is blocked by Alibaba's WAF (x5secdata/punish), so
this drives the actual web UI: answer the age gate, type, send, then read the
reply from the streamed /api/v2/chat/completions response or, when the stream
was blocked, from the page DOM. WAF is probabilistic, so each attempt uses a
fresh browser context.

Usage: python3 agent/qwen_browser.py "halo" [--model qwen3.7-plus]
"""
import asyncio
import json
import os
import re
import sys

# Playwright downloads its own chromium; no hardcoded path needed.
# CHROME_PATH is an optional override.

UA = ("Mozilla/5.0 (Linux; Android 16; 25080RABDG) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36")
URL = "https://chat.qwen.ai/"
NOISE = ("Qwen", "Aplikasi resmi dari Qwen", "Obrolan", "Agen", "Masuk",
         "Bisa saya bantu?", "Tanya Qwen, Ketahui Lebih Banyak.",
         "Berpikir selesai", "Menelusuri web", "Lewati", "X",
         "Dengan menggunakan Qwen, Anda menyetujui Ketentuan Layanan dan Kebijakan Privasi kami.")
# NOTE: NOISE holds the Indonesian strings the Qwen web UI renders (locale id-ID).
# They are site text, not messages from boneCODE.


def find_chrome():
    """CHROME_PATH override, else a chromium binary that actually exists.

    An interrupted Playwright download can leave an empty chromium-* dir; a
    path that is not a regular executable file makes the launch fail with
    ENOENT, so validate existence and the x bit here.
    """
    def usable(path):
        return bool(path) and os.path.isfile(path) and os.access(path, os.X_OK)

    override = os.environ.get("CHROME_PATH")
    if usable(override):
        return override
    import glob
    cache = os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or os.path.expanduser("~/.cache/ms-playwright")
    patterns = (
        "chromium_headless_shell-*/chrome-headless-shell-linux*/chrome-headless-shell",
        "chromium-*/chrome-linux*/chrome",
        "chromium-*/chrome-mac*/Chromium.app/Contents/MacOS/Chromium",
        "chromium-*/chrome-mac*/Chromium",
        "chromium-*/chrome-win*/chrome.exe",
    )
    for pattern in patterns:
        hits = [h for h in sorted(glob.glob(os.path.join(cache, pattern))) if usable(h)]
        if hits:
            return hits[-1]
    return None


async def dismiss_gates(page):
    """Answer the age drawer (adult year + Lanjutkan) and any 'Lewati'."""
    if await page.locator(".ant-drawer-open").count():
        item = page.locator(".age-confirmation-mobile-wheel-item", has_text="1995").first
        if await item.count():
            await item.scroll_into_view_if_needed()
            await item.click()
        await page.wait_for_timeout(600)
        for b in await page.locator(".ant-drawer-open button").all():
            if (await b.inner_text()).strip() not in ("", "Tutup"):
                await b.click()
                break
        await page.wait_for_timeout(1500)
    for _ in range(3):
        w = page.get_by_text("Lewati", exact=True)
        if await w.count():
            try:
                await w.last.click(timeout=1500)
                await page.wait_for_timeout(500)
            except Exception:
                pass
        else:
            break


def parse_sse_text(raw):
    out = []
    for line in raw.splitlines():
        line = line.strip()
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if payload in ("", "[DONE]"):
            continue
        try:
            ev = json.loads(payload)
        except json.JSONDecodeError:
            continue
        delta = ((ev.get("choices") or [{}])[0]).get("delta") or {}
        piece = delta.get("content") or ev.get("response") or ""
        if isinstance(piece, str) and piece:
            out.append(piece)
    return "".join(out)


def dom_answer(body, prompt):
    """Best-effort answer from rendered page text."""
    cut = body.find("Dengan menggunakan Qwen")
    if cut != -1:
        body = body[:cut]
    idx = body.rfind(prompt)
    tail = body[idx + len(prompt):] if idx != -1 else body
    lines = [l.strip() for l in tail.split("\n")]
    keep = [l for l in lines if l and l not in NOISE and l != prompt]
    return "\n".join(keep).strip()


async def attempt(text, wait_s=40):
    try:
        from playwright.async_api import async_playwright
    except ImportError as e:
        raise RuntimeError(
            "Playwright is not installed. Run: "
            "pip3 install --break-system-packages playwright && playwright install chromium "
            "(or set QWEN_TOKEN to use plain HTTP instead)"
        ) from e

    # Node on Termux reports platform "android"; Playwright only knows linux/darwin/win.
    # The Playwright driver runs as a Node subprocess, so this must be in os.environ
    # BEFORE the driver starts - chapter and verse: set it unconditionally.
    if not os.environ.get("PLAYWRIGHT_HOST_PLATFORM_OVERRIDE"):
        import platform as _plat
        arch = _plat.machine().lower()
        suffix = "-arm64" if arch in ("aarch64", "arm64") else "-x64"
        os.environ["PLAYWRIGHT_HOST_PLATFORM_OVERRIDE"] = "ubuntu24.04" + suffix

    async with async_playwright() as p:
        launch = {"headless": True, "args": ["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"]}
        exe = find_chrome()
        if exe:
            launch["executable_path"] = exe
        try:
            browser = await p.chromium.launch(**launch)
        except Exception as e:
            if exe and "ENOENT" in str(e):
                # a half-downloaded browser; let Playwright pick its own
                launch.pop("executable_path", None)
                browser = await p.chromium.launch(**launch)
            else:
                raise
        ctx = await browser.new_context(user_agent=UA,
                                        viewport={"width": 412, "height": 915},
                                        locale="id-ID")
        page = await ctx.new_page()
        box = {"sse": "", "punish": False}

        async def on_response(r):
            if "/api/v2/chat/completions" not in r.url or r.request.method != "POST":
                return
            try:
                body = await r.text()
            except Exception:
                return
            if "punish" in body or "FAIL_SYS_USER_VALIDATE" in body:
                box["punish"] = True
                return
            txt = parse_sse_text(body)
            if txt:
                box["sse"] = txt

        page.on("response", lambda r: asyncio.create_task(on_response(r)))
        try:
            await page.goto(URL, wait_until="domcontentloaded", timeout=25000)
            await page.wait_for_timeout(4500)
            await dismiss_gates(page)
            ta = page.locator("textarea").first
            if not await ta.count():
                return ""
            await ta.click()
            await ta.fill(text)
            await page.wait_for_timeout(250)
            btn = page.locator("button[aria-label=Kirim]")
            if not await btn.count():
                return ""
            await btn.click()
            await page.wait_for_timeout(2500)
            if await page.locator(".ant-drawer-open").count():
                await dismiss_gates(page)
                await page.wait_for_timeout(1200)
                ta = page.locator("textarea").first
                if await ta.count():
                    await ta.click()
                    await ta.fill(text)
                    await page.locator("button[aria-label=Kirim]").click()

            for _ in range(max(1, wait_s // 3)):
                await page.wait_for_timeout(3000)
                await dismiss_gates(page)
                if box["sse"]:
                    break
                body = await page.evaluate("document.body.innerText")
                cand = dom_answer(body, text)
                if cand and len(cand) > 25 and "tidak memiliki izin" not in cand:
                    box["sse"] = cand
                    break
        except Exception:
            pass
        await browser.close()
        return box["sse"]


async def ask_async(text, model="qwen3.7-plus", attempts=8):
    for _ in range(attempts):
        ans = await attempt(text, wait_s=30)
        if ans and "tidak memiliki izin" not in ans:
            return ans
    return ""


def ask(text, model="qwen3.7-plus"):
    return asyncio.run(ask_async(text, model))


if __name__ == "__main__":
    args = sys.argv[1:]
    model = "qwen3.7-plus"
    if "--model" in args:
        i = args.index("--model")
        model = args[i + 1]
        args = args[:i] + args[i + 2:]
    print(ask(" ".join(args) if args else "halo", model))
