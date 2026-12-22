"""Kolam image processing, geometry, rendering and analysis. No Streamlit in here."""
import json
import math
import textwrap
from io import BytesIO

import cv2
import matplotlib
import matplotlib.colors
import numpy as np
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from PIL import Image
from scipy.interpolate import splprep, splev
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import minimum_spanning_tree
from scipy.spatial import cKDTree
from skimage.measure import label
from skimage.morphology import skeletonize

from sikku import CROSS, DOT_RADIUS, FLAT, UPRIGHT, Kolam, read_name

MAX_IMAGE_SIDE = 1000  # larger images are shrunk to this before processing

# Vector graphics support
try:
    import svgwrite
    SVG_AVAILABLE = True
except ImportError:
    SVG_AVAILABLE = False

MAX_PIXELS = 51_000_000  # a 50 megapixel phone photo

def is_safe_image(data):
    """Reads only the header: a file of a few KB can unpack to gigabytes and take the app down for everyone."""
    try:
        with Image.open(BytesIO(data)) as img:
            return img.width * img.height <= MAX_PIXELS
    except Exception:  # not an image, or one that Pillow itself finds too large
        return False

def _decode_bgr(data):
    """Decode image bytes to 8-bit BGR, flattening transparency. None if undecodable or too large."""
    if not is_safe_image(data):
        return None
    buf = np.frombuffer(data, dtype=np.uint8)
    try:
        raw = cv2.imdecode(buf, cv2.IMREAD_UNCHANGED)
        if raw is None:
            return None
        if raw.ndim != 3 or raw.shape[2] != 4:
            return cv2.imdecode(buf, cv2.IMREAD_COLOR)  # also applies EXIF rotation
    except cv2.error:  # empty data or absurd dimensions
        return None
    shrink = 2 * MAX_IMAGE_SIDE / max(raw.shape[:2])
    if shrink < 1:  # blending needs several times the memory of the picture
        raw = cv2.resize(raw, None, fx=shrink, fy=shrink, interpolation=cv2.INTER_AREA)
    if raw.dtype == np.uint16:
        raw = (raw // 257).astype(np.uint8)
    alpha = raw[..., 3:].astype(np.float32) / 255
    bgr = raw[..., :3]
    backdrop = 255
    # Light strokes on a transparent canvas (the kaleidoscope PNG) would vanish on white
    if alpha.mean() < 0.5 and alpha.any():
        if np.average(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), weights=alpha[..., 0]) > 127:
            backdrop = 0
    return (bgr * alpha + backdrop * (1 - alpha)).astype(np.uint8)

