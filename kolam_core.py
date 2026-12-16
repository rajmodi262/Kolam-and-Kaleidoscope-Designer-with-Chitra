"""Kolam image processing, geometry, rendering and analysis. No Streamlit in here."""
import math
from io import BytesIO

import cv2
import matplotlib
import matplotlib.colors
import numpy as np
from matplotlib.figure import Figure
from PIL import Image
from scipy.interpolate import splprep, splev
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import minimum_spanning_tree
from scipy.spatial import cKDTree
from skimage.measure import label
from skimage.morphology import skeletonize

from sikku import CROSS, DOT_RADIUS, FLAT, UPRIGHT, Kolam

MAX_IMAGE_SIDE = 1000  # larger images are shrunk to this before processing
MAX_GENERATED_POINTS = 250_000  # about one second to draw

# Vector graphics support
try:
    import svgwrite
    SVG_AVAILABLE = True
except ImportError:
    SVG_AVAILABLE = False

def generate_new_kolam(base_points, symmetry_order=6, complexity=3, style='loopy', variation=0.1):
    """
    Generates a new Kolam design based on an existing set of points.
    Dense bases are thinned so the result stays below MAX_GENERATED_POINTS.
    """
    if base_points is None or len(base_points) < 2:
        return None

    points_per_base = 1 + {'loopy': 8 + complexity, 'spiky': complexity + 1, 'floral': 10 + complexity}.get(style, 0)
    max_base = MAX_GENERATED_POINTS // (symmetry_order * points_per_base)
    center = np.mean(base_points, axis=0)
    if len(base_points) > max_base:
        base_points = base_points[np.linspace(0, len(base_points) - 1, max_base).astype(int)]
    # Normalize points by shifting them to be centered around the origin
    normalized_points = base_points - center

    all_generated_points = []

    # Get the distances of points from the center to use for scaling effects
    distances = np.linalg.norm(normalized_points, axis=1)
    max_dist = np.max(distances) or 1.0  # all points may coincide

    for i in range(symmetry_order):
        angle = i * (2 * np.pi / symmetry_order)
        rot_matrix = np.array([[np.cos(angle), -np.sin(angle)],
                               [np.sin(angle), np.cos(angle)]])
        
        # Rotate the entire base pattern for each symmetry sector
        rotated_base = normalized_points.dot(rot_matrix.T)
        
        sector_points = []
        for p, dist in zip(rotated_base, distances):
            # Add the base rotated point
            sector_points.append(p)

            # Apply style-based modifications
            if style == 'loopy':
                # Create a small loop/circle around each point
                radius = complexity * 2 * (dist / max_dist) # Scale loop size by distance from center
                num_loop_points = 8 + complexity
                loop_angles = np.linspace(0, 2 * np.pi, num_loop_points, endpoint=False)
                loop_x = p[0] + radius * np.cos(loop_angles)
                loop_y = p[1] + radius * np.sin(loop_angles)
                sector_points.extend(np.column_stack([loop_x, loop_y]))

            elif style == 'spiky':
                # Create a line of points from the point towards the center
                num_spike_points = complexity + 1
                spike = np.linspace(p, p * 0.5, num_spike_points)
                sector_points.extend(spike)

            elif style == 'floral':
                 # Create petal shapes originating from each point
                petal_length = complexity * 4 * (dist / max_dist)
                num_petal_points = 10 + complexity
                petal_shape = np.sin(np.linspace(0, np.pi, num_petal_points))**2
                
                # Angle of the point relative to origin
                point_angle = np.arctan2(p[1], p[0])
                
                # Create petal points along the direction from origin
                petal_radii = np.linspace(0, petal_length, num_petal_points)
                
                petal_x = p[0] + (petal_radii * np.cos(point_angle)) + (petal_shape * 5 * np.cos(point_angle + np.pi/2))
                petal_y = p[1] + (petal_radii * np.sin(point_angle)) + (petal_shape * 5 * np.sin(point_angle + np.pi/2))
                sector_points.extend(np.column_stack([petal_x, petal_y]))

        all_generated_points.append(np.array(sector_points))

    final_points = np.vstack(all_generated_points)
    
    # Add random variation for an organic feel
    if variation > 0:
        noise = (np.random.rand(*final_points.shape) - 0.5) * (max_dist * variation)
        final_points += noise

    # Translate points back to their original position
    return final_points + center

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

