"""Thirty visitors open the app at the same moment: python tools/crowd.py http://localhost:8501

Only for your own computer. Needs Playwright with a browser: pip install -r requirements-dev.txt
"""
import asyncio
import sys
import time

from playwright.async_api import Error, async_playwright


async def visit(browser, url):
    start = time.perf_counter()
    page = await browser.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    await page.goto(url, timeout=120_000)
    await page.get_by_text("Your name", exact=True).first.click(timeout=120_000)
    await page.get_by_label("Name", exact=True).first.wait_for(timeout=120_000)
    await page.frame_locator("iframe").first.locator("#card").wait_for(state="attached", timeout=120_000)
    errors += await page.locator("[data-testid=stException]").all_inner_texts()
    return time.perf_counter() - start, errors


async def main(url, number=30):
    async with async_playwright() as p:
        try:
            browser = await p.chromium.launch()
        except Error:
            browser = await p.chromium.launch(channel="msedge")
        results = await asyncio.gather(*(visit(browser, url) for _ in range(number)), return_exceptions=True)
    failed = [r for r in results if isinstance(r, BaseException) or r[1]]
    waits = sorted(r[0] for r in results if not isinstance(r, BaseException))
    print(f"{number} visitors, {len(failed)} failed" + (f", half were served in {waits[len(waits) // 2]:.1f} s, the last in {waits[-1]:.1f} s" if waits else ""), *failed[:3], sep="\n")


address = sys.argv[1] if sys.argv[1:] else "http://localhost:8501"
assert address.startswith(("http://localhost:", "http://127.0.0.1:")), "Only for your own computer"
asyncio.run(main(address))
