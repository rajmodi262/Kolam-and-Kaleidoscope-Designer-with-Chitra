"""Chitra: voice in, voice out, command handling and conversational drawing."""
import re
import threading
from io import BytesIO

import cv2
import numpy as np
import speech_recognition as sr
import streamlit as st
from gtts import gTTS
from skimage.morphology import skeletonize

from sikku import name_size

SPEECH_TIMEOUT = 12  # seconds the page may wait for Google's text-to-speech

def speak_text(text):
    """Queue Chitra's reply; play_pending_audio() shows it and plays it in the user's browser."""
    st.session_state.pending_speech = text

@st.cache_data(max_entries=50, ttl=3600, show_spinner=False)
def _synthesize(text):
    """Return MP3 bytes, or raise if Google is unreachable or too slow."""
    # gTTS sends one request per comma by default; one token makes it pack 100 characters into each
    tts = gTTS(text=text, lang='en', tld='co.in', slow=False, timeout=5,
               tokenizer_func=lambda t: [" ".join(t.split())])
    buf, errors = BytesIO(), []

    def work():
        try:
            tts.write_to_fp(buf)
        except Exception as e:
            errors.append(e)

    # gTTS's own timeout covers one request, not the DNS lookup or the whole reply
    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    worker.join(SPEECH_TIMEOUT)
    if worker.is_alive():
        raise TimeoutError("the speech service took too long")
    if errors:
        raise errors[0]
    return buf.getvalue()

def play_pending_audio():
    """Call once at the end of the page, so a rerun cannot cut the reply off."""
    text = st.session_state.pop('pending_speech', None)
    if not text:
        return
    st.info(f"Chitra: {text}")
    # Markdown marks and emoji would be read out or rejected
    spoken = re.sub('[*_#`~>|•‍️←-⯿\U0001F000-\U0001FFFF]', ' ', text)
    # The kolam's own sound is starting: do not talk over it
    if not st.session_state.get('voice_feedback', True) or not spoken.strip() or st.session_state.get('trigger_sound'):
        return
    try:
        st.audio(_synthesize(spoken), format="audio/mp3", autoplay=True)
    except Exception as e:
        st.warning(f"Chitra's voice is temporarily unavailable. Internet connection may be required. Error: {e}")

# ---- Speech Recognition ----
def transcribe_audio(audio_data):
    """Return the spoken words in lower case, or None if there are none.

    When the cause is a failure rather than unclear speech, st.session_state.voice_error
    holds a message for the user.
    """
    st.session_state.pop('voice_error', None)
    if not audio_data:
        return None

    r = sr.Recognizer()
    r.operation_timeout = 10
    try:
        # The recorder returns a whole WAV file, often stereo; AudioFile reads the header and mixes to mono
        with sr.AudioFile(BytesIO(audio_data["bytes"])) as source:
            audio = r.record(source)
        return r.recognize_google(audio, language="en-IN").lower()
    except sr.UnknownValueError:
        return None
    except (sr.RequestError, OSError):
        message = "I can't reach the speech recognition service. Please check your internet connection, or type your message."
    except Exception as e:
        message = f"I couldn't process that recording. Please try again or type your message. Error: {e}"
    st.session_state.voice_error = message
    return None

# ---- Understanding commands ----
COLORS = {
    "black": "#000000", "white": "#FFFFFF", "red": "#FF0000",
    "blue": "#0000FF", "green": "#00FF00", "yellow": "#FFFF00",
    "purple": "#800080", "orange": "#FFA500", "pink": "#FFC0CB"
}
SIZES = {"tiny": 20, "small": 50, "medium": 100, "large": 150, "big": 150, "huge": 200}
SHAPES = "circle|square|line|triangle|star"
SHAPE_LIST = "a circle, square, triangle, star or line"
OFF_WORDS = r"off|no|hide|remove|disable|without|stop|clear|reset|don't"

