"""Measurements for docs/method.md. Prints them; takes a few minutes: python tools/measure.py"""
import itertools
import random
import sys
import time
from collections import Counter
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]
import kolam_core
from kolam_core import read_kolam
from sikku import CROSS, FLAT, UPRIGHT, Kolam, _one_line_walls, _outline, dot_grid, generate_sikku_kolam, name_kolam, node_groups, put, read_name, trace
from simulate_photos import photo

WALLS = CROSS, UPRIGHT, FLAT


def turned(nodes, size):
    return {(2 * size - y, x): {CROSS: CROSS, UPRIGHT: FLAT, FLAT: UPRIGHT}[w] for (x, y), w in nodes.items()}


def flipped(nodes, size):
    return {(2 * size - x, y): w for (x, y), w in nodes.items()}


def same_design(nodes, size):
    """One name for all turned and mirrored copies of a design."""
    copies = []
    for start in (nodes, flipped(nodes, size)):
        for _ in range(4):
            copies.append(tuple(sorted(start.items())))
            start = turned(start, size)
    return min(copies)


print("All kolams with quarter turns, counted one by one")
for size, layout in ((3, "diamond"), (5, "diamond"), (7, "diamond"), (2, "square"), (3, "square"), (4, "square")):
    dots = dot_grid(size, layout)
    groups, one_line, mirrored = node_groups(dots, size, "quarter turns"), [], 0
    for walls in itertools.product(WALLS, repeat=len(groups)):
        nodes = {}
        for group, wall in zip(groups, walls):
            put(nodes, group, wall)
        if len(trace(dots, nodes)) == 1:
            one_line.append(same_design(nodes, size))
            mirrored += Kolam(size, frozenset(dots), nodes).mirror_lines > 0
    print(f"  {layout} {size} across, {len(dots)} dots: {3 ** len(groups)} settings, {len(one_line)} with one line, "
          f"{len(set(one_line))} different designs, {mirrored} with mirror lines")

print("\nGenerator: share with more than one line, time for one kolam")
for size in (3, 5, 7, 9, 11, 6):
    start, n = time.perf_counter(), 100
    many = sum(len(generate_sikku_kolam(size, "square", 5, seed).loops) > 1 for seed in range(n))
    print(f"  square {size}: {many} of {n}, {(time.perf_counter() - start) / n * 1000:.0f} ms")

print("\nGroups with exactly two settings that keep one line, in random name-sized kolams")
good = tried = 0
for seed in range(200):
    rng = random.Random(seed)
    size = rng.choice((7, 9, 11))
    dots, groups, nodes = _outline(size)
    for group in groups:
        walls = _one_line_walls(dots, nodes, group)
        tried += 1
        good += len(walls) == 2
        put(nodes, group, rng.choice(walls))
print(f"  {good} of {tried}")

print("\nName INDIA read back after damage, of 200")
kolam = name_kolam("INDIA")
for share in (0.05, 0.1, 0.15, 0.2, 0.3):
    results = Counter()
    for seed in range(200):
        rng = random.Random(seed)
        hit = rng.sample(sorted(kolam.nodes), round(share * len(kolam.nodes)))
        results[read_name(Kolam(kolam.size, kolam.dots, {**kolam.nodes, **{k: rng.choice(WALLS) for k in hit}}))] += 1
    print(f"  {share:.0%} of nodes set at random: right {results['INDIA']}, refused {results[None]}, another name {200 - results['INDIA'] - results[None]}")
for share in (0.1, 0.25):
    right = wrong = 0
    for seed in range(200):
        rng = random.Random(seed)
        cx, cy = rng.uniform(0, 2 * kolam.size), rng.uniform(0, 2 * kolam.size)
        hit = sorted(kolam.nodes, key=lambda k: (k[0] - cx) ** 2 + (k[1] - cy) ** 2)[:round(share * len(kolam.nodes))]
        name = read_name(Kolam(kolam.size, kolam.dots, {**kolam.nodes, **{k: rng.choice(WALLS) for k in hit}}))
        right += name == "INDIA"
        wrong += name not in ("INDIA", None)
    print(f"  one patch of {share:.0%}: right {right}, refused {200 - right - wrong}, another name {wrong}")

print("\nWhat a node is read as, 25 dots, hand strays by 4% of the dot gap")
table, took = Counter(), []
for i in range(40):
    kolam = generate_sikku_kolam(7, "diamond", 1 + i % 10, i)
    data = photo(kolam, 0.04, np.random.default_rng(2000 + i))
    start = time.perf_counter()
    found = read_kolam(data)
    took.append(time.perf_counter() - start)
    if not isinstance(found, str) and found[0].nodes.keys() == kolam.nodes.keys():
        for k, wall in kolam.nodes.items():
            kind = "cross" if wall == CROSS else "bend"
            read = found[0].nodes[k]
            table[kind, "right" if read == wall else "cross" if read == CROSS else "bend" if kind == "cross" else "other bend", k in found[1]] += 1
for (kind, read, marked), n in sorted(table.items()):
    print(f"  {kind} read as {read}{', marked' if marked else ''}: {n}")
print(f"  seconds for one picture of 1600 x 1600: {np.median(took):.2f}")

print("\nWhat each step is worth, 25 dots, 40 pictures each, read right")

def rival(flat, node):
    """Ink in the middle is a crossing, else the side with more ink."""
    if kolam_core._ink_at(flat, node, 0 * kolam_core.T, 0 * kolam_core.T).mean() > 0.5:
        return CROSS, True
    return max((UPRIGHT, FLAT), key=lambda wall: kolam_core._strand(flat, node, 1, wall == UPRIGHT)), True


