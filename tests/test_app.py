import base64
import json
import sys
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))

import chitra
import kolam_core
import sikku

MODES = ["Predefined Kolam", "Upload Image", "Draw Freehand", "Kaleidoscope Draw",
         "Conversational Drawing", "Generative Design"]
STORY_PAGES = ["Discover Kolam", "Draw Your First Kolam", "Name Kolam"]


@pytest.fixture(autouse=True)
def spoken(monkeypatch):
    """Keep the tests offline; collects what Chitra says aloud."""
    said = []

    class FakeTTS:
        def __init__(self, text, **kwargs):
            said.append(text)

        def write_to_fp(self, fp):
            fp.write(b"audio")

    monkeypatch.setattr(chitra, "gTTS", FakeTTS)
    st.cache_data.clear()  # Chitra caches her audio
    return said


@pytest.fixture
def shown(monkeypatch):
    """Collects the points of every pattern that is drawn."""
    drawn, draw = [], kolam_core.draw_kolam_static
    monkeypatch.setattr(kolam_core, "draw_kolam_static", lambda points, **kw: drawn.append(points) or draw(points, **kw))
    return drawn


def open_app(**state):
    at = AppTest.from_file(str(APP_DIR / "kolam.py"), default_timeout=60)
    for key, value in {"current_mode": "Predefined Kolam", **state}.items():
        at.session_state[key] = value
    at.run()
    assert not at.exception
    return at


def say(at, text):
    at.chat_input[0].set_value(text).run()
    assert not at.exception
    return at


def widget(elements, label):
    return next(e for e in elements if e.label == label)


def has_heading(at, text):
    return any(text in h.value for h in [*at.header, *at.subheader])


@pytest.mark.parametrize("mode", MODES)
def test_mode_loads(mode):
    at = open_app()
    widget(at.radio, "Kolam Source").set_value(mode).run()
    assert not at.exception
    assert not at.error
    assert at.session_state.current_mode == mode


@pytest.mark.parametrize("command,mode", [
    ("predefined", MODES[0]), ("upload", MODES[1]), ("freehand", MODES[2]),
    ("kaleidoscope", MODES[3]), ("conversational drawing", MODES[4]), ("generative design", MODES[5]),
    ("name kolam", STORY_PAGES[2])])
def test_chat_mode_switch_updates_radio(command, mode, spoken):
    start = MODES[1] if mode == MODES[0] else MODES[0]
    at = say(open_app(chitra_activated=True, current_mode=start), command)
    assert at.session_state.current_mode == mode
    assert widget(at.radio, "Page" if mode in STORY_PAGES else "Kolam Source").value == mode
    assert [m["content"] for m in at.session_state.messages if m["role"] == "user"] == [command]
    assert at.session_state.messages[-1]["role"] == "assistant"
    assert len(spoken) == 2  # welcome, then the reply


@pytest.mark.parametrize("scale,shown", [(5.0, 3.0), (0.1, 0.5), (2.0, 2.0)])
def test_scale_stays_within_the_slider(scale, shown):
    assert widget(open_app(scale=scale).slider, "Scale").value == shown


def test_chat_cannot_push_scale_out_of_range():
    at = say(open_app(chitra_activated=True), "scale 5")
    assert widget(at.slider, "Scale").value == 3.0


def test_generative_design_visited_directly():
    at = open_app(current_mode="Generative Design", gen_symmetry="mirror")
    assert at.session_state.generated_kolam.symmetry_group[0] == "D"  # one kolam is there from the start
    first, number = at.session_state.generated_kolam, at.session_state.gen_seed
    widget(at.button, "Generate New Design").click().run()
    assert not at.exception and not at.warning
    assert at.session_state.gen_seed != number
    widget(at.number_input, "Design number").set_value(number).run()
    assert at.session_state.generated_kolam.nodes == first.nodes  # the same number, the same kolam
    widget(at.button, "Change it a little").click().run()
    assert at.session_state.generated_kolam.nodes != first.nodes and len(at.session_state.generated_kolam.loops) == 1
    assert widget(at.number_input, "Design number").value == number


@pytest.mark.parametrize("leave", [
    lambda at: widget(at.radio, "Kolam Source").set_value("Predefined Kolam").run(),
    lambda at: say(at, "predefined")], ids=["radio", "chat"])
