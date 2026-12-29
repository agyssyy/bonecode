#!/usr/bin/env python3
"""Loop: fresh browser context per attempt, try to get a Qwen chat reply.

WAF (x5secdata/punish) is probabilistic; this retries with a clean context
until the streamed answer comes through.

Usage: python3 agent/qwen_retry.py "pertanyaan" [max_attempts]
Writes the answer (when found) to /tmp/qwen_answer.txt and logs progress.
"""
import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qwen_browser as qb  # noqa: E402


async def one(text):
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True, executable_path=qb.find_chrome(),
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        ctx = await browser.new_context(user_agent=qb.UA,
                                        viewport={"width": 412, "height": 915},
                                        locale="id-ID")
        page = await ctx.new_page()
        box = {"text": ""}

        async def on_response(r):
            if "/api/v2/chat/completions" not in r.url or r.request.method != "POST":
                return
            try:
                body = await r.text()
            except Exception:
                return
            if "punish" in body or "FAIL_SYS_USER_VALIDATE" in body:
                return
            txt = qb.parse_sse_text(body)
            if txt:
                box["text"] = txt

        page.on("response", lambda r: asyncio.create_task(on_response(r)))
        try:
            await page.goto(qb.URL, wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_timeout(4500)
            await qb.dismiss_gates(page)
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
                await qb.dismiss_gates(page)
                await page.wait_for_timeout(1500)
                ta = page.locator("textarea").first
                await ta.click()
                await ta.fill(text)
                await page.locator("button[aria-label=Kirim]").click()
            for _ in range(8):
                if box["text"]:
                    break
                await page.wait_for_timeout(2500)
        except Exception as e:
            print(f"  attempt error: {str(e)[:90]}", flush=True)
        await browser.close()
        return box["text"]


async def main():
    text = sys.argv[1] if len(sys.argv) > 1 else "halo, siapa kamu?"
    max_attempts = int(sys.argv[2]) if len(sys.argv) > 2 else 12
    t0 = time.time()
    for i in range(max_attempts):
        ans = await one(text)
        if ans:
            with open("/tmp/qwen_answer.txt", "w") as f:
                f.write(ans)
            print(f"OK attempt {i} in {time.time()-t0:.0f}s: {ans[:200]}", flush=True)
            return
        print(f"attempt {i} empty ({time.time()-t0:.0f}s)", flush=True)
        await asyncio.sleep(2)
    print("ALL ATTEMPTS EMPTY", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
