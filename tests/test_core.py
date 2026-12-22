import re
import sys
import time
import zlib
from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import kolam_core as core
import sikku

JPGS = sorted(ROOT.glob("*kolam.jpg"))


def canvas(size=200, value=0, channels=None):
    return np.full((size, size) if channels is None else (size, size, channels), value, np.uint8)


def png(img):
    return cv2.imencode(".png", img)[1].tobytes()


def outline(vertices, n=400):
    v = np.array(vertices, float)
    t = np.linspace(0, len(v), n, endpoint=False)
    i, f = t.astype(int), (t % 1)[:, None]
    return 100 * (v[i] * (1 - f) + v[(i + 1) % len(v)] * f)


def polygon(n):
    a = np.arange(n) * 2 * np.pi / n
    return np.column_stack((np.cos(a), np.sin(a)))


# ---- Analysis ----

def counts(mask):
    r = core.analyze_mask_enhanced(mask)[0]
    return tuple(r[k] for k in ("Separate Pieces", "Loose Ends", "Side Branches", "Crossings", "Enclosed Areas"))


def circle(m, w): cv2.circle(m, (100, 100), 60, 255, w)
def line(m, w): cv2.line(m, (30, 40), (170, 120), 255, w)
def tee(m, w): cv2.line(m, (30, 60), (170, 60), 255, w); cv2.line(m, (100, 60), (100, 170), 255, w)
def plus(m, w): cv2.line(m, (100, 30), (100, 170), 255, w); cv2.line(m, (30, 100), (170, 100), 255, w)
def oblique(m, w): cv2.line(m, (30, 60), (170, 140), 255, w); cv2.line(m, (30, 140), (170, 60), 255, w)
def theta(m, w): circle(m, w); cv2.line(m, (40, 100), (160, 100), 255, w)
def ring_in_ring(m, w): circle(m, w); cv2.circle(m, (100, 100), 30, 255, w)
def overlapping(m, w): cv2.circle(m, (75, 100), 45, 255, w); cv2.circle(m, (125, 100), 45, 255, w)


SHAPES = [(circle, (1, 0, 0, 0, 1)), (line, (1, 2, 0, 0, 0)), (tee, (1, 3, 1, 0, 0)),
          (plus, (1, 4, 0, 1, 0)), (oblique, (1, 4, 0, 1, 0)), (theta, (1, 0, 2, 0, 2)),
          (ring_in_ring, (2, 0, 0, 0, 2)), (overlapping, (1, 0, 0, 2, 3))]


@pytest.mark.parametrize("width", [1, 2, 3, 5, 8])
@pytest.mark.parametrize("draw, expected", SHAPES)
def test_topology(draw, expected, width):
    mask = canvas()
    draw(mask, width)
    assert counts(mask) == expected


@pytest.mark.parametrize("scale, rotation", [(0.5, 0), (1, 0), (1, 33), (3, 45)])
@pytest.mark.parametrize("draw, expected", SHAPES)
def test_topology_survives_points_to_mask(draw, expected, scale, rotation):
    mask = canvas()
    draw(mask, 3)
    points = core.transform_points(core.image_bytes_to_points(png(255 - mask)), scale, rotation)
    assert counts(core.points_to_mask(points)) == expected


def test_blank_mask():
    results, skel = core.analyze_mask_enhanced(canvas())
    assert results["Separate Pieces"] == 0 and not skel.any()
    assert core.explain(results, None, False)


# ---- points_to_mask ----

def test_points_to_mask_format_and_degenerate_input():
    for points in (None, np.empty((0, 2)), np.full((4, 2), 7.0)):
        mask = core.points_to_mask(points, size=100)
        assert mask.shape == (100, 100) and mask.dtype == np.uint8
        assert set(np.unique(mask)) <= {0, 255}
    assert mask.any()


def test_points_to_mask_bridges_spacing_but_not_strokes():
    x = np.arange(0, 400, 4.0)
    stroke = np.column_stack((x, np.zeros_like(x)))
    assert counts(core.points_to_mask(np.vstack((stroke, stroke + [0, 20]))))[:2] == (2, 4)


def test_points_to_mask_keeps_dot_grid_apart():
    grid = np.array([(x, y) for x in range(5) for y in range(5)], float)
    assert counts(core.points_to_mask(grid)) == (25, 0, 0, 0, 0)