def test_generated_design_survives_leaving(leave):
    at = open_app(chitra_activated=True, current_mode="Generative Design", gen_symmetry="mirror")
    widget(at.slider, "Dots Across").set_value(9).run()
    say(at, "generate now")
    generated = at.session_state.generated_points
    assert generated is not None
    leave(at)
    assert not has_heading(at, "The kolam")
    widget(at.radio, "Kolam Source").set_value("Generative Design").run()
    assert widget(at.slider, "Dots Across").value == 9
    assert has_heading(at, "The kolam")
    assert at.session_state.generated_points is generated


def test_analysis_stays_until_the_pattern_changes(spoken):
    at = open_app(chitra_activated=True)
    widget(at.button, "Analyze Kolam").click().run()
    assert has_heading(at, "Pattern Analysis")
    said = len(spoken)
    widget(at.checkbox, "Show Grid").check().run()
    assert not at.exception
    assert has_heading(at, "Pattern Analysis")
    assert len(spoken) == said
    widget(at.selectbox, "Choose a sample").set_value("Lotus Kolam").run()
    assert not has_heading(at, "Pattern Analysis")


def test_command_for_another_mode_does_not_fire_later():
    at = say(open_app(chitra_activated=True, current_mode="Upload Image"), "analyze")
    assert has_heading(at, "Read a kolam from a picture")
    widget(at.radio, "Kolam Source").set_value("Predefined Kolam").run()
    assert not has_heading(at, "Pattern Analysis")


def test_upload_is_announced_once_and_bad_file_is_reported(spoken):
    img = np.full((200, 200, 3), 255, np.uint8)
    cv2.circle(img, (100, 100), 60, (0, 0, 0), 5)
    at = open_app(chitra_activated=True, current_mode="Upload Image")
    at.file_uploader[0].set_value(("k.png", cv2.imencode(".png", img)[1].tobytes(), "image/png")).run()
    assert not at.exception and "separate round dots" in at.warning[0].value
    widget(at.checkbox, "Show Grid").check().run()
    assert sum("only traced its outline" in s for s in spoken) == 1

    at.file_uploader[0].set_value(("bad.png", b"not an image", "image/png")).run()
    assert not at.exception and at.error
    widget(at.checkbox, "Show Grid").uncheck().run()
    assert sum("trouble opening" in s for s in spoken) == 1


def test_freehand_strokes_stay_separate_and_canvas_can_be_cleared(monkeypatch, shown):
    def stroke(left, top, angle=0):  # a straight 200 px stroke, as the canvas reports it
        return {"type": "Path", "left": left, "top": top, "angle": angle, "scaleX": 1, "scaleY": 1,
                "flipX": False, "flipY": False,
                "path": [["M", 50, 50], *(["Q", 999, 999, x, 50] for x in range(60, 251, 10))]}
    keys = []

    def fake_canvas(**kwargs):
        keys.append(kwargs["key"])
        return SimpleNamespace(json_data={"objects": [stroke(150, 50), stroke(150, 400), stroke(400, 200, angle=90)]})
    open_app()  # the canvas package can only be imported inside a running app
    monkeypatch.setattr(sys.modules["streamlit_drawable_canvas"], "st_canvas", fake_canvas)

    at = open_app(current_mode="Draw Freehand")
    assert has_heading(at, "The outline")
    points = shown[-1]
    flat = points[points[:, 0] < 300]
    assert set(np.round(flat[:, 1])) == {50, 400}  # nothing drawn between the strokes
    assert flat[:, 0].min() == pytest.approx(50) and flat[:, 0].max() == pytest.approx(250)
    turned = points[points[:, 0] > 300]  # turned upright with the canvas's edit tool
    assert np.ptp(turned[:, 0]) < 1 and np.ptp(turned[:, 1]) == pytest.approx(200)

    at.session_state.clear_canvas = True
    at.run()
    assert keys[-1] != keys[0]


def test_traditional_kolam_by_voice(spoken):
    at = say(open_app(chitra_activated=True), "7 dots across")
    say(at, "generate now")
    assert has_heading(at, "The kolam")
    assert any("One unbroken line loops around 25 dots" in m.value for m in at.markdown)
    assert "One unbroken line loops around 25 dots" in spoken[-1]
    assert widget(at.slider, "Dots Across").value == 7


