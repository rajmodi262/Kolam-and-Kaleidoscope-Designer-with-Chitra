"""Traditional sikku kolam: closed lines looping around a grid of dots (pulli)."""
import random

import numpy as np

# Dots sit at odd (x, y). Half way between neighbouring dots is a node, where two strands
# either cross or bend away from each other, as if off a wall standing "|" or lying "-".
CROSS, UPRIGHT, FLAT = "x", "|", "-"


def dot_grid(size, layout="diamond"):
    """Centers of the dots: a size x size square, or a diamond of rows 1, 3, ... size ... 3, 1."""
    middle = size // 2
    return {(2 * i + 1, 2 * j + 1) for i in range(size) for j in range(size)
            if layout == "square" or abs(i - middle) + abs(j - middle) <= middle}


def edge_node(x, y):
    """The wall at a node that has a dot on one side only."""
    return UPRIGHT if x % 2 == 0 else FLAT


def trace(dots, nodes):
    """Follow the strands; returns closed loops as lists of (x, y, dx, dy): a node and the way out of it."""
    unused = {(x + sx, y, -sx, sy) for x, y in dots for sx in (1, -1) for sy in (1, -1)}
    unused |= {(x, y + sy, sx, -sy) for x, y in dots for sx in (1, -1) for sy in (1, -1)}
    loops = []
    while unused:
        x, y, dx, dy = start = min(unused)
        loop = []
        while True:
            loop.append((x, y, dx, dy))
            unused.discard((x, y, dx, dy))
            x, y = x + dx, y + dy
            wall = nodes.get((x, y)) or edge_node(x, y)
            unused.discard((x, y, -dx, -dy))  # the same stretch, walked backwards
            if wall == UPRIGHT: dx = -dx
            elif wall == FLAT: dy = -dy
            if (x, y, dx, dy) == start:
                break
        loops.append(loop)
    return loops


def random_nodes(dots, size, density, rng):
    """Random walls with four-fold symmetry, rearranged until as few loops as possible are left."""
    inner = {(x + 1, y) for x, y in dots if (x + 2, y) in dots} | {(x, y + 1) for x, y in dots if (x, y + 2) in dots}
    orbits, left = [], set(inner)
    while left:
        x, y = min(left)
        orbit = []
        for _ in range(4):
            orbit.append((x, y))
            x, y = 2 * size - y, x  # quarter turn
        orbits.append(orbit)
        left -= set(orbit)

    nodes = {}

    def put(orbit, wall):
        for i, node in enumerate(orbit):
            # a quarter turn lays an upright wall down
            nodes[node] = wall if wall == CROSS or i % 2 == 0 else (FLAT if wall == UPRIGHT else UPRIGHT)

    for orbit in orbits:
        put(orbit, rng.choice((UPRIGHT, FLAT)) if rng.random() < density else CROSS)
    count = len(trace(dots, nodes))
    for _ in range(6):
        for orbit in rng.sample(orbits, len(orbits)):
            if count == 1:
                return nodes
            before = nodes[orbit[0]]
            for wall in (CROSS, UPRIGHT, FLAT):
                put(orbit, wall)
                new = len(trace(dots, nodes))
                if new < count or (new == count and rng.random() < 0.3):
                    count, before = new, wall
            put(orbit, before)
    return nodes


def loop_points(loop, nodes, steps):
    """Smooth curve through the nodes of one loop."""
    n = len(loop)
    at, along = [], []
    for i, (x, y, dx, dy) in enumerate(loop):
        wall = nodes.get((x, y)) or edge_node(x, y)
        gap = 0.22 if nodes.get((x, y)) else 0  # keep the two strands at a wall apart
        if wall == UPRIGHT:
            at.append((x + gap * dx, y)); along.append((0, 2 * dy))
        elif wall == FLAT:
            at.append((x, y + gap * dy)); along.append((2 * dx, 0))
        else:
            at.append((x, y)); along.append((1.2 * dx, 1.2 * dy))
    p, m = np.array(at, float), np.array(along, float)
    q, k = np.roll(p, -1, axis=0), np.roll(m, -1, axis=0)
    t = np.linspace(0, 1, steps, endpoint=False)[:, None, None]
    curve = (2*t**3 - 3*t**2 + 1) * p + (t**3 - 2*t**2 + t) * m + (3*t**2 - 2*t**3) * q + (t**3 - t**2) * k
    return curve.transpose(1, 0, 2).reshape(n * steps, 2)


def generate_sikku_kolam(size=5, layout="diamond", complexity=3, seed=None):
    """Returns (points, dot count, loop count). Points are the curves followed by the dots, 500 units wide.

    An odd size always gives one unbroken line in practice; even sizes often leave two.
    """
    rng = random.Random(seed)
    dots = dot_grid(size, layout)
    nodes = min((random_nodes(dots, size, (11 - complexity) / 14, rng) for _ in range(3)),
                key=lambda nodes: len(trace(dots, nodes)))
    loops = trace(dots, nodes)
    r, a = np.meshgrid([0, 0.05, 0.1], np.linspace(0, 2 * np.pi, 12, endpoint=False))
    disc = np.column_stack(((r * np.cos(a)).ravel(), (r * np.sin(a)).ravel()))
    points = np.vstack([loop_points(loop, nodes, 10 + 200 // size) for loop in loops] + [disc + dot for dot in sorted(dots)])
    return points * 250 / size, len(dots), len(loops)
