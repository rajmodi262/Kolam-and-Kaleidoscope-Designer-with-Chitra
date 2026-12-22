import re
import sys
import time
import wave
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest
import speech_recognition as sr

sys.path.insert(0, str(Path(__file__).parent.parent))
import chitra

DRAW = "Conversational Drawing"


class State(dict):
    """Stands in for st.session_state: a dict that also allows attribute access."""
    __setattr__ = dict.__setitem__

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name)


@pytest.fixture
def state(monkeypatch):
    s = State(current_mode="Predefined Kolam", current_pattern="Simple Kolam", scale=1.0, rotation=0,
              bg_color=chitra.FLOOR, dot_size=5, dot_marker="Circle", opacity=1.0, horizontal_mirror=False, vertical_mirror=False,
              fill_shape=False, show_grid=False, dot_color_style="Solid Color", solid_dot_color=chitra.FLOUR,
              drawn_objects=[], generated_points=None, generated_kolam=None, gen_symmetry="quarter turns",
              gen_complexity=3, gen_dots=5, gen_layout="diamond", voice_feedback=True)
    monkeypatch.setattr(chitra.st, "session_state", s)
    return s


def say(*commands):
    for command in commands:
        reply = chitra.handle_chat_prompt(command)
    return reply


# ---- Every command, exact and in natural sentences ----
COMMANDS = [
    ("predefined", "current_mode", "Predefined Kolam"),
    ("upload", "current_mode", "Upload Image"),
    ("draw", "current_mode", "Draw Freehand"),
    ("draw freehand", "current_mode", "Draw Freehand"),
    ("kaleidoscope", "current_mode", "Kaleidoscope Draw"),
    ("conversational drawing", "current_mode", DRAW),
    ("Start conversational drawing.", "current_mode", DRAW),
    ("draw for me please", "current_mode", DRAW),
    ("generative design", "current_mode", "Generative Design"),
    ("create a new design", "current_mode", "Generative Design"),
    ("simple", "current_pattern", "Simple Kolam"),
    ("lotus", "current_pattern", "Lotus Kolam"),
    ("star", "current_pattern", "Star Kolam"),
    ("simple lotus pattern", "current_pattern", "Lotus Kolam"),
    ("draw a star kolam", "current_pattern", "Star Kolam"),
    ("bigger", "scale", 1.5),
    ("please make it smaller", "scale", 0.7),
    ("large", "scale", 2.0),
    ("tiny", "scale", 0.5),
    ("scale 2", "scale", 2.0),
    ("scale .8", "scale", 0.8),
    ("turn right", "rotation", 90),
    ("turn left", "rotation", 270),
    ("flip", "rotation", 180),
    ("upside down", "rotation", 180),
    ("rotate 45", "rotation", 45),
    ("rotate left 30 degrees", "rotation", 330),
    ("rotate counter-clockwise", "rotation", 270),
    ("please make the background blue", "bg_color", "#0000FF"),
    ("change the background from red to green", "bg_color", "#00FF00"),
    ("small dots", "dot_size", 3),
    ("medium dots", "dot_size", 8),
    ("big dots", "dot_size", 15),
    ("large dots", "dot_size", 15),
    ("huge dots", "dot_size", 25),
    ("dot size 12", "dot_size", 12),
    ("make the dots bigger", "dot_size", 8),
    ("7 dots across", "gen_dots", 7),
    ("make it 8 dots wide", "gen_dots", 9),
    ("square layout", "gen_layout", "square"),
    ("mirror horizontal", "horizontal_mirror", True),
    ("please mirror it horizontally", "horizontal_mirror", True),
    ("please mirror it vertically", "vertical_mirror", True),
    ("mirror vertical", "vertical_mirror", True),
    ("show grid", "show_grid", True),
    ("can you turn on the grid", "show_grid", True),
    ("mirror symmetry", "gen_symmetry", "mirror"),
    ("half turn symmetry please", "gen_symmetry", "half turn"),
    ("give it 2-fold symmetry", "gen_symmetry", "half turn"),
    ("increase complexity", "gen_complexity", 5),
    ("fewer crossings", "gen_complexity", 1),
    ("more crossings", "gen_complexity", 5),
    ("set complexity to 8", "gen_complexity", 8),
    ("draw a kolam", "trigger_generation", True),
    ("hi Chitra, please draw me a new kolam", "trigger_generation", True),
    ("generate now", "trigger_generation", True),
    ("analyze", "trigger_analysis", True),
    ("analyse this pattern please", "trigger_analysis", True),
    ("analyze this column", "trigger_analysis", True),
] + [(f"{name} background", "bg_color", code) for name, code in chitra.COLORS.items()]