def create_kolam_svg(kolam, dot_color="black", bg_color="white", dot_size=3, width=800, height=600, *, cmap=None, opacity=1.0):
    """SVG of a sikku.Kolam as real curves and circles, which print and edit cleanly. Options as in create_svg."""
    ends = np.vstack(kolam.curves)[:, 0]
    low, high = ends.min(axis=0), ends.max(axis=0)
    scale = (min(width, height) - 100) / (high - low).max()
    offset = (np.array([width, height]) - (low + high) * scale) / 2
    stroke = max(math.sqrt(dot_size) * min(width, height) / 576, 0.5)

    dwg = svgwrite.Drawing(size=(width, height), debug=False)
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
    tags = [0, "SECTION", 2, "ENTITIES"]
    for curve in kolam.curves:
        tags += [0, "POLYLINE", 8, "LINE", 66, 1, 70, 1, 10, 0.0, 20, 0.0, 30, 0.0]
        for x, y in place((weights @ curve).reshape(-1, 2)):
            tags += [0, "VERTEX", 8, "LINE", 10, f"{x:.3f}", 20, f"{y:.3f}", 30, 0.0]
        tags += [0, "SEQEND", 8, "LINE"]
    for dot in sorted(kolam.dots):
        x, y = place(dot)
        tags += [0, "CIRCLE", 8, "DOTS", 10, f"{x:.3f}", 20, f"{y:.3f}", 30, 0.0, 40, f"{DOT_RADIUS * scale:.3f}"]
    return "\n".join(map(str, tags + [0, "ENDSEC", 0, "EOF"])) + "\n"

def smooth_path(points, smooth_factor=200):
    """Smooth ONE stroke into smooth_factor points; strokes too short to smooth are returned as they are."""
    if len(points) < 2: return points
    # splprep rejects repeated consecutive points, which freehand strokes often contain
    distinct = points[np.r_[True, np.any(np.diff(points, axis=0) != 0, axis=1)]]
    if len(distinct) < 4: return points
    tck, u = splprep([distinct[:, 0], distinct[:, 1]], s=5.0)
    x_new, y_new = splev(np.linspace(0, 1, smooth_factor), tck)
    return np.vstack((x_new, y_new)).T

def paths_to_mask(paths, canvas_width, canvas_height, stroke_width=3):
    mask = np.zeros((canvas_height, canvas_width), dtype=np.uint8)
    for p in paths:
        pts = np.array(p, dtype=np.int32)
        if pts.shape[0] > 1:
             cv2.polylines(mask, [pts.reshape((-1,1,2))], False, 255, thickness=stroke_width, lineType=cv2.LINE_AA)
    return mask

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

def apply_glow_effect(mask, glow_color_hex="#00FFFF", blur_strengths=(9, 21, 41), intensity=0.9):
    """Neon glow around a 0-255 mask, as an RGB uint8 image (swap channels before cv2.imwrite/imencode)."""
    if mask is None or mask.size == 0: return np.zeros((100,100,3), dtype=np.uint8)
    hex_col = glow_color_hex.lstrip('#')
    color_rgb = np.array([int(hex_col[i:i+2], 16) for i in (0, 2, 4)], dtype=np.float32) / 255.0
    colored = (mask.astype(np.float32) / 255.0)[..., None] * color_rgb
    glow = np.zeros_like(colored)
    for k in blur_strengths:
        ksize = k if k % 2 == 1 else k + 1
        glow = cv2.add(glow, cv2.GaussianBlur(colored, (ksize, ksize), sigmaX=0))
    if np.max(glow) > 0: glow = glow / np.max(glow)
    final = np.clip(glow * intensity + colored, 0, 1.0)
    return (final * 255).astype(np.uint8)

