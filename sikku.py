"""Traditional sikku kolam: closed lines looping around a grid of dots (pulli)."""
import random
import unicodedata
from dataclasses import dataclass
from functools import cached_property

import numpy as np

# Dots sit at odd (x, y). Half way between neighbouring dots is a node, where two strands
# either cross or bend away from each other, as if off a wall standing "|" or lying "-".
CROSS, UPRIGHT, FLAT = "x", "|", "-"
DOT_RADIUS = 0.1  # grid units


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


def node_orbits(dots, size):
    """The nodes between dots, in groups of four that a quarter turn moves onto each other."""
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
    return orbits


def put(nodes, orbit, wall):
    """Set the first node of a group to wall and the other three to match."""
    for i, node in enumerate(orbit):
        # a quarter turn lays an upright wall down
        nodes[node] = wall if wall == CROSS or i % 2 == 0 else (FLAT if wall == UPRIGHT else UPRIGHT)


def random_nodes(dots, size, density, rng):
    """Random walls with four-fold symmetry, rearranged until as few loops as possible are left."""
    orbits, nodes = node_orbits(dots, size), {}
    for orbit in orbits:
        put(nodes, orbit, rng.choice((UPRIGHT, FLAT)) if rng.random() < density else CROSS)
    count = len(trace(dots, nodes))
    for _ in range(6):
        for orbit in rng.sample(orbits, len(orbits)):
            if count == 1:
                return nodes
            before = nodes[orbit[0]]
            for wall in (CROSS, UPRIGHT, FLAT):
                put(nodes, orbit, wall)
                new = len(trace(dots, nodes))
                if new < count or (new == count and rng.random() < 0.3):
                    count, before = new, wall
            put(nodes, orbit, before)
    return nodes


def loop_curve(loop, nodes):
    """One loop as cubic Bezier pieces: an array (pieces, 4 control points, xy) in grid units."""
    at, along = [], []
    for x, y, dx, dy in loop:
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
    return np.stack((p, p + m / 3, q - k / 3, q), axis=1)