def image_bytes_to_points(data: bytes):
    """Skeleton points (N, 2) of the drawing in an encoded image.

    Works for dark-on-light and light-on-dark drawings. A blank image gives an
    empty array, data that is not an image gives None.
    """
    img = _decode_bgr(data)
    if img is None:
        return None
    shrink = MAX_IMAGE_SIDE / max(img.shape[:2])
    if shrink < 1:
        img = cv2.resize(img, None, fx=shrink, fy=shrink, interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    if np.ptp(cv2.GaussianBlur(gray, (3, 3), 0)) < 25:  # blank apart from noise
        return np.empty((0, 2), dtype=np.int64)
    _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    ink = thresh > 0
    if ink.mean() > 0.5:  # line art covers the smaller part of the picture
        ink = ~ink
    y_coords, x_coords = np.where(skeletonize(ink))
    return np.column_stack((x_coords, y_coords))

def load_pattern_as_points(file_path):
    """image_bytes_to_points for a file; None if it cannot be read."""
    try:
        with open(file_path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    return image_bytes_to_points(data)

def transform_points(points, scale=1.0, rotation=0):
    if points is None or len(points) == 0: return points
    center = np.mean(points, axis=0)
    shifted = (points - center) * scale
    theta = np.radians(rotation)
    rot_matrix = np.array([[np.cos(theta), -np.sin(theta)], [np.sin(theta), np.cos(theta)]])
    rotated = shifted.dot(rot_matrix.T)
    return rotated + center

def points_view(points, margin=50):
    """Square (x_min, x_max, y_min, y_max) around the centroid that still fits the points at any rotation."""
    center = np.mean(points, axis=0)
    half = np.linalg.norm(points - center, axis=1).max() + margin
    return (center[0] - half, center[0] + half, center[1] - half, center[1] + half)

def draw_kolam_static(points, dot_color="black", bg_color="white", dot_size=3, opacity=1.0, fill=False, grid=False, marker='o', figsize=(8,8), cmap=None, *, view=None):
    """Draw points in image coordinates (y grows downwards) and return the figure.

    view: (x_min, x_max, y_min, y_max) to show, see points_view(). Default: fit the points.
    """
    # Not a pyplot figure: pyplot keeps every figure alive and is not thread-safe
    fig = Figure(figsize=figsize)
    ax = fig.subplots()
    ax.set_aspect("equal")
    fig.patch.set_facecolor(bg_color)
    ax.set_facecolor(bg_color)

    has_points = points is not None and points.size > 0
    if view is not None:
        x_min, x_max, y_min, y_max = view
    elif has_points:
        margin = 50
        x_min, x_max = np.min(points[:, 0]) - margin, np.max(points[:, 0]) + margin
        y_min, y_max = np.min(points[:, 1]) - margin, np.max(points[:, 1]) + margin
    else:
        x_min, x_max, y_min, y_max = 0, 400, 0, 400

    if grid:
        grid_spacing = max(20, min((x_max - x_min) / 20, (y_max - y_min) / 20))
        ax.set_xticks(np.arange(x_min, x_max, grid_spacing))
        ax.set_yticks(np.arange(y_min, y_max, grid_spacing))
        ax.grid(True, linestyle='-', alpha=0.3, color='#CCCCCC', linewidth=0.8)
        ax.set_axisbelow(True)  # Put grid behind the points
        ax.tick_params(left=False, bottom=False, labelleft=False, labelbottom=False)
    else:
        ax.axis("off")

    if has_points:
        ax.scatter(points[:, 0], points[:, 1], s=dot_size, alpha=opacity,
                   marker=marker, c=dot_color, cmap=cmap, edgecolors='none')

        if fill and len(points) > 2:
            fill_color = matplotlib.colormaps[cmap](0.5) if cmap and not isinstance(dot_color, str) else dot_color
            hull = cv2.convexHull(points.astype(np.float32))[:, 0]
            ax.fill(hull[:, 0], hull[:, 1], color=fill_color, alpha=0.2)

    ax.set_xlim(x_min, x_max)
    ax.set_ylim(y_max, y_min)
    fig.tight_layout()
    return fig

def create_svg(points, dot_color="black", bg_color="white", dot_size=3, width=800, height=600, *, cmap=None, opacity=1.0):
    """Create SVG vector graphics of Kolam pattern. dot_size is the same marker area as in draw_kolam_static.

    cmap: color the points along this matplotlib gradient instead of dot_color.
    """
    if not SVG_AVAILABLE or points is None or len(points) == 0:
        return None
    
    # Calculate bounds and center the pattern
    x_min, x_max = np.min(points[:, 0]), np.max(points[:, 0])
    y_min, y_max = np.min(points[:, 1]), np.max(points[:, 1])
    
    # Scale to fit SVG canvas with margin, centered
    margin = 50
    scale = min((width - 2 * margin) / max(x_max - x_min, 1), (height - 2 * margin) / max(y_max - y_min, 1))
    offset = np.array([width - (x_min + x_max) * scale, height - (y_min + y_max) * scale]) / 2
    xy = np.round(points * scale + offset, 1)

    # matplotlib's size is an area in pt^2; its 8 inch figure is 576 pt wide
    diameter = math.sqrt(dot_size) * min(width, height) / 576

    # One path of zero-length round-capped strokes: far smaller than a circle element per point
    dwg = svgwrite.Drawing(size=(width, height), debug=False)
    dwg.add(dwg.rect(insert=(0, 0), size=(width, height), fill=bg_color))
    if cmap:  # one path per color step
        bands = np.array_split(xy, min(64, len(xy)))
        colors = [matplotlib.colors.to_hex(c) for c in matplotlib.colormaps[cmap](np.linspace(0, 1, len(bands)))]
    else:
        bands, colors = [xy], [dot_color]
    for band, color in zip(bands, colors):
        dwg.add(dwg.path(d="".join(f"M{x:g} {y:g}h0" for x, y in np.unique(band, axis=0)), fill="none", stroke=color,
                         stroke_width=round(diameter, 2), stroke_linecap="round", stroke_opacity=opacity))
    return dwg.tostring()

CREDIT = "Kolam, the rice flour floor art of Tamil Nadu. Made with Echoes of Kolam."

def create_kolam_svg(kolam, dot_color="black", bg_color="white", dot_size=3, width=800, height=600, *, cmap=None, opacity=1.0):
    """SVG of a sikku.Kolam as real curves and circles, which print and edit cleanly. Options as in create_svg."""
    ends = np.vstack(kolam.curves)[:, 0]
    low, high = ends.min(axis=0), ends.max(axis=0)
    scale = (min(width, height) - 100) / (high - low).max()
    offset = (np.array([width, height]) - (low + high) * scale) / 2
    stroke = max(math.sqrt(dot_size) * min(width, height) / 576, 0.5)

    dwg = svgwrite.Drawing(size=(width, height), debug=False)
    dwg.set_desc("Kolam", CREDIT)
    dwg.add(dwg.rect(insert=(0, 0), size=(width, height), fill=bg_color))
    lines = dwg.add(dwg.g(fill="none", stroke_width=round(stroke, 2), stroke_linecap="round", stroke_linejoin="round",
                          stroke_opacity=opacity))
    total, drawn = sum(map(len, kolam.curves)), 0
    for curve in kolam.curves:
        xy = np.round(curve * scale + offset, 2)
        starts = [f"M{a[0]:g} {a[1]:g}" for a in xy[:, 0]]
        bends = ["C" + " ".join(f"{v:g}" for v in piece[1:].ravel()) for piece in xy]
        if cmap:  # one path per piece, so the color can run along the line
            for start, bend in zip(starts, bends):
                lines.add(dwg.path(d=start + bend, stroke=matplotlib.colors.to_hex(matplotlib.colormaps[cmap](drawn / total))))
                drawn += 1
        else:
            lines.add(dwg.path(d=starts[0] + "".join(bends) + "Z", stroke=dot_color))
    fill = matplotlib.colors.to_hex(matplotlib.colormaps[cmap](1.0)) if cmap else dot_color
    dots = dwg.add(dwg.g(fill=fill, fill_opacity=opacity))
    for dot in sorted(kolam.dots):
        x, y = np.array(dot) * scale + offset
        dots.add(dwg.circle(center=(round(x, 2), round(y, 2)), r=round(DOT_RADIUS * scale + stroke / 2, 2)))
    return dwg.tostring()

def kolam_paths(kolam):
    """What the player page needs to draw a kolam: SVG paths and dots. In both, y points down."""
    def place(xy):
        return f"{xy[0]:.3f} {xy[1]:.3f}"
    return {
        "size": kolam.size,
        "paths": [f"M{place(curve[0][0])}" + "".join("C" + " ".join(map(place, piece[1:])) for piece in curve) + "Z"
                  for curve in kolam.curves],
        "dots": sorted(map(list, kolam.dots), key=lambda dot: (dot[1], dot[0])),
    }

def qr_rows(text):
    """A QR code as rows of "1" (black) and "0"."""
    return ["".join("0" if cell else "1" for cell in row) for row in cv2.QRCodeEncoder.create().encode(text)]

def create_kolam_dxf(kolam, size_mm=300):
    """DXF of a sikku.Kolam for cutters and CAD: closed lines on layer LINE, circles on layer DOTS.

    size_mm is the longer side. Written as R12, which every program opens but which cannot name its unit.
    """
    ends = np.vstack(kolam.curves)[:, 0]
    low, high = ends.min(axis=0), ends.max(axis=0)
    scale = size_mm / (high - low).max()
    # Enough straight steps per curve piece to stay within a few hundredths of a millimeter
    t = np.linspace(0, 1, math.ceil(math.sqrt(scale / 0.04)), endpoint=False)
    weights = np.stack(((1 - t)**3, 3 * t * (1 - t)**2, 3 * t**2 * (1 - t), t**3), axis=1)

    def place(xy):  # y points up in DXF
        return (np.asarray(xy) - (low[0], high[1])) * (scale, -scale)
    tags = [999, CREDIT, 0, "SECTION", 2, "ENTITIES"]
    for curve in kolam.curves:
        tags += [0, "POLYLINE", 8, "LINE", 66, 1, 70, 1, 10, 0.0, 20, 0.0, 30, 0.0]
        for x, y in place((weights @ curve).reshape(-1, 2)):
            tags += [0, "VERTEX", 8, "LINE", 10, f"{x:.3f}", 20, f"{y:.3f}", 30, 0.0]
        tags += [0, "SEQEND", 8, "LINE"]
    for dot in sorted(kolam.dots):
        x, y = place(dot)
        tags += [0, "CIRCLE", 8, "DOTS", 10, f"{x:.3f}", 20, f"{y:.3f}", 30, 0.0, 40, f"{DOT_RADIUS * scale:.3f}"]
    return "\n".join(map(str, tags + [0, "ENDSEC", 0, "EOF"])) + "\n"

def create_kolam_json(kolam, **more):
    """The design itself, to rebuild or study a kolam. The format is explained in docs/format.md."""
    return json.dumps({"format": "echoes-of-kolam/1", **more, "size": kolam.size, "dots": sorted(map(list, kolam.dots)),
                       "nodes": [[x, y, wall] for (x, y), wall in sorted(kolam.nodes.items())],
                       "lines": len(kolam.loops), "crossings": kolam.crossings, "symmetry": kolam.symmetry_group})

def create_floor_guide(kolam, gap_cm=10):
    """A4 PDF for drawing a sikku.Kolam on the floor with its dots gap_cm apart: the kolam to copy, then only its dots.

    Lines and dots are printed as thick as they should be on the floor. In simulated photos read_kolam() did best there.
    """
    ends = np.vstack(kolam.curves)[:, 0]
    low, high = ends.min(axis=0), ends.max(axis=0)
    wide, high_cm = (high - low) / 2 * gap_cm  # dots are 2 units apart
    first, last = np.min(list(kolam.dots), axis=0), np.max(list(kolam.dots), axis=0)
    center, reach = (low + high) / 2, (high - low).max() * 0.55 + 0.4  # leaves room for the numbers
    point = 7.2 * 72 / (2 * reach)  # one unit on paper, in points
    line, dot = 0.08, 0.18  # share of the gap between dots
    steps = [
        "Sweep the floor. A plain, dark floor and white rice flour work best.",
        f"Mark the dots with chalk, {gap_cm} cm apart. The numbers show the cm from the first dot. Use a string to keep the rows straight.",
        f"Put a round flour dot about {dot * gap_cm:.1f} cm wide on every mark.",
        f"Draw the lines lightly in chalk first, less than {0.04 * gap_cm:.1f} cm off, and compare every crossing and bend with this sheet.",
        f"Follow the chalk with flour, in a line about {line * gap_cm:.1f} cm wide and never over {0.15 * gap_cm:.1f} cm.",
        "Take the photo from straight above, in even light, with the whole kolam and nothing else in it.",
    ]
    if kolam.rotation_order == 4:
        steps.insert(3, "All four quarters are the same. After one quarter, turn this sheet a quarter turn and draw the same again.")
    buf = BytesIO()
    with PdfPages(buf) as pdf:
        for title, notes in ((f"Floor guide: {wide / 100:.2f} m wide, {high_cm / 100:.2f} m high, {len(kolam.dots)} dots", steps),
                             ("Practice sheet: draw the line around the dots", [])):
            fig = Figure(figsize=(8.27, 11.69))
            ax = fig.add_axes((0.535 / 8.27, 3.6 / 11.69, 7.2 / 8.27, 7.2 / 11.69))
            ax.set(xlim=(center[0] - reach, center[0] + reach), ylim=(center[1] + reach, center[1] - reach))
            ax.axis("off")
            if notes:
                t = np.linspace(0, 1, 16, endpoint=False)
                weights = np.stack(((1 - t)**3, 3 * t * (1 - t)**2, 3 * t**2 * (1 - t), t**3), axis=1)
                for curve in kolam.curves:
                    ax.fill(*(weights @ curve).reshape(-1, 2).T, fill=False, edgecolor="black", linewidth=2 * line * point)
                for side in (0, 1):
                    for at in range(first[side], last[side] + 1, 2):
                        where = (at, low[1] - 0.6) if side == 0 else (low[0] - 0.3, at)
                        ax.text(*where, f"{(at - first[side]) // 2 * gap_cm}", ha="right" if side else "center", va="center", fontsize=8, color="0.4")
            ax.scatter(*np.transpose(list(kolam.dots)), s=(2 * dot * point) ** 2, color="black", linewidths=0)
            fig.text(0.5, 11.1 / 11.69, title, ha="center", fontsize=15, weight="bold")
            for i, step in enumerate(notes, 1):
                fig.text(0.07, (3.55 - 0.47 * i) / 11.69, "\n   ".join(textwrap.wrap(f"{i}. {step}", 100)), fontsize=10, va="center")
            pdf.savefig(fig)
    return buf.getvalue()

def smooth_path(points, smooth_factor=200):
    """Smooth ONE stroke into smooth_factor points; strokes too short to smooth are returned as they are."""
    if len(points) < 2: return points
    # splprep rejects repeated consecutive points, which freehand strokes often contain
    distinct = points[np.r_[True, np.any(np.diff(points, axis=0) != 0, axis=1)]]
    if len(distinct) < 4: return points
    tck, u = splprep([distinct[:, 0], distinct[:, 1]], s=5.0)
    x_new, y_new = splev(np.linspace(0, 1, smooth_factor), tck)
    return np.vstack((x_new, y_new)).T

def points_to_mask(points, size=420):
    """Rasterise points, fitted to a size x size uint8 mask (0/255), joining neighbours along a stroke.

    The joining distance follows the spacing of the points themselves, so strokes
    further apart than that stay separate.
    """
    mask = np.zeros((size, size), dtype=np.uint8)
    if points is None or len(points) == 0:
        return mask
    margin = 15
    low, high = np.min(points, axis=0), np.max(points, axis=0)
    scale = (size - 2 * margin) / max(np.max(high - low), 1e-9)
    pixels = np.unique(np.round((points - (low + high) / 2) * scale + size / 2).astype(int), axis=0)
    mask[pixels[:, 1], pixels[:, 0]] = 255
    if len(pixels) < 2:
        return cv2.dilate(mask, np.ones((3, 3), np.uint8))

    # Nearly all edges of the minimum spanning tree run along strokes: their length is the spacing
    k = min(9, len(pixels))
    dist, idx = cKDTree(pixels).query(pixels, k=k)
    rows = np.repeat(np.arange(len(pixels)), k - 1)
    graph = coo_matrix((dist[:, 1:].ravel(), (rows, idx[:, 1:].ravel())), shape=(len(pixels),) * 2)
    spacing = np.percentile(minimum_spanning_tree(graph.tocsr()).data, 95)
    # Isolated dots are far apart: never bridge more than 3% of the mask
    reach = math.ceil(min(1.5 * spacing, 0.03 * size)) | 1
    mask = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (reach, reach)))
    # Pinholes left between dilated points would count as closed loops
    holes = label(mask == 0, connectivity=1)
    mask[np.bincount(holes.ravel())[holes] <= reach ** 2 / 2] = 255
    return mask