@pytest.mark.parametrize("command, key, expected", COMMANDS)
def test_command(state, command, key, expected):
    before = dict(state)
    reply = say(command)
    assert state[key] == expected
    assert "didn't quite" not in reply
    # Only the setting asked for may change; a pattern or a generation also opens its page
    allowed = {key, "pending_speech"}
    if key == "trigger_generation":
        allowed |= {"trigger_generation", "current_mode"}
    if key in ("current_pattern", "trigger_generation"):
        allowed.add("current_mode")
    if key == "bg_color":
        allowed.add("solid_dot_color")  # changes when the kolam would disappear
    assert {k for k in state if state[k] != before.get(k)} <= allowed


@pytest.mark.parametrize("mode", ["Predefined Kolam", DRAW])
def test_every_quoted_command_in_help_works(state, mode):
    state.current_mode = mode
    help_text = say("help")
    quoted = re.findall(r"(?<!\w)'([^']+)'(?!\w)", help_text)
    assert len(quoted) > 10
    for command in quoted:
        state.current_mode = mode
        if mode == DRAW:
            if command == "draw" or command in "tiny small medium large huge top bottom left right center bottom right":
                command = f"draw a {command} circle"
            state.drawn_objects = [{"type": "circle", "label": "red circle at the top"}]
        assert "didn't quite" not in say(command), command


def test_help_is_spoken_in_full(state):
    reply = say("what can you do?")
    assert reply == chitra.HELP == state.pending_speech


@pytest.mark.parametrize("command, key", [
    ("hide grid", "show_grid"), ("turn off the grid", "show_grid"), ("don’t show the grid", "show_grid"),
    ("mirror horizontal off", "horizontal_mirror"), ("remove the vertical mirror", "vertical_mirror")])
def test_turning_things_off(state, command, key):
    state[key] = True
    say(command)
    assert state[key] is False


def test_no_mirror_turns_both_off(state):
    state.horizontal_mirror = state.vertical_mirror = True
    say("no mirror")
    assert not state.horizontal_mirror and not state.vertical_mirror


def test_normal_size(state):
    say("large", "normal size")
    assert state.scale == 1.0


# ---- Repeats and limits ----
def test_relative_commands_repeat(state):
    say("bigger", "bigger")
    assert state.scale == 2.25
    say("turn right", "turn right")
    assert state.rotation == 180
    say("turn left", "turn left", "turn left")
    assert state.rotation == 270


@pytest.mark.parametrize("command, key, low, high", [
    ("bigger", "scale", 0.5, 3.0), ("smaller", "scale", 0.5, 3.0), ("scale 99", "scale", 0.5, 3.0),
    ("scale -1", "scale", 0.5, 3.0), ("turn right", "rotation", 0, 360), ("turn left", "rotation", 0, 360),
    ("rotate -90", "rotation", 0, 360), ("rotate 1000", "rotation", 0, 360), ("dot size 900", "dot_size", 1, 50),
    ("dot size 0", "dot_size", 1, 50), ("bigger dots", "dot_size", 1, 50), ("smaller dots", "dot_size", 1, 50),
    ("more complexity", "gen_complexity", 1, 10), ("less complexity", "gen_complexity", 1, 10)])
def test_values_stay_in_slider_range(state, command, key, low, high):
    kind = type(state[key])
    for _ in range(20):
        say(command)
        assert low <= state[key] <= high
        assert type(state[key]) is kind # sliders crash when int and float are mixed