def brightness(color):
    """0 to 1 for a "#RRGGBB" color, as the eye sees it."""
    r, g, b = bytes.fromhex(color[1:])
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255

DRAWING_HELP = f"""I'm drawing for you. Here's what you can say:

**Draw**: Say 'draw' and {SHAPE_LIST}. For example, 'draw a big red circle at the top left'.
**Sizes**: 'tiny', 'small', 'medium', 'large', or 'huge'.
**Colors**: {', '.join(COLORS)}.
**Places**: 'top', 'bottom', 'left', 'right', 'center', or a corner like 'bottom right'.
**Lines**: 'draw a line from top to bottom', or 'draw a line from left to right'.
**Check**: Say 'describe my drawing' to hear what is on the canvas.
**Fix**: Say 'undo' to remove the last shape, or 'clear drawing' to start over.
**Leave**: Say 'stop drawing', or name another mode, like 'predefined'.

Commands such as 'analyze', 'generate now', 'bigger' and 'blue background' work here too."""

HELP = f"""Hello! I'm Chitra, and here's what I can help you with:

**Discover**: Say 'about kolam' for its story, or 'teach me' to draw your first one.
**Navigation**: Say 'predefined', 'upload', 'draw', 'kaleidoscope', 'conversational drawing', 'generative design', or 'name kolam'.
**Names**: Say 'my name is Raj' to turn your name into a kolam.
**Sound**: Say 'play the kolam' to hear a traditional or name kolam as music.
**Patterns**: Say 'simple', 'lotus', or 'star'.
**Size**: Say 'bigger', 'smaller', 'large', 'tiny', 'normal size', or 'scale 2'.
**Rotation**: Say 'turn right', 'turn left', 'flip', 'upside down', or 'rotate 45'.
**Background**: Say a color and 'background', like 'red background'. I know {', '.join(COLORS)}.
**Dots**: Say 'small dots', 'medium dots', 'big dots', 'huge dots', or 'dot size 12'.
**Mirror**: Say 'mirror horizontal', 'mirror vertical', or 'no mirror'.
**Grid**: Say 'show grid' or 'hide grid'.
**New designs**: Say 'set symmetry to 8', 'increase complexity', 'decrease complexity', 'traditional style', 'spiky style', 'loopy style', 'floral style', then 'generate now'. For the traditional style, also say '7 dots across', 'diamond layout' or 'square layout'.
**Actions**: Say 'analyze', 'save', 'clear', 'undo', or 'reset'.

To have me draw shapes for you, say 'conversational drawing', then 'help' to hear the drawing commands. What would you like to create?"""

def has(text, pattern):
    """Whole-word search, so 'star' does not match 'start'."""
    return re.search(rf"\b(?:{pattern})\b", text) is not None

def find_color(text):
    """The last color named, so 'from red to blue' gives blue."""
    found = re.findall(rf"\b(?:{'|'.join(COLORS)})\b", text)
    return found[-1] if found else None

def clamp(value, low, high):
    return max(low, min(high, value))