CLEAR = 0.95  # symmetry below this is not reported: nearly symmetric kolams reach 0.9
LANDS = 0.0125  # a point lands on the pattern if it is this near, as a share of the radius
AS_GOOD = 0.07  # a higher order wins if it fits at most this much worse than the best

def calculate_symmetry_properties(points):
    """Symmetry of a pattern of points, estimated by turning and reflecting it around its middle.

    symmetry_confidence runs from 0 (no better than turning by any other angle) to 1 (the pattern lands on itself),
    for likely_symmetry_order. Orders 2 to 12 are tried. Dense ink lands on itself at any angle, so that share is
    subtracted; a circle therefore scores 0 as well. mirror_lines is the number of mirror lines found.
    """
    if points is None or len(points) == 0:
        return {}
    centered = points - np.mean(points, axis=0)
    wide, high = np.ptp(points, axis=0)
    properties = {"likely_symmetry_order": 1, "symmetry_confidence": 0.0, "mirror_lines": 0,
                  "aspect_ratio": float(wide / high) if high > 0 else (float("inf") if wide > 0 else 1.0)}
    radius = np.linalg.norm(centered, axis=1).max()
    if radius == 0:
        return properties
    tolerance = max(LANDS * radius, 1.5)  # 1.5 px covers pixel rounding
    tree = cKDTree(centered)
    sample = centered[np.linspace(0, len(points) - 1, min(len(points), 3000)).astype(int)]

    def lands(angle, mirror=1, sample=sample):
        c, s = np.cos(angle), np.sin(angle)
        return float(np.mean(tree.query((sample * [1, mirror]) @ np.array([[c, s], [-s, c]]))[0] <= tolerance))
    # Angles that are no 1/2 to 1/12 of a turn show how much lands on itself by chance
    chance = np.median([lands(np.radians(a)) for a in (13, 23, 41, 67, 77, 101, 131, 157, 163)])
    if chance > 0.85:  # nearly solid ink
        return properties
    beyond = lambda share: max(0.0, (share - chance) / (1 - chance))
    scores = {order: beyond(lands(2 * np.pi / order)) for order in range(2, 13)}
    # A 6-fold pattern is also 2- and 3-fold: take the highest order that fits about as well as the best
    best = max(scores.values())
    order = max(n for n, score in scores.items() if score >= best - AS_GOOD)
    if best > 0:
        properties.update(likely_symmetry_order=order, symmetry_confidence=float(scores[order]))
    few = sample[::3]
    if max(beyond(lands(np.radians(a), -1, few)) for a in range(0, 360, 2)) > CLEAR:
        properties["mirror_lines"] = order if scores[order] > CLEAR else 1
    return properties