# ---- Symmetry ----

@pytest.mark.parametrize("vertices, order", [
    ([[0, 0], [3, 0], [3, 1], [0, 1]], 2), ([[0, 0], [1.2, 0], [1.2, 1], [0, 1]], 2),
    (polygon(3), 3), (polygon(4), 4), (polygon(5), 5), (polygon(6), 6), (polygon(8), 8)])
def test_symmetry_order(vertices, order):
    props = core.calculate_symmetry_properties(outline(vertices))
    assert props["likely_symmetry_order"] == order
    assert 0.9 < props["symmetry_confidence"] <= 1


@pytest.mark.parametrize("symmetry", ["quarter turns", "half turn", "mirror"])
def test_nearly_symmetric_kolams_are_not_called_symmetric(symmetry):
    """Read from a picture, where the structure is not known. Such kolams come close to symmetries they do not have."""
    for seed in range(4):
        kolam = sikku.generate_sikku_kolam(7, "diamond", 5, seed, symmetry)
        found = core.calculate_symmetry_properties(kolam.points)
        turns = found["likely_symmetry_order"] if found["symmetry_confidence"] > core.CLEAR else 1
        assert (turns, found["mirror_lines"]) == (kolam.rotation_order, kolam.mirror_lines)


def test_asymmetric_shapes_have_low_confidence():
    rng = np.random.default_rng(0)
    shapes = [outline([[0, 0], [2, 0], [.3, 1.4]]), outline([[0, 0], [1, 0], [1, .3], [.3, .3], [.3, 2], [0, 2]]),
              rng.random((800, 2)) * [300, 100], np.cumsum(rng.normal(size=(3000, 2)), 0) * 5,
              np.full((5, 2), 3.0), rng.random((30000, 2)) * 300]  # dense ink fits itself at any angle
    for points in shapes:
        assert core.calculate_symmetry_properties(points)["symmetry_confidence"] < core.CLEAR


# ---- Drawing ----

def render(fig):
    fig.savefig(BytesIO())  # what Streamlit does
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    agg = FigureCanvasAgg(fig)
    agg.draw()
    return np.asarray(agg.buffer_rgba())[..., :3].min(axis=2) < 128


def centre_of_ink(ink):
    ys, xs = np.nonzero(ink)
    return xs.mean() / ink.shape[1], ys.mean() / ink.shape[0]


def test_drawing_is_upright_and_turns_clockwise():
    stem = np.array([[200.0, y] for y in range(0, 400, 2)])
    bar = np.array([[x, 0.0] for x in range(150, 250)])  # at the top, y grows downwards
    points = np.vstack((stem, bar))
    view = core.points_view(points)
    assert centre_of_ink(render(core.draw_kolam_static(bar, view=view)))[1] < 0.4
    turned_bar = core.transform_points(points, rotation=90)[len(stem):]
    assert centre_of_ink(render(core.draw_kolam_static(turned_bar, view=view)))[0] > 0.6


@pytest.mark.parametrize("grid", [False, True])
def test_view_fixes_limits_so_scale_is_visible(grid):
    points = outline(polygon(4))
    view = core.points_view(points)
    widths = []
    for scale in (0.5, 1.0):
        scaled = core.transform_points(points, scale)
        ax = core.draw_kolam_static(scaled, view=view, grid=grid).axes[0]
        assert ax.get_xlim() == pytest.approx(view[:2])
        assert ax.get_ylim() == pytest.approx((view[3], view[2]))
        widths.append(np.ptp(np.nonzero(render(core.draw_kolam_static(scaled, view=view)))[1]))
    assert widths[1] == pytest.approx(2 * widths[0], rel=0.05)


def test_points_view_is_square_and_never_clips():
    points = outline([[0, 0], [3, 0], [3, 1], [0, 1]])
    x0, x1, y0, y1 = core.points_view(points)
    assert x1 - x0 == pytest.approx(y1 - y0)
    for rotation in range(0, 360, 15):
        turned = core.transform_points(points, rotation=rotation)
        assert (turned.min(0) >= [x0, y0]).all() and (turned.max(0) <= [x1, y1]).all()


def test_draw_edge_cases():
    for points in (None, np.empty((0, 2)), np.array([[1.0, 1], [2, 2], [3, 3]])):
        render(core.draw_kolam_static(points, fill=True, grid=True))
    points = outline(polygon(4))
    render(core.draw_kolam_static(points, dot_color=np.arange(len(points)), cmap="viridis", fill=True))