# ---- Words inside other words, and replies that must be true ----
@pytest.mark.parametrize("command", ["please restart", "start", "what a starry night", "make the dots on", "mirror",
                                     "background", "rotate", "change the style", "undo", "clear", "start again",
                                     "draw a circle", "draw a red star", "save", "hello", "", "don't make it bigger", "do not clear it",
                                     "what is a kolam", "how are you?", "are you an AI?", "who made this", "वणक्कम", "வணக்கம்", "what is rangoli",
                                     "what is your name", "is this free?", "can men draw kolam", "draw a peacock", "change it a little", "thank you"])
def test_changes_nothing(state, command):
    before = dict(state)
    reply = say(command)
    assert state.pop("pending_speech") == reply != ""
    assert state == before


def test_clear_and_undo_replies_are_honest(state):
    assert "no drawing to clear" in say("clear")
    assert "nothing was changed" in say("undo")
    state.current_mode = "Draw Freehand"
    say("clear")
    assert state.clear_canvas is True


def test_analysis_is_not_promised_where_impossible(state):
    state.kolam_name = ""
    for mode in ("Name Kolam", DRAW):
        state.current_mode = mode
        say("analyze")
        assert "trigger_analysis" not in state


def test_generate_and_pattern_open_the_page_that_shows_them(state):
    say("generate now")
    assert state.current_mode == "Generative Design"
    say("lotus")
    assert state.current_mode == "Predefined Kolam"


def test_reset_restores_everything(state):
    defaults = dict(state)
    state.update(scale=2.0, rotation=90, bg_color="#FF0000", dot_size=20, dot_marker="Star", opacity=0.5, horizontal_mirror=True,
                 vertical_mirror=True, fill_shape=True, show_grid=True, dot_color_style="Color Gradient",
                 solid_dot_color="#123456", drawn_objects=[1], generated_points=1,
                 gen_symmetry="mirror", gen_complexity=9, gen_dots=9, gen_layout="square")
    say("reset")
    assert {k: state[k] for k in defaults} == defaults


# ---- Conversational drawing ----
@pytest.mark.parametrize("command, mode", [
    ("stop drawing", "Predefined Kolam"), ("exit conversational drawing", "Predefined Kolam"),
    ("go back", "Predefined Kolam"), ("predefined", "Predefined Kolam"), ("upload", "Upload Image"),
    ("draw freehand", "Draw Freehand"), ("kaleidoscope", "Kaleidoscope Draw"),
    ("create a new design", "Generative Design"), ("lotus", "Predefined Kolam")])
def test_leaving_by_voice_keeps_the_drawing(state, command, mode):
    say("conversational drawing", "draw a circle", command)
    assert state.current_mode == mode
    say("conversational drawing")
    assert len(state.drawn_objects) == 1


def test_settings_and_actions_work_while_drawing(state):
    say("conversational drawing", "draw a circle", "red background", "bigger", "show grid", "analyze")
    assert (state.current_mode, state.bg_color, state.scale, state.show_grid, state.trigger_analysis) == \
        (DRAW, "#FF0000", 1.5, True, True)
    assert len(state.drawn_objects) == 1
    assert say("help") == chitra.DRAWING_HELP


def test_undo_and_clear(state):
    say("conversational drawing", "draw a circle", "add a line", "undo")
    assert [o["type"] for o in state.drawn_objects] == ["circle"]
    for command in ("clear", "clear drawing", "start over", "reset drawing"):
        say("draw a square")
        say(command)
        assert state.drawn_objects == []
    assert "nothing to undo" in say("undo")


@pytest.mark.parametrize("command", ["make the circle bigger", "remove the circle", "draw a hexagon", "draw"])
def test_unsupported_drawing_requests_add_nothing(state, command):
    state.current_mode = DRAW
    say(command)
    assert state.drawn_objects == []
    assert state.scale == 1.0


@pytest.mark.parametrize("shape", ["circle", "square", "triangle", "star", "line"])
@pytest.mark.parametrize("size", chitra.SIZES)
def test_shapes_render_in_color_and_give_points(state, shape, size):
    state.current_mode = DRAW
    reply = say(f"draw a {size} red {shape} at the top-left")
    assert shape in reply and "red" in reply
    img = chitra.render_drawn_objects(state.drawn_objects, 600, 600)
    assert img.shape == (600, 600, 3) and img.dtype == np.uint8
    assert (img == (255, 0, 0)).all(axis=2).any() # RGB, not BGR
    points = chitra.render_drawn_objects_to_points(state.drawn_objects, 600, 600)
    assert len(points) > 10
    if shape != "line":
        half = chitra.SIZES[size] // 2
        assert np.abs((points.min(axis=0) + points.max(axis=0)) / 2 - (50 + half)).max() <= half * 0.2 + 1
        assert np.ptp(points, axis=0).min() >= half # the shape did not collapse