def _count_nodes(skel, half_width):
    """Number of line ends, and the branch count of every junction, in a boolean skeleton."""
    kernel = np.ones((3, 3), np.uint8)
    neighbours = cv2.filter2D(skel.astype(np.uint8), -1, kernel, borderType=cv2.BORDER_CONSTANT).astype(int) - 1
    # A crossing of thick lines becomes several nearby junction pixels: merge those within a line width
    reach = 2 * half_width + 1
    disk = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * reach + 1, 2 * reach + 1))
    zone = cv2.dilate((skel & (neighbours >= 3)).astype(np.uint8), disk)
    zones = label(zone)
    # Branches of a junction are the skeleton pieces that leave its zone
    ring = label(skel & (zone == 0) & (cv2.dilate(zone, kernel) > 0))
    grown = cv2.dilate(zones.astype(np.float32), kernel).astype(int)
    exits = np.unique(np.column_stack((grown[ring > 0], ring[ring > 0])), axis=0)
    branches = np.bincount(exits[:, 0], minlength=zones.max() + 1)[1:]

    # Skeletons of dots are tiny specks, not lines with two ends
    parts = label(skel)
    is_line = np.bincount(parts.ravel())[parts] > reach
    endpoints = np.sum(skel & (neighbours == 1) & (zone == 0) & is_line)
    return int(endpoints), branches