def test_figures_are_not_held_by_pyplot():
    import matplotlib.pyplot as plt
    fig = core.draw_kolam_static(outline(polygon(4)))
    assert plt.get_fignums() == []
    plt.close(fig)  # what the caller does; must stay harmless


# ---- Image loading ----

def test_undecodable_input_gives_none(tmp_path):
    for data in (b"", b"not an image", JPGS[0].read_bytes()[:50]):
        assert core.image_bytes_to_points(data) is None
    assert core.load_pattern_as_points(str(tmp_path / "missing.png")) is None


@pytest.mark.parametrize("value", [0, 128, 255])
def test_blank_images_have_no_points(value):
    noise = np.random.default_rng(0).integers(-3, 4, (200, 200))
    for img in (canvas(value=value), np.clip(value + noise, 0, 255).astype(np.uint8)):
        assert core.image_bytes_to_points(png(img)).shape == (0, 2)
    assert len(core.image_bytes_to_points(png(canvas(channels=4)))) == 0  # fully transparent


def assert_on_circle(points, radius=60, tol=3):
    assert len(points) > 200
    assert np.abs(np.linalg.norm(points - 100, axis=1) - radius).max() < tol


@pytest.mark.parametrize("background, ink", [(255, (0, 0, 0)), (0, (255, 255, 255)), (0, (136, 255, 0)),
                                             (0, (205, 90, 106)), (255, (0, 0, 200))])
def test_either_polarity(background, ink):
    img = canvas(value=background, channels=3)
    cv2.circle(img, (100, 100), 60, ink, 4)
    assert_on_circle(core.image_bytes_to_points(png(img)))


@pytest.mark.parametrize("ink", [(0, 0, 0), (255, 255, 255), (0, 255, 255), (136, 255, 0), (205, 90, 106)])
def test_strokes_on_transparent_background(ink):
    img = canvas(channels=4)
    cv2.circle(img, (100, 100), 60, (*ink, 255), 4)
    assert_on_circle(core.image_bytes_to_points(png(img)))
    assert_on_circle(core.image_bytes_to_points(png(img.astype(np.uint16) * 257)))


def test_large_photo_is_downscaled():
    img = canvas(4000, 255, 3)
    cv2.circle(img, (2000, 2000), 1500, (0, 0, 0), 30)
    data = png(img)
    start = time.perf_counter()
    points = core.image_bytes_to_points(data)
    assert time.perf_counter() - start < 5
    assert 1000 < len(points) and points.max() < core.MAX_IMAGE_SIDE


def test_load_pattern_matches_bytes_and_handles_unicode_path(tmp_path):
    path = tmp_path / "கோலம்.jpg"
    path.write_bytes(JPGS[0].read_bytes())
    assert np.array_equal(core.load_pattern_as_points(str(path)), core.image_bytes_to_points(path.read_bytes()))


# ---- SVG, strokes ----

def test_svg():
    points = outline([[0, 0], [3, 0], [3, 1], [0, 1]])
    svg = core.create_svg(points, dot_color="#123456", dot_size=16)
    xy = np.array(re.findall(r"M([\d.]+) ([\d.]+)h0", svg), float)
    assert (xy.min(0) + xy.max(0)) / 2 == pytest.approx([400, 300], abs=0.2)
    assert xy.min() >= 50 and "#123456" in svg
    width = float(re.search(r'stroke-width="([\d.]+)"', svg)[1])
    assert width == pytest.approx(4 * 600 / 576, abs=0.01)
    assert core.create_svg(np.empty((0, 2))) is None
    vertical = core.create_svg(np.array([[0.0, 0], [0, 100]]))
    assert "M400 50h0" in vertical and "M400 550h0" in vertical


def test_smooth_path():
    t = np.linspace(0, 3, 40)
    stroke = np.column_stack((t * 100, np.sin(t) * 100))
    assert len(core.smooth_path(stroke, 300)) == 300
    smoothed = core.smooth_path(np.repeat(stroke, 2, axis=0), 300)  # a paused pen repeats points
    assert len(smoothed) == 300
    assert np.allclose(smoothed[[0, -1]], stroke[[0, -1]], atol=3)
    for short in (np.empty((0, 2)), np.zeros((1, 2)), np.zeros((6, 2)), np.repeat(np.eye(2), 3, axis=0)):
        assert np.array_equal(core.smooth_path(short), short)


