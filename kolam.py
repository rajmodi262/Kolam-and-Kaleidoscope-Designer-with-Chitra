import base64
import datetime
import functools
import os
import random
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import streamlit as st
import streamlit.components.v1 as components
from streamlit_drawable_canvas import st_canvas
from streamlit_mic_recorder import mic_recorder

import story
from chitra import (FLOOR, FLOUR, VOICE, handle_chat_prompt, play_pending_audio, render_drawn_objects,
                    render_drawn_objects_to_points, speak_text, transcribe_audio)
from kolam_core import (MAX_PIXELS, SOUND_RATE, SVG_AVAILABLE, analyze_kolam, analyze_mask_enhanced,
                        calculate_symmetry_properties, create_floor_guide, create_kolam_dxf, create_kolam_json, create_kolam_svg,
                        create_svg, draw_kolam_static, explain, image_bytes_to_points, is_safe_image, kolam_paths, kolam_sound, name_in_image as find_name,
                        load_pattern_as_points, points_to_mask, points_view, qr_rows, read_kolam, smooth_path, transform_points)
from sikku import (SYMMETRIES, change_a_little, clean_name, dot_grid, generate_sikku_kolam, is_allowed_name, letter_places,
                   name_kolam, name_size, read_name)

APP_DIR = Path(__file__).parent

# ---- App Configuration ----
st.set_page_config(layout="wide", page_title="Echoes of Kolam: draw a kolam, or turn your name into one")
st.html("""<style>[data-testid=stMainBlockContainer] {padding-top: 3.2rem} hr {margin: 1rem 0 !important}
/* The pages as large buttons for a thumb; still radio buttons for the keyboard and screen readers */
.st-key-page_choice label {border: 1px solid #C9A98F; border-radius: 10px; padding: 10px 16px; margin: 0}
.st-key-page_choice label:has(input:checked) {background: #A34A28; border-color: #A34A28}
.st-key-page_choice label:has(input:checked) p {color: #FFF8EC}
.st-key-page_choice label:has(input:focus-visible) {outline: 3px solid #E0A020; outline-offset: 2px}
.st-key-page_choice label > div:first-child:not(:has(p)) {display: none}
[data-testid=stExpandSidebarButton]::after {content: "Colors and line"; font-size: 14px; padding: 0 8px}
h2 img {height: 1.15em !important; vertical-align: -.22em; margin-right: 4px}
[data-testid=stExpandSidebarButton] {width: auto}</style>""")

if 'chitra_activated' not in st.session_state:
    st.session_state.chitra_activated = False

# ---- Predefined Kolam Library ----
PREMADE_PATTERNS = {
    "Simple Kolam": str(APP_DIR / "simple kolam.jpg"),
    "Lotus Kolam": str(APP_DIR / "lotus kolam.jpg"),
    "Star Kolam": str(APP_DIR / "star kolam.jpg"),
}

# Returns a PNG data URL once "Use as Kolam" is clicked
kaleidoscope = components.declare_component("kaleidoscope", path=str(APP_DIR / "kaleidoscope"))
# Draws a kolam line by line and lets the visitor trace it; returns nothing
player = components.declare_component("player", path=str(APP_DIR / "player"))

APP_URL = "https://kolam-chitra.streamlit.app"  # printed on the cards
DESIGNS = {(3, "diamond"): 2, (5, "diamond"): 12, (3, "square"): 6}  # counted one by one, docs/method.md part 11
VERSION = "2.0"  # raise it with every change that visitors see; a showing or an approval names this number
REPO_URL = "https://github.com/rajmodi262/Kolam-and-Kaleidoscope-Designer-with-Chitra"
STORY_PAGES = ["Discover Kolam", "Draw Your First Kolam", "Name Kolam"]
STUDIO_MODES = ["Generative Design", "Upload Image", "Predefined Kolam", "Draw Freehand", "Kaleidoscope Draw", "Conversational Drawing"]
SHORT_NAMES = {"Discover Kolam": "Discover", "Draw Your First Kolam": "Draw one", "Name Kolam": "Your name", "Studio": "Studio: more tools",
               "Generative Design": "New kolams", "Upload Image": "Read a picture", "Predefined Kolam": "Samples", "Draw Freehand": "Draw by hand",
               "Kaleidoscope Draw": "Kaleidoscope", "Conversational Drawing": "Draw by telling"}
# what each Studio tool is for, in the order of STUDIO_MODES
STUDIO_PURPOSE = ["main tool: make one by the rules", "main tool: find the rules", "pictures to try it with", "for practice", "for children", "for people who cannot draw with a hand"]
FIRST_KOLAMS = {"5 dots": (3, 1), "13 dots": (5, 1), "25 dots": (7, 5)}  # dots across, crossings
CARD_COLORS = {"Red earth": "#6E3B26", "Night": "#1F2550", "Leaf": "#1F4D36", "Temple wall": "#8E2B2B"}
HARD_SAMPLE = APP_DIR / "sample shaky photo.jpg"  # the app is unsure in some places
SAMPLE = APP_DIR / "sample floor photo.jpg"  # made by tools/simulate_photos.py

load_pattern = st.cache_data(load_pattern_as_points)
# ttl: what visitors give the app should not stay in memory for long
read_upload = st.cache_data(image_bytes_to_points, max_entries=10, ttl=3600)
write_name = st.cache_data(name_kolam, max_entries=50, ttl=3600, show_spinner=False)

rebuild_kolam = st.cache_data(read_kolam, max_entries=10, ttl=3600, show_spinner="Reading the kolam...")

name_in_image = st.cache_data(find_name, max_entries=10, ttl=3600, show_spinner="Reading the kolam...")

def kept_uploader(label, slot):
    """A file uploader whose file survives leaving the page."""
    key = f"{slot}_widget"
    def keep():  # runs only when the user adds or removes a file
        st.session_state[slot] = st.session_state[key]
    chosen = st.file_uploader(label, type=["png", "jpg", "jpeg"], key=key, on_change=keep)
    kept = st.session_state[slot]
    if kept is not None and chosen is None:
        st.caption(f"Still using {kept.name}. Choose another file to replace it.")
        if st.button("Remove image", key=f"{slot}_remove"):
            st.session_state[slot] = None
            st.rerun()
    return kept

