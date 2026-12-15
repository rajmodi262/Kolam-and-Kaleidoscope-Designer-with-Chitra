import sys
from pathlib import Path

import numpy as np
import pytest
from scipy.ndimage import label

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import sikku


@pytest.mark.parametrize("layout", ["diamond", "square"])
@pytest.mark.parametrize("size", [3, 5, 7, 9, 11])
def test_one_unbroken_line_at_every_complexity(size, layout):
    for complexity in (1, 5, 10):
        for seed in range(4):
            points, dots, loops = sikku.generate_sikku_kolam(size, layout, complexity, seed)
            assert loops == 1
            assert dots == (size ** 2 if layout == "square" else (size ** 2 + 1) // 2)
            assert np.isfinite(points).all()


@pytest.mark.parametrize("layout", ["diamond", "square"])
def test_line_encloses_every_dot_without_touching_it(layout):
    size, scale = 5, 50
    points, count, _ = sikku.generate_sikku_kolam(size, layout, 3, seed=2)
    disc = count * 36
    line, dots = points[:-disc], points[-disc::36]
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
    assert len({sikku.generate_sikku_kolam(7)[0].tobytes() for _ in range(5)}) > 1
