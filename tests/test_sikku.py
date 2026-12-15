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
    line, dots = kolam.line_points, kolam.points[len(kolam.line_points)::36]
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
    for key in ("Connected Components", "Endpoints", "T-junctions", "Crossings", "Euler Characteristic", "Number of Cycles"):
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


@pytest.mark.parametrize("name", ["", "   ", "Raj 🎉", "Z" * 40, "a\x00b", "李"])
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
    kolam = sikku.name_kolam("Raj")
    for node, wall in kolam.nodes.items():
        for other in {sikku.CROSS, sikku.UPRIGHT, sikku.FLAT} - {wall}:
            assert sikku.read_name(sikku.Kolam(9, kolam.dots, {**kolam.nodes, node: other})) is None