# ---- Conversational Drawing Logic ----
def draw_shape(prompt):
    """Add the shape named in the prompt to the drawing and describe what was added."""
    width, height, margin = 600, 600, 50 # Standard canvas size for this mode

    shape = re.search(rf"\b({SHAPES})\b", prompt).group(1)
    size = next((s for s in SIZES if has(prompt, s)), "medium")
    half = SIZES[size] // 2
    color = find_color(prompt) or "black"

    x, y, places = width // 2, height // 2, []
    if has(prompt, "top|upper"):
        y = margin + half
        places.append("top")
    elif has(prompt, "bottom|lower"):
        y = height - margin - half
        places.append("bottom")
    if has(prompt, "left"):
        x = margin + half
        places.append("left")
    elif has(prompt, "right"):
        x = width - margin - half
        places.append("right")

    description = f"{size} {color} {shape}"
    place = " ".join(places) or "center"
    obj = {'type': shape, 'color': tuple(bytes.fromhex(COLORS[color][1:]))}
    if shape == "circle":
        obj.update({'center': (x, y), 'radius': half})
    elif shape == "square":
        obj.update({'top_left': (x - half, y - half), 'bottom_right': (x + half, y + half)})
    elif shape == "triangle":
        obj['points'] = [(x, y - half), (x + half, y + half), (x - half, y + half)]
    elif shape == "star":
        # Five tips, with the inner corners at 0.4 of the radius
        angles = np.pi * np.arange(10) / 5
        radii = np.where(np.arange(10) % 2, half * 0.4, half)
        obj['points'] = [(int(round(px)), int(round(py)))
                         for px, py in zip(x + radii * np.sin(angles), y - radii * np.cos(angles))]
    elif has(prompt, "top to bottom|bottom to top|vertical(?:ly)?"):
        x = width // 2 if has(prompt, "center|middle") else x
        obj.update({'start': (x, margin), 'end': (x, height - margin)})
        description, place = f"vertical {color} line", places[-1] if x != width // 2 else "center"
    elif has(prompt, "left to right|right to left|horizontal(?:ly)?"):
        obj.update({'start': (margin, y), 'end': (width - margin, y)})
        description, place = f"horizontal {color} line", places[0] if y != height // 2 else "center"
    else:
        obj.update({'start': (margin, margin), 'end': (width - margin, height - margin)})
        description, place = f"diagonal {color} line", "center"

    obj['label'] = f"{description} at the {place}"
    # Assign a new list: the old one may be shared with an earlier run
    st.session_state.drawn_objects = st.session_state.drawn_objects + [obj]
    note = " White does not show on the white canvas, but it is part of your kolam." if color == "white" else ""
    return f"Done. I've drawn a {obj['label']}.{note}"

# ---- Chat Logic with Chitra's Personality ----
def handle_chat_prompt(prompt):
    """Carry out a spoken or typed command, queue the spoken reply and return it."""
    response = _run_command(prompt)
    speak_text(response)
    return response