def analyze_mask_enhanced(mask):
    """Counts in a picture of lines (0/255 mask): (results, skeleton)."""
    results = {}

    # Basic connectivity analysis
    components = int(label(mask > 0).max())
    results["Separate Pieces"] = components

    # Skeleton analysis for mathematical properties
    skeleton = skeletonize(mask > 0)
    skel = skeleton.astype(np.uint8) * 255
    if components:
        thickness = cv2.distanceTransform(np.pad((mask > 0).astype(np.uint8), 1), cv2.DIST_L2, 3)[1:-1, 1:-1]
        endpoints, branches = _count_nodes(skeleton, math.ceil(np.median(thickness[skeleton])))
        t_junctions, crossings = int(np.sum(branches == 3)), int(np.sum(branches >= 4))
        loops = int(label(np.pad(~skeleton, 1, constant_values=True), connectivity=1).max()) - 1

        results["Loose Ends"] = endpoints
        results["Side Branches"] = t_junctions
        results["Crossings"] = crossings
        results["Enclosed Areas"] = loops

    return results, skel

def analyze_kolam(kolam):
    """As analyze_mask_enhanced and calculate_symmetry_properties, but counted from the structure instead of pixels.

    Returns (mask, results, skeleton, symmetry properties).
    """
    mask = points_to_mask(kolam.line_points)
    results, skel = analyze_mask_enhanced(mask)
    results.update({"Dots": len(kolam.dots), "Closed Lines": len(kolam.loops), "Separate Pieces": kolam.pieces, "Loose Ends": 0,
                    "Side Branches": 0, "Crossings": kolam.crossings, "Enclosed Areas": kolam.pieces + kolam.crossings})
    symmetry = {**calculate_symmetry_properties(kolam.line_points), "likely_symmetry_order": kolam.rotation_order,
                "symmetry_confidence": 1.0 if kolam.rotation_order > 1 else 0.0, "mirror_lines": kolam.mirror_lines}
    return mask, results, skel, symmetry