def calculate_symmetry_properties(points):
    """Calculate symmetry and geometric properties of Kolam

    symmetry_confidence is the share of the pattern that lands on itself when turned
    by 360/likely_symmetry_order degrees. Orders 2 to 12 are tried, so a circle gives 12.
    """
    if points is None or len(points) == 0:
        return {}
    
    center = np.mean(points, axis=0)
    properties = {}
    
    # Calculate radial distances
    centered = points - center
    distances = np.linalg.norm(centered, axis=1)
    properties['avg_radius'] = float(np.mean(distances))
    properties['radius_std'] = float(np.std(distances))

    # Compare the pattern with its rotated self; a sample of the points is enough
    radius = distances.max()
    scores = {1: 0.0}
    if radius > 0:
        tolerance = max(0.015 * radius, 1.5)  # 1.5 px covers pixel rounding
        tree = cKDTree(centered)
        sample = centered[np.linspace(0, len(points) - 1, min(len(points), 3000)).astype(int)]
        for order in range(2, 13):
            a = 2 * np.pi / order
            rotated = sample @ np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]])
            scores[order] = float(np.mean(tree.query(rotated)[0] <= tolerance))

    # A 6-fold pattern is also 2- and 3-fold: take the highest order that fits about as well as the best
    best = max(scores.values())
    order = max(n for n, score in scores.items() if score >= best - 0.05)
    properties['likely_symmetry_order'] = order
    properties['symmetry_confidence'] = scores[order]

    # Calculate bounding box properties
    x_range = np.max(points[:, 0]) - np.min(points[:, 0])
    y_range = np.max(points[:, 1]) - np.min(points[:, 1])
    properties['aspect_ratio'] = float(x_range / y_range) if y_range > 0 else (float('inf') if x_range > 0 else 1.0)
    properties['bounding_area'] = float(x_range * y_range)
    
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
    """Enhanced Kolam analysis with educational information"""
    results = {}

    # Basic connectivity analysis
    components = int(label(mask > 0).max())
    results["Connected Components"] = components

    # Skeleton analysis for mathematical properties
    skeleton = skeletonize(mask > 0)
    skel = skeleton.astype(np.uint8) * 255
    results["Skeleton Length (pixels)"] = int(skeleton.sum())

    if components:
        thickness = cv2.distanceTransform(np.pad((mask > 0).astype(np.uint8), 1), cv2.DIST_L2, 3)[1:-1, 1:-1]
        endpoints, branches = _count_nodes(skeleton, math.ceil(np.median(thickness[skeleton])))
        t_junctions, crossings = int(np.sum(branches == 3)), int(np.sum(branches >= 4))
        # Every independent cycle (E - V + C) of a plane drawing encloses exactly one hole
        cycles = int(label(np.pad(~skeleton, 1, constant_values=True), connectivity=1).max()) - 1

        results["Endpoints"] = endpoints
        results["T-junctions"] = t_junctions
        results["Crossings"] = crossings
        results["Euler Characteristic"] = components - cycles  # = V - E
        nodes = endpoints + t_junctions + crossings
        if nodes:
            results["Average Degree"] = round((endpoints + int(branches[branches >= 3].sum())) / nodes, 2)
        results["Number of Cycles"] = cycles

    # Geometric analysis
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if contours:
        largest_contour = max(contours, key=cv2.contourArea)
        area = cv2.contourArea(largest_contour)
        perimeter = cv2.arcLength(largest_contour, True)
        
        results["Pattern Area"] = int(area)
        results["Pattern Perimeter"] = int(perimeter)
        
        if perimeter > 0:
            # Compactness measure (closer to 1 = more circular)
            compactness = 4 * math.pi * area / (perimeter ** 2)
            results["Compactness"] = round(compactness, 3)
    
    return results, skel

def analyze_kolam(kolam):
    """As analyze_mask_enhanced and calculate_symmetry_properties, but counted from the structure instead of pixels.

    Returns (mask, results, skeleton, symmetry properties).
    """
    mask = points_to_mask(kolam.line_points)
    results, skel = analyze_mask_enhanced(mask)
    crossings, pieces = kolam.crossings, kolam.pieces
    results.update({"Dots": len(kolam.dots), "Closed Lines": len(kolam.loops), "Connected Components": pieces,
                    "Endpoints": 0, "T-junctions": 0, "Crossings": crossings,
                    # Each crossing has four line ends, so there are twice as many edges as crossings
                    "Euler Characteristic": -crossings, "Number of Cycles": pieces + crossings})
    results.pop("Average Degree", None)
    if crossings:
        results["Average Degree"] = 4.0
    order = kolam.rotation_order
    symmetry = calculate_symmetry_properties(kolam.line_points)
    symmetry.update(likely_symmetry_order=order, symmetry_confidence=1.0 if order > 1 else 0.0,
                    mirror_lines=kolam.mirror_lines)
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

MAX_DOTS_ACROSS = 25

