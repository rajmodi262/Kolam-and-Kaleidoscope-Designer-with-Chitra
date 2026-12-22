"""Traditional sikku kolam: closed lines looping around a grid of dots (pulli)."""
import math
import random
import re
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
    """Set the first node of a group to wall and the others to match."""
    for i, node in enumerate(orbit):
        # a quarter turn lays an upright wall down; a half turn and a left-right mirror leave it as it is
        nodes[node] = wall if wall == CROSS or i % 2 == 0 or len(orbit) < 4 else (FLAT if wall == UPRIGHT else UPRIGHT)


SYMMETRIES = ("quarter turns", "half turn", "mirror")


def node_groups(dots, size, symmetry):
    """The nodes between dots, in groups that the symmetry moves onto each other."""
    if symmetry == "quarter turns":
        return node_orbits(dots, size)
    inner = {node for orbit in node_orbits(dots, size) for node in orbit}
    return [list(pair) for pair in sorted({tuple(sorted({(x, y), (2 * size - x, 2 * size - y if symmetry == "half turn" else y)}))
                                           for x, y in inner})]


def random_nodes(dots, size, density, rng, symmetry="quarter turns"):
    """Random walls with the given symmetry, rearranged until as few loops as possible are left."""
    orbits, nodes = node_groups(dots, size, symmetry), {}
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
        rings = math.ceil(DOT_RADIUS * 250 / self.size / 1.2) + 1  # close enough that the points melt into a filled dot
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

    @property
    def mirrored(self):
        """As seen in a mirror, or in a photo that a phone has flipped."""
        wide = self._ends[0]
        return Kolam(self.size, frozenset((wide - x, y) for x, y in self.dots),
                     {(wide - x, y): wall for (x, y), wall in self.nodes.items()})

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
    def directions(self):
        """The line in words, one step from dot gap to dot gap, for someone who cannot see the picture."""
        ways = {(1, 1): "right and down", (1, -1): "right and up", (-1, 1): "left and down", (-1, -1): "left and up"}
        steps = []
        for loop in self.loops:
            for x, y, dx, dy in loop:
                wall = self.nodes.get((x, y))
                turn = "cross the line" if wall == CROSS else "bend away" if wall else "turn at the edge"
                # round the dot: the way out of a node passes the dot on one side
                steps.append(f"{turn}, then go {ways[dx, dy]}")
        return steps

    @property
    def symmetry_group(self):
        """The name mathematicians use: C for turns only, D when there are mirror lines too."""
        return f"{'D' if self.mirror_lines else 'C'}{self.rotation_order}"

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


def generate_sikku_kolam(size=5, layout="diamond", complexity=3, seed=None, symmetry="quarter turns"):
    """A random Kolam, the same again for the same seed. In all our tests an odd size gave one unbroken line. That is not proved.

    symmetry: one of SYMMETRIES. Beyond the smallest grids, one line never has quarter turns and mirror lines together.
    """
    rng = random.Random(seed)
    dots = dot_grid(size, layout)
    nodes = min((random_nodes(dots, size, (11 - complexity) / 14, rng, symmetry) for _ in range(3)),
                key=lambda nodes: len(trace(dots, nodes)))
    return Kolam(size, frozenset(dots), nodes)


def change_a_little(kolam, rng=random):
    """The same dots and symmetry with a few nodes changed, still with as few lines, or the kolam itself if there is none."""
    order, mirrors = kolam.rotation_order, kolam.mirror_lines
    groups = node_groups(kolam.dots, kolam.size, "quarter turns" if order == 4 else "half turn" if order == 2 else "mirror")
    for group in rng.sample(groups, len(groups)):
        for wall in rng.sample((CROSS, UPRIGHT, FLAT), 3):
            nodes = dict(kolam.nodes)
            put(nodes, group, wall)
            new = Kolam(kolam.size, kolam.dots, nodes)
            if nodes != kolam.nodes and len(new.loops) <= len(kolam.loops) and (new.rotation_order, new.mirror_lines) == (order, mirrors):
                return new
    return kolam


# ---- Names ----
# In a symmetric one-line kolam on an odd square grid, every group of four nodes has exactly two settings that keep
# the line unbroken. That is one bit per group. Kolams already printed must stay readable: do not change this format.
NAME_SIZES = range(7, 22, 2)
CHECK_BITS = 8  # at least this many spare groups are filled from the name itself, to catch misread kolams


def clean_name(text):
    """The name as a kolam can hold it: plain Latin letters become capitals."""
    text = unicodedata.normalize("NFC", text.replace("\u2019", "'"))
    # Invisible characters and emoji are left out; letters a kolam cannot hold are kept, so that name_size refuses them
    text = " ".join("".join(c for c in text if c not in "\u200b\u200c\u200d\ufe0e\ufe0f\ufeff"
                            and not "\U0001f000" <= c <= "\U0001ffff" and unicodedata.category(c) != "So").split())
    return text.upper() if all(c.isascii() and c.isalpha() or c == " " for c in text) else text


