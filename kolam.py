import base64
import functools
from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
import streamlit as st
import streamlit.components.v1 as components
from streamlit_drawable_canvas import st_canvas
from streamlit_mic_recorder import mic_recorder

from chitra import (handle_chat_prompt, play_pending_audio, render_drawn_objects,
                    render_drawn_objects_to_points, speak_text, transcribe_audio)
from kolam_core import (MAX_PIXELS, SOUND_RATE, SVG_AVAILABLE, analyze_kolam, analyze_mask_enhanced, apply_glow_effect,
                        calculate_symmetry_properties, create_kolam_dxf, create_kolam_svg, create_svg, draw_kolam_static,
                        generate_educational_analysis, generate_new_kolam,
                        image_bytes_to_points, is_safe_image, kolam_paths, kolam_sound, load_pattern_as_points, paths_to_mask,
                        points_to_mask, points_view, qr_rows, read_kolam, smooth_path, transform_points)
from sikku import clean_name, generate_sikku_kolam, name_kolam, name_size, read_name

APP_DIR = Path(__file__).parent

# ---- App Configuration ----
st.set_page_config(layout="wide", page_title="Echoes of Kolam")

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

APP_URL = "https://kolam-chitra.streamlit.app"  # printed on the name cards
STORY_PAGES = ["Discover Kolam", "Draw Your First Kolam", "Name Kolam"]
STUDIO_MODES = ["Predefined Kolam", "Upload Image", "Draw Freehand", "Kaleidoscope Draw", "Conversational Drawing", "Generative Design"]
FIRST_KOLAMS = {"5 dots": (3, 1), "13 dots": (5, 1), "25 dots": (7, 5)}  # dots across, complexity

load_pattern = st.cache_data(load_pattern_as_points)
# ttl: what visitors give the app should not stay in memory for long
read_upload = st.cache_data(image_bytes_to_points, max_entries=10, ttl=3600)
write_name = st.cache_data(name_kolam, max_entries=50, ttl=3600, show_spinner=False)

rebuild_kolam = st.cache_data(read_kolam, max_entries=10, ttl=3600, show_spinner="Reading the kolam...")