def test_kaleidoscope_art_reaches_analysis(monkeypatch, shown):
    img = np.full((700, 700, 3), 255, np.uint8)
    cv2.circle(img, (350, 350), 200, (0, 0, 0), 5)
    url = "data:image/png;base64," + base64.b64encode(cv2.imencode(".png", img)[1]).decode()
    monkeypatch.setattr("streamlit.components.v1.declare_component", lambda *a, **k: lambda **k: url)
    at = say(open_app(chitra_activated=True, current_mode="Kaleidoscope Draw"), "analyze")
    assert has_heading(at, "The outline") and has_heading(at, "Pattern Analysis")
    points = shown[-1]
    assert np.allclose(np.linalg.norm(points - 350, axis=1), 200, atol=4)


def test_empty_kaleidoscope_is_reported(monkeypatch):
    url = "data:image/png;base64," + base64.b64encode(cv2.imencode(".png", np.full((700, 700), 255, np.uint8))[1]).decode()
    monkeypatch.setattr("streamlit.components.v1.declare_component", lambda *a, **k: lambda **k: url)
    at = open_app(current_mode="Kaleidoscope Draw")
    assert any("canvas is empty" in w.value for w in at.warning)


def test_generated_kolam_can_be_analyzed(spoken):
    at = say(open_app(chitra_activated=True, current_mode="Generative Design"), "generate now")
    say(at, "analyze")
    assert has_heading(at, "Pattern Analysis")
    kolam = at.session_state.generated_kolam
    assert any(f"Crossings: {kolam.crossings}" in m.value for m in at.markdown)
    assert "It looks the same 4 times in one full turn." in spoken[-1]


def test_upload_survives_leaving_and_can_be_removed():
    img = np.full((200, 200, 3), 255, np.uint8)
    cv2.circle(img, (100, 100), 60, (0, 0, 0), 5)
    at = open_app(current_mode="Upload Image")
    at.file_uploader[0].set_value(("k.png", cv2.imencode(".png", img)[1].tobytes(), "image/png")).run()
    widget(at.radio, "Kolam Source").set_value("Predefined Kolam").run()
    widget(at.radio, "Kolam Source").set_value("Upload Image").run()
    assert has_heading(at, "The outline")
    assert any("k.png" in c.value for c in at.caption)
    widget(at.button, "Remove image").click().run()
    assert not at.exception and not has_heading(at, "The outline")


def test_freehand_drawing_survives_leaving_but_not_a_reset(monkeypatch):
    drawing = {"objects": [{"type": "Path", "left": 150, "top": 50, "angle": 0, "scaleX": 1, "scaleY": 1,
                            "flipX": False, "flipY": False, "path": [["M", 50, 50], ["Q", 1, 1, 90, 60], ["Q", 1, 1, 150, 50]]}]}
    reported, initial = [drawing], []

    def fake_canvas(**kwargs):
        initial.append(kwargs["initial_drawing"])
        return SimpleNamespace(json_data=reported[0])
    open_app()
    monkeypatch.setattr(sys.modules["streamlit_drawable_canvas"], "st_canvas", fake_canvas)
    at = open_app(chitra_activated=True, current_mode="Draw Freehand")
    at.run()
    assert initial == [None, None]  # a changing value would restart the canvas while drawing
    say(at, "lotus")
    reported[0] = None  # a canvas that has not loaded yet
    say(at, "freehand")
    assert initial[-1] == drawing and has_heading(at, "The outline")
    say(at, "lotus")
    say(at, "reset")
    say(at, "freehand")
    assert initial[-1] is None and not has_heading(at, "The outline")


def test_kaleidoscope_kolam_survives_leaving(monkeypatch):
    img = np.full((700, 700), 255, np.uint8)
    cv2.circle(img, (350, 350), 200, 0, 5)
    value = ["data:image/png;base64," + base64.b64encode(cv2.imencode(".png", img)[1]).decode()]
    monkeypatch.setattr("streamlit.components.v1.declare_component", lambda *a, **k: lambda **k: value[0])
    at = open_app(current_mode="Kaleidoscope Draw")
    value[0] = None  # the component starts again when the page comes back
    widget(at.radio, "Kolam Source").set_value("Predefined Kolam").run()
    widget(at.radio, "Kolam Source").set_value("Kaleidoscope Draw").run()
    assert has_heading(at, "The outline")


def name_picture(name, mirrored=False):
    kolam = sikku.name_kolam(name)
    kolam = kolam.mirrored if mirrored else kolam
    png = BytesIO()
    kolam_core.draw_kolam_static(kolam.points, dot_size=5).savefig(png, format="png", dpi=150)
    return png.getvalue()