def test_star_and_triangle_outlines(state):
    say("conversational drawing", "draw a star", "draw a triangle")
    assert [len(o["points"]) for o in state.drawn_objects] == [10, 3]


@pytest.mark.parametrize("command, start, end", [
    ("draw a line from top to bottom", (300, 50), (300, 550)),
    ("draw a line from left to right", (50, 300), (550, 300)),
    ("draw a vertical line on the right", (500, 50), (500, 550)),
    ("draw a horizontal line at the top", (50, 100), (550, 100)),
    ("draw a line", (50, 50), (550, 550))])
def test_lines(state, command, start, end):
    state.current_mode = DRAW
    say(command)
    assert (state.drawn_objects[0]["start"], state.drawn_objects[0]["end"]) == (start, end)


def test_thin_lines_survive():
    line = [{"type": "line", "start": (50, 60), "end": (550, 400), "color": (0, 0, 0)}]
    assert len(chitra.render_drawn_objects_to_points(line, 600, 600, thickness=1)) > 400
    assert chitra.render_drawn_objects_to_points([], 600, 600) is None


# ---- Voice in ----
def recording(channels=1):
    buf = BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(48000)
        w.writeframes(b"\x01\x02" * channels * 48000)
    return {"bytes": buf.getvalue(), "sample_rate": 48000, "sample_width": 2, "format": "wav", "id": 1}


@pytest.mark.parametrize("channels", [1, 2])
def test_transcribe_reads_the_wav_header(state, monkeypatch, channels):
    heard = []
    monkeypatch.setattr(sr.Recognizer, "recognize_google", lambda self, audio, language: heard.append(audio) or "Draw A Circle")
    assert chitra.transcribe_audio(recording(channels)) == "draw a circle"
    assert len(heard[0].get_raw_data()) == 96000 # one second, mono, no header
    assert "voice_error" not in state


@pytest.mark.parametrize("error, message", [
    (sr.UnknownValueError(), None), (sr.RequestError("offline"), "internet"), (TimeoutError(), "internet")])
def test_transcribe_failures(state, monkeypatch, error, message):
    def fail(self, audio, language):
        raise error
    monkeypatch.setattr(sr.Recognizer, "recognize_google", fail)
    assert chitra.transcribe_audio(recording()) is None
    assert ("voice_error" in state) == bool(message)
    assert (message or "") in state.get("voice_error", "")


def test_transcribe_bad_recording(state):
    assert chitra.transcribe_audio(None) is None
    assert chitra.transcribe_audio({"bytes": b"junk"}) is None
    assert "couldn't process" in state.voice_error


# ---- Voice out ----
@pytest.fixture
def page(monkeypatch):
    shown = {"info": [], "audio": [], "warning": []}
    for name, calls in shown.items():
        monkeypatch.setattr(chitra.st, name, lambda value, calls=calls, **kw: calls.append(value))
    return shown


def test_speech_is_cleaned_and_played_once(state, page, monkeypatch):
    spoken = []
    monkeypatch.setattr(chitra, "_synthesize", lambda text: spoken.append(text) or b"mp3")
    chitra.speak_text("🎨 **Grid**: say 'show grid'.")
    chitra.play_pending_audio()
    chitra.play_pending_audio()
    assert page["audio"] == [b"mp3"]
    assert spoken[0].split() == ["Grid", ":", "say", "'show", "grid'."]


def test_text_is_shown_when_voice_is_off(state, page, monkeypatch):
    monkeypatch.setattr(chitra, "_synthesize", lambda text: pytest.fail("must not speak"))
    state.voice_feedback = False
    say("show grid")
    chitra.play_pending_audio()
    assert "grid" in page["info"][0]