# ---- Whole pipeline on the bundled patterns ----

# cycles: areas enclosed in the pictures of tools/draw_samples.py
@pytest.mark.parametrize("name, order, cycles", [("lotus", 8, 42), ("simple", 4, 17), ("star", 5, 21)])
def test_bundled_pattern(name, order, cycles):
    start = time.perf_counter()
    points = core.load_pattern_as_points(str(ROOT / f"{name} kolam.jpg"))
    assert len(points) > 1000
    props = core.calculate_symmetry_properties(points)
    assert props["likely_symmetry_order"] == order and props["symmetry_confidence"] > core.CLEAR
    results, _ = core.analyze_mask_enhanced(core.points_to_mask(points))
    assert results["Enclosed Areas"] == pytest.approx(cycles, rel=0.1)
    assert results["Crossings"] > 0
    assert any(str(order) in line for line in core.explain(results, props, False))
    assert len(core.create_svg(points)) < 500_000
    render(core.draw_kolam_static(points, view=core.points_view(points)))
    print(name, results, props, round(time.perf_counter() - start, 2))
    assert time.perf_counter() - start < 15


def test_svg_uses_gradient_and_opacity():
    points = np.column_stack((np.arange(200), np.arange(200)))
    svg = core.create_svg(points, cmap="viridis", opacity=0.5)
    assert svg.count("<path") == 64
    assert "#440154" in svg and "#fde725" in svg  # both ends of viridis
    assert 'stroke-opacity="0.5"' in svg


def _picture(kolam, **style):
    png = BytesIO()
    fig = core.draw_kolam_static(kolam.points, **{"dot_size": 5, **style})
    fig.savefig(png, format="png", dpi=150, facecolor=fig.get_facecolor())
    return png.getvalue()


@pytest.mark.parametrize("style", [{}, {"dot_color": "#FFFF00", "bg_color": "#101040"}, {"opacity": 0.3}])
@pytest.mark.parametrize("name", ["RAJ", "PRATIYUSH SHARMA", "कोलम"])
def test_kolam_is_read_from_its_picture(name, style):
    kolam = sikku.name_kolam(name)
    found, unsure = core.read_kolam(_picture(kolam, **style))
    assert not unsure and found.nodes == kolam.nodes and sikku.read_name(found) == name