def _run_command(prompt):
    state = st.session_state
    text = " ".join(prompt.lower().replace("’", "'").split())
    text = re.sub(r"-(?=[a-z])", " ", text) # 'top-left', '8-fold'
    number = re.search(r"-?(?:\d+\.?\d*|\.\d+)", text)
    value = float(number.group()) if number else None
    drawing = state.current_mode == "Conversational Drawing"

    # Names come first, since a name may contain any other command. Take it from the prompt, to keep its capitals.
    if named := re.search(r"\b(?:my name is|(?:write|draw) (?:the |my )?name|name kolam (?:for|of)|kolam (?:for|of|with) (?:the |my )?name)\b[\s:]+(\S.*)",
                          prompt, re.IGNORECASE | re.DOTALL):
        name = re.sub(r"\s+as an? kolam$", "", named.group(1).strip(" .!?\"'\n"), flags=re.IGNORECASE)
        if not name_size(name):
            return "I can't fit that name into a kolam. Please try a shorter one, without emoji."
        state.current_mode, state.kolam_name = "Name Kolam", name
        return f"Here is {name} as a kolam, in one unbroken line. Say 'play the kolam' to hear it."
    if has(text, "name"):
        state.current_mode = "Name Kolam"
        return "Let's turn a name into a kolam. Say 'my name is', followed by the name, or type it on the page."

    if has(text, "(?:about|story of|history of) (?:the )?kolams?"):
        state.current_mode = "Discover Kolam"
        return "A kolam is a drawing in rice flour, made at the doorstep by women across South India, who learn it from their elders. It welcomes good fortune, and it feeds ants and birds. By evening it is gone, and the next day they draw a new one."
    if has(text, "teach me|first kolam|learn to draw|how to draw"):
        state.current_mode = "Draw Your First Kolam"
        return "Let's draw your first kolam. Place a grid of dots, then loop one line around them until it ends where it began. The page shows you the line, and you can trace it with a finger or a mouse."

    if has(text, "play|hear|listen") or has(text, "(?:kolam|pattern|design) (?:sound|music)"):
        ready = name_size(state.kolam_name) if state.current_mode == "Name Kolam" else \
            state.get("uploaded_kolam") if state.current_mode == "Upload Image" else \
            state.current_mode == "Generative Design" and state.generated_kolam
        if not ready:
            return "I can play traditional kolams, name kolams and dot kolams recreated from a picture. Say 'my name is' with a name, or 'traditional style' and then 'generate now'. Then ask me again."
        state.trigger_sound = True
        return "Listen to your kolam."

    if has(text, "undo|(?:remove|delete) (?:the )?last"):
        if not drawing:
            return "I can only undo shapes in conversational drawing mode, so nothing was changed."
        if not state.drawn_objects:
            return "There's nothing to undo. The canvas is empty."
        state.drawn_objects = state.drawn_objects[:-1]
        return "Okay, I've removed the last shape you added."

    if has(text, "describe|what(?:'s| is) (?:on|in) (?:the |my )?(?:canvas|drawing)|what (?:have|did) i (?:drawn?|made|make)"):
        if not state.drawn_objects:
            return "Your drawing is empty. " + ("Try 'draw a circle'." if drawing else "Say 'conversational drawing' to start one.")
        count = len(state.drawn_objects)
        shapes = " ".join(f"{i}: a {obj['label']}." for i, obj in enumerate(state.drawn_objects, 1))
        return f"Your drawing has {count} shape{'s' if count > 1 else ''}. {shapes}"

    if has(text, "layout") and (layout := re.search(r"\b(diamond|square)\b", text)):
        state.gen_style, state.gen_layout = "traditional", layout.group(1)
        return f"Okay, I'll lay the dots out in a {state.gen_layout} for the next traditional kolam. Say 'generate now' to see it."

    # A shape to draw, as opposed to 'star kolam' or 'grid line'
    if has(text, SHAPES) and not has(text, "kolam|pattern|grid"):
        asked_to_draw = has(text, "draw|add|create|put|place")
        about_existing = has(text, "bigger|larger|smaller|move|change|remove|delete|erase") or \
            has(text, rf"(?:the|that|this|my) (?:\w+ )?(?:{SHAPES})")
        if drawing and (asked_to_draw or not about_existing):
            return draw_shape(text)
        if drawing:
            return "I can't change a shape once it is drawn. Say 'undo' to remove the last one, then draw it again."
        if asked_to_draw:
            return "I can draw that for you in conversational drawing mode. Say 'conversational drawing' first."

    if has(text, "help|commands|what can (?:you|i) (?:do|say)"):
        return DRAWING_HELP if drawing else HELP

    # ---- Appearance ----
    if has(text, "grid"):
        state.show_grid = not has(text, OFF_WORDS)
        if state.show_grid:
            return "Perfect! I've made the grid visible to help you see the pattern structure."
        return "Done! I've hidden the grid so you can see your pattern clearly."

    if has(text, r"mirror\w*"):
        on = not has(text, OFF_WORDS)
        both = has(text, "both")
        horizontal = both or has(text, "horizontal(?:ly)?")
        vertical = both or has(text, "vertical(?:ly)?")
        if not horizontal and not vertical:
            if on:
                return "Which mirror would you like? Say 'mirror horizontal' or 'mirror vertical'."
            horizontal = vertical = True
        if horizontal: state.horizontal_mirror = on
        if vertical: state.vertical_mirror = on
        which = "horizontal and vertical" if horizontal and vertical else "horizontal" if horizontal else "vertical"
        return f"Turned {'on' if on else 'off'} {which} mirroring."

    if has(text, "background"):
        color = find_color(text)
        if not color:
            return f"Which background color would you like? I know {', '.join(COLORS)}."
        state.bg_color = COLORS[color]
        paper, line = brightness(state.bg_color), brightness(state.solid_dot_color)
        if abs(paper - line) < 0.3 and state.dot_color_style == "Solid Color":
            line = "black" if paper > 0.5 else "white"
            state.solid_dot_color = COLORS[line]
            return f"Beautiful! I've changed the background to {color}, and the kolam to {line} so that it stands out."
        return f"Beautiful! I've changed the background to {color}."

    if has(text, "dots?") and has(text, r"across|wide|\d+ by \d+") and value is not None:
        state.gen_style = "traditional"
        state.gen_dots = int(clamp(value, 3, 11)) | 1 # odd sizes give one unbroken line
        return f"The next traditional kolam will be {state.gen_dots} dots across. I can use odd numbers from 3 to 11. Say 'generate now' to see it."

    if has(text, "dots?"):
        if value is not None: size = value
        elif has(text, "bigger|larger|increase"): size = state.dot_size + 3
        elif has(text, "smaller|decrease|reduce"): size = state.dot_size - 3
        elif has(text, "small|tiny"): size = 3
        elif has(text, "medium|normal"): size = 8
        elif has(text, "big|large"): size = 15
        elif has(text, "huge"): size = 25
        else: return "I can change the dot size. Say 'small dots', 'medium dots', 'big dots', 'huge dots', or 'dot size 12'."
        state.dot_size = int(clamp(size, 1, 50))
        return f"Done! The dot size is now {state.dot_size}, on a scale of 1 to 50."

    # ---- Generative design ----
    if has(text, "symmetry|fold"):
        if value is None:
            return f"Generative symmetry is {state.gen_symmetry}-fold. To change it, say 'set symmetry to 8'."
        state.gen_symmetry = int(clamp(value, 2, 16))
        return f"Generative symmetry set to {state.gen_symmetry}-fold. I can use 2 to 16." + (
            " This applies to the loopy, spiky and floral styles." if state.gen_style == "traditional" else "")

    if has(text, "complexity|complex"):
        if value is not None: level = value
        elif has(text, "increase|more|higher"): level = state.gen_complexity + 1
        elif has(text, "decrease|less|lower|reduce"): level = state.gen_complexity - 1
        else: level = state.gen_complexity
        state.gen_complexity = int(clamp(level, 1, 10))
        return f"Generative complexity is now {state.gen_complexity}, on a scale of 1 to 10."

    if style := re.search(r"\b(traditional|loopy|spiky|floral)\b", text):
        state.gen_style = style.group(1)
    if style and not has(text, "(?:re)?generate"):
        return f"Okay, I'll use a {state.gen_style} style for the next generation."
    if has(text, "style"):
        return f"The style is {state.gen_style}. I can use a traditional, loopy, spiky or floral style."

    if has(text, "(?:re)?generate"):
        state.current_mode = "Generative Design" # only that page generates
        state.trigger_generation = True
        return "On it! I'm creating a new design with your settings."

    if has(text, r"analy[sz]e|analy[sz]ing|analysis"):
        if state.current_mode == "Generative Design" and state.generated_points is None:
            return "There is no design to analyze yet. Say 'generate now' first."
        if state.current_mode == "Name Kolam" and not name_size(state.kolam_name):
            return "There is no name kolam to analyze yet. Say 'my name is', followed by a name."
        if state.current_mode in ("Discover Kolam", "Draw Your First Kolam"):
            return "This page has no kolam to analyze. Say 'lotus' to open one, or 'my name is', followed by a name."
        if drawing and not state.drawn_objects:
            return "Your canvas is empty, so there is nothing to analyze yet. Try 'draw a circle' first."
        state.trigger_analysis = True
        if state.current_mode in ("Upload Image", "Draw Freehand", "Kaleidoscope Draw"):
            return "Let me analyze your pattern. If you haven't added one yet, please do that first and ask me again. In kaleidoscope mode, that is the 'Use as Kolam' button."
        return "Certainly! Let me analyze your Kolam pattern for you."

    # ---- Modes ----
    if has(text, "kaleidoscope"):
        state.current_mode = "Kaleidoscope Draw"
        return "Wonderful! Kaleidoscope mode is now active. You can create symmetrical patterns that mirror beautifully."
    if has(text, "upload"):
        state.current_mode = "Upload Image"
        return "Great choice! I've switched to upload mode. Please upload an image file and I'll help you work with it."
    if has(text, "pre ?defined"):
        state.current_mode = "Predefined Kolam"
        return "Perfect! I've switched to predefined Kolam mode. Say 'simple', 'lotus', or 'star' to choose a beautiful pattern."
    if has(text, "free ?hand"):
        state.current_mode = "Draw Freehand"
        return "Excellent! I've switched to freehand drawing mode. Use the canvas to draw your own unique pattern."
    if has(text, "generative|new design"):
        state.current_mode = "Generative Design"
        return "This is my favorite mode! Say 'generate now' for a traditional kolam, one line looping around a grid of dots. You can also change the style, the dots and the complexity."
    if drawing and has(text, "stop|exit|leave|quit|close|finish|finished|go back|(?:i'm|i am) done"):
        state.current_mode = "Predefined Kolam"
        return "I've left conversational drawing and switched to predefined Kolam mode. Your drawing is kept; say 'conversational drawing' to return to it."
    if has(text, "conversational|conversation drawing|draw for me"):
        state.current_mode = "Conversational Drawing"
        if state.drawn_objects:
            return f"I'm ready to be your hands! Your drawing has {len(state.drawn_objects)} shapes so far. Keep adding, or say 'clear drawing' to start over."
        return "I'm ready to be your hands! Tell me what to draw. For example, say 'draw a circle'. Say 'help' to hear more, or 'stop drawing' to leave."

    # ---- Pattern selection ----
    if pattern := re.search(r"\b(lotus|star)\b", text) or re.search(r"\b(simple)\b", text):
        name = f"{pattern.group(1).title()} Kolam"
        state.current_pattern = name
        state.current_mode = "Predefined Kolam" # only that page shows it
        return f"Beautiful choice! I've selected the {name} pattern for you."

    # ---- Clear and reset ----
    if has(text, "clear|erase|start (?:over|again)|reset (?:the |my )?(?:drawing|canvas)"):
        if drawing:
            state.drawn_objects = []
            return "The canvas is cleared. Let's start a new drawing!"
        if state.current_mode == "Draw Freehand":
            state.clear_canvas = True
            return "Canvas is cleared! You have a fresh start to create something new and beautiful."
        return "There is no drawing to clear in this mode. To put all settings back to their defaults, say 'reset'."

    # ---- Rotation and scale ----
    if has(text, r"rotat\w*|(?:turn|spin)(?: \w+)* (?:left|right)|(?:counter ?|anti ?)?clockwise|flip|upside down"):
        if has(text, "flip|upside down"):
            state.rotation = (state.rotation + 180) % 360
            return f"Flipped! Your pattern is now rotated to {state.rotation} degrees."
        turn = -1 if has(text, "left|counter ?clockwise|anti ?clockwise") else 1 if has(text, "right|clockwise|by") else 0
        if turn:
            state.rotation = int(state.rotation + turn * (90 if value is None else value)) % 360
        elif has(text, "reset|normal|original"):
            state.rotation = 0
        elif value is not None:
            state.rotation = int(value) % 360
        else:
            return "How far should I rotate it? Say 'turn right', 'turn left', or 'rotate 45'."
        return f"Done! Your pattern is now rotated to {state.rotation} degrees."

    scale = None
    if has(text, "scale|size|zoom") and value is not None: scale = value
    elif has(text, "(?:normal|original|regular|reset|default)(?: the)? (?:size|scale|zoom)"): scale = 1.0
    elif has(text, "bigger|larger|enlarge|zoom in|scale up|increase"): scale = state.scale * 1.5
    elif has(text, "smaller|shrink|zoom out|scale down|decrease|reduce"): scale = state.scale * 0.7
    elif has(text, "large|big|huge"): scale = 2.0
    elif has(text, "tiny|small"): scale = 0.5
    if scale is not None:
        state.scale = round(clamp(scale, 0.5, 3.0), 2)
        limit = {0.5: ", the smallest I can make it", 3.0: ", the largest I can make it"}.get(state.scale, "")
        return f"Done! The pattern size is now {state.scale:g} times normal{limit}."

    if has(text, "reset"):
        state.scale = 1.0
        state.rotation = 0
        state.bg_color = "#FFFFFF"
        state.dot_size = 5
        state.dot_marker = "Circle"
        state.opacity = 1.0
        state.horizontal_mirror = False
        state.vertical_mirror = False
        state.fill_shape = False
        state.show_grid = False
        state.dot_color_style = "Solid Color"
        state.solid_dot_color = "#000000"
        state.color_gradient = "viridis"
        state.gen_symmetry = 6
        state.gen_complexity = 3
        state.gen_style = "traditional"
        state.gen_dots = 5
        state.gen_layout = "diamond"
        state.gen_variation = 0.1
        state.drawn_objects = []
        state.generated_points = state.generated_kolam = None
        state.kolam_name = state.dedication = ""
        state.base_points_for_generation = None
        state.clear_canvas = True # takes effect when the freehand page is open
        return "All done! I've cleared your drawing and reset all your settings back to their defaults. Ready to start fresh!"

    if has(text, "save|download"):
        if state.current_mode == "Kaleidoscope Draw":
            return "I can't save the file for you, but the drawing tool has a 'Save PNG' button."
        return "I can't save the file for you, but there are download buttons below your pattern. PNG is always offered, SVG for most patterns, and DXF for dot kolams."

    if has(text, "draw|add|create"):
        if drawing:
            return f"I can draw {SHAPE_LIST}, one at a time. What would you like?"
        if has(text, "draw"):
            state.current_mode = "Draw Freehand"
            return "Excellent! I've switched to freehand drawing mode. Use the canvas to draw your own unique pattern. If you'd like me to draw for you, say 'conversational drawing'."

    if drawing:
        return "I didn't quite understand that. Tell me what to draw, for example 'draw a big circle in the center', or say 'help' or 'stop drawing'."
    return "I didn't quite understand that command. Please say 'help' and I'll tell you what I can do for you."