def changed(changes):
    return patch.multiple(kolam_core, **changes) if changes else nullcontext()


def stretch(dots, grid):
    return np.vstack((cv2.estimateAffine2D(dots, (grid + 1).astype(np.float32) * kolam_core.UNIT)[0], (0, 0, 1)))


def tiles(data):
    """The same photo on a floor of tiles with dark joints."""
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    for at in range(130, 1600, 270):
        image[at:at + 6] = image[at:at + 6] // 2
        image[:, at:at + 6] = image[:, at:at + 6] // 2
    return cv2.imencode(".jpg", image)[1].tobytes()


READERS = {
    "as it is": {},
    "without evening out the light": {"_paper": lambda img: np.full_like(img, np.median(img, axis=(0, 1)))},
    "without the correct tilt (stretch and turn only)": {"_straighten": stretch},
    "without help from the symmetry": {"SAME_AFTER_TURN": 9},
    "simple rival: ink in the middle is a crossing, else the side with more ink": {"_judge_node": rival, "SAME_AFTER_TURN": 9},
}
pictures = [(k := generate_sikku_kolam(7, "diamond", 1 + i % 10, 500 + i), photo(k, shake, np.random.default_rng(3000 + i)), shake) for shake in (0.02, 0.03, 0.04) for i in range(40)]
for floor, change in (("plain floor", lambda data: data), ("tiles", tiles)):
    for name, changes in READERS.items():
        right = Counter()
        for kolam, data, shake in pictures:
            with changed(changes):
                found = kolam_core._read_kolam(kolam_core._decode_bgr(change(data)))
            right[shake] += not isinstance(found, str) and found[0].nodes == kolam.nodes
        print(f"  {floor}, {name}: {', '.join(f'{right[s]} at {s:.0%}' for s in (0.02, 0.03, 0.04))}", flush=True)
        if floor == "tiles":
            break

print("\nEach limit moved by 20%, plain floor, the same pictures: right / wrong without a sign / refused, of 120")
for name in ("", "CLEAR_FIT", "CLEAR_LEAD", "IN_ROWS", "SAME_AFTER_TURN", "OUTSIDE_INK", "OUTSIDE_SHARE", "MOST_UNSURE"):
    for factor in (0.8, 1.2) if name else (1,):
        changes = {name: getattr(kolam_core, name) * factor} if name else {}
        result = Counter()
        with changed(changes):
            for kolam, data, _ in pictures:
                found = read_kolam(data)
                result["refused" if isinstance(found, str) else "right" if found[0].nodes == kolam.nodes else "marked" if found[1] else "silent"] += 1
        print(f"  {name or 'as it is'} x {factor}: {result['right']} / {result['silent']} / {result['refused']}")

print("\nSymmetry of a picture: how often the answer is right when a limit moves by 20%, of 120 kolams")
kolams = [generate_sikku_kolam(5 + 2 * (i % 3), "diamond", 1 + i % 10, i, symmetry) for i in range(40) for symmetry in ("quarter turns", "half turn", "mirror")]
for name in ("", "LANDS", "AS_GOOD", "CLEAR"):
    for factor in (0.8, 1.2) if name else (1,):
        with changed({name: getattr(kolam_core, name) * factor} if name else {}):
            right = 0
            for kolam in kolams:
                found = kolam_core.calculate_symmetry_properties(kolam.points)
                turns = found["likely_symmetry_order"] if found["symmetry_confidence"] > kolam_core.CLEAR else 1
                right += (turns, found["mirror_lines"]) == (kolam.rotation_order, kolam.mirror_lines)
        print(f"  {name or 'as it is'} x {factor}: {right}")

print("\nPictures that are no dot kolam: how many were taken for one, of 60 each")
def no_kolam(kind, i):
    """A picture with ink, and often with dots, but without one line around every dot."""
    rng, image = np.random.default_rng(i), np.full((800, 800, 3), 255, np.uint8)
    spot = lambda: tuple(int(v) for v in rng.integers(80, 720, 2))
    places = [(x, y) for x in range(160, 700, 120) for y in range(160, 700, 120)]
    if "grid" in kind:
        for at in places:
            cv2.circle(image, at, 14, (0, 0, 0), -1)
    for _ in range(12):
        if "strokes" in kind:
            cv2.polylines(image, [np.array([spot() for _ in range(5)])], False, (0, 0, 0), 6)
        if "circles" in kind:
            cv2.circle(image, spot(), int(rng.integers(20, 160)), (0, 0, 0), 6)
        if "petals" in kind:
            cv2.ellipse(image, places[int(rng.integers(25))], (70, 24), int(rng.integers(8)) * 45, 0, 360, (0, 0, 0), 6)
        if "loose" in kind:
            cv2.circle(image, spot(), 14, (0, 0, 0), -1)
    if "ring" in kind:
        for at in places:
            cv2.circle(image, at, 45, (0, 0, 0), 6)
    return cv2.imencode(".png", image)[1].tobytes()
for kind in ("strokes", "circles", "loose dots and strokes", "grid only", "grid and strokes", "grid and petals", "grid and circles", "grid with a ring around every dot"):
    found = [read_kolam(no_kolam(kind, i)) for i in range(60)]
    print(f"  {kind}: {sum(not isinstance(f, str) for f in found)}, of them without a doubtful place: {sum(not isinstance(f, str) and not f[1] for f in found)}")