@st.cache_data(max_entries=10, ttl=3600, show_spinner="Reading the kolam...")
def name_in_image(data):
    found = read_kolam(data)
    name = found and read_name(found[0])
    if not name and is_safe_image(data):
        # Perhaps a name card: look at the part with the kolam, without the text and the QR code
        image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if image is not None and abs(image.shape[0] / image.shape[1] - 1.25) < 0.01:
            height = image.shape[0]
            part = image[height * 150 // 1350:height * 1010 // 1350]
            found = read_kolam(cv2.imencode(".png", part)[1].tobytes())
            name = found and read_name(found[0])
    return name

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

def play_kolam(kolam, key, card_name=None, dedication="", living=False):
    """Show a kolam being drawn, and a card to save if there is a name for it. living: from dawn until the ants have eaten it."""
    card = card_name and {"name": card_name, "dedication": dedication, "link": APP_URL, "qr": qr_rows(APP_URL)}
    player(**kolam_paths(kolam), summary=kolam.summary, card=card, living=living, key=key, default=None)

def first_kolam(level):
    size, complexity = FIRST_KOLAMS[level]
    return generate_sikku_kolam(size, "diamond", complexity, seed=0)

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
        fig.axes[0].scatter(*np.transpose(marks), s=300, facecolors="none", edgecolors="red", linewidths=2, zorder=5)
    st.pyplot(fig)

    def png():
        # Runs only when the download button is clicked: 300 DPI is too slow for every rerun
        fig = draw_kolam_static(points, **style)
        buf = BytesIO()
        fig.savefig(buf, format="png", bbox_inches='tight', pad_inches=0.1, facecolor=fig.get_facecolor(), dpi=300)
        return buf.getvalue()
    return png

def show_actions(points, png, png_name, kolam=None):
    """Download buttons and analysis below a pattern. kolam: the sikku.Kolam behind the points, if there is one."""
    # Download options
    col_dl1, col_dl2, col_dl3, col_dl4 = st.columns(4)

    # PNG Download
    col_dl1.download_button("💾 Download PNG", data=png, 
                            file_name=png_name, mime="image/png", on_click="ignore")

    # SVG Download
    if SVG_AVAILABLE:
        svg = functools.partial(create_kolam_svg, kolam) if kolam else functools.partial(create_svg, points)
        col_dl2.download_button("🎨 Download SVG", data=functools.partial(
                                    svg,
                                    dot_color=st.session_state.solid_dot_color,
                                    cmap=st.session_state.get('color_gradient', 'viridis') if st.session_state.dot_color_style == "Color Gradient" else None,
                                    opacity=st.session_state.opacity,
                                    bg_color=st.session_state.bg_color,
                                    dot_size=st.session_state.dot_size),
                                file_name="kolam_vector.svg", mime="image/svg+xml", on_click="ignore")
    else:
        col_dl2.info("Install svgwrite for SVG")

    # DXF Download
    if kolam:
        col_size, col_dxf = st.columns([1, 3], vertical_alignment="bottom")
        size_mm = col_size.number_input("DXF size (mm)", 20, 3000, 300, 10)
        col_dxf.download_button("📐 Download DXF", data=functools.partial(create_kolam_dxf, kolam, size_mm),
                                file_name=f"kolam_{size_mm}mm.dxf", mime="application/dxf", on_click="ignore")
        st.caption("DXF is for laser engravers, CNC routers and CAD programs. Choose millimeters if the program asks for the unit. It holds the middle of the line, so engrave or route it: cutting right through would make the pieces between the lines fall out.")

    # Analysis button. The result stays on the page until the pattern changes.
    pattern_id = points.tobytes()
    if kolam:
        if col_dl4.button("🎵 Hear Kolam") or st.session_state.get('trigger_sound', False):
            st.session_state.sound = pattern_id
        if st.session_state.get('sound') == pattern_id:
            st.audio(kolam_sound(kolam), sample_rate=SOUND_RATE, autoplay=True)
            st.caption("This is the line from start to finish, or its first 40 seconds. Crossings are drum beats, and notes rise away from the middle. Four-fold symmetry sounds like the same phrase four times.")
    analyze_now = col_dl3.button("🔍 Analyze Kolam") or st.session_state.get('trigger_analysis', False)
    if analyze_now:
        with st.spinner("🔬 Chitra is analyzing your Kolam pattern..."):
            if kolam:
                mask_an, mask_results, skel, symmetry_props = analyze_kolam(kolam)
            else:
                mask_an = points_to_mask(points)
                mask_results, skel = analyze_mask_enhanced(mask_an)
                symmetry_props = calculate_symmetry_properties(points)
            educational_analysis = generate_educational_analysis(points, mask_results, symmetry_props)
            if kolam:
                educational_analysis["overview"] = kolam.summary
        st.session_state.analysis = (pattern_id, mask_an, mask_results, skel, symmetry_props, educational_analysis)

    if st.session_state.get('analysis', (None,))[0] == pattern_id:
        _, mask_an, mask_results, skel, symmetry_props, educational_analysis = st.session_state.analysis
        st.markdown("---")
        st.header("📊 Enhanced Kolam Pattern Analysis")

        # Display results
        tab1, tab2, tab3 = st.tabs(["📈 Technical Analysis", "🎓 Educational Insights", "🖼 Visual Analysis"])

        with tab1:
            st.subheader("Technical Metrics")
            col1_tech, col2_tech = st.columns(2)

            with col1_tech:
                st.markdown("**Topological Properties:**")
                for key in ["Dots", "Closed Lines", "Connected Components", "Endpoints", "T-junctions", "Crossings", "Euler Characteristic"]:
                    if key in mask_results:
                        st.write(f"• {key}: {mask_results[key]}")

            with col2_tech:
                st.markdown("**Geometric Properties:**")
                for key in ["Pattern Area", "Pattern Perimeter", "Compactness", "Average Degree"]:
                    if key in mask_results:
                        st.write(f"• {key}: {mask_results[key]}")

                if symmetry_props:
                    st.write(f"• Symmetry Order: {symmetry_props.get('likely_symmetry_order', 'Unknown')}")
                    st.write(f"• Symmetry Confidence: {symmetry_props.get('symmetry_confidence', 0):.2f}")
                    if 'mirror_lines' in symmetry_props:
                        st.write(f"• Mirror Lines: {symmetry_props['mirror_lines']}")
                    st.write(f"• Aspect Ratio: {symmetry_props.get('aspect_ratio', 1):.2f}")

        with tab2:
            st.subheader("Educational Insights")

            st.markdown("#### 🎯 Pattern Overview")
            st.write(educational_analysis["overview"])

            st.markdown("#### 🧮 Mathematical Concepts")
            for concept in educational_analysis["mathematical_concepts"]:
                st.markdown(concept)

            st.markdown("#### 📐 Geometric Properties")
            for prop in educational_analysis["geometric_properties"]:
                st.markdown(f"• {prop}")

            st.markdown("#### 📊 Complexity Analysis")
            for metric in educational_analysis["complexity_metrics"]:
                st.markdown(f"• {metric}")

            st.markdown("#### 🏛 Cultural Significance")
            st.markdown(educational_analysis["cultural_significance"])

        with tab3:
            st.subheader("Visual Analysis")

            col_vis1, col_vis2 = st.columns(2)
            with col_vis1:
                st.image(mask_an, caption="Pattern Structure Analysis", width="stretch")
                st.markdown("*Shows the overall structure and connectivity of your Kolam pattern.*")

            with col_vis2:
                st.image(skel, caption="Skeleton Analysis", width="stretch")
                st.markdown("*Displays the mathematical skeleton - the core structure reduced to single-pixel width lines.*")

        # Summary for Chitra's voice feedback
        if analyze_now and st.session_state.chitra_activated:
            components_count = mask_results.get('Connected Components', 0)
            endpoints_count = mask_results.get('Endpoints', 0)
            if kolam:
                summary = f"Analysis complete! {kolam.summary.rstrip('.')}"
            else:
                summary = f"Analysis complete! Your beautiful Kolam has {components_count} connected components"
                if endpoints_count > 0:
                    summary += f" with {endpoints_count} endpoints"
            if symmetry_props and symmetry_props.get('symmetry_confidence', 0) > 0.7:
                order = symmetry_props['likely_symmetry_order']
                summary += f" and lovely {order}-fold symmetry"
            summary += ". The mathematical beauty in your pattern is truly remarkable!"

            speak_text(summary)
        st.success("✅ Comprehensive analysis completed!")

# ---- Session State Initialization ----
if 'messages' not in st.session_state:
    st.session_state.messages = [
        {"role": "assistant", "content": "Hello! I'm Chitra, your voice-enabled Kolam assistant. Click 'Activate Chitra' to begin, then I can help you create beautiful patterns using voice commands!"}
    ]
if 'bg_color' not in st.session_state: st.session_state.bg_color = "#FFFFFF"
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
if 'solid_dot_color' not in st.session_state: st.session_state.solid_dot_color = "#000000"
if 'drawn_objects' not in st.session_state: st.session_state.drawn_objects = []
if 'generated_points' not in st.session_state: st.session_state.generated_points = None
if 'generated_kolam' not in st.session_state: st.session_state.generated_kolam = None # set for traditional kolams only
if 'gen_symmetry' not in st.session_state: st.session_state.gen_symmetry = 6
if 'gen_complexity' not in st.session_state: st.session_state.gen_complexity = 3
if 'gen_style' not in st.session_state: st.session_state.gen_style = 'traditional'
if 'gen_dots' not in st.session_state: st.session_state.gen_dots = 5
if 'gen_layout' not in st.session_state: st.session_state.gen_layout = 'diamond'
if 'gen_variation' not in st.session_state: st.session_state.gen_variation = 0.1
if 'kolam_name' not in st.session_state: st.session_state.kolam_name = ""
if 'dedication' not in st.session_state: st.session_state.dedication = ""
# Work kept while its page is closed
for key in ('saved_upload', 'saved_reference', 'saved_drawing', 'restored_drawing', 'saved_kaleidoscope', 'saved_name_image'):
    st.session_state.setdefault(key, None)
if 'canvas_version' not in st.session_state: st.session_state.canvas_version = 0
# Streamlit drops the state of widgets that are not on the page; keep these across modes
for key in ('gen_symmetry', 'gen_complexity', 'gen_style', 'gen_variation', 'gen_dots', 'gen_layout', 'kolam_name', 'dedication', 'bg_color', 'dot_size',
            'opacity', 'scale', 'rotation', 'horizontal_mirror', 'vertical_mirror', 'fill_shape', 'show_grid', 'dot_color_style',
            'solid_dot_color', 'color_gradient', 'dot_marker'):
    if key in st.session_state: st.session_state[key] = st.session_state[key]
if 'base_points_for_generation' not in st.session_state: st.session_state.base_points_for_generation = None

PRIVACY = "🔒 Privacy: when you use Chitra, your voice recordings and the text of her replies are sent to Google. Typed commands are not, but her spoken reply may repeat them, such as a name. Pictures, drawings and names stay on the app's server: they are held in memory for a while and never saved to disk."

# ---- Main Streamlit App UI ----
st.title("🎨 Echoes of Kolam")
st.markdown("Discover, draw and design the threshold art of South India.")
page_picker = st.container()  # filled below, after Chitra may have changed the page

# Chitra activation section
if not st.session_state.chitra_activated:
    if st.button("🎤 Activate Chitra, the voice assistant"):
        st.session_state.chitra_activated = True
        st.rerun()
    st.caption("Use this app by voice. Your recordings and the text of her replies are sent to Google.")
else:
    # CONSOLIDATED: Welcome message on first activation
    if 'chitra_welcomed' not in st.session_state:
        st.session_state.chitra_welcomed = True
        welcome_message = "Welcome! I'm Chitra, your voice assistant. I'm ready to help you create beautiful patterns. Try saying 'lotus' or ask for 'help' to get started."
        speak_text(welcome_message)
        # Add this welcome to the chat history
        if len(st.session_state.messages) == 1:
            st.session_state.messages.append({"role": "assistant", "content": welcome_message})

# ---- Enhanced Sidebar with Chitra Voice Assistant ----
# Runs before the other controls, so they all show what a command changed.
with st.sidebar:
    if st.session_state.chitra_activated:
        st.header("🎤 Chat with Chitra")
        st.markdown("**Try saying:**\n- 'Start conversational drawing'\n- 'Create a new design'\n- 'Analyze this kolam'\n- 'Show grid'")
        
        st.markdown("---")
        col_mic1, col_mic2 = st.columns(2)
        with col_mic1:
            audio_data = mic_recorder(start_prompt="🎤 Talk to Chitra", stop_prompt="🔴 Stop and send", just_once=True, use_container_width=True, format="wav", key="chitra_mic")
        with col_mic2:
            if st.button("🆘 Ask for Help", help="Get help from Chitra"):
                st.session_state.messages.append({"role": "assistant", "content": handle_chat_prompt("help")})

        if audio_data and audio_data.get("bytes"):
            with st.spinner("🔄 Chitra is listening..."):
                spoken_prompt = transcribe_audio(audio_data)
                if spoken_prompt:
                    st.success(f"👂 Chitra heard: '{spoken_prompt}'")
                    st.session_state.messages.append({"role": "user", "content": spoken_prompt})
                    response = handle_chat_prompt(spoken_prompt)
                    st.session_state.messages.append({"role": "assistant", "content": response})
                else:
                    error_msg = st.session_state.get('voice_error') or "I'm sorry, I couldn't quite hear that. Could you please try again or type your message?"
                    st.error(error_msg)
                    speak_text(error_msg)
                    st.session_state.messages.append({"role": "assistant", "content": error_msg})

        st.markdown("---")
        
        st.subheader("💬 Conversation with Chitra")
        chat_container = st.container()
        with chat_container:
            for msg in st.session_state.messages:
                with st.chat_message(msg["role"]):
                    st.write(msg["content"])
        
        if prompt := st.chat_input("Type a message to Chitra", key="chitra_text_input"):
            st.session_state.messages.append({"role": "user", "content": prompt})
            chat_container.chat_message("user").write(prompt)
            response = handle_chat_prompt(prompt)
            st.session_state.messages.append({"role": "assistant", "content": response})
            chat_container.chat_message("assistant").write(response)
    else:
        st.header("🎤 Chitra Voice Assistant")
        st.info("Activate Chitra above to start voice interaction!")

    st.checkbox("Enable Chitra's Voice", key='voice_feedback')
    with st.expander("🔒 Privacy"):
        st.caption(PRIVACY)
    st.markdown("---")

# Above the columns: on a phone they stack, and the second one ends up below the whole page
def open_page():
    chosen = st.session_state.page_choice
    st.session_state.current_mode = st.session_state.get("studio_mode", STUDIO_MODES[0]) if chosen == "Studio" else chosen

def open_studio_mode():
    st.session_state.current_mode = st.session_state.mode_choice

page = st.session_state.current_mode if st.session_state.current_mode in STORY_PAGES else "Studio"
st.session_state.page_choice = page
with page_picker:
    st.radio("Page", [*STORY_PAGES, "Studio"], key="page_choice", on_change=open_page, horizontal=True, label_visibility="collapsed")
    if page == "Studio":
        st.session_state.studio_mode = st.session_state.mode_choice = st.session_state.current_mode
        st.radio("Kolam Source", STUDIO_MODES, key="mode_choice", on_change=open_studio_mode, horizontal=True)

if st.session_state.get('last_mode') != st.session_state.current_mode:
    st.session_state.last_mode = st.session_state.current_mode
    st.session_state.pop('sound', None)  # or it would play again on coming back
    # Fixed until the next visit: the canvas starts again whenever this changes
    st.session_state.restored_drawing = st.session_state.saved_drawing

col1, _ = st.columns([5, 1])

# ---- Manual Controls ----
if page in ("Studio", "Name Kolam"):  # the other pages have nothing to style
    with st.sidebar:
        st.header("Manual Controls")

        # Coloring options with improved UI
        with st.expander("🎨 Coloring Options", expanded=True):
            st.color_picker("Background Color", key="bg_color")
            st.markdown("---")
        
            dot_style = st.radio(
                "Dot Color Style",
                ["Solid Color", "Color Gradient"],
                key="dot_color_style"
            )

            if dot_style == "Solid Color":
                st.color_picker("Dot Color", key="solid_dot_color")
            else: # "Color Gradient"
                st.selectbox(
                    "Color Gradient",
                    options=['viridis', 'plasma', 'inferno', 'magma', 'cividis', 'rainbow', 'jet'],
                    key="color_gradient"
                )

        with st.expander("🎛 Shape & Style Settings", expanded=False):
            st.slider("Dot Size", 1, 50, key="dot_size")
            marker_options = {"Circle": "o", "Square": "s", "Diamond": "D", "Star": "*", "Point": "."}
            marker_choice = st.selectbox("Dot Style", list(marker_options.keys()), key="dot_marker")
            marker = marker_options[marker_choice]
            st.slider("Opacity", 0.1, 1.0, key="opacity")
            st.checkbox("Fill Kolam Shape", key="fill_shape")
            st.checkbox("Show Grid", key="show_grid")
        
            st.markdown("**Transformations**")
            if not 0.5 <= st.session_state.scale <= 3.0:
                st.session_state.scale = min(3.0, max(0.5, st.session_state.scale))
            st.slider("Scale", 0.5, 3.0, key="scale")
            st.slider("Rotation (degrees)", 0, 360, key="rotation")
            st.checkbox("Horizontal Mirror", key="horizontal_mirror")
            st.checkbox("Vertical Mirror", key="vertical_mirror")

# ---- Main Content Area ----
with col1:
    points = None
    canvas_width, canvas_height = 520, 480

    if page == "Discover Kolam":
        play_kolam(first_kolam("13 dots"), "discover_player", living=True)
        st.header("Every morning, a drawing made to disappear")
        st.markdown("""
Before the day begins, millions of women in Tamil Nadu sweep the ground at their door and draw a **kolam** in rice flour.
By evening, feet, wind and hungry ants have carried it away. The next day they draw a new one.
""")
        st.markdown("""
### 🙏 Why is it drawn?
- **To welcome.** A kolam at the doorstep is a sign of good fortune. Many also believe it keeps harm out of the home.
- **To give.** Ants, birds and insects eat the rice flour, so the day begins with a gift. Scholar Vijaya Nagarajan calls this "feeding a thousand souls".
- **To mark life.** Special kolams are drawn for festivals, births and weddings. In the month of Margazhi, from mid-December to mid-January, streets fill with them and towns hold contests. The harvest festival Pongal follows.

### 👩 Who keeps it alive?
Women, who learn it from their elders. Many keep a notebook of designs and trade the hardest ones.

### 📐 The mathematics inside
A kolam begins with a grid of dots, the **pulli**. In a **sikku kolam** the line loops around the dots, crosses itself and ends where it began.
Drawing all of it in one unbroken line takes planning, and is a matter of pride.

### 🗺️ One art, many names
| Name | Where |
|---|---|
| Kolam | Tamil Nadu, Kerala |
| Muggu | Andhra Pradesh, Telangana |
| Rangole | Karnataka |

Other regions have floor arts of their own, such as Rangoli in Maharashtra, Alpana in Bengal and Mandana in Rajasthan.

### 🏛️ A recognised heritage
India's list of intangible cultural heritage, kept by the Sangeet Natak Akademi, includes
"Kolam: Ritualistic Threshold Drawings and Designs of Tamil Nadu".
""")
        st.success("👆 Now try it: open **Draw Your First Kolam**, or see your own name in **Name Kolam**.")
        st.caption("Sources: [Sangeet Natak Akademi, heritage list](https://sangeetnatak.gov.in/sections/ICH) and its [kolam entry](https://sangeetnatak.gov.in/public/uploads/events/16478855876442.pdf) · [Sahapedia, Significance of Kolam in Tamil Culture](https://www.sahapedia.org/significance-of-kolam-tamil-culture) · [Vijaya Nagarajan, Feeding a Thousand Souls, Oxford University Press](https://global.oup.com/academic/product/feeding-a-thousand-souls-9780190858070) · [Wikipedia, Kolam](https://en.wikipedia.org/wiki/Kolam)")

    elif page == "Draw Your First Kolam":
        st.header("Draw your first kolam")
        st.markdown("""
1. **Place the dots.** Watch the grid of pulli appear.
2. **Follow the line.** See how it bends around each dot and crosses itself.
3. **Draw it yourself.** Press the button and trace it with your finger or mouse.
""")
        level = st.radio("Size", list(FIRST_KOLAMS), horizontal=True)
        play_kolam(first_kolam(level), "first_player")
        st.info("On the ground, take a pinch of rice flour between thumb and forefinger, and let it fall in a thin line as your hand moves.")

    elif st.session_state.current_mode == "Predefined Kolam":
        st.subheader("📚 Predefined Kolam Library")
        def choose_pattern():
            st.session_state.current_pattern = st.session_state.pattern_choice
            if st.session_state.chitra_activated:
                speak_text(f"Selected {st.session_state.pattern_choice}")
        # Set through its key: a changing index would make it a new widget, which forgets every second choice
        st.session_state.pattern_choice = st.session_state.current_pattern
        choice = st.selectbox("Choose a Kolam Pattern", list(PREMADE_PATTERNS.keys()),
                              key="pattern_choice", on_change=choose_pattern)
        points = load_pattern(PREMADE_PATTERNS[choice])
        if points is None:
            st.error(f"⚠ Could not load {choice}. Please check the file path.")
            speak_once(("load failed", choice), f"I'm sorry, I couldn't load the {choice} pattern. Please check the file path.")

    elif st.session_state.current_mode == "Upload Image":
        st.subheader("📁 Upload Your Kolam Image")
        uploaded_file = kept_uploader("Choose an image file", "saved_upload")
        st.session_state.uploaded_kolam = None
        if uploaded_file is not None:
            points = read_upload(uploaded_file.getvalue())
            rebuilt = rebuild_kolam(uploaded_file.getvalue())
            if rebuilt and st.radio("Show", ["Recreated kolam", "Outline of the picture"], horizontal=True) == "Recreated kolam":
                kolam, unsure = rebuilt
                points = None
                st.session_state.uploaded_kolam = kolam
                st.session_state.base_points_for_generation = kolam.points
                st.success("✅ I found the dots and the line, and drew this kolam again from its design. Compare it with your picture, as rough or faint drawings can be misread.")
                speak_once(uploaded_file.file_id, f"I recreated the kolam in your picture. {kolam.summary}")
                st.markdown("#### 📐 Design Principles\n" + "\n".join(f"- **{name}**: {text}" for name, text in kolam.principles))
                if unsure:
                    st.warning(f"Compare the {len(unsure)} places circled in red with your picture: I could not see clearly how the line runs there. A sharper picture may help.")
                before, after = st.columns(2)
                before.image(uploaded_file, caption="Your picture")
                with after:
                    rebuilt_png = show_kolam(kolam.points, figsize=(8, 8), marks=np.array(unsure) * 250 / kolam.size)
                    st.caption("Recreated")
                show_actions(kolam.points, rebuilt_png, "recreated_kolam.png", kolam)
            elif points is not None and points.size > 0:
                st.success("✅ Image uploaded and processed successfully!")
                if not rebuilt:
                    st.caption("This is the outline of your picture. To recreate a kolam exactly, I need a straight grid of dots with closed lines around them, seen from above.")
                speak_once(uploaded_file.file_id, "Perfect! I've processed your uploaded image successfully.")
            else:
                st.error(f"❌ Could not process the uploaded image. Use a PNG or JPG of at most {MAX_PIXELS // 10**6 - 1} megapixels.")
                speak_once(uploaded_file.file_id, "I'm sorry, I had trouble processing your uploaded image. Please try a different image.")

    elif st.session_state.current_mode == "Draw Freehand":
        st.subheader("✏️ Freehand Drawing Canvas")
        with st.expander("🎨 Drawing Options", expanded=True):
            c1, c2 = st.columns(2)
            stroke_width = c1.slider("Stroke Width", 1, 30, 3)
            smoothness = c2.slider("Smoothing", 50, 800, 300)
            
            enable_aod = st.checkbox("Enable Glow Effect", value=True)
            
            if enable_aod:
                glow_color = st.color_picker("Glow Color", "#00FFFF")
                glow_intensity = st.slider("Glow Intensity", 0.1, 2.0, 0.9)
        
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
            st.markdown("#### 🖼️ Reference Image")
            st.info("Upload a Kolam pattern to use as a visual guide while you draw.")
            reference_image = kept_uploader("Upload reference image", "saved_reference")
            if reference_image is not None and not is_safe_image(reference_image.getvalue()):
                st.error("❌ This picture is damaged or too large.")
            elif reference_image is not None:
                st.image(reference_image, caption="Your Reference Pattern")
            else:
                st.markdown("Your reference image will appear here once uploaded.")

        with canvas_col:
            # Regular canvas without grid
            canvas_result = st_canvas(
                fill_color="rgba(0,0,0,0)", stroke_width=stroke_width, stroke_color="#000000",
                background_color="#FFFFFF", update_streamlit=True, 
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
                        
                        if enable_aod:
                            st.subheader("✨ Glow Effect Preview")
                            mask = paths_to_mask(paths, canvas_width, canvas_height, stroke_width=stroke_width*2)
                            glow_img = apply_glow_effect(mask, glow_color_hex=glow_color, intensity=glow_intensity)
                            st.image(glow_img, caption="Kolam with Glow Effect", width="stretch")
                            _, png = cv2.imencode('.png', cv2.cvtColor(glow_img, cv2.COLOR_RGB2BGR))
                            st.download_button("💾 Download Glow PNG", data=png.tobytes(), file_name="kolam_glow.png", mime="image/png", on_click="ignore")
                    except ValueError:
                        st.warning("Drawing data is inconsistent. Please try drawing again.")
                        points = None
    
    elif st.session_state.current_mode == "Conversational Drawing":
        st.subheader("🗣️ Conversational Drawing with Chitra")
        st.info("Tell Chitra what to draw! Use commands like 'draw a circle', 'add a line', 'undo', or 'clear drawing'.")
        # Render the current drawing and convert it to points for processing
        conv_canvas_w, conv_canvas_h = 600, 600
        points = render_drawn_objects_to_points(st.session_state.drawn_objects, conv_canvas_w, conv_canvas_h)
        
        # Display the rendered drawing
        if st.session_state.drawn_objects:
            temp_img = render_drawn_objects(st.session_state.drawn_objects, conv_canvas_w, conv_canvas_h)
            st.image(temp_img, caption="Your drawing by Chitra", width="stretch")
        else:
            st.info("The canvas is currently empty. Tell Chitra what to draw!")


    elif st.session_state.current_mode == "Kaleidoscope Draw":
        st.subheader("🌀 Kaleidoscope Pattern Creator")
        st.info("🎨 Draw in the tool below. Your strokes will be mirrored symmetrically! Click 'Use as Kolam' to style, analyze or download the result below.")
        drawing = kaleidoscope(key="kaleidoscope") or st.session_state.saved_kaleidoscope
        st.session_state.saved_kaleidoscope = drawing
        st.markdown("---")
        st.markdown("💡 **Tips:**\n- Start from the center and draw outward.\n- Try different colors for vibrant patterns.\n- Switch to 'Generative Design' to build on your kolam.")
        if drawing:
            points = read_upload(base64.b64decode(drawing.partition(",")[2]))
            if points is None or len(points) == 0:
                st.warning("The canvas is empty. Draw something, then click 'Use as Kolam'.")
        
    if st.session_state.current_mode == "Generative Design":
        st.subheader("🔮 Generative Kolam Creator")
        st.info("The traditional style loops lines around a grid of dots (a sikku kolam). The other styles build on your current kolam. Adjust the parameters below and click 'Generate'!")

        # Generative Design Controls
        with st.expander("🛠️ Generation Parameters", expanded=True):
            st.selectbox("Generation Style", ['traditional', 'loopy', 'spiky', 'floral'], key='gen_style')
            traditional = st.session_state.gen_style == 'traditional'
            if traditional:
                st.slider("Dots Across", 3, 11, step=2, key='gen_dots')
                st.radio("Dot Layout", ['diamond', 'square'], key='gen_layout', horizontal=True)
            else:
                st.slider("Symmetry Order", 2, 16, key='gen_symmetry')
                st.slider("Variation/Randomness", 0.0, 0.5, key='gen_variation')
            st.slider("Complexity", 1, 10, key='gen_complexity')
        
        if st.session_state.base_points_for_generation is None:
            st.session_state.base_points_for_generation = load_pattern(PREMADE_PATTERNS[st.session_state.current_pattern])

        if st.button("✨ Generate New Design") or st.session_state.get('trigger_generation', False):
            st.session_state.generated_kolam = None
            if traditional:
                kolam = generate_sikku_kolam(st.session_state.gen_dots, st.session_state.gen_layout, st.session_state.gen_complexity)
                st.session_state.generated_kolam, st.session_state.generated_points = kolam, kolam.points
                if st.session_state.chitra_activated:
                    speak_text(f"Your new kolam is ready. {kolam.summary}")
            elif st.session_state.base_points_for_generation is not None:
                with st.spinner("Chitra is imagining a new pattern..."):
                    generated = generate_new_kolam(
                        st.session_state.base_points_for_generation,
                        symmetry_order=st.session_state.gen_symmetry,
                        complexity=st.session_state.gen_complexity,
                        style=st.session_state.gen_style,
                        variation=st.session_state.gen_variation
                    )
                    st.session_state.generated_points = generated
            else:
                st.warning("Please select, upload, or draw a base Kolam first before generating.")
        
        # Display the generated design if it exists
        if st.session_state.generated_points is not None:
            st.markdown("---")
            st.subheader("🌱 Your Generated Creation")
            kolam = st.session_state.generated_kolam
            if kolam:
                st.markdown(kolam.summary)
            gen_png = show_kolam(st.session_state.generated_points, figsize=(8, 8))
            show_actions(st.session_state.generated_points, gen_png, "generated_kolam.png", kolam)

    if st.session_state.current_mode == "Name Kolam":
        st.subheader("✍️ Your Name Is a Kolam")
        st.info("Type a name and it becomes one unbroken line. The name is hidden in the crossings and bends, and this app can read it back. It is not a secret code: anyone with this app can read it.")
        st.text_input("Name", key="kolam_name", placeholder="Raj, கோலம், राज ...", max_chars=60)
        st.text_input("For someone who draws kolam, or taught you (optional, printed on the card)", key="dedication", placeholder="Paati, who drew one every morning", max_chars=60)
        typed = st.session_state.kolam_name
        if name_size(typed):
            kolam = write_name(clean_name(typed))
            st.markdown(f"**{kolam.summary}**")
            play_kolam(kolam, "name_player", typed.strip(), st.session_state.dedication.strip())
            st.markdown("#### 🎨 Style and download")
            name_png = show_kolam(kolam.points, figsize=(8, 8))
            show_actions(kolam.points, name_png, "name_kolam.png", kolam)
        elif typed.strip():
            st.warning("That name does not fit. Use up to 39 plain English letters, or up to 15 letters and signs in Indian and other scripts. Emoji do not work.")

        st.markdown("---")
        st.subheader("🔎 Read a Name Kolam")
        name_image = kept_uploader("Upload a name kolam: a name card, the downloaded PNG, a screenshot, or a clear photo of the whole kolam", "saved_name_image")
        if name_image is not None:
            found = name_in_image(name_image.getvalue())
            if found:
                st.success("✅ The name in this kolam is:")
                st.text(found)
                speak_once(name_image.file_id, f"The name in this kolam is {found}.")
            else:
                st.error("❌ I could not read a name here. Show the whole kolam, seen from straight above, with thin lines and nothing covering it. Only kolams made on this page hold a name.")
                speak_once(name_image.file_id, "I could not read a name in this picture.")

    # This block handles the display of the ORIGINAL kolam
    if points is not None and len(points) > 0:
        st.markdown("---")
        st.subheader("🎨 Your Kolam Creation")
        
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
        st.session_state.base_points_for_generation = combined_points # Update the base points with transformations
        
        kolam_png = show_kolam(combined_points, figsize=(10, 8), view=points_view(unscaled_points))

        show_actions(combined_points, kolam_png, "accessible_kolam.png")

    elif st.session_state.current_mode == "Predefined Kolam" or (
            st.session_state.current_mode == "Upload Image" and not st.session_state.uploaded_kolam):
        st.info("👆 Choose or upload a Kolam pattern to get started!")

# ---- Footer ----
if page == "Studio":
    st.markdown("---")
    st.markdown("### 🌟 Enhanced Accessibility Features with Chitra")
    st.markdown("""
- 🎤 **Chitra Voice Assistant**: Your personal AI companion with natural conversation
- 🔮 **Generative Design Mode**: Chitra creates traditional one-line kolams around a grid of dots, or builds on your existing design.
- ✍️ **Name Kolam**: Turns a name into a one-line kolam, and reads the name back from a picture of it.
- 📐 **Recreate a Kolam**: Upload a picture of a dot kolam to see its design principles and an exact redrawing.
- 🎵 **Hear a Kolam**: Plays the line of a traditional, name or recreated kolam as music.
- 🗣️ **Conversational Drawing**: A new mode for visually impaired users to create art through voice commands.
- 🔊 **Audio Feedback**: Chitra speaks to you with a clear, friendly voice  
- ⌨️ **Keyboard Accessible**: All controls work with keyboard navigation
- 📐 **Make It**: Download dot kolams as DXF files for laser engravers and CNC routers
- 🎨 **Vector Graphics**: Download scalable SVG files for high-quality prints
- 📊 **Educational Analysis**: Learn about the mathematics and culture behind Kolam patterns
- 🌐 **Grid Display**: Visual grid overlay to help with pattern alignment
""")

play_pending_audio()

# A command given in a mode that cannot carry it out must not fire in a later one
st.session_state.pop('trigger_generation', None)
st.session_state.pop('trigger_analysis', None)
st.session_state.pop('trigger_sound', None)