# ---- Rendering ----
def _draw_object(img, obj, color, thickness):
    if obj['type'] == 'circle':
        cv2.circle(img, obj['center'], obj['radius'], color, thickness, cv2.LINE_AA)
    elif obj['type'] == 'square':
        cv2.rectangle(img, obj['top_left'], obj['bottom_right'], color, thickness, cv2.LINE_AA)
    elif obj['type'] == 'line':
        cv2.line(img, obj['start'], obj['end'], color, thickness, cv2.LINE_AA)
    elif obj['type'] in ('triangle', 'star'):
        cv2.polylines(img, [np.array(obj['points'], np.int32)], True, color, thickness, cv2.LINE_AA)

def render_drawn_objects_to_points(objects, width, height, thickness=5):
    """Renders shapes from a list onto an image and extracts points."""
    if not objects:
        return None

    img = np.zeros((height, width), dtype=np.uint8)
    for obj in objects:
        _draw_object(img, obj, 255, thickness)

    # Now, convert this rendered image to points using skeletonization
    y_coords, x_coords = np.where(skeletonize(img > 127))
    if y_coords.size > 0:
        return np.vstack((x_coords, y_coords)).T
    return None

def render_drawn_objects(objects, width, height):
    """Draw the conversational shapes on white, as an RGB image."""
    img = np.full((height, width, 3), 255, dtype=np.uint8)
    for obj in objects:
        _draw_object(img, obj, obj['color'], 5)
    return img