def test_kolam_is_read_from_a_tilted_shaded_photo():
    img = cv2.imdecode(np.frombuffer(_picture(sikku.name_kolam("RAJ")), np.uint8), cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    tilt = cv2.getPerspectiveTransform(np.float32([[0, 0], [w, 0], [w, h], [0, h]]),
                                       np.float32([[150, 120], [w - 60, 60], [w - 20, h - 40], [40, h - 100]]))
    photo = cv2.warpPerspective(img, tilt, (w, h), borderValue=(120, 140, 160)) * np.linspace(0.5, 1, w)[None, :, None]
    found, _ = core.read_kolam(cv2.imencode(".jpg", photo.astype(np.uint8))[1].tobytes())
    assert sikku.read_name(found) == "RAJ"


@pytest.mark.parametrize("data", [b"not an image", cv2.imencode(".png", np.full((60, 60), 255, np.uint8))[1].tobytes(),
                                  cv2.imencode(".png", np.random.default_rng(0).integers(0, 255, (300, 300), np.uint8))[1].tobytes()])
def test_no_kolam_in_the_picture(data):
    assert core.read_kolam(data).endswith(".")  # the reason, to show to the visitor


def test_sound_repeats_four_times_for_four_fold_symmetry():
    kolam = sikku.generate_sikku_kolam(5, "diamond", 5, seed=1)
    sound = core.kolam_sound(kolam)
    assert np.abs(sound).max() <= 0.9001
    quarter = int(0.2 * core.SOUND_RATE) * len(kolam.loops[0]) // 4
    # The first second has no earlier notes ringing in it, so compare the next two phrases
    assert np.allclose(sound[quarter:2 * quarter], sound[2 * quarter:3 * quarter], atol=0.02)


@pytest.mark.parametrize("size, layout", [(3, "square"), (5, "diamond"), (6, "square"), (7, "diamond"), (11, "diamond")])
def test_any_dot_kolam_is_rebuilt_from_its_picture(size, layout):
    for seed in range(3):
        kolam = sikku.generate_sikku_kolam(size, layout, 5, seed)
        rebuilt, unsure = core.read_kolam(_picture(kolam))
        assert (rebuilt.size, rebuilt.dots, rebuilt.nodes, unsure) == (size, kolam.dots, kolam.nodes, [])


def test_kolam_with_round_loops_and_a_rectangular_grid_is_rebuilt():
    """Drawn by other means than ours: arcs of circles, as in books. Three rows of two separate loops side by side."""
    img = canvas(600, 20, 3)
    for x in (150, 250, 350, 450):
        for y in (200, 300, 400):
            cv2.circle(img, (x, y), 6, (240, 240, 240), -1, cv2.LINE_AA)
            cv2.circle(img, (x, y), 33, (240, 240, 240), 2, cv2.LINE_AA)
    kolam, _ = core.read_kolam(cv2.imencode(".png", img)[1].tobytes())
    assert len(kolam.dots) == len(kolam.loops) == 12 and kolam.crossings == 0
    assert (kolam.rotation_order, kolam.mirror_lines) == (2, 2)
    assert kolam.principles[0] == ("Dot grid", "12 dots in rows of 4, 4, 4")


@pytest.mark.parametrize("path", JPGS, ids=lambda p: p.stem)
def test_flower_kolams_are_not_mistaken_for_dot_kolams(path):
    assert isinstance(core.read_kolam(path.read_bytes()), str)


def test_unclear_places_are_reported():
    kolam = sikku.generate_sikku_kolam(7, "square", 5, seed=1)
    img = cv2.imdecode(np.frombuffer(_picture(kolam), np.uint8), cv2.IMREAD_COLOR)
    clean = cv2.imencode(".png", img)[1].tobytes()
    dots = core._find_dots(255 - cv2.threshold(img[..., 0], 127, 255, cv2.THRESH_BINARY)[1])
    first, second = sorted(dots.tolist(), key=lambda d: (round(d[1] / 20), d[0]))[16:18]
    x, y = np.mean([first, second], axis=0).astype(int)
    cv2.circle(img, (int(x), int(y)), 28, (255, 255, 255), -1)  # the powder is gone here
    _, unsure = core.read_kolam(cv2.imencode(".png", img)[1].tobytes())
    assert len(unsure) == 1 and core.read_kolam(clean)[1] == []


def test_image_that_unpacks_to_gigabytes_is_refused_unopened(monkeypatch):
    import struct
    import zlib
    header = struct.pack(">IIBBBBB", 40000, 40000, 8, 0, 0, 0, 0)
    chunk = lambda name, body: struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body))
    bomb = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"\0" * 99)) + chunk(b"IEND", b"")
    monkeypatch.setattr(core.cv2, "imdecode", lambda *a: pytest.fail("it was unpacked"))
    assert core.image_bytes_to_points(bomb) is None and isinstance(core.read_kolam(bomb), str)


