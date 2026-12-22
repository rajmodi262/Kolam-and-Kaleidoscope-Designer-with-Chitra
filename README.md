# Kolam Designer with Chitra

Before sunrise, women in South India draw a kolam at the door with rice flour. It is one line that loops around dots. This app draws them, reads them and even plays them as music.

![A star kolam](star%20kolam.jpg)

[Open the web page](https://rajmodi262.github.io/Kolam-and-Kaleidoscope-Designer-with-Chitra/) · [Open the app](https://kolam-chitra.streamlit.app) (it sleeps when nobody uses it, so press the wake-up button)

## What you can do

- **Draw** freehand, or with mirrors like a kaleidoscope.
- **Type a name** and get a kolam made from it. The app can read the name back from the picture.
- **Upload a photo** of a dot kolam and get a clean copy.
- **Listen.** The line becomes a melody.
- **Talk to Chitra,** a voice helper, so that people who cannot see well can also use it.

## Where it comes from

Our team BrainChain drew the first patterns in Python Turtle for Smart India Hackathon 2025. The web app came later.

## Run it

```bash
git clone https://github.com/rajmodi262/Kolam-and-Kaleidoscope-Designer-with-Chitra.git
cd Kolam-and-Kaleidoscope-Designer-with-Chitra
pip install -r requirements.txt
streamlit run kolam.py
```

Tests: `python -m pytest tests` (493 pass)

## How it works inside

```mermaid
flowchart LR
  N["A name"] --> B["Bits"] --> G["Grid of crossings"]
  P["Photo"] --> R["Find dots and line"] --> G
  F["Your drawing"] --> D["Picture"]
  G --> K["One closed line"] --> D & M["Melody"]
  K --> Q["Read the name back"]
```

## Limits

- Reading a photo works best on clear pictures of dot kolams.
- The voice helper needs the internet.
- It was not yet tested with blind users.

More: [full guide](docs/FULL_GUIDE.md), [the method](docs/method.md), [what it cannot do](docs/limits.md), [file format](docs/format.md).