def _name_code(name, block=True):
    """(bits before the first character, bits per character, codes) for a name.

    0, then 5 bits for each of A-Z and space. Or 1, then 7 bits per character behind a 12-bit number that tells the
    script: a block of 128 characters, 31 for ASCII. These numbers are control characters, so the older way, 12 bits for
    every character and nothing in front, is still told apart and read (block=False writes it).
    """
    if all("A" <= c <= "Z" or c == " " for c in name):
        return [0], 5, [27 if c == " " else ord(c) - 64 for c in name]
    scripts = {ord(c) >> 7 for c in name if c != " "}
    codes = [127 if c == " " else ord(c) % 128 for c in name]
    if block and len(scripts) == 1 and 31 not in scripts and 0 not in codes and codes.count(127) == name.count(" "):
        return [1] + [int(bit) for bit in f"{scripts.pop() or 31:012b}"], 7, codes
    return [1], 12, [ord(c) for c in name]


def _name_bits(name, block=True):
    """The whole name as bits, with a zero character to end."""
    start, width, codes = _name_code(name, block)
    return start + [int(bit) for code in codes + [0] for bit in f"{code:0{width}b}"]


def name_size(text, block=True):
    """Dots across needed for a name; None if it is empty, too long or has characters such as emoji."""
    name = clean_name(text)
    if not name or any(ord(c) >= 1 << 12 or not c.isprintable() for c in name):
        return None
    needed = len(_name_bits(name, block)) + CHECK_BITS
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


def name_kolam(text, block=True):
    """A symmetric one-line Kolam that read_name() turns back into clean_name(text)."""
    name, size = clean_name(text), name_size(text, block)
    if size is None:
        raise ValueError("this name cannot be written as a kolam")
    dots, orbits, nodes = _outline(size)
    bits = _name_bits(name, block)
    spare = len(orbits) - len(bits)
    bits += [int(bit) for bit in f"{random.Random(name).getrandbits(spare):0{spare}b}"]
    for orbit, bit in zip(orbits, bits):
        put(nodes, orbit, _one_line_walls(dots, nodes, orbit)[bit])
    return Kolam(size, frozenset(dots), nodes)


# Words a public screen should not print on a card, and names that would make the card look official
BLOCKED = re.compile(r"(?i)\b(fuck\w*|shit\w*|bitch\w*|bastard|asshole|cunt|whore|slut|rape|nazi|hitler|nigg\w*|faggot|chutiya|madarchod|bhenchod"
                     r"|bhosdi\w*|randi|gandu|punda|thevidiya|otha|government|govt|ministry|minister|president|police|army|supreme court|aadhaar|rbi|bjp|congress|aiadmk|a?dmk|tmc|cpim?|shiv sena)\b"
                     # Whole words only where no person is called so: Sarkar and Arasu are names
                     r"|भारत सरकार|राज्य सरकार|मंत्रालय|मंत्री|पुलिस|आधार कार्ड|इंडिया सरकार|இந்திய அரசு|தமிழ்நாடு அரசு|அரசாங்கம்|அமைச்ச|காவல்துறை|காவல் துறை"
                     r"|चूतिया|मादरचोद|भोसड|बहनचोद|रंडी|गांडू|हरामी|தேவடியா|புண்டை|ஓத்தா|சுன்னி")


def is_allowed_name(text):
    name = clean_name(text)
    return not any(BLOCKED.search(n) for n in (name, name.translate(str.maketrans("013457@$", "oieastas"))))


def letter_places(text):
    """(letter, the nodes that hold it) for every letter of a name, to show where each one hides."""
    name = clean_name(text)
    orbits = _outline(name_size(name))[1]
    start, width, _ = _name_code(name)
    return [(c, [node for orbit in orbits[len(start) + i * width:][:width] for node in orbit]) for i, c in enumerate(name)]


def read_name(kolam):
    """The name in a kolam made by name_kolam(), or None for any other kolam."""
    if kolam.size not in NAME_SIZES or len(kolam.dots) != kolam.size ** 2:
        return None
    dots, orbits, nodes = _outline(kolam.size)
    bits = ""
    for orbit in orbits:
        walls = _one_line_walls(dots, nodes, orbit)
        # The four nodes of a group say the same, so they outvote a spot that was drawn or read wrongly
        votes = []
        for wall in walls:
            turned = {}
            put(turned, orbit, wall)
            votes.append(sum(kolam.nodes[node] == turned[node] for node in orbit))
        wall = walls[votes.index(max(votes))]
        bits += str(walls.index(wall))
        put(nodes, orbit, wall)
    start, width, script = (1, 5, 0) if bits[0] == "0" else (1, 12, 0)
    if width == 12 and 0 < int(bits[1:13], 2) < 32:
        start, width, script = 13, 7, int(bits[1:13], 2) % 31
    name = ""
    for at in range(start, len(bits) - width + 1, width):
        code = int(bits[at:at + width], 2)
        if code == 0:
            break
        name += chr(code) if width == 12 else " " if code == 2 ** width - 1 or (width, code) == (5, 27) else chr(code + (64 if width == 5 else script * 128))
    # Writing the name again also checks the spare groups and the symmetry
    if name_size(name, width != 12) != kolam.size or name_kolam(name, width != 12).nodes != nodes:
        return None
    # Any other kolam also votes for something, but then most of its nodes disagree
    same = sum(kolam.nodes[node] == wall for node, wall in nodes.items())
    return name if same >= 0.85 * len(nodes) else None
