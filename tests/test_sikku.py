import itertools
import random
import sys
from pathlib import Path

import numpy as np
import pytest
from scipy.ndimage import label

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import kolam_core
import sikku


@pytest.mark.parametrize("layout", ["diamond", "square"])
@pytest.mark.parametrize("size", [3, 5, 7, 9, 11])
def test_one_unbroken_line_at_every_complexity(size, layout):
    for complexity in (1, 5, 10):
        for seed in range(4):
            kolam = sikku.generate_sikku_kolam(size, layout, complexity, seed)
            assert len(kolam.loops) == 1
            assert len(kolam.dots) == (size ** 2 if layout == "square" else (size ** 2 + 1) // 2)
            assert np.isfinite(kolam.points).all()


@pytest.mark.parametrize("layout", ["diamond", "square"])
def test_line_encloses_every_dot_without_touching_it(layout):
    size, scale = 5, 50
    kolam = sikku.generate_sikku_kolam(size, layout, 3, seed=2)
    line, dots = kolam.line_points, np.array(sorted(kolam.dots)) * 250 / size
    assert len(dots) == len(kolam.dots)
    for dot in dots:
        assert np.linalg.norm(line - dot, axis=1).min() > 0.3 * scale
    # Flood the paper from outside: no dot may be reached
    canvas = np.zeros((520, 520), bool)
    for dx in range(-4, 5):
        for dy in range(-4, 5):
            canvas[tuple((line + 10 + (dx, dy)).astype(int).T)] = True
    regions, _ = label(~canvas)
    for x, y in (dots + 10).astype(int):
        assert regions[x, y] not in (0, regions[0, 0])


def test_same_settings_give_different_kolams():
    assert len({sikku.generate_sikku_kolam(7).points.tobytes() for _ in range(5)}) > 1


@pytest.mark.parametrize("layout", ["diamond", "square"])
@pytest.mark.parametrize("size", [3, 5, 8])  # 8 leaves two lines on a square
@pytest.mark.parametrize("complexity", [1, 10])
def test_counts_from_the_structure_match_the_drawing(size, layout, complexity):
    kolam = sikku.generate_sikku_kolam(size, layout, complexity, seed=1)
    _, exact, _, _ = kolam_core.analyze_kolam(kolam)
    drawn, _ = kolam_core.analyze_mask_enhanced(kolam_core.points_to_mask(kolam.line_points, size=1200))
    for key in ("Separate Pieces", "Loose Ends", "Side Branches", "Crossings", "Enclosed Areas"):
        assert exact[key] == drawn[key], key


def test_symmetry_from_the_structure():
    dots = frozenset(sikku.dot_grid(3, "square"))
    inner = [(x, y) for x in range(1, 6) for y in range(1, 6) if (x + y) % 2]
    kolam = sikku.Kolam(3, dots, dict.fromkeys(inner, sikku.CROSS))
    assert (kolam.rotation_order, kolam.mirror_lines) == (4, 4)
    one_wall = sikku.Kolam(3, dots, {**kolam.nodes, (2, 1): sikku.UPRIGHT})
    assert (one_wall.rotation_order, one_wall.mirror_lines) == (1, 0)
    two_walls = sikku.Kolam(3, dots, {**one_wall.nodes, (4, 5): sikku.UPRIGHT})
    assert (two_walls.rotation_order, two_walls.mirror_lines) == (2, 0)


@pytest.mark.parametrize("cmap", [None, "viridis"])
def test_svg_has_real_curves_for_every_line_and_a_circle_for_every_dot(cmap):
    kolam = sikku.generate_sikku_kolam(5, "square", 5, seed=1)
    svg = kolam_core.create_kolam_svg(kolam, cmap=cmap)
    assert svg.count("<circle") == len(kolam.dots)
    assert svg.count("C") == len(kolam.loops[0])
    assert svg.count("<path") == (len(kolam.loops[0]) if cmap else 1)
    assert len(svg) < 30_000


@pytest.mark.parametrize("typed, read", [
    ("Raj", "RAJ"), ("  raj   modi ", "RAJ MODI"), ("A", "A"), ("Anne-Marie", "Anne-Marie"), ("O’Neil", "O'Neil"),
    ("கோலம்", "கோலம்"), ("राज", "राज"), ("José", "José"), ("Z" * 39, "Z" * 39)])
def test_name_becomes_one_symmetric_line_and_back(typed, read):
    kolam = sikku.name_kolam(typed)
    assert len(kolam.loops) == 1 and kolam.rotation_order == 4
    assert sikku.read_name(kolam) == read


@pytest.mark.parametrize("name", ["", "   ", "Z" * 40, "a\x00b", "李"])
def test_names_that_do_not_fit(name):
    assert sikku.name_size(name) is None
    with pytest.raises(ValueError):
        sikku.name_kolam(name)


def test_name_format_never_changes():
    """Kolams people have printed must stay readable. If this fails, the format changed: undo that."""
    kolam = sikku.name_kolam("RAJ")
    assert (kolam.size, "".join(kolam.nodes[n] for n in sorted(kolam.nodes))) == (9, "x-xx-xxxxx|-|-x-x|xxx|||xx--x|-|x|x-x--x|-x-x---xxx|||x-|x||-||-x|xx--||||--xx|x-||-||x|-x|||xxx---x-x-|x--x-x|x|-|x--xx|||xxx|x-x-|-|xxxxx-xx-x")


def test_other_and_damaged_kolams_have_no_name():
    for seed in range(40):
        assert sikku.read_name(sikku.generate_sikku_kolam(9, "square", 5, seed)) is None
    assert sikku.read_name(sikku.generate_sikku_kolam(9, "diamond", 5, 1)) is None


def test_name_survives_a_few_mistakes_but_never_becomes_another():
    kolam, walls = sikku.name_kolam("Raj"), (sikku.CROSS, sikku.UPRIGHT, sikku.FLAT)
    for node in kolam.nodes:
        for wall in walls:
            assert sikku.read_name(sikku.Kolam(9, kolam.dots, {**kolam.nodes, node: wall})) == "RAJ"
    for seed in range(100):
        rng = random.Random(seed)
        wrong = {node: rng.choice(walls) for node in rng.sample(sorted(kolam.nodes), 10 + seed)}
        assert sikku.read_name(sikku.Kolam(9, kolam.dots, {**kolam.nodes, **wrong})) in ("RAJ", None)


@pytest.mark.parametrize("symmetry, turns, mirrors", [("quarter turns", 4, 0), ("half turn", 2, 0), ("mirror", 1, 1)])
@pytest.mark.parametrize("layout", ["diamond", "square"])
def test_every_symmetry_gives_one_line(symmetry, turns, mirrors, layout):
    for seed in range(4):
        kolam = sikku.generate_sikku_kolam(7, layout, 6, seed, symmetry)
        assert len(kolam.loops) == 1 and kolam.rotation_order % turns == 0 and kolam.mirror_lines >= mirrors
        changed = sikku.change_a_little(kolam)
        assert changed.nodes != kolam.nodes and changed.dots == kolam.dots and len(changed.loops) == 1
        assert changed.rotation_order % turns == 0 and changed.mirror_lines >= mirrors


def test_words_for_the_line_cover_every_loop():
    kolam = sikku.generate_sikku_kolam(3, "diamond", 1, seed=0)
    assert kolam.directions and all(isinstance(step, str) and step for step in kolam.directions)


def test_mirrored_twice_is_the_same():
    kolam = sikku.name_kolam("RAJ")
    assert kolam.mirrored.nodes != kolam.nodes and kolam.mirrored.mirrored.nodes == kolam.nodes


def test_official_and_rude_names_are_not_put_on_a_card():
    assert sikku.is_allowed_name("Raj") and sikku.is_allowed_name("கோலம்")
    assert not sikku.is_allowed_name("Ministry of Culture")


def test_an_even_grid_never_gives_one_line_with_a_turn():
    # The reason is in docs/method.md, and the page says so
    for size, symmetry in ((2, "quarter turns"), (2, "half turn"), (4, "quarter turns")):
        dots = sikku.dot_grid(size, "square")
        groups = sikku.node_groups(dots, size, symmetry)
        for walls in itertools.product("x|-", repeat=len(groups)):
            nodes = {}
            for group, wall in zip(groups, walls):
                sikku.put(nodes, group, wall)
            assert len(sikku.trace(dots, nodes)) > 1


@pytest.mark.parametrize("name", ["பொன்னியின் செல்வன் கோலம்", "श्रीमती लक्ष्मीबाई", "Raj 2"])
def test_long_indian_names_fit_and_every_old_card_stays_readable(name):
    assert sikku.read_name(sikku.name_kolam(name)) == sikku.clean_name(name)
    old = name[:5]  # written the older way, with 12 bits for every character
    assert sikku.read_name(sikku.name_kolam(old, block=False)) == sikku.clean_name(old)


def test_the_format_page_is_enough_to_write_a_name():
    """docs/format.md, followed step by step without the app's own code for names. Only trace() is borrowed."""
    n, bits = 9, "0" + "01111" + "01101" + "00000"  # OM
    bits += f"{random.Random('OM').getrandbits(36 - len(bits)):0{36 - len(bits)}b}"
    dots = {(x, y) for x in range(1, 2 * n, 2) for y in range(1, 2 * n, 2)}
    left = sorted((x, y) for x in range(1, 2 * n) for y in range(1, 2 * n) if (x + y) % 2)
    groups = []
    while left:
        x, y = left[0]
        groups.append([(x, y), (2 * n - y, x), (2 * n - x, 2 * n - y), (y, 2 * n - x)])
        left = [node for node in left if node not in groups[-1]]
    nodes = {}
    for x, y in (node for group in groups for node in group):
        s = (x - n) * (y - n)
        nodes[x, y] = ("-" if s >= 0 else "|") if x % 2 == 0 else ("|" if s <= 0 else "-")
    swap = {"x": "x", "|": "-", "-": "|"}
    for group, bit in zip(groups, bits):
        good = []
        for sign in "x|-":
            turned = [sign, swap[sign], sign, swap[sign]]
            if len(sikku.trace(dots, {**nodes, **dict(zip(group, turned))})) == 1:
                good.append(turned)
        assert len(good) == 2
        nodes.update(zip(group, good[int(bit)]))
    assert nodes == sikku.name_kolam("OM").nodes
    assert "".join(nodes[group[0]] for group in groups) in (Path(__file__).parent.parent / "docs" / "format.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("name", ["भारत सरकार", "இந்திய அரசு", "sh1t", "शिक्षा मंत्रालय"])
def test_offices_and_abuse_are_refused_in_other_scripts_and_spellings(name):
    assert not sikku.is_allowed_name(name)


@pytest.mark.parametrize("name", ["राज सरकार", "அரசு", "Sarkar", "R2D2", "Assisi"])
def test_family_names_stay_allowed(name):
    assert sikku.is_allowed_name(name)
