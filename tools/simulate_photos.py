"""Imitation floor photos, to measure how often read_kolam() gets a kolam right. Writes docs/reading_test.csv.

    python tools/simulate_photos.py          about 15 minutes
    python tools/simulate_photos.py sample   only the two sample pictures for the app

They stand in for real floors until enough real photos exist: uneven flour, a shaking hand, a rough floor, light from one side and a
tilted camera. They leave out much that real floors have, such as tiles, shadows, feet and color, so expect real results to be worse.
"""
import csv
import math
import sys
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kolam_core import read_kolam
from sikku import generate_sikku_kolam, name_kolam, read_name


def photo(kolam, shake, rng, line=0.08, dot=0.18, faint=1.0, turn=0, lens=0.0):
    """JPEG bytes. shake, line and dot: how far the hand strays and how wide things are, as a share of the gap between dots.

    lens: how far a wide lens moves the corners toward the middle, as a share of their distance from it.
    """
    wide, n = 1600, kolam.size
    unit = wide / (2 * n + 3)
    cloud = lambda k: cv2.resize(rng.normal(size=(k, k)).astype(np.float32), (wide, wide), interpolation=cv2.INTER_CUBIC)
    strays = [cloud(3 * n) * shake * 2 * unit for _ in "xy"]

    def place(points):
        points = points * unit + 1.5 * unit
        at = np.clip(points.astype(int), 0, wide - 1)
        return (points + np.stack([stray[at[:, 1], at[:, 0]] for stray in strays], 1)).round().astype(int)
    ink, t = np.zeros((wide, wide), np.float32), np.linspace(0, 1, 12)[:, None]
    for curve in kolam.curves:
        for a, b, c, d in curve:
            points = (1 - t)**3 * a + 3 * t * (1 - t)**2 * b + 3 * t**2 * (1 - t) * c + t**3 * d
            cv2.polylines(ink, [place(points)], False, 1.0, max(1, round(line * 2 * unit * rng.uniform(0.75, 1.25))), cv2.LINE_AA)
    for center in place(np.array(sorted(kolam.dots), float)):
        cv2.circle(ink, tuple(map(int, center)), round(dot * unit), 1.0, -1, cv2.LINE_AA)
    ink *= np.clip(0.85 + 0.25 * rng.normal(size=ink.shape), 0, 1) * faint
    floor = np.array([62, 84, 128]) / 100  # reddish, in OpenCV's order blue, green, red
    grain = (95 + 10 * cloud(60) + 6 * rng.normal(size=(wide, wide)))[..., None] * floor
    image = (grain + (np.array([215, 226, 232]) - grain) * ink[..., None]) * np.linspace(0.75, 1.1, wide)[None, :, None]
    corners = np.float32([[0, 0], [wide, 0], [wide, wide], [0, wide]])
    tilt = cv2.getPerspectiveTransform(corners, corners + rng.uniform(-0.05, 0.05, (4, 2)).astype(np.float32) * wide)
    image = cv2.warpPerspective(image.astype(np.float32), tilt, (wide, wide), borderMode=cv2.BORDER_REFLECT)
    if lens:
        y, x = np.mgrid[:wide, :wide].astype(np.float32) / (wide / 2) - 1
        swell = 1 + lens * (x * x + y * y) / 2
        image = cv2.remap(image, (x * swell + 1) * wide / 2, (y * swell + 1) * wide / 2, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    image = cv2.GaussianBlur(np.clip(image, 0, 255), (0, 0), 1.5).astype(np.uint8)
    return cv2.imencode(".jpg", np.rot90(image, turn), [cv2.IMWRITE_JPEG_QUALITY, 82])[1].tobytes()


def wilson(good, n):
    """95% confidence interval for a share."""
    z, p = 1.96, good / n
    middle, half = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0, middle - half) / (1 + z * z / n), (middle + half) / (1 + z * z / n)


def a_name(length, i):
    return "".join(np.random.default_rng(i).choice(list("ABCDEFGHIJKLMNOPQRSTUVWXYZ"), length))


NEW, NAME = "a new kolam of 25 dots", "the name INDIA, 121 dots"
ROWS = [(kind, shake, faint, 0) for kind in (NEW, NAME)
        for shake, faint in ((0.02, 1), (0.03, 1), (0.04, 1), (0.05, 1), (0.06, 1), (0.03, 0.5), (0.03, 0.3))]
ROWS += [(kind, 0.02, 1, lens) for kind in (NEW, NAME) for lens in (0.03, 0.06, 0.12)]
ROWS += [(f"random names of {length} letters", 0.03, 1, 0) for length in (2, 5, 10, 20, 30)]
ROWS += [(f"a new kolam, {size} dots across", 0.02, 1, 0) for size in (9, 13, 17, 21, 25)]


def measure(number=60):
    rows = []
    for kind, shake, faint, lens in ROWS:
        result, wrong, unmarked, marked, nodes = Counter(), 0, 0, 0, 0
        for i in range(number):
            rng = np.random.default_rng(1000 + i)
            number_in = next((int(word) for word in kind.split() if word.isdigit()), 0)
            name = "INDIA" if kind == NAME else a_name(number_in, i) if "names" in kind else None
            kolam = name_kolam(name) if name else generate_sikku_kolam(number_in if "across" in kind else 7, "diamond", 1 + i % 10, i)
            found = read_kolam(photo(kolam, shake, rng, faint=faint, lens=lens))
            if isinstance(found, str):
                result["refused"] += 1
                continue
            read = found[0]
            if name:
                result["right" if read_name(read) == name else "wrong" if read_name(read) else "refused"] += 1
            else:
                result["right" if read.nodes == kolam.nodes else "wrong, but marked as unsure" if found[1] else "wrong"] += 1
            if read.nodes.keys() == kolam.nodes.keys():
                missed = {k for k, wall in kolam.nodes.items() if read.nodes[k] != wall}
                nodes, marked, wrong, unmarked = nodes + len(kolam.nodes), marked + len(found[1]), wrong + len(missed), unmarked + len(missed - set(found[1]))
        low, high = wilson(result["right"], number)
        rows.append({"kolam": kind, "hand strays (share of dot gap)": shake, "flour": {1: "normal", 0.5: "half as bright", 0.3: "very faint"}[faint], "lens bends corners by": lens,
                     "photos": number, "right": result["right"], "right, 95% interval": f"{low:.0%} to {high:.0%}", "refused": result["refused"],
                     "wrong, but marked as unsure": result["wrong, but marked as unsure"], "wrong without a sign": result["wrong"],
                     "nodes looked at": nodes, "nodes misread": wrong, "of these, not marked": unmarked, "nodes marked": marked})
        print(rows[-1], flush=True)
    with open(ROOT / "docs" / "reading_test.csv", "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, rows[0])
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    if sys.argv[1:] == ["sample"]:
        (ROOT / "sample floor photo.jpg").write_bytes(photo(generate_sikku_kolam(5, "diamond", 5, 3), 0.03, np.random.default_rng(4)))
        (ROOT / "sample shaky photo.jpg").write_bytes(photo(generate_sikku_kolam(7, "diamond", 5, 8), 0.04, np.random.default_rng(8)))
    else:
        measure()