def read_kolam(data):
    """Rebuild the sikku kolam in an image (bytes): (Kolam, nodes it is not sure of), or None if there is none.

    Needs a straight grid of dots with closed lines around them. Takes any two colors, some tilt and some shadow.
    """
    img = _decode_bgr(data)
    if img is None:
        return None
    scale = 1400 / max(img.shape[:2])
    if scale < 1:
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    elif scale > 2:  # thin lines in small pictures
        img = cv2.resize(img, None, fx=min(scale / 2, 4), fy=min(scale / 2, 4), interpolation=cv2.INTER_CUBIC)
    # Ink is whatever differs from the paper around it, so any two colors and uneven light will do
    paper = cv2.medianBlur(img, min(255, max(img.shape[:2]) // 6 | 1))
    ink = cv2.GaussianBlur(cv2.absdiff(img, paper).max(axis=2), (0, 0), 1)
    level, mask = cv2.threshold(ink, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    dots = _find_dots(mask)
    if not 5 <= len(dots) <= 3000:
        return None
    found = _fit_grid(dots)
    if len(found) < max(5, 0.6 * len(dots)):
        return None

    # Columns and rows become the odd coordinates of a Kolam, with the shorter side in the middle
    cells = np.array(list(found))
    cells -= cells.min(axis=0)
    size = int(cells.max()) + 1
    if size > MAX_DOTS_ACROSS or cells.max(axis=0).min() == 0:
        return None
    grid = 2 * (cells + (size - 1 - cells.max(axis=0)) // 2) + 1
    unit = 24  # pixels per grid unit in the straightened picture, which has a margin of one unit
    to_grid, _ = cv2.findHomography(dots[list(found.values())], (grid + 1).astype(np.float32) * unit, cv2.RANSAC, unit / 2)
    if to_grid is None:
        return None
    flat = cv2.warpPerspective(ink, to_grid, ((2 * size + 2) * unit,) * 2).astype(np.float32)
    flat = np.minimum(flat / max(2 * level, 1), 1)
    dots = frozenset((int(x), int(y)) for x, y in grid)

    # Look at each node for a cross, or for a strand on both sides of an upright or a lying wall
    t = np.linspace(-0.15, 0.15, 7)
    gaps = np.linspace(0.14, 0.5, 10)
    far = np.array([-0.35, -0.3, 0.3, 0.35])
    def ink_at(node, dx, dy):
        x = np.clip(np.round((node[0] + 1 + dx) * unit), 0, flat.shape[1] - 1).astype(int)
        y = np.clip(np.round((node[1] + 1 + dy) * unit), 0, flat.shape[0] - 1).astype(int)
        return flat[y, x]
    def strand(node, side, upright, gaps=gaps):
        away, along = np.meshgrid(side * gaps, t, indexing="ij")
        return ink_at(node, *((away, along) if upright else (along, away))).mean(axis=1).max()
    nodes, unsure = {}, []
    for x, y in dots:
        for node, other in (((x + 1, y), (x + 2, y)), ((x, y + 1), (x, y + 2))):
            if other not in dots:
                continue
            # Ink where the strands run, less ink where that setting leaves the paper empty
            middle = ink_at(node, 0 * t, 0 * t).mean()
            beside = max(ink_at(node, far, 0 * far).mean(), ink_at(node, 0 * far, far).mean())
            fit = {CROSS: np.r_[ink_at(node, 1.4 * t, 1.4 * t), ink_at(node, 1.4 * t, -1.4 * t)].mean() - beside,
                   UPRIGHT: min(strand(node, 1, True), strand(node, -1, True)) - middle,
                   FLAT: min(strand(node, 1, False), strand(node, -1, False)) - middle}
            second, first = sorted(fit, key=fit.get)[1:]
            nodes[node] = first
            if fit[first] < 0.35 or fit[first] - fit[second] < 0.3:
                unsure.append(node)
    # The line must also turn around the outside of the grid; flowers drawn over dots do not
    outside = [strand((x + dx, y + dy), 1, dx != 0, np.linspace(-0.5, 0.5, 21))
               for x, y in dots for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)) if (x + 2 * dx, y + 2 * dy) not in dots]
    if len(unsure) > 0.25 * len(nodes) or np.mean(np.array(outside) > 0.4) < 0.7:
        return None
    return Kolam(size, dots, nodes), unsure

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

def generate_educational_analysis(points, mask_results, symmetry_props):
    """Generate educational analysis of the Kolam pattern"""
    
    analysis = {
        "overview": "",
        "mathematical_concepts": [],
        "cultural_significance": "",
        "geometric_properties": [],
        "complexity_metrics": []
    }
    
    # Overview
    components = mask_results.get("Connected Components", 0)
    if components == 0:
        analysis["overview"] = "No pattern was found to analyze."
    elif components == 1:
        analysis["overview"] = "This Kolam consists of a single connected pattern, often read as a symbol of unity and continuity."
    elif components > 1:
        analysis["overview"] = f"This Kolam has {components} separate components, which may represent different elements or phases in life's journey."
    
    # Mathematical concepts
    analysis["mathematical_concepts"].append("**Topology**: The study of spatial properties preserved under continuous deformations.")
    
    endpoints = mask_results.get("Endpoints", 0)
    crossings = mask_results.get("Crossings", 0)
    
    if endpoints > 0:
        analysis["mathematical_concepts"].append(f"**Graph Theory**: This pattern has {endpoints} endpoints, indicating open paths in the design.")
    
    if crossings > 0:
        analysis["mathematical_concepts"].append(f"**Network Analysis**: The pattern contains {crossings} crossing points, showing intersection complexity.")
    
    euler_char = mask_results.get("Euler Characteristic")
    if euler_char is not None:
        analysis["mathematical_concepts"].append(f"**Euler Characteristic**: V - E = {euler_char}. For a line drawing this equals the number of separate pieces minus the number of independent closed loops.")
    
    # Symmetry analysis
    if symmetry_props and 'likely_symmetry_order' in symmetry_props:
        order = symmetry_props['likely_symmetry_order']
        confidence = symmetry_props['symmetry_confidence']
        if confidence > 0.7:
            analysis["mathematical_concepts"].append(f"**Rotational Symmetry**: Pattern shows {order}-fold rotational symmetry (confidence: {confidence:.2f}).")
    
    # Geometric properties
    compactness = mask_results.get("Compactness")
    if compactness is not None:
        if compactness > 0.8:
            analysis["geometric_properties"].append("**Shape**: High compactness indicates a nearly circular overall form.")
        elif compactness > 0.5:
            analysis["geometric_properties"].append("**Shape**: Moderate compactness indicates a balanced, organic form.")
        else:
            analysis["geometric_properties"].append("**Shape**: Low compactness indicates an elongated or complex boundary.")
    
    aspect_ratio = symmetry_props.get("aspect_ratio", 1) if symmetry_props else 1
    if aspect_ratio > 1.5:
        analysis["geometric_properties"].append("**Proportion**: The pattern is horizontally elongated.")
    elif aspect_ratio < 0.67:
        analysis["geometric_properties"].append("**Proportion**: The pattern is vertically elongated.")
    else:
        analysis["geometric_properties"].append("**Proportion**: The pattern has balanced proportions.")
    
    # Cultural significance
    analysis["cultural_significance"] = """
    **Cultural Context**: Kolam is a traditional South Indian art form, primarily practiced in Tamil Nadu. 
    These geometric patterns are drawn daily at dawn using rice flour, serving both aesthetic and spiritual purposes.
    
    **Symbolism**: Kolam patterns often represent:
    - The infinite nature of existence (continuous loops)
    - Protection and welcome (drawn at thresholds)
    - Mathematical precision and cosmic order
    - Prosperity and abundance (rice flour feeds ants and birds)
    """
    
    # Complexity metrics
    skeleton_length = mask_results.get("Skeleton Length (pixels)", 0)
    if skeleton_length > 5000:
        analysis["complexity_metrics"].append("**High Complexity**: Extensive pattern with rich detail.")
    elif skeleton_length > 2000:
        analysis["complexity_metrics"].append("**Moderate Complexity**: Well-developed pattern with good detail.")
    else:
        analysis["complexity_metrics"].append("**Low Complexity**: Clean, minimalist pattern.")
    
    avg_degree = mask_results.get("Average Degree")
    if avg_degree is not None:
        if avg_degree > 3:
            analysis["complexity_metrics"].append(f"**High Connectivity**: On average {avg_degree} lines meet at each endpoint or junction.")
        else:
            analysis["complexity_metrics"].append(f"**Moderate Connectivity**: On average {avg_degree} lines meet at each endpoint or junction.")
    
    return analysis