def speak_once(event, text):
    """Announce an event on the run it happens, not on every rerun after it."""
    if st.session_state.get('last_announced') != event:
        st.session_state.last_announced = event
        if st.session_state.chitra_activated:
            speak_text(text)

def play_kolam(kolam, key, card=None, others=(), letters=None):
    """Show a kolam being drawn, to watch and to trace. card: what to print on a card to save.

    others: kolams on the same dots. With them, the whole day is told, from dawn until the ants have eaten it.
    """
    if card:
        card = {"dedication": "", "tall": False, "paper": CARD_COLORS["Red earth"], "link": APP_URL, "qr": qr_rows(APP_URL), **card}
    player(**kolam_paths(kolam), summary=kolam.summary, card=card, living=bool(others), others=[kolam_paths(k)["paths"] for k in others],
           letters=letters, key=key, default=None)

@st.cache_data(show_spinner=False)
def first_kolam(level, number=0):
    size, crossings = FIRST_KOLAMS[level]
    return generate_sikku_kolam(size, "diamond", crossings, seed=number)

def go_to(page):
    st.session_state.current_mode = page

def show_kolam(points, figsize, view=None, marks=()):
    """Draw points with the sidebar's style settings; returns a function that builds the PNG.

    marks: places to circle in red, on the page only.
    """
    gradient = st.session_state.dot_color_style == "Color Gradient"
    style = dict(
        dot_color=np.arange(len(points)) if gradient else st.session_state.solid_dot_color,
        cmap=st.session_state.get('color_gradient', 'viridis') if gradient else None,
        bg_color=st.session_state.bg_color,
        dot_size=st.session_state.dot_size,
        opacity=st.session_state.opacity,
        fill=st.session_state.fill_shape,
        grid=st.session_state.show_grid,
        marker=marker,
        figsize=figsize,
        view=view,
    )
    fig = draw_kolam_static(points, **style)
    if len(marks):
        fig.axes[0].scatter(*np.transpose(marks), s=900, facecolors="none", edgecolors="red", linewidths=2, zorder=5)
    st.pyplot(fig)

    def png():
        # Runs only when the download button is clicked: 300 DPI is too slow for every rerun
        fig = draw_kolam_static(points, **style)
        buf = BytesIO()
        fig.savefig(buf, format="png", bbox_inches='tight', pad_inches=0.1, facecolor=fig.get_facecolor(), dpi=300)
        return buf.getvalue()
    return png

def show_actions(points, png, png_name, kolam=None, more=None):
    """Download buttons and analysis below a pattern. kolam: the sikku.Kolam behind the points, if there is one.

    more: facts to keep with the design in its JSON file.
    """
    col_png, col_analyze, col_sound = st.columns(3)
    col_png.download_button("Save picture", data=png, file_name=png_name, mime="image/png", on_click="ignore")
    with st.expander("Draw it on the floor, print it, or cut it" if kolam else "Save for print"):
        if kolam:
            col_gap, col_guide = st.columns([1, 3], vertical_alignment="bottom")
            gap_cm = col_gap.number_input("Dots apart (cm)", 5, 50, 10)
            col_guide.download_button("Floor guide (PDF)", data=functools.partial(create_floor_guide, kolam, gap_cm),
                                      file_name=f"floor_guide_{gap_cm}cm.pdf", mime="application/pdf", on_click="ignore")
            st.caption(f"This kolam will be about {kolam.size * gap_cm / 100:.1f} m wide. Two A4 pages: where the dots go and how thick the line is, with the kolam to copy by eye, and a practice sheet with only the dots. Wider gaps are easier to draw exactly.")
        if SVG_AVAILABLE:
            svg = functools.partial(create_kolam_svg, kolam) if kolam else functools.partial(create_svg, points)
            st.download_button("SVG, for posters, T-shirts and phone cases", data=functools.partial(
                                   svg,
                                   dot_color=st.session_state.solid_dot_color,
                                   cmap=st.session_state.get('color_gradient', 'viridis') if st.session_state.dot_color_style == "Color Gradient" else None,
                                   opacity=st.session_state.opacity,
                                   bg_color=st.session_state.bg_color,
                                   dot_size=st.session_state.dot_size),
                               file_name="kolam_vector.svg", mime="image/svg+xml", on_click="ignore")
        if kolam:
            col_size, col_dxf = st.columns([1, 3], vertical_alignment="bottom")
            size_mm = col_size.number_input("DXF size (mm)", 20, 3000, 300, 10)
            col_dxf.download_button("DXF, for engraving machines", data=functools.partial(create_kolam_dxf, kolam, size_mm),
                                    file_name=f"kolam_{size_mm}mm.dxf", mime="application/dxf", on_click="ignore")
            st.caption("For laser engravers, CNC routers and CAD programs. We have not yet cut one on a real machine, so try a small piece first. Choose millimeters if the program asks. The file holds the middle of the line, so engrave or route it: cutting right through would make the pieces between the lines fall out.")
            st.download_button("Design data (JSON)", data=functools.partial(create_kolam_json, kolam, **(more or {})),
                               file_name="kolam_design.json", mime="application/json", on_click="ignore")
            st.caption("The dots and what the line does between them: enough to rebuild this exact kolam.")
            st.download_button("The line in words (text)", data=lambda: "\n".join(
                                   [kolam.summary, "Start at the leftmost edge of the kolam and follow the line:"]
                                   + [f"{i}. {step}" for i, step in enumerate(kolam.directions, 1)]),
                               file_name="kolam_in_words.txt", mime="text/plain", on_click="ignore")
            st.caption("For a screen reader, or to read out to someone who is drawing. Not yet tried with blind users.")

    # The result stays on the page until the pattern changes.
    pattern_id = points.tobytes()
    if kolam:
        if col_sound.button("Hear Kolam") or st.session_state.get('trigger_sound', False):
            st.session_state.sound = pattern_id
        if st.session_state.get('sound') == pattern_id:
            st.audio(kolam_sound(kolam), sample_rate=SOUND_RATE, autoplay=True)
            st.caption("The line from start to finish, or its first 40 seconds. Crossings are drum beats, and notes rise away from the middle. With quarter-turn symmetry you hear the same phrase four times. Turning kolam into sound is our idea, not a tradition.")
    analyze_now = col_analyze.button("Analyze Kolam") or st.session_state.get('trigger_analysis', False)
    if analyze_now:
        with st.spinner("Counting and measuring..."):
            if kolam:
                mask_an, results, skel, symmetry = analyze_kolam(kolam)
            else:
                mask_an = points_to_mask(points)
                results, skel = analyze_mask_enhanced(mask_an)
                symmetry = calculate_symmetry_properties(points)
        st.session_state.analysis = (pattern_id, mask_an, results, skel, symmetry)

    if st.session_state.get('analysis', (None,))[0] == pattern_id:
        _, mask_an, results, skel, symmetry = st.session_state.analysis
        findings = explain(results, symmetry, bool(kolam))
        st.markdown("---")
        st.header("Pattern Analysis")
        st.caption("Counted from the design itself, so exact." if kolam else "Estimated from the picture: thick, faint or touching lines can change these numbers.")
        tab_plain, tab_numbers, tab_pictures = st.tabs(["What we found", "Numbers", "Pictures"])

        with tab_plain:
            for finding in findings:
                st.markdown(f"- {finding}")
            if kolam:
                st.markdown("#### The design principles\n" + "\n".join(f"- **{name}**: {text}" for name, text in kolam.principles))

        with tab_numbers:
            for key, value in results.items():
                st.write(f"• {key}: {value}")
            if kolam:
                st.write(f"• Symmetry group: {kolam.symmetry_group}")
                st.caption("C4 means: looks the same after each of 4 quarter turns. D4 would add mirror lines. On a square grid only C1, C2, C4, D1, D2 and D4 are possible.")
            elif symmetry:
                st.write(f"• Best turn: {symmetry['likely_symmetry_order']} times in a full turn, score {symmetry['symmetry_confidence']:.2f}")
                st.write(f"• Width divided by height: {symmetry['aspect_ratio']:.2f}")
                st.caption("The score is 1 when the pattern lands exactly on itself, and 0 when it fits no better than at a random angle. Below 0.95 we report no symmetry. Turns from 2 to 12 times are tried, around the middle of the ink.")

        with tab_pictures:
            col_vis1, col_vis2 = st.columns(2)
            col_vis1.image(mask_an, caption="The lines", width="stretch")
            col_vis2.image(skel, caption="The same lines, one pixel thin. Crossings and loose ends are counted here.", width="stretch")

        if analyze_now and st.session_state.chitra_activated:
            speak_text(" ".join(findings).replace("**", ""))

