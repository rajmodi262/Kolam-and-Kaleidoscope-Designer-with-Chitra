"""The card as the browser draws it, read back by the app. Skipped where no browser is installed."""
import base64
import functools
import http.server
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from kolam_core import kolam_paths, name_in_image, qr_rows
from sikku import generate_sikku_kolam, name_kolam

playwright = pytest.importorskip("playwright.sync_api")
ROOT = Path(__file__).parent.parent


@pytest.fixture(scope="module")
def page():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        log_message = lambda *_: None
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=ROOT / "player"))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with playwright.sync_playwright() as p:
        browser = None
        for channel in (None, "msedge", "chrome"):
            try:
                browser = p.chromium.launch(channel=channel)
                break
            except playwright.Error:
                pass
        if not browser:
            pytest.skip("no browser")
        page = browser.new_page()
        page.goto(f"http://127.0.0.1:{server.server_port}/index.html")
        yield page
        browser.close()
    server.shutdown()


def show(page, kolam, card):
    args = {**kolam_paths(kolam), "summary": kolam.summary, "living": False, "others": [], "letters": None,
            "card": {"dedication": "", "tall": False, "paper": "#A34A28", "link": "https://example.org", "qr": qr_rows("https://example.org"), **card}}
    page.evaluate("args => window.postMessage({type: 'streamlit:render', args}, '*')", args)
    page.wait_for_function("title => data?.card.title === title", arg=card["title"])


def card_picture(page):
    return base64.b64decode(page.evaluate("document.getElementById('card').toDataURL()").partition(",")[2])


@pytest.mark.parametrize("name, more", [("RAJ", {}), ("கோலம்", {"tall": True}), ("MEENA", {"dedication": "Paati"})])
def test_the_real_card_is_read_back(page, name, more):
    show(page, name_kolam(name), {"name": name, "title": name, **more})
    assert name_in_image(card_picture(page)) == name


def test_a_hidden_name_is_not_in_the_file_name(page):
    show(page, name_kolam("RAJ"), {"name": "RAJ", "title": "Whose name is this?"})
    assert page.evaluate("fileName()") == "kolam_card.png"
    assert "RAJ" not in page.evaluate("document.getElementById('card').getAttribute('aria-label')")


def test_a_kolam_can_be_finished_without_a_mouse(page):
    show(page, generate_sikku_kolam(3, "diamond", 1, 0), {"name": "", "title": "My first kolam", "mine": True})
    page.click("#trace")
    for _ in range(40):
        if page.is_visible("#card"):
            break
        page.focus("#next")
        page.keyboard.press("Enter")
    assert page.is_visible("#card") and "finished" in page.inner_text("#status")
