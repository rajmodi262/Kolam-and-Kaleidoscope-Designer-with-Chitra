import base64
import sys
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

MODES = ["Predefined Kolam", "Upload Image", "Draw Freehand", "Kaleidoscope Draw",
         "Conversational Drawing", "Generative Design"]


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


def open_app(**state):
    at = AppTest.from_file(str(APP_DIR / "kolam.py"), default_timeout=60)
    for key, value in state.items():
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
    ("kaleidoscope", MODES[3]), ("conversational drawing", MODES[4]), ("generative design", MODES[5])])
def test_chat_mode_switch_updates_radio(command, mode, spoken):
    start = MODES[1] if mode == MODES[0] else MODES[0]
    at = say(open_app(chitra_activated=True, current_mode=start), command)
    assert widget(at.radio, "Kolam Source").value == mode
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
    at = open_app(current_mode="Generative Design", current_pattern="Simple Kolam", gen_style="loopy")
    widget(at.button, "✨ Generate New Design").click().run()
    assert not at.exception and not at.warning
    assert at.session_state.generated_points is not None


@pytest.mark.parametrize("leave", [
    lambda at: widget(at.radio, "Kolam Source").set_value("Predefined Kolam").run(),
    lambda at: say(at, "predefined")], ids=["radio", "chat"])
def test_leaving_generative_design(leave):
    at = open_app(chitra_activated=True, current_mode="Generative Design", current_pattern="Simple Kolam", gen_style="loopy")
    widget(at.slider, "Symmetry Order").set_value(9).run()
    say(at, "generate now")
    assert at.session_state.generated_points is not None
    leave(at)
    assert at.session_state.generated_points is None
    widget(at.radio, "Kolam Source").set_value("Generative Design").run()
    assert widget(at.slider, "Symmetry Order").value == 9


def test_analysis_stays_until_the_pattern_changes(spoken):
    at = open_app(chitra_activated=True)
    widget(at.button, "🔍 Analyze Kolam").click().run()
    assert has_heading(at, "Pattern Analysis")
    said = len(spoken)
    widget(at.checkbox, "Show Grid").check().run()
    assert not at.exception
    assert has_heading(at, "Pattern Analysis")
    assert len(spoken) == said
    widget(at.selectbox, "Choose a Kolam Pattern").set_value("Lotus Kolam").run()
    assert not has_heading(at, "Pattern Analysis")


def test_command_for_another_mode_does_not_fire_later():
    at = say(open_app(chitra_activated=True, current_mode="Upload Image"), "analyze")
    assert has_heading(at, "Upload Your Kolam")
    widget(at.radio, "Kolam Source").set_value("Predefined Kolam").run()
    assert not has_heading(at, "Pattern Analysis")


def test_upload_is_announced_once_and_bad_file_is_reported(spoken):
    img = np.full((200, 200, 3), 255, np.uint8)
    cv2.circle(img, (100, 100), 60, (0, 0, 0), 5)
    at = open_app(chitra_activated=True, current_mode="Upload Image")
    at.file_uploader[0].set_value(("k.png", cv2.imencode(".png", img)[1].tobytes(), "image/png")).run()
    assert not at.exception and at.success
    widget(at.checkbox, "Show Grid").check().run()
    assert sum("processed your uploaded image" in s for s in spoken) == 1

    at.file_uploader[0].set_value(("bad.png", b"not an image", "image/png")).run()
    assert not at.exception and at.error
    widget(at.checkbox, "Show Grid").uncheck().run()
    assert sum("trouble processing" in s for s in spoken) == 1


def test_freehand_strokes_stay_separate_and_canvas_can_be_cleared(monkeypatch):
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

    at = open_app(current_mode="Draw Freehand")  # the glow option is on by default
    assert has_heading(at, "Glow Effect Preview") and has_heading(at, "Your Kolam Creation")
    points = at.session_state.base_points_for_generation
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
    assert has_heading(at, "Your Generated Creation")
    assert any("One unbroken line loops around 25 dots" in m.value for m in at.markdown)
    assert "One unbroken line loops around 25 dots" in spoken[-1]
    assert widget(at.slider, "Dots Across").value == 7


def test_kaleidoscope_art_reaches_analysis_and_generation(monkeypatch):
    img = np.full((700, 700, 3), 255, np.uint8)
    cv2.circle(img, (350, 350), 200, (0, 0, 0), 5)
    url = "data:image/png;base64," + base64.b64encode(cv2.imencode(".png", img)[1]).decode()
    monkeypatch.setattr("streamlit.components.v1.declare_component", lambda *a, **k: lambda **k: url)
    at = say(open_app(chitra_activated=True, current_mode="Kaleidoscope Draw"), "analyze")
    assert has_heading(at, "Your Kolam Creation") and has_heading(at, "Pattern Analysis")
    points = at.session_state.base_points_for_generation
    assert np.allclose(np.linalg.norm(points - 350, axis=1), 200, atol=4)


def test_empty_kaleidoscope_is_reported(monkeypatch):
    url = "data:image/png;base64," + base64.b64encode(cv2.imencode(".png", np.full((700, 700), 255, np.uint8))[1]).decode()
    monkeypatch.setattr("streamlit.components.v1.declare_component", lambda *a, **k: lambda **k: url)
    at = open_app(current_mode="Kaleidoscope Draw")
    assert any("canvas is empty" in w.value for w in at.warning)