def _find_dots(mask):
    """Centers of the small solid pieces of ink that are alike in size: the dots, plus perhaps some specks."""
    _, _, stats, centers = cv2.connectedComponentsWithStats(mask)
    w, h, area = stats[1:, 2], stats[1:, 3], stats[1:, 4]
    longest = np.maximum(w, h)
    solid = (longest < 1.8 * np.minimum(w, h)) & (longest < max(mask.shape) / 10) & (area > 0.55 * w * h) & (area > 3)
    if not solid.any():
        return np.empty((0, 2), np.float32)
    typical = np.median(np.sort(area[solid])[-(solid.sum() + 1) // 2:])  # specks are smaller than dots
    return centers[1:][solid & (area > 0.3 * typical) & (area < 3 * typical)].astype(np.float32)

def _fit_grid(dots):
    """Number the dots by column and row, also in a tilted picture: {(column, row): index into dots}."""
    tree = cKDTree(dots)
    pitch = np.median(tree.query(dots, k=2)[0][:, 1])
    best = {}
    for seed in np.argsort(np.linalg.norm(dots - np.median(dots, axis=0), axis=1))[:5]:
        near = dots[tree.query_ball_point(dots[seed], 1.3 * pitch)] - dots[seed]
        near = near[np.any(near != 0, axis=1)]
        flat = np.abs(near[:, 0]) >= np.abs(near[:, 1])
        if not flat.any() or flat.all():
            continue
        # Steps to the next column and row. Each dot passes on what it measured, which follows the perspective.
        right, down = near[flat][0], near[~flat][0]
        right, down = right * np.sign(right[0]), down * np.sign(down[1])
        if abs(right @ down) > 0.5 * np.linalg.norm(right) * np.linalg.norm(down):
            continue
        found, queue = {(0, 0): seed}, [((0, 0), right, down)]
        for (col, row), right, down in queue:
            here = dots[found[col, row]]
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                cell, step = (col + dx, row + dy), dx * right + dy * down
                gap, index = tree.query(here + step)
                if cell in found or gap > 0.3 * np.linalg.norm(step):
                    continue
                found[cell] = index
                seen = (dots[index] - here) * (dx + dy)
                queue.append((cell, (right + seen) / 2, down) if dx else (cell, right, (down + seen) / 2))
        if len(found) > len(best) and len(set(found.values())) == len(found):
            best = found
    return best

# The limits of the reading, all chosen by trying: docs/method.md, part 5, shows what happens when they move
MAX_DOTS_ACROSS = 25
IN_ROWS = 0.6  # share of the dots that must stand in straight rows
CLEAR_FIT = 0.35  # a node that fits its sign worse than this is marked as unsure
CLEAR_LEAD = 0.3  # and so is one whose second-best sign comes closer than this
SAME_AFTER_TURN = 0.9  # share of the clear nodes that must agree before symmetry helps at the unclear ones
OUTSIDE_INK, OUTSIDE_SHARE = 0.4, 0.7  # how often there must be ink where the line turns around the edge
MOST_UNSURE = 0.25  # with more unsure nodes than this, no kolam is returned
UNIT = 24  # pixels per grid unit in the straightened picture, which has a margin of one unit


def read_kolam(data):
    """Rebuild the sikku kolam in an image (bytes): (Kolam, nodes it is not sure of), or the reason why it cannot.

    Needs a straight grid of dots with closed lines around them. Takes any two colors, some tilt and some shadow.
    """
    img = _decode_bgr(data)
    if img is None:
        return "The picture could not be opened."
    found = _read_kolam(img)
    second = _read_kolam(img, faint=True) if isinstance(found, str) else found
    return found if isinstance(second, str) else second


def _paper(img):
    """The floor without the drawing. Ink is whatever differs from it, so any two colors and uneven light will do."""
    return cv2.medianBlur(img, min(255, max(img.shape[:2]) // 6 | 1))


def _find_ink(img, faint):
    if faint:  # grain is as often darker as lighter than the floor: blurred before its sign is dropped, it vanishes
        ink = np.abs(cv2.GaussianBlur((img.astype(np.float32) - _paper(img)).mean(axis=2), (0, 0), 2.5))
        return (ink * 255 / max(ink.max(), 1)).astype(np.uint8)
    return cv2.GaussianBlur(cv2.absdiff(img, _paper(img)).max(axis=2), (0, 0), 1)


def _straighten(dots, grid):
    """The 3 x 3 matrix that takes dots in the picture to their places in the view from straight above, or None."""
    return cv2.findHomography(dots, (grid + 1).astype(np.float32) * UNIT, cv2.RANSAC, UNIT / 2)[0]


T = np.linspace(-0.15, 0.15, 7)

def _ink_at(flat, node, dx, dy):
    x = np.clip(np.round((node[0] + 1 + dx) * UNIT), 0, flat.shape[1] - 1).astype(int)
    y = np.clip(np.round((node[1] + 1 + dy) * UNIT), 0, flat.shape[0] - 1).astype(int)
    return flat[y, x]

def _strand(flat, node, side, upright, gaps=np.linspace(0.14, 0.5, 10)):
    away, along = np.meshgrid(side * gaps, T, indexing="ij")
    return _ink_at(flat, node, *((away, along) if upright else (along, away))).mean(axis=1).max()

def _judge_node(flat, node):
    """(the sign that fits the ink at a node best, is it clear): a cross, or a strand on both sides of a wall."""
    far = np.array([-0.35, -0.3, 0.3, 0.35])
    # Ink where the strands run, less ink where that sign leaves the paper empty
    middle = _ink_at(flat, node, 0 * T, 0 * T).mean()
    beside = max(_ink_at(flat, node, far, 0 * far).mean(), _ink_at(flat, node, 0 * far, far).mean())
    fit = {CROSS: np.r_[_ink_at(flat, node, 1.4 * T, 1.4 * T), _ink_at(flat, node, 1.4 * T, -1.4 * T)].mean() - beside,
           UPRIGHT: min(_strand(flat, node, 1, True), _strand(flat, node, -1, True)) - middle,
           FLAT: min(_strand(flat, node, 1, False), _strand(flat, node, -1, False)) - middle}
    second, first = sorted(fit, key=fit.get)[1:]
    return first, fit[first] >= CLEAR_FIT and fit[first] - fit[second] >= CLEAR_LEAD


def _ask_symmetry(nodes, unsure, size):
    """Where it is unclear, the same place after each turn may be clear. Only if the clear places show that symmetry.

    These nodes stay marked as unsure, for the maker may have broken the symmetry on purpose.
    """
    for quarter in (True, False):
        turned = {((2 * size - y, x) if quarter else (2 * size - x, 2 * size - y)):
                  {UPRIGHT: FLAT, FLAT: UPRIGHT}.get(wall, wall) if quarter else wall
                  for (x, y), wall in nodes.items() if (x, y) not in unsure}
        both = [turned[node] == wall for node, wall in nodes.items() if node in turned and node not in unsure]
        if len(both) >= 4 and np.mean(both) >= SAME_AFTER_TURN:
            nodes.update({node: turned[node] for node in unsure if node in turned})
            break


def _read_kolam(img, faint=False):
    scale = 1400 / max(img.shape[:2])
    if scale < 1:
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    elif scale > 2:  # thin lines in small pictures
        img = cv2.resize(img, None, fx=min(scale / 2, 4), fy=min(scale / 2, 4), interpolation=cv2.INTER_CUBIC)
    ink = _find_ink(img, faint)
    level, mask = cv2.threshold(ink, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    dots = _find_dots(mask)
    if not 5 <= len(dots) <= 3000:
        return f"I need at least 5 separate round dots, and found {len(dots)}."
    found = _fit_grid(dots)
    if len(found) < max(5, IN_ROWS * len(dots)):
        return f"I found {len(dots)} dots, but only {len(found)} of them stand in straight rows and columns."

    # Columns and rows become the odd coordinates of a Kolam, with the shorter side in the middle
    cells = np.array(list(found))
    cells -= cells.min(axis=0)
    size = int(cells.max()) + 1
    if size > MAX_DOTS_ACROSS or cells.max(axis=0).min() == 0:
        return f"The dots must fill 2 to {MAX_DOTS_ACROSS} rows and columns."
    grid = 2 * (cells + (size - 1 - cells.max(axis=0)) // 2) + 1
    to_grid = _straighten(dots[list(found.values())], grid)
    if to_grid is None:
        return "The dots do not fit a flat grid. Take the picture from straight above."
    flat = cv2.warpPerspective(ink, to_grid, ((2 * size + 2) * UNIT,) * 2).astype(np.float32)
    flat = np.minimum(flat / max(2 * level, 1), 1)
    dots = frozenset((int(x), int(y)) for x, y in grid)

    nodes, unsure = {}, []
    for x, y in dots:
        for node, other in (((x + 1, y), (x + 2, y)), ((x, y + 1), (x, y + 2))):
            if other in dots:
                nodes[node], clear = _judge_node(flat, node)
                if not clear:
                    unsure.append(node)
    _ask_symmetry(nodes, unsure, size)
    # The line must also turn around the outside of the grid; flowers drawn over dots do not
    outside = [_strand(flat, (x + dx, y + dy), 1, dx != 0, np.linspace(-0.5, 0.5, 21))
               for x, y in dots for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)) if (x + 2 * dx, y + 2 * dy) not in dots]
    if np.mean(np.array(outside) > OUTSIDE_INK) < OUTSIDE_SHARE:
        return f"I found a grid of {len(dots)} dots, but no line that turns around the outside of it."
    if len(unsure) > MOST_UNSURE * len(nodes):
        return f"I found a grid of {len(dots)} dots, but the line is unclear at {len(unsure)} of {len(nodes)} places between them."
    return Kolam(size, dots, nodes), unsure

def name_in_image(data):
    """The name held by the kolam in a picture, also when the picture is a mirror image, or None."""
    def look(picture):
        found = read_kolam(picture)
        return not isinstance(found, str) and (read_name(found[0]) or read_name(found[0].mirrored)) or None
    name = look(data)
    if not name and is_safe_image(data):
        # Perhaps a card: look at the part with the kolam, without the text and the QR code
        image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if image is not None and abs(image.shape[0] / image.shape[1] - 1920 / 1080) < 0.01:  # a tall card has space above and below
            image = image[len(image) * 285 // 1920:len(image) * 1635 // 1920]
        if image is not None and abs(image.shape[0] / image.shape[1] - 1.25) < 0.01:
            height = image.shape[0]
            name = look(cv2.imencode(".png", image[height * 150 // 1350:height * 1010 // 1350])[1].tobytes())
    return name

SOUND_RATE = 22050
MAX_SOUND = 40  # seconds

def kolam_sound(kolam):
    """The kolam as music, following its line: samples for SOUND_RATE.

    Crossings are drum beats, turns at the edge are soft taps, and the farther from the middle, the higher the
    note, in raga Mohanam. Four-fold symmetry is heard as the same phrase four times.
    """
    steps = [step for loop in kolam.loops for step in loop]
    beat = float(np.clip(MAX_SOUND / len(steps), 0.1, 0.2))
    steps = steps[:int(MAX_SOUND / beat)]
    t = np.arange(SOUND_RATE) / SOUND_RATE  # every note rings for a second
    raga = [0, 2, 4, 7, 9, 12, 14, 16, 19]
    notes = [sum(np.sin(2 * np.pi * 220 * 2 ** (tone / 12) * h * t) * np.exp(-t * (3 + 1.5 * h)) / h for h in range(1, 6))
             for tone in raga]
    drum = 2.5 * np.sin(2 * np.pi * (70 * t + 3 * (1 - np.exp(-30 * t)))) * np.exp(-11 * t)
    tap = 0.6 * np.random.default_rng(0).normal(size=len(t)) * np.exp(-90 * t)

    sound = np.zeros(int(len(steps) * beat * SOUND_RATE) + len(t) + 1)
    farthest = math.hypot(kolam.size, kolam.size - 1)
    for i, (x, y, _, _) in enumerate(steps):
        wall = kolam.nodes.get((x, y))
        distance = math.hypot(x - kolam.size, y - kolam.size) / farthest
        start = int(i * beat * SOUND_RATE)
        sound[start:start + len(t)] += notes[min(int(distance * len(raga)), len(raga) - 1)] + (
            drum if wall == CROSS else tap if wall is None else 0)
    return (sound / np.abs(sound).max() * 0.9).astype(np.float32)

def explain(results, symmetry, counted):
    """The analysis in plain sentences. counted: from a kolam's structure, and not estimated from a picture."""
    many = lambda n, one, more=None: f"{n} {one if n == 1 else more or one + 's'}"
    if not results.get("Separate Pieces"):
        return ["There is no line to look at."]
    said = []
    if counted:
        lines, dots = results["Closed Lines"], results["Dots"]
        said.append(f"**{many(lines, 'line')} around {many(dots, 'dot')}.** " + (
            "You could draw all of it without lifting your hand." if lines == 1 else "Each line closes on itself."))
    else:
        said.append(f"**{many(results['Separate Pieces'], 'separate piece')}.** Parts that touch each other count as one piece.")
        if ends := results.get("Loose Ends"):
            said.append(f"**{many(ends, 'loose end')}.** In a sikku kolam every line closes, so there would be none.")
    if crossings := results.get("Crossings"):
        said.append(f"**{many(crossings, 'crossing')}**, where the line passes over itself" + (" or another line." if not counted or results["Closed Lines"] > 1 else "."))
    order, mirrors = symmetry.get("likely_symmetry_order", 1), symmetry.get("mirror_lines", 0)
    if symmetry.get("symmetry_confidence", 0) > CLEAR:
        said.append(f"**Turn symmetry.** It looks the same {order} times in one full turn.")
    if mirrors:
        said.append(f"**Mirror symmetry.** {'One half is' if mirrors == 1 else 'Along ' + str(mirrors) + ' lines, one half is'} the mirror image of the other.")
    if not mirrors and symmetry.get("symmetry_confidence", 0) <= CLEAR:
        said.append("**No clear symmetry.** Turned or mirrored, it does not land on itself.")
    return said