@pytest.mark.parametrize("size, size_mm", [(3, 3000), (7, 300), (21, 100)])
def test_dxf_has_the_right_size_and_follows_the_curves(size, size_mm):
    kolam = sikku.generate_sikku_kolam(size, "diamond", 5, seed=1)
    tags = core.create_kolam_dxf(kolam, size_mm).split("\n")
    pairs = list(zip(tags[::2], tags[1::2]))
    assert pairs[-1] == ("0", "EOF")
    assert pairs.count(("0", "POLYLINE")) == len(kolam.loops) and pairs.count(("0", "CIRCLE")) == len(kolam.dots)

    at = [i for i, pair in enumerate(pairs) if pair == ("0", "VERTEX")]
    xy = np.array([(pairs[i + 2][1], pairs[i + 3][1]) for i in at], float)
    assert np.allclose(xy.min(axis=0), 0, atol=0.01) and np.allclose(xy.max(axis=0), size_mm, atol=0.01)

    # The middle of every straight step stays on the true curve
    t = np.linspace(0, 1, 40 * size_mm // size)  # about 0.02 mm apart
    bezier = np.stack(((1 - t)**3, 3 * t * (1 - t)**2, 3 * t**2 * (1 - t), t**3), axis=1)
    true = np.vstack([(bezier @ curve).reshape(-1, 2) for curve in kolam.curves])
    low, high = true.min(axis=0), true.max(axis=0)
    true = (true - (low[0], high[1])) * np.array([1, -1]) * size_mm / (high - low).max()
    middles = (xy + np.roll(xy, -1, axis=0)) / 2 if len(kolam.loops) == 1 else xy
    assert core.cKDTree(true).query(middles)[0].max() < 0.1


@pytest.mark.parametrize("kolam", [sikku.name_kolam("India"), sikku.generate_sikku_kolam(5, "diamond", 5, seed=1)])
def test_floor_guide_is_a_two_page_pdf(kolam):
    pdf = core.create_floor_guide(kolam, 15)
    assert pdf.startswith(b"%PDF") and b"/Count 2" in pdf


def test_design_data_rebuilds_the_kolam():
    import json
    kolam = sikku.generate_sikku_kolam(5, "diamond", 5, seed=2)
    saved = json.loads(core.create_kolam_json(kolam, number=2))
    again = sikku.Kolam(saved["size"], frozenset(map(tuple, saved["dots"])), {(x, y): wall for x, y, wall in saved["nodes"]})
    assert again.nodes == kolam.nodes and again.dots == kolam.dots and saved["number"] == 2


def test_sample_photo_is_read_without_a_mistake():
    found, unsure = core.read_kolam((ROOT / "sample floor photo.jpg").read_bytes())
    assert found.nodes == sikku.generate_sikku_kolam(5, "diamond", 5, 3).nodes and not unsure


def test_flour_half_as_bright_is_read():
    from tools.simulate_photos import photo
    kolam = sikku.generate_sikku_kolam(7, "diamond", 5, 305)
    found, _ = core.read_kolam(photo(kolam, 0.02, np.random.default_rng(5004), faint=0.5))
    assert found.nodes == kolam.nodes


def test_symmetry_does_not_undo_a_clear_change_by_the_maker():
    kolam = sikku.generate_sikku_kolam(5, "diamond", 5, seed=3)
    changed = dict(kolam.nodes)
    node = next(node for node, wall in changed.items() if wall == "x" and 2 < node[0] < 8 and 2 < node[1] < 8)
    changed[node] = "|"
    found, unsure = core.read_kolam(_picture(sikku.Kolam(kolam.size, kolam.dots, changed)))
    assert found.nodes == changed and not unsure


@pytest.mark.parametrize("gap", [5, 15, 50])
def test_floor_guide_dots_are_evenly_spaced_on_paper(gap):
    """The dots as they stand in the PDF, read back from its drawing commands."""
    kolam = sikku.generate_sikku_kolam(5, "diamond", 5, 3)
    streams = [zlib.decompress(part.split(b"endstream")[0].strip(b"\r\n")) for part in core.create_floor_guide(kolam, gap).split(b"stream\n")[1::1]
               if part[:1] == b"x"]
    pages = [np.array([[float(v) for v in m] for m in re.findall(rb"1 0 0 1 ([\d.-]+) ([\d.-]+) cm /M\d Do", text)]) for text in streams]
    pages = [np.cumsum(moves, axis=0) for moves in pages if len(moves)]  # each dot is placed from the one before
    assert len(pages) == 2
    for dots in pages:
        columns, rows = (np.unique(dots[:, side].round(2)) for side in (0, 1))
        assert len(dots) == 13 and len(columns) == len(rows) == 5
        assert np.ptp(np.r_[np.diff(columns), np.diff(rows)]) < 0.05  # points, so 0.02 mm


@pytest.mark.parametrize("drawing", ["dots", "dots and strokes", "circles"])
def test_other_drawings_are_not_taken_for_a_kolam(drawing):
    image = np.full((800, 800, 3), 255, np.uint8)
    for x in range(160, 700, 120):
        for y in range(160, 700, 120):
            if "dots" in drawing:
                cv2.circle(image, (x, y), 14, (0, 0, 0), -1)
            if "circles" in drawing:
                cv2.circle(image, (x, y), 45, (0, 0, 0), 6)
    if "strokes" in drawing:
        cv2.polylines(image, [np.random.default_rng(1).integers(80, 720, (12, 2)).astype(np.int32)], False, (0, 0, 0), 6)
    assert isinstance(core.read_kolam(cv2.imencode(".png", image)[1].tobytes()), str)