# ---- Session State Initialization ----
if 'messages' not in st.session_state:
    st.session_state.messages = [
        {"role": "assistant", "content": "Vanakkam! I'm Chitra. I follow a fixed list of commands, typed or spoken; I am not an AI. Try 'draw a kolam', 'about kolam', or 'help'."}
    ]
if 'bg_color' not in st.session_state: st.session_state.bg_color = FLOOR
if 'dot_size' not in st.session_state: st.session_state.dot_size = 5
if 'opacity' not in st.session_state: st.session_state.opacity = 1.0
if 'scale' not in st.session_state: st.session_state.scale = 1.0
if 'rotation' not in st.session_state: st.session_state.rotation = 0
if 'current_mode' not in st.session_state: st.session_state.current_mode = "Discover Kolam"
if 'current_pattern' not in st.session_state: st.session_state.current_pattern = "Simple Kolam"
if 'horizontal_mirror' not in st.session_state: st.session_state.horizontal_mirror = False
if 'vertical_mirror' not in st.session_state: st.session_state.vertical_mirror = False
if 'fill_shape' not in st.session_state: st.session_state.fill_shape = False
if 'show_grid' not in st.session_state: st.session_state.show_grid = False
if 'voice_feedback' not in st.session_state: st.session_state.voice_feedback = True
if 'dot_color_style' not in st.session_state: st.session_state.dot_color_style = "Solid Color"
if 'solid_dot_color' not in st.session_state: st.session_state.solid_dot_color = FLOUR
if 'drawn_objects' not in st.session_state: st.session_state.drawn_objects = []
if 'generated_points' not in st.session_state: st.session_state.generated_points = None
if 'generated_kolam' not in st.session_state: st.session_state.generated_kolam = None
if 'gen_symmetry' not in st.session_state: st.session_state.gen_symmetry = SYMMETRIES[0]
if 'gen_complexity' not in st.session_state: st.session_state.gen_complexity = 3
if 'gen_dots' not in st.session_state: st.session_state.gen_dots = 5
if 'gen_layout' not in st.session_state: st.session_state.gen_layout = 'diamond'
if 'gen_seed' not in st.session_state: st.session_state.gen_seed = datetime.date.today().toordinal() % 99999 + 1  # a kolam of the day
if 'kolam_name' not in st.session_state: st.session_state.kolam_name = ""
if 'dedication' not in st.session_state: st.session_state.dedication = ""
# Work kept while its page is closed
for key in ('saved_upload', 'saved_reference', 'saved_drawing', 'restored_drawing', 'saved_kaleidoscope', 'saved_name_image'):
    st.session_state.setdefault(key, None)
if 'canvas_version' not in st.session_state: st.session_state.canvas_version = 0
# Streamlit drops the state of widgets that are not on the page; keep these across modes
for key in ('gen_symmetry', 'gen_complexity', 'gen_dots', 'gen_layout', 'gen_seed', 'kolam_name', 'dedication', 'bg_color', 'dot_size',
            'opacity', 'scale', 'rotation', 'horizontal_mirror', 'vertical_mirror', 'fill_shape', 'show_grid', 'dot_color_style',
            'solid_dot_color', 'color_gradient', 'dot_marker'):
    if key in st.session_state: st.session_state[key] = st.session_state[key]