@dataclass(frozen=True)
class Kolam:
    """A sikku kolam by its structure. Lines, drawings and measurements all follow from these three fields."""
    size: int  # dots across
    dots: frozenset  # dot centers, at odd (x, y) from 1 to 2 * size - 1
    nodes: dict  # (x, y) half way between two dots -> CROSS, UPRIGHT or FLAT

    @cached_property
    def loops(self):
        return trace(self.dots, self.nodes)

    @cached_property
    def curves(self):
        return [loop_curve(loop, self.nodes) for loop in self.loops]

    @cached_property
    def line_points(self):
        """Points along the lines, 500 units wide."""
        t = np.linspace(0, 1, 10 + 200 // self.size, endpoint=False)
        weights = np.stack(((1 - t)**3, 3 * t * (1 - t)**2, 3 * t**2 * (1 - t), t**3), axis=1)
        return np.vstack([(weights @ curve).reshape(-1, 2) for curve in self.curves]) * 250 / self.size

    @cached_property
    def points(self):
        """line_points followed by a small disc for every dot."""
        rings = max(3, 15 // self.size)  # dots are bigger on small kolams
        r, a = np.meshgrid(np.linspace(0, DOT_RADIUS, rings), np.linspace(0, 2 * np.pi, 6 * (rings - 1), endpoint=False))
        disc = np.column_stack(((r * np.cos(a)).ravel(), (r * np.sin(a)).ravel()))
        return np.vstack([self.line_points] + [(disc + dot) * 250 / self.size for dot in sorted(self.dots)])

    @property
    def crossings(self):
        return sum(wall == CROSS for wall in self.nodes.values())

    @property
    def pieces(self):
        """Connected parts of the drawing: loops that cross each other are one piece."""
        groups = []
        for loop in self.loops:
            group = {(x, y) for x, y, _, _ in loop if self.nodes.get((x, y)) == CROSS}
            for other in [g for g in groups if g & group]:
                groups.remove(other)
                group |= other
            groups.append(group)
        return len(groups)

    @property
    def _ends(self):
        """Twice the middle of the dots, across and down. A grid read from a picture may not be square."""
        return tuple(min(side) + max(side) for side in zip(*self.dots))

    def _unchanged_by(self, move, turns_walls):
        swap = {CROSS: CROSS, UPRIGHT: FLAT, FLAT: UPRIGHT} if turns_walls else {w: w for w in (CROSS, UPRIGHT, FLAT)}
        return {move(*dot) for dot in self.dots} == self.dots and \
            {move(*node): swap[wall] for node, wall in self.nodes.items()} == self.nodes

    @property
    def rotation_order(self):
        """4, 2 or 1: how many times the kolam fits onto itself in a full turn."""
        wide, high = self._ends
        if wide == high and self._unchanged_by(lambda x, y: (wide - y, x), True): return 4
        return 2 if self._unchanged_by(lambda x, y: (wide - x, high - y), False) else 1

    @property
    def mirror_lines(self):
        wide, high = self._ends
        return sum(self._unchanged_by(*mirror) for mirror in (
            (lambda x, y: (wide - x, y), False), (lambda x, y: (x, high - y), False),
            (lambda x, y: (y, x), True), (lambda x, y: (wide - y, high - x), True)))

    @property
    def summary(self):
        count = len(self.loops)
        lines = "One unbroken line loops" if count == 1 else f"{count} closed lines loop"
        return f"{lines} around {len(self.dots)} dots, with {self.crossings} crossings."

    @property
    def principles(self):
        """The rules this kolam was designed by, as (name, description)."""
        rows = [sum(y == row for _, y in self.dots) for row in sorted({y for _, y in self.dots})]
        turns, mirrors, bends = self.rotation_order, self.mirror_lines, len(self.nodes) - self.crossings
        return [
            ("Dot grid", f"{len(self.dots)} dots in rows of {', '.join(map(str, rows))}"),
            ("Line", "one unbroken line" if len(self.loops) == 1 else f"{len(self.loops)} closed lines"),
            ("Between neighboring dots", f"the line crosses {self.crossings} times and bends away {bends} times"),
            ("Symmetry", (f"looks the same {turns} times in a full turn" if turns > 1 else "no turning symmetry") +
             (f", with {mirrors} mirror line{'s' if mirrors > 1 else ''}" if mirrors else ", and no mirror lines"))]


def generate_sikku_kolam(size=5, layout="diamond", complexity=3, seed=None):
    """A random Kolam. An odd size always gives one unbroken line in practice; even sizes often leave two."""
    rng = random.Random(seed)
    dots = dot_grid(size, layout)
    nodes = min((random_nodes(dots, size, (11 - complexity) / 14, rng) for _ in range(3)),
                key=lambda nodes: len(trace(dots, nodes)))
    return Kolam(size, frozenset(dots), nodes)


# ---- Names ----
# In a symmetric one-line kolam on an odd square grid, every group of four nodes has exactly two settings that keep
# the line unbroken. That is one bit per group. Kolams already printed must stay readable: do not change this format.
NAME_SIZES = range(7, 22, 2)
CHECK_BITS = 8  # at least this many spare groups are filled from the name itself, to catch misread kolams


def clean_name(text):
    """The name as a kolam can hold it: plain Latin letters become capitals."""
    text = unicodedata.normalize("NFC", text.replace("\u2019", "'"))
    text = " ".join("".join(c for c in text if c not in "\u200b\u200c\u200d\ufeff").split())  # invisible characters
    return text.upper() if all(c.isascii() and c.isalpha() or c == " " for c in text) else text


def _name_bits(name):
    """A bit for the alphabet, 5 bits for each of A-Z and space or else 12 per character, and a zero to end."""
    latin = all("A" <= c <= "Z" or c == " " for c in name)
    codes = [27 if c == " " else ord(c) - 64 for c in name] if latin else [ord(c) for c in name]
    width = 5 if latin else 12
    return [int(not latin)] + [int(bit) for code in codes + [0] for bit in f"{code:0{width}b}"]


def name_size(text):
    """Dots across needed for a name; None if it is empty, too long or has characters such as emoji."""
    name = clean_name(text)
    if not name or any(ord(c) >= 1 << 12 or not c.isprintable() for c in name):
        return None
    needed = len(_name_bits(name)) + CHECK_BITS
    return next((size for size in NAME_SIZES if size * (size - 1) // 2 >= needed), None)


def _outline(size):
    """Where every name starts: one line around a pinwheel-shaped tree of dots. Returns (dots, orbits, nodes)."""
    dots, nodes = dot_grid(size, "square"), {}
    orbits = node_orbits(dots, size)
    for orbit in orbits:
        for x, y in orbit:
            side = (x - size) * (y - size)
            if x % 2 == 0:  # between left and right neighbors: FLAT joins them
                nodes[x, y] = FLAT if side >= 0 else UPRIGHT
            else:
                nodes[x, y] = UPRIGHT if side <= 0 else FLAT
    return dots, orbits, nodes


def _one_line_walls(dots, nodes, orbit):
    """The two settings of a group that keep one unbroken line. Leaves the group changed."""
    walls = []
    for wall in (CROSS, UPRIGHT, FLAT):
        put(nodes, orbit, wall)
        if len(trace(dots, nodes)) == 1:
            walls.append(wall)
    return walls


def name_kolam(text):
    """A symmetric one-line Kolam that read_name() turns back into clean_name(text)."""
    name, size = clean_name(text), name_size(text)
    if size is None:
        raise ValueError("this name cannot be written as a kolam")
    dots, orbits, nodes = _outline(size)
    bits = _name_bits(name)
    spare = len(orbits) - len(bits)
    bits += [int(bit) for bit in f"{random.Random(name).getrandbits(spare):0{spare}b}"]
    for orbit, bit in zip(orbits, bits):
        put(nodes, orbit, _one_line_walls(dots, nodes, orbit)[bit])
    return Kolam(size, frozenset(dots), nodes)


def read_name(kolam):
    """The name in a kolam made by name_kolam(), or None for any other kolam."""
    if kolam.size not in NAME_SIZES or len(kolam.dots) != kolam.size ** 2:
        return None
    dots, orbits, nodes = _outline(kolam.size)
    bits = ""
    for orbit in orbits:
        walls, wall = _one_line_walls(dots, nodes, orbit), kolam.nodes[orbit[0]]
        if wall not in walls:
            return None
        bits += str(walls.index(wall))
        put(nodes, orbit, wall)
    width, name = (12 if bits[0] == "1" else 5), ""
    for start in range(1, len(bits) - width + 1, width):
        code = int(bits[start:start + width], 2)
        if code == 0:
            break
        name += chr(code) if width == 12 else " " if code == 27 else chr(code + 64)
    # Writing the name again also checks the spare groups and the symmetry
    if name_size(name) == kolam.size and name_kolam(name).nodes == kolam.nodes:
        return name
    return None