def test_name_kolam_is_shown_played_analyzed_and_kept(spoken):
    at = say(open_app(chitra_activated=True), "My name is Raj")
    assert any("One unbroken line loops around 81 dots" in m.value for m in at.markdown)
    assert not at.get("audio")[0].proto.url.endswith(".wav")  # only Chitra so far
    said = len(spoken)
    say(at, "play the kolam")
    assert len(spoken) == said  # she does not talk over the music
    assert len(at.get("audio")) == 1
    say(at, "analyze")
    assert has_heading(at, "Pattern Analysis")
    widget(at.radio, "Page").set_value("Studio").run()
    widget(at.radio, "Page").set_value("Name Kolam").run()
    assert widget(at.text_input, "Name").value == "Raj"
    assert not at.get("audio")  # and it does not start again by itself
    say(at, "reset")
    assert widget(at.text_input, "Name").value == ""


def test_name_that_does_not_fit_is_reported():
    at = open_app(current_mode="Name Kolam")
    widget(at.text_input, "Name").set_value("z" * 40).run()
    assert not at.exception and any("does not fit" in w.value for w in at.warning)
    widget(at.text_input, "Name").set_value("Ministry of Culture").run()
    assert not at.exception and any("not put that on a card" in w.value for w in at.warning)
    widget(at.text_input, "Name").set_value("Raj 🎉").run()  # without the emoji
    assert not at.exception and not at.warning and [t.value for t in at.text] == ["RAJ"]


def test_sample_picture_is_recreated():
    at = open_app(current_mode="Upload Image")
    widget(at.button, "Try it with our sample picture").click().run()
    assert not at.exception and len(at.session_state.uploaded_kolam.dots) == 13
    widget(at.button, "Remove image").click().run()
    assert not at.exception and at.session_state.uploaded_kolam is None


def test_every_name_letter_has_its_own_places():
    for name in ("RAJ", "கோலம்"):
        kolam, places = sikku.name_kolam(name), sikku.letter_places(name)
        assert "".join(letter for letter, _ in places) == name
        everywhere = [tuple(node) for _, nodes in places for node in nodes]
        assert len(everywhere) == len(set(everywhere)) and set(everywhere) <= set(kolam.nodes)


@pytest.mark.parametrize("data, found", [(name_picture("கோலம்"), "கோலம்"), (name_picture("RAJ", mirrored=True), "RAJ"), ((APP_DIR / "star kolam.jpg").read_bytes(), None)])
def test_name_is_read_from_a_picture(data, found):
    at = open_app(current_mode="Name Kolam")
    at.file_uploader[0].set_value(("k.png", data, "image/png")).run()
    assert not at.exception
    assert [t.value for t in at.text] == ([found] if found else [])
    assert bool(at.error) == (not found)


def test_uploaded_dot_kolam_is_recreated(spoken):
    kolam = sikku.generate_sikku_kolam(5, "diamond", 5, seed=1)
    png = BytesIO()
    kolam_core.draw_kolam_static(kolam.points, dot_size=5).savefig(png, format="png", dpi=150)
    at = open_app(chitra_activated=True, current_mode="Upload Image")
    say(at, "play the kolam")
    assert "recreated from a picture" in spoken[-1]
    at.file_uploader[0].set_value(("k.png", png.getvalue(), "image/png")).run()
    assert not at.exception and at.session_state.uploaded_kolam.nodes == kolam.nodes
    assert "I recreated the kolam" in spoken[-1]
    assert any("13 dots in rows of 1, 3, 5, 3, 1" in m.value for m in at.markdown)
    assert not any("get started" in i.value for i in at.info)
    said = len(spoken)
    say(at, "play the kolam")
    assert len(spoken) == said and len(at.get("audio")) == 1
    say(at, "analyze")
    assert has_heading(at, "Pattern Analysis")
    widget(at.radio, "Show").set_value("Outline of the picture").run()
    assert not at.exception and has_heading(at, "The outline")


def test_every_pattern_choice_counts():
    at = open_app()
    for name in ("Lotus Kolam", "Star Kolam", "Simple Kolam", "Star Kolam"):
        widget(at.selectbox, "Choose a sample").set_value(name).run()
        assert widget(at.selectbox, "Choose a sample").value == at.session_state.current_pattern == name


def test_visitors_start_with_the_story():
    at = AppTest.from_file(str(APP_DIR / "kolam.py"), default_timeout=60).run()
    assert not at.exception
    assert at.session_state.current_mode == "Discover Kolam"
    assert not any(r.label == "Kolam Source" for r in at.radio)