PRIVACY = "When you record your voice, the recording goes to Google to be turned into text, and Chitra's replies go to Google to be spoken. Typed commands do not, but her spoken reply may repeat them, such as a name. Pictures, drawings and names stay on the app's server: they are held in memory for about an hour and never saved to disk. There are no accounts. The free server belongs to Streamlit (Snowflake Inc.). We do not choose its country, and the company may log visits under its own terms. An official version would need its own server."
CONTACT = os.environ.get("KOLAM_CONTACT", "")  # an e-mail address or a form, for people who do not use GitHub
NAMES = os.environ.get("KOLAM_NAMES", "on").lower() != "off"  # a host can stop name cards at once

# ---- Main Streamlit App UI ----
mark = kolam_paths(generate_sikku_kolam(3, "diamond", 1, 0))
mark = f"""<svg xmlns="http://www.w3.org/2000/svg" width="40" height="40" viewBox="0 0 6 6"><path d="{mark['paths'][0]}" fill="none" stroke="#A34A28" stroke-width=".28"/>{
    "".join(f'<circle cx="{x}" cy="{y}" r=".24" fill="#A34A28"/>' for x, y in mark["dots"])}</svg>"""
st.markdown(f"## ![](data:image/svg+xml;base64,{base64.b64encode(mark.encode()).decode()}) Echoes of Kolam")
tagline = st.empty()
page_picker = st.container()  # filled below, after Chitra may have changed the page

# ---- Chitra ----
# Runs before the other controls, so they all show what a command changed. On the page and not in the sidebar, which phones hide.
def talk(prompt):
    st.session_state.messages += [{"role": "user", "content": prompt}, {"role": "assistant", "content": handle_chat_prompt(prompt)}]

telling = st.session_state.current_mode == "Conversational Drawing"
if st.session_state.chitra_activated:
    if 'chitra_welcomed' not in st.session_state:
        st.session_state.chitra_welcomed = True
        speak_text("Vanakkam! Try saying 'draw a kolam', or ask for 'help'.")
    with st.expander("Chitra, the helper", expanded=True):
        col_talk, col_help, col_close = st.columns([2, 1, 1], vertical_alignment="center")
        with col_talk:
            if not VOICE:
                st.caption("Voice is switched off on this server. Type below.")
            elif st.checkbox("I agree that my recordings are sent to Google", key="voice_agreed"):
                audio_data = mic_recorder(start_prompt="Talk to Chitra", stop_prompt="Stop and send", just_once=True, use_container_width=True, format="wav", key="chitra_mic")
                if audio_data and audio_data.get("bytes"):
                    with st.spinner("Listening..."):
                        spoken_prompt = transcribe_audio(audio_data)
                    if spoken_prompt:
                        st.caption(f"Chitra heard: {spoken_prompt}")
                        talk(spoken_prompt)
                    else:
                        error_msg = st.session_state.get('voice_error') or "I couldn't quite hear that. Please try again, or type your message."
                        st.error(error_msg)
                        speak_text(error_msg)
        if col_help.button("What can I say?"):
            talk("help")
        if col_close.button("Close Chitra"):
            st.session_state.chitra_activated = False
            st.rerun()
        if VOICE:
            st.checkbox("Read her replies aloud", key='voice_feedback')
        chat_container = st.container(height=240)
if st.session_state.chitra_activated or telling:
    if prompt := st.chat_input("Draw a big circle at the top" if telling else "Type to Chitra, for example: draw a kolam", key="chitra_text_input"):
        talk(prompt)
if st.session_state.chitra_activated:
    for msg in st.session_state.messages[-12:]:
        chat_container.chat_message(msg["role"]).write(msg["content"])

# Above the columns: on a phone they stack, and the second one ends up below the whole page
def open_page():
    chosen = st.session_state.page_choice
    st.session_state.current_mode = st.session_state.get("studio_mode", STUDIO_MODES[0]) if chosen == "Studio" else chosen

def open_studio_mode():
    st.session_state.current_mode = st.session_state.mode_choice

page = st.session_state.current_mode if st.session_state.current_mode in STORY_PAGES else "Studio"
st.session_state.page_choice = page
if page == STORY_PAGES[0]:
    tagline.markdown("Kolam is the floor art of Tamil Nadu: rice flour at the door, new every morning. **See it, draw one, and turn your name into one.**")
with page_picker:
    st.radio("Page", [*STORY_PAGES, "Studio"], key="page_choice", on_change=open_page, format_func=SHORT_NAMES.get, horizontal=True, label_visibility="collapsed")
    if page == "Studio":
        st.session_state.studio_mode = st.session_state.mode_choice = st.session_state.current_mode
        st.radio("Kolam Source", STUDIO_MODES, key="mode_choice", on_change=open_studio_mode, format_func=SHORT_NAMES.get, captions=STUDIO_PURPOSE, horizontal=True, label_visibility="collapsed")

if st.session_state.get('last_mode') != st.session_state.current_mode:
    st.session_state.last_mode = st.session_state.current_mode
    st.session_state.pop('sound', None)  # or it would play again on coming back
    # Fixed until the next visit: the canvas starts again whenever this changes
    st.session_state.restored_drawing = st.session_state.saved_drawing

# ---- Manual Controls ----
marker = "o"
if page == "Studio":  # the other pages have nothing to style
    with st.sidebar:
        st.header("Look")

        # Coloring options with improved UI
        with st.expander("Colors", expanded=True):
            st.color_picker("Floor", key="bg_color")
            st.markdown("---")
        
            dot_style = st.radio(
                "Kolam color",
                ["Solid Color", "Color Gradient"],
                key="dot_color_style"
            )

            if dot_style == "Solid Color":
                st.color_picker("Kolam", key="solid_dot_color")
            else: # "Color Gradient"
                st.selectbox(
                    "Color Gradient",
                    options=['viridis', 'plasma', 'inferno', 'magma', 'cividis', 'rainbow', 'jet'],
                    key="color_gradient"
                )

        with st.expander("Line, size and turn", expanded=False):
            st.slider("Line thickness", 1, 50, key="dot_size")
            marker_options = {"Circle": "o", "Square": "s", "Diamond": "D", "Star": "*", "Point": "."}
            marker_choice = st.selectbox("Brush shape", list(marker_options.keys()), key="dot_marker")
            marker = marker_options[marker_choice]
            st.slider("Opacity", 0.1, 1.0, key="opacity")
            st.checkbox("Fill the shape", key="fill_shape")
            st.checkbox("Show Grid", key="show_grid")
        
            st.markdown("**Size, turn and mirror** (not for New kolams and Your name)")
            if not 0.5 <= st.session_state.scale <= 3.0:
                st.session_state.scale = min(3.0, max(0.5, st.session_state.scale))
            st.slider("Scale", 0.5, 3.0, key="scale")
            st.slider("Rotation (degrees)", 0, 360, key="rotation")
            st.checkbox("Horizontal Mirror", key="horizontal_mirror")
            st.checkbox("Vertical Mirror", key="vertical_mirror")