def test_slow_network_does_not_freeze_the_page(state, page, monkeypatch):
    monkeypatch.setattr(chitra, "SPEECH_TIMEOUT", 0.1)
    monkeypatch.setattr(chitra.gTTS, "write_to_fp", lambda self, fp: time.sleep(2))
    say("show grid")
    start = time.monotonic()
    chitra.play_pending_audio()
    assert time.monotonic() - start < 1
    assert page["info"] and "too long" in page["warning"][0]


def test_speech_error_is_reported(state, page, monkeypatch):
    def fail(self, fp):
        raise OSError("offline")
    monkeypatch.setattr(chitra.gTTS, "write_to_fp", fail)
    say("show grid")
    chitra.play_pending_audio()
    assert "offline" in page["warning"][0] and not page["audio"]


def test_help_needs_few_speech_requests(state, monkeypatch):
    requests = []
    monkeypatch.setattr(chitra.gTTS, "write_to_fp", lambda self, fp: requests.extend(self.get_bodies()))
    chitra._synthesize(chitra.HELP)
    assert 5 < len(requests) < 18


def test_describe_my_drawing(state):
    assert "empty" in say("describe my drawing")
    state.current_mode = DRAW
    say("draw a big red circle at the top left", "draw a blue star")
    for question in ("describe my drawing", "what have I drawn?", "what's on the canvas"):
        reply = say(question)
        assert "2 shapes" in reply
        assert "1: a big red circle at the top left." in reply
        assert "2: a medium blue star at the center." in reply
    say("undo")
    assert "1 shape." in say("describe my drawing")


def test_changing_dots_by_an_amount_is_not_a_grid_size(state):
    say("make the dots bigger by 3")
    assert state.gen_dots == 5


@pytest.mark.parametrize("command, name", [
    ("my name is Raj", "Raj"), ("Hi Chitra, my name is raj modi.", "raj modi"), ("write my name Star", "Star"),
    ("name kolam for Generate Help", "Generate Help"), ("draw the name கோலம்", "கோலம்"), ("write the name Asha as a kolam", "Asha")])
def test_name_command(state, command, name):
    say(command)
    assert (state.current_mode, state.kolam_name) == ("Name Kolam", name)


def test_name_that_does_not_fit_changes_nothing(state):
    assert "can't fit" in say("my name is " + "z" * 40)
    assert state.current_mode == "Predefined Kolam" and "kolam_name" not in state


def test_play_needs_a_kolam(state):
    assert "my name is" in say("play the kolam") and "trigger_sound" not in state
    say("my name is Raj", "play the kolam")
    assert state.trigger_sound


@pytest.mark.parametrize("before, command, after", [
    ("#000000", "black background", "#FFFFFF"),
    ("#000000", "blue background", "#FFFFFF"),
    ("#FFFFFF", "white background", "#000000"),
    ("#000000", "yellow background", "#000000"),
    ("#FF0000", "white background", "#FF0000"),
])
def test_kolam_stays_visible_on_a_new_background(state, before, command, after):
    state.solid_dot_color = before
    reply = say(command)
    assert state.solid_dot_color == after
    assert ("stands out" in reply) == (before != after)


def test_questions_are_answered_and_greetings_do_not_hide_commands(state):
    assert "rice flour" in say("what is a kolam?") and "not an AI" in say("are you a robot?")
    assert "BrainChain" in say("who made this?") and "Vanakkam" in say("namaste")
    say("hi, show the grid")
    assert state.show_grid is True


def test_official_names_are_refused(state):
    assert "won't" in say("my name is Government of India")
    assert "kolam_name" not in state


def test_voice_can_be_switched_off_for_everyone(state, page, monkeypatch):
    monkeypatch.setattr(chitra, "VOICE", False)
    monkeypatch.setattr(chitra, "_synthesize", lambda text: pytest.fail("must not speak"))
    say("show grid")
    chitra.play_pending_audio()
    assert page["info"]


def test_small_changes_need_a_kolam(state):
    assert "first" in say("change it a little") and "trigger_change" not in state
    state.update(current_mode="Generative Design", generated_kolam=object())
    say("change it a little")
    assert state.trigger_change


@pytest.mark.parametrize("question", ["Why is a kolam drawn every day?", "why is it erased", "why do they make it again each morning"])
def test_why_every_day_is_answered(state, question):
    assert "every morning" in say(question)