@pytest.mark.parametrize("page", STORY_PAGES)
def test_pages_keep_the_studio_as_it_was(page):
    at = open_app(current_mode="Generative Design", bg_color="#102040", kolam_name="Raj")
    widget(at.radio, "Page").set_value(page).run()
    assert not at.exception and not at.error
    assert at.session_state.current_mode == page
    widget(at.radio, "Page").set_value("Studio").run()
    assert at.session_state.current_mode == "Generative Design"
    assert at.session_state.bg_color == "#102040"


@pytest.mark.parametrize("command, page", [
    ("tell me about kolam", "Discover Kolam"), ("teach me to draw", "Draw Your First Kolam"), ("my name is Raj", "Name Kolam"),
])
def test_chitra_opens_the_story_pages(command, page):
    at = say(open_app(chitra_activated=True), command)
    assert widget(at.radio, "Page").value == page


def test_chitra_leaves_the_story_for_the_studio():
    at = say(open_app(chitra_activated=True, current_mode="Discover Kolam"), "lotus")
    assert widget(at.radio, "Kolam Source").value == "Predefined Kolam"


def test_player_gets_one_closed_line_and_every_dot():
    kolam = sikku.generate_sikku_kolam(5, "diamond", 1, seed=0)
    paths = kolam_core.kolam_paths(kolam)
    assert len(paths["paths"]) == 1 and paths["paths"][0].startswith("M") and paths["paths"][0].endswith("Z")
    assert len(paths["dots"]) == 13 and paths["dots"][0] == [5, 1]  # the top dot comes first


def test_card_code_opens_the_app():
    rows = kolam_core.qr_rows("https://kolam-chitra.streamlit.app")
    image = np.array([[0 if cell == "1" else 255 for cell in row] for row in rows], np.uint8).repeat(8, 0).repeat(8, 1)
    assert cv2.QRCodeDetector().detectAndDecode(image)[0] == "https://kolam-chitra.streamlit.app"


def test_name_is_read_from_a_card():
    """Same layout as drawCard in player/index.html: the kolam 800 wide at (140, 180) on a 1080 x 1350 card."""
    kolam = sikku.name_kolam("RAJ")
    card = np.full((1350, 1080, 3), (38, 59, 110), np.uint8)
    for curve in kolam.curves:
        for points in curve * 800 / (2 * kolam.size) + [140, 180]:
            t = np.linspace(0, 1, 20)[:, None]
            line = (1 - t)**3 * points[0] + 3 * t * (1 - t)**2 * points[1] + 3 * t**2 * (1 - t) * points[2] + t**3 * points[3]
            cv2.polylines(card, [line.round().astype(int)], False, (236, 248, 255), 7, cv2.LINE_AA)
    for x, y in kolam.dots:
        cv2.circle(card, (round(140 + x * 800 / (2 * kolam.size)), round(180 + y * 800 / (2 * kolam.size))), 7, (236, 248, 255), -1, cv2.LINE_AA)
    rows = kolam_core.qr_rows("https://kolam-chitra.streamlit.app")
    code = np.array([[0 if cell == "1" else 255 for cell in row] for row in rows], np.uint8).repeat(6, 0).repeat(6, 1)
    card[1100:1100 + len(code), 810:810 + len(code)] = code[..., None]
    at = open_app(current_mode="Name Kolam")
    at.file_uploader[0].set_value(("card.jpg", cv2.imencode(".jpg", card)[1].tobytes(), "image/jpeg")).run()
    assert not at.exception
    assert [t.value for t in at.text] == ["RAJ"]
    tall = cv2.copyMakeBorder(card, 285, 285, 0, 0, cv2.BORDER_CONSTANT, value=(38, 59, 110))
    at.file_uploader[0].set_value(("tall.png", cv2.imencode(".png", tall)[1].tobytes(), "image/png")).run()
    assert [t.value for t in at.text] == ["RAJ"]


def test_dedication_is_printed_on_the_card_until_reset():
    at = open_app(chitra_activated=True, current_mode="Name Kolam", kolam_name="Raj")
    next(i for i in at.text_input if i.key == "dedication").set_value(" Paati ").run()
    card = lambda: json.loads(next(c.proto.json_args for c in at.get("component_instance") if "name_player" in c.proto.id))["card"]
    assert card()["name"] == "RAJ" and card()["dedication"] == "Paati"
    say(at, "reset")
    assert at.session_state.dedication == ""