# ---- Main Content Area ----
with st.container():
    points = None
    canvas_width, canvas_height = 520, 480

    if page == "Discover Kolam":
        picture, words = st.columns([5, 6], gap="medium")
        with picture:
            play_kolam(first_kolam("13 dots"), "discover_player", others=[generate_sikku_kolam(5, "diamond", c, n) for c, n in ((1, 0), (5, 3), (3, 8), (7, 2))])
        with words:
            st.header("Every morning, a drawing made to disappear")
            st.markdown("""
Before the day begins, women in homes across Tamil Nadu sweep the ground at their door and draw a **kolam** in rice flour.

By evening, feet, wind and hungry ants have carried it away. The next morning they draw a new one.

**Now it is your turn:**""")
            st.button("Draw your first kolam", on_click=go_to, args=["Draw Your First Kolam"], type="primary", width="stretch")
            st.button("See your name as a kolam", on_click=go_to, args=["Name Kolam"], width="stretch")
            today = datetime.date.today()
            if (today.month, today.day) >= (12, 16) or (today.month, today.day) <= (1, 14):
                st.caption("It is Margazhi now, the kolam month: the best time of the year to see them in the streets.")
        for tab, text in zip(st.tabs(["Who", "Why", "Then and now", "The pattern", "Across India", "Words", "தமிழ் · हिन्दी"]),
                             [story.WHO, story.WHY, story.CHANGED, story.PATTERN, story.REGIONS, story.WORDS, story.TAMIL + story.HINDI]):
            with tab:
                st.markdown(text)
                if text.startswith(story.TAMIL):
                    st.caption("A draft that no native speaker of Tamil has checked yet. Please tell us what to correct.")
        with st.container(border=True):
            st.markdown("#### Three things to remember\n1. The **dots** come first, then one line around them.\n2. It is made of **food**, for ants and birds.\n3. It is **gone by evening**, and that is the point.")
            st.button("Try it at your own door", on_click=go_to, args=["Draw Your First Kolam"])
        with st.expander("Three quick questions"):
            for question, options, right, why in story.QUIZ:
                choice = st.radio(question, options, index=None, horizontal=True)
                if choice:
                    st.markdown(f"{'Yes.' if choice == right else f'Not quite. The answer is: {right.lower()}.'} {why}")

    elif page == "Draw Your First Kolam":
        words, picture = st.columns([5, 6], gap="medium")
        with words:
            st.header("Draw your first kolam")
            st.markdown("Watch it once. Then press **Draw it yourself** and follow the line. When that is easy, try **Only the dots**.")
            level = st.radio("How many dots?", list(FIRST_KOLAMS), horizontal=True)
            def another():
                # Small grids hold few different kolams: look for one that is not the same
                now, number = first_kolam(level, st.session_state.first_number), st.session_state.first_number + 1
                while first_kolam(level, number).nodes == now.nodes:
                    number += 1
                st.session_state.first_number = number
            st.session_state.setdefault("first_number", 0)
            st.button("Another kolam", on_click=another)
            st.number_input("Kolam number", 0, 9999, key="first_number", help="Tell a friend this number and your time. They open the same kolam and try to be faster.")
            kolam = first_kolam(level, st.session_state.first_number)
        with picture:
            play_kolam(kolam, "first_player", {"name": "", "title": "My first kolam", "mine": True})
        st.subheader("Now at your own door")
        st.markdown("""
1. Sweep the floor and sprinkle a little water. Draw while it is still damp, so that the flour holds.
2. Take a pinch of rice flour between thumb and forefinger. Hold your hand about an inch above the floor.
3. Place the dots, then let the flour fall in a thin line as your hand moves.

It will look shaky. That is how everyone begins.""")
        st.caption(f"How to hold the flour and prepare the floor: {story.cite('Sahapedia')} and [Gayathri Ramachandran](https://www.dailygood.org/story/2737/kolam-ritual-art-that-feeds-a-thousand-souls-every-day-gayathri-ramachandran/), who nearly cried the first time.")
        st.download_button("Floor guide for this kolam (PDF)", data=functools.partial(create_floor_guide, kolam, 10),
                           file_name="first_kolam_floor_guide.pdf", mime="application/pdf", on_click="ignore")
        st.caption("No printer? Open the PDF on your phone and measure the gaps from it. We have not timed it on a floor yet, so take your time.")

    elif st.session_state.current_mode == "Predefined Kolam":
        st.subheader("Samples")
        st.caption("Three pictures to try the tools with. Our team drew them, so they are free to use, and they are not traditional designs. They are traced as outlines, not rebuilt from dots.")
        def choose_pattern():
            st.session_state.current_pattern = st.session_state.pattern_choice
            if st.session_state.chitra_activated:
                speak_text(f"Selected {st.session_state.pattern_choice}")
        # Set through its key: a changing index would make it a new widget, which forgets every second choice
        st.session_state.pattern_choice = st.session_state.current_pattern
        choice = st.selectbox("Choose a sample", list(PREMADE_PATTERNS.keys()),
                              key="pattern_choice", on_change=choose_pattern)
        points = load_pattern(PREMADE_PATTERNS[choice])
        if points is None:
            st.error(f"Could not load {choice}. Please check the file path.")
            speak_once(("load failed", choice), f"I'm sorry, I couldn't load the {choice} pattern. Please check the file path.")

    elif st.session_state.current_mode == "Upload Image":
        st.subheader("Read a kolam from a picture")
        st.markdown("Upload a **dot kolam** seen from straight above. The app finds the dots, follows the line, names the design principles, and draws the kolam again. Other pictures are only traced as an outline.")
        uploaded_file = kept_uploader("Choose a picture (PNG or JPG)", "saved_upload")
        if uploaded_file is None:
            def use_sample(sample):
                data = sample.read_bytes()
                st.session_state.saved_upload = SimpleNamespace(name=sample.name, file_id=sample.name, getvalue=lambda: data)
            st.button("Try it with our sample picture", on_click=use_sample, args=[SAMPLE])
            st.button("Try a harder one, drawn with a shaky hand", on_click=use_sample, args=[HARD_SAMPLE])
            st.caption("The samples are computer-made imitations of floor photos. Please upload only pictures you may use, without people's faces or house numbers.")
        st.session_state.uploaded_kolam = None
        if uploaded_file is not None:
            points = read_upload(uploaded_file.getvalue())
            rebuilt = rebuild_kolam(uploaded_file.getvalue())
            refused = isinstance(rebuilt, str)
            if not refused and st.radio("Show", ["Recreated kolam", "Outline of the picture"], horizontal=True) == "Recreated kolam":
                kolam, unsure = rebuilt
                points = None
                st.session_state.uploaded_kolam = kolam
                st.success(f"I read {len(kolam.dots)} dots and drew this kolam again from its design. Please compare the two.")
                speak_once(uploaded_file.file_id, f"I recreated the kolam in your picture. {kolam.summary}")
                before, after = st.columns(2)
                before.image(uploaded_file.getvalue(), caption="Your picture")
                with after:
                    rebuilt_png = show_kolam(kolam.points, figsize=(8, 8), marks=np.array(unsure) * 250 / kolam.size)
                    st.caption("Recreated")
                if unsure:
                    st.warning(f"Compare the {len(unsure)} places circled in red with your picture: I could not see clearly how the line runs there.")
                st.markdown("#### Design principles\n" + "\n".join(f"- **{name}**: {text}" for name, text in kolam.principles))
                st.caption(f"How far to trust this: in our computer-made floor photos, very careful drawings were read without a mistake, a slightly shaky hand caused a wrong turn in 1 of 12, and rough or faint ones, or kolams on tiles, mostly failed. It has not been tested on real floors yet. [Numbers and method]({REPO_URL}/blob/main/docs/limits.md)")
                show_actions(kolam.points, rebuilt_png, "recreated_kolam.png", kolam)
            elif points is not None and points.size > 0:
                if refused:
                    st.warning(f"I could not read this as a dot kolam. {rebuilt} Below is only an outline of your picture.")
                    speak_once(uploaded_file.file_id, "I could not read this as a dot kolam, so I only traced its outline.")
            else:
                st.error(f"This picture could not be opened. Use a PNG or JPG of at most {MAX_PIXELS // 10**6 - 1} megapixels.")
                speak_once(uploaded_file.file_id, "I had trouble opening your picture. Please try a different one.")

    elif st.session_state.current_mode == "Draw Freehand":
        st.subheader("Draw by hand")
        c1, c2 = st.columns(2)
        stroke_width = c1.slider("Pen width", 1, 30, 3)
        smoothness = c2.slider("Smoothing", 50, 800, 300, help="Further left: straighter and simpler. Further right: closer to every move of your hand.")

        if st.session_state.pop('clear_canvas', False):
            st.session_state.canvas_version += 1
            st.session_state.saved_drawing = st.session_state.restored_drawing = None

        # The reference image goes below the canvas: side by side, the canvas is cut off on most screens
        canvas_col, ref_col = st.container(key="freehand_canvas"), st.container()
        # The canvas has a fixed size. Shrink it on narrow screens, so nothing is cut off and a drawing keeps its
        # coordinates when the screen turns. tan(atan2()) divides two lengths into the plain number scale() needs.
        canvas_col.html(f"""<style>
            .st-key-freehand_canvas {{ container-type: inline-size; }}
            .st-key-freehand_canvas .stBidiComponent {{
                --fit: min(1, tan(atan2(100cqw, {canvas_width}px)));
                width: {canvas_width}px !important; max-width: none;
                transform: scale(var(--fit)); transform-origin: 0 0;
                margin-bottom: calc((var(--fit) - 1) * {canvas_height}px);
            }}</style>""")

        with ref_col:
            st.markdown("#### A picture to look at while you draw")
            reference_image = kept_uploader("Choose a picture to copy from", "saved_reference")
            if reference_image is not None and not is_safe_image(reference_image.getvalue()):
                st.error("This picture is damaged or too large.")
            elif reference_image is not None:
                st.image(reference_image, caption="Your reference")

        with canvas_col:
            # Regular canvas without grid
            canvas_result = st_canvas(
                fill_color="rgba(0,0,0,0)", stroke_width=stroke_width, stroke_color=FLOUR,
                background_color=FLOOR, update_streamlit=True, 
                initial_drawing=st.session_state.restored_drawing,
                height=canvas_height, width=canvas_width, drawing_mode="freedraw", key=f"canvas_{st.session_state.canvas_version}"
            )
        
            # Process the canvas results
            if canvas_result.json_data is not None:
                st.session_state.saved_drawing = canvas_result.json_data
            drawing = st.session_state.saved_drawing  # the canvas reports nothing until it has loaded
            if drawing and drawing.get("objects"):
                paths = []
                for obj in drawing["objects"]:
                    if obj['type'].lower() == 'path' and 'path' in obj:
                        try:
                            path_data = obj["path"]
                            if len(path_data) > 0:
                                path_points = [point[-2:] for point in path_data if len(point) >= 3] # end point of each curve
                                if len(path_points) > 1:
                                    path = np.array(path_points, dtype=float)
                                    # Apply moves, resizes and turns made with the canvas's edit tool
                                    path = (path - (path.min(axis=0) + path.max(axis=0)) / 2) * [
                                        -obj["scaleX"] if obj["flipX"] else obj["scaleX"],
                                        -obj["scaleY"] if obj["flipY"] else obj["scaleY"]]
                                    angle = np.radians(obj["angle"])
                                    path = path @ [[np.cos(angle), np.sin(angle)], [-np.sin(angle), np.cos(angle)]]
                                    paths.append(path + [obj["left"], obj["top"]])
                        except (IndexError, ValueError, TypeError):
                            continue
                
                if paths:
                    try:
                        points = np.vstack([smooth_path(path, smooth_factor=smoothness) for path in paths])
                    except ValueError:
                        st.warning("Drawing data is inconsistent. Please try drawing again.")
                        points = None
    
    elif st.session_state.current_mode == "Conversational Drawing":
        st.subheader("Draw by telling")
        st.markdown("For anyone who cannot use a mouse or a finger. Type below, or open Chitra to speak: **draw a circle**, **add a red line at the top**, **undo**, **describe my drawing**, **clear drawing**.")
        # Render the current drawing and convert it to points for processing
        conv_canvas_w, conv_canvas_h = 600, 600
        points = render_drawn_objects_to_points(st.session_state.drawn_objects, conv_canvas_w, conv_canvas_h)
        
        # Display the rendered drawing
        if st.session_state.drawn_objects:
            temp_img = render_drawn_objects(st.session_state.drawn_objects, conv_canvas_w, conv_canvas_h)
            st.image(temp_img, caption="Your drawing", width="stretch")
        else:
            st.info("Nothing drawn yet. Type 'draw a circle' below.")

    elif st.session_state.current_mode == "Kaleidoscope Draw":
        st.subheader("Kaleidoscope")
        st.markdown("A toy to feel what symmetry does: every stroke is repeated around the middle. It is not a traditional kolam. Press **Use this drawing** to analyze it: it then becomes one color, like flour. To keep your colors, save the picture from the toy itself.")
        drawing = kaleidoscope(key="kaleidoscope") or st.session_state.saved_kaleidoscope
        st.session_state.saved_kaleidoscope = drawing
        if drawing:
            points = read_upload(base64.b64decode(drawing.partition(",")[2]))
            if points is None or len(points) == 0:
                st.warning("The canvas is empty. Draw something, then press 'Use this drawing'.")
        
    if st.session_state.current_mode == "Generative Design":
        controls, picture = st.columns([5, 6], gap="medium")
        with controls:
            st.subheader("New kolams")
            st.markdown("The app places the dots and tries random crossings and bends until **one line** runs around all of them. It uses rules, not AI. The first one you see is the kolam of the day: tomorrow there is another.")
            col_dots, col_crossings = st.columns(2)
            col_dots.slider("Dots Across", 3, 11, step=2, key='gen_dots')
            col_crossings.slider("Crossings (1 few, 10 many)", 1, 10, key='gen_complexity')
            col_layout, col_symmetry = st.columns(2)
            col_layout.radio("Dot Layout", ['diamond', 'square'], key='gen_layout', horizontal=True)
            col_symmetry.radio("Symmetry", SYMMETRIES, key='gen_symmetry', horizontal=True)
            size, layout = st.session_state.gen_dots, st.session_state.gen_layout
            st.caption(f"This makes a kolam of **{len(dot_grid(size, layout))} dots**. Only odd numbers across: they have a dot in the middle, and the line closes into one. With even numbers and a turn, it never can." + (f" On this small grid there are only **{DESIGNS[size, layout]} different kolams** with quarter turns, so they repeat soon." if (size, layout) in DESIGNS and st.session_state.gen_symmetry == "quarter turns" else ""))

            col_new, col_change = st.columns(2)
            fresh = col_new.button("Generate New Design", type="primary", width="stretch") or st.session_state.get('trigger_generation', False)
            change = col_change.button("Change it a little", help="The same dots, one small change: many kolams can grow from one grid.", width="stretch") or st.session_state.get('trigger_change', False)
            if change and st.session_state.generated_kolam:
                st.session_state.generated_kolam = change_a_little(st.session_state.generated_kolam)
                st.session_state.gen_changed = True
            elif fresh or st.session_state.generated_kolam is None or st.session_state.get('trigger_number', False):
                before = st.session_state.generated_kolam
                for _ in range(20 if fresh else 1):  # a new design should not be the one already on the screen
                    if fresh:
                        st.session_state.gen_seed = random.randint(1, 99999)
                    st.session_state.generated_kolam = generate_sikku_kolam(size, layout, st.session_state.gen_complexity, st.session_state.gen_seed, st.session_state.gen_symmetry)
                    if st.session_state.generated_kolam != before:
                        break
                st.session_state.gen_changed = False
                if fresh and st.session_state.chitra_activated:
                    speak_text(f"Your new kolam is ready. {st.session_state.generated_kolam.summary}")
            kolam = st.session_state.generated_kolam
            st.session_state.generated_points = kolam.points
            def open_number():
                st.session_state.trigger_number = True
            st.number_input("Design number", 1, 99999, key="gen_seed", on_change=open_number, help="The same number and settings give the same kolam again.")

        with picture:
            st.subheader("The kolam")
            st.markdown(kolam.summary + (" You changed this one, so its number will not bring it back: save the design data to keep it." if st.session_state.get("gen_changed") else ""))
            gen_png = show_kolam(kolam.points, figsize=(8, 8))
        show_actions(kolam.points, gen_png, "generated_kolam.png", kolam,
                     {} if st.session_state.get("gen_changed") else {"number": st.session_state.gen_seed})

    if st.session_state.current_mode == "Name Kolam" and not NAMES:
        st.info("Name cards are switched off here.")
    elif st.session_state.current_mode == "Name Kolam":
        words, picture = st.columns([5, 6], gap="medium")
        words.header("Your name as a kolam")
        words.markdown("Type a name, and it becomes **one unbroken line**. The letters are hidden in the crossings and bends, and this app can read them back from a picture. This is our team's new idea, not an old tradition.")
        col_name, col_make = words.columns([3, 1], vertical_alignment="bottom")
        col_name.text_input("Name", key="kolam_name", placeholder="Raj, கோலம், राज ...", max_chars=60)
        col_make.button("Make it", type="primary", width="stretch")  # leaving the text field is what sends the name
        typed = st.session_state.kolam_name
        if name_size(typed) and is_allowed_name(typed):
            name = clean_name(typed)
            kolam = write_name(name)
            with words.expander("Change the card"):
                st.text_input("Make it a gift: for whom? (you may leave this empty)", key="dedication", placeholder="Grandma, or your best friend", max_chars=60)
                col_paper, col_shape = st.columns(2)
                paper = col_paper.selectbox("Color", list(CARD_COLORS))
                tall = col_shape.radio("Shape", ["Post", "Tall, for a status or story"], horizontal=True) != "Post"
                hidden = st.toggle("Leave the name off the card, so that friends have to find it with the app")
            dedication = st.session_state.dedication.strip()
            with picture:
                play_kolam(kolam, "name_player", {"name": name, "title": "Whose name is this?" if hidden else name, "paper": CARD_COLORS[paper], "tall": tall,
                                                  "dedication": dedication if is_allowed_name(dedication) else ""}, letters=letter_places(name))
            st.markdown(f"**{kolam.summary}** Read back by the app, it says:")
            st.text(read_name(kolam))
            letters = "".join(c for c in name if "A" <= c.upper() <= "Z" or c == " ")
            if name.isascii() and letters.strip() and name_size(letters) < kolam.size:
                st.caption(f"A number or sign makes the kolam bigger: {name} needs {kolam.size ** 2} dots, and {clean_name(letters)} needs {name_size(letters) ** 2}.")
            if kolam.size > 9:
                st.caption(f"{kolam.size} rows of {kolam.size} dots are fine on a card and hard on a floor. A shorter name needs fewer.")
            st.caption("Use a first name or a nickname, above all for a child: anyone with this app can read the card. We do not save it. Please do not write another person's name to hurt them: the host may remove a card. If the name is also the name of a god, think first whether it should lie on a floor where people walk.")
            with st.expander("More: files, floor guide, sound and analysis", expanded="sound" in st.session_state or "analysis" in st.session_state):
                name_png = show_kolam(kolam.points, figsize=(8, 8))
                show_actions(kolam.points, name_png, f"kolam_{name.replace(' ', '_')}.png", kolam)
        elif name_size(typed):
            st.warning("We will not put that on a card. Please use a person's name.")
        elif clean_name(typed):
            st.warning("That name does not fit. Use up to 39 plain English letters, or up to 26 letters and signs in Indian and many other scripts.")
        else:
            words.caption("Up to 39 plain English letters, or up to 26 letters and signs in Tamil, Hindi and many other scripts. Emoji are left out. For two friends, type both names with a space. The example here is the word Kolam.")
            with picture:
                play_kolam(write_name("Kolam"), "example_player", letters=letter_places("Kolam"))

        st.markdown("---")
        st.subheader("Read a name kolam")
        name_image = kept_uploader("Choose a card, a screenshot, or a clear photo of the whole kolam", "saved_name_image")
        if name_image is not None:
            found = name_in_image(name_image.getvalue())
            if found:
                st.success("The name in this kolam is:")
                st.text(found)
                speak_once(name_image.file_id, f"The name in this kolam is {found}.")
            else:
                st.error("I could not read a name here. Show the whole kolam, seen from straight above, with thin lines and nothing covering it. Only kolams made on this page hold a name.")
                speak_once(name_image.file_id, "I could not read a name in this picture.")

    # This block handles the display of the ORIGINAL kolam
    if points is not None and len(points) > 0:
        st.markdown("---")
        st.subheader("The outline")
        
        transformed_points = transform_points(points, rotation=st.session_state.rotation)
        
        final_points_list = [transformed_points]
        center = np.mean(transformed_points, axis=0)
        if st.session_state.horizontal_mirror:
            mirrored_h = transformed_points.copy()
            mirrored_h[:, 1] = 2 * center[1] - mirrored_h[:, 1]
            final_points_list.append(mirrored_h)
        if st.session_state.vertical_mirror:
            mirrored_v = transformed_points.copy()
            mirrored_v[:, 0] = 2 * center[0] - mirrored_v[:, 0]
            final_points_list.append(mirrored_v)
        if st.session_state.horizontal_mirror and st.session_state.vertical_mirror:
            mirrored_hv = transformed_points.copy()
            mirrored_hv[:, 0] = 2 * center[0] - mirrored_hv[:, 0]
            mirrored_hv[:, 1] = 2 * center[1] - mirrored_hv[:, 1]
            final_points_list.append(mirrored_hv)

        unscaled_points = np.vstack(final_points_list)
        # The view stays that of the unscaled pattern, otherwise the axes would zoom out and hide the scale
        combined_points = transform_points(unscaled_points, scale=st.session_state.scale)
        
        kolam_png = show_kolam(combined_points, figsize=(10, 8), view=points_view(unscaled_points))

        show_actions(combined_points, kolam_png, "kolam.png")

# ---- Footer ----
st.markdown("---")
if not st.session_state.chitra_activated:
    if st.button("Use this app by typing or talking"):
        st.session_state.chitra_activated = True
        st.rerun()
st.caption(f"""Version {VERSION}. Made by Team BrainChain, students of MIT World Peace University, for Smart India Hackathon 2025, problem SIH25107. **A student prototype, not an official government site.**
The app has not yet been reviewed by a kolam artist. [Report a mistake or a card]({REPO_URL}/issues){f" or write to {CONTACT}" if CONTACT else ""} · [Limits and tests]({REPO_URL}/blob/main/docs/limits.md) · [Research and credits]({REPO_URL}/blob/main/docs/research.md)""")
with st.expander("Privacy"):
    st.caption(PRIVACY)
    if st.button("Forget everything on this screen", help="For a shared tablet: the next visitor starts fresh."):
        st.session_state.clear()
        st.rerun()

play_pending_audio()

# A command given in a mode that cannot carry it out must not fire in a later one
st.session_state.pop('trigger_generation', None)
st.session_state.pop('trigger_analysis', None)
st.session_state.pop('trigger_sound', None)
st.session_state.pop('trigger_change', None)
st.session_state.pop('trigger_number', None)
