"""Draws the three sample pictures, so that their origin is known: python tools/draw_samples.py"""
import math
from pathlib import Path

import cv2
import numpy as np

ROOT, SIDE, FINE = Path(__file__).resolve().parent.parent, 1000, 4


def draw(name, curves, dots, turns):
    """curves and dots: one part of the drawing, in a circle of radius 1, repeated around the middle."""
    image = np.full((SIDE * FINE,) * 2, 255, np.uint8)
    place = lambda p: ((np.asarray(p) * 0.46 + 0.5) * SIDE * FINE).round().astype(np.int32)
    for k in range(turns):
        c, s = math.cos(2 * math.pi * k / turns), math.sin(2 * math.pi * k / turns)
        turn = np.array([[s, -c], [c, s]])
        for curve in curves:
            cv2.polylines(image, [place(curve @ turn)], False, 0, 7 * FINE)
        for dot in dots:
            cv2.circle(image, tuple(map(int, place(np.array(dot) @ turn))), 9 * FINE, 0, -1)
    cv2.imwrite(str(ROOT / f"{name} kolam.jpg"), cv2.resize(image, (SIDE, SIDE), interpolation=cv2.INTER_AREA))


def petal(start, end, width, tip=1.0):
    """A leaf shape along the x axis. tip above 1 makes the far end more pointed."""
    t = np.linspace(0, 1, 80)
    side = width * np.sin(np.pi * t ** (1 / tip)) ** 0.9
    x = start + (end - start) * t
    return np.vstack((np.c_[x, side], np.c_[x, -side][::-1]))


def ring(radius, x=0):
    a = np.linspace(0, 2 * np.pi, 200)
    return np.c_[x + radius * np.cos(a), radius * np.sin(a)]


half = np.array([[math.cos(math.pi / 8), math.sin(math.pi / 8)], [-math.sin(math.pi / 8), math.cos(math.pi / 8)]])
draw("simple", [petal(0.05, 0.62, 0.2, 1.5), ring(0.12), petal(0.66, 0.96, 0.1)], [(0.4, 0), (0.45, 0.45)], 4)
draw("lotus", [petal(0.2, 0.62, 0.15, 1.5), petal(0.3, 0.5, 0.05), petal(0.45, 0.96, 0.16, 1.5) @ half, ring(0.14)], [(0.75, 0), np.array([0.7, 0]) @ half], 8)
a = np.linspace(0, 1, 60)[:, None]
point = lambda r, degrees: np.array([r * math.cos(math.radians(degrees)), r * math.sin(math.radians(degrees))])
draw("star", [(1 - a) * point(0.95, 0) + a * point(0.95, 144), ring(0.07, 0.6), petal(0.05, 0.3, 0.07), ring(0.045, 0.99) * 0.96], [(0.6, 0), (0.75, 0.545)], 5)
