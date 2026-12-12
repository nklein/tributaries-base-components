"""Drawing dots at unit-square coordinates in a window.

Coordinates run from the top-left corner, with x to the right and y down, and
the window's longer side spans 0 to 1: pixel (px, py) is the point
(px / s, py / s), where s = max(width, height). Resizing never changes a point's
coordinates, only where it's drawn: changing the longer side moves every point on
screen in proportion, and changing only the shorter side shows more or less of
the square, which can leave some points off the edge.
"""

from __future__ import annotations

import colorsys
import tkinter as tk
import zlib

BACKGROUND = "black"
HINT_COLOR = "gray50"


def scale(width: int, height: int) -> float:
    """Pixels per unit."""
    return float(max(width, height, 1))


def to_pixels(x: float, y: float, width: int, height: int) -> tuple[float, float]:
    s = scale(width, height)
    return x * s, y * s


def to_unit(px: float, py: float, width: int, height: int) -> tuple[float, float]:
    s = scale(width, height)
    return px / s, py / s


def color_for(entity_id: str) -> str:
    """An ID's color, the same in every Tributaries component that draws IDs
    (see "Colors" in tributaries-proto's README): in HSV, the hue is the CRC-32
    of the ID's UTF-8 bytes, mod 360 degrees, with saturation 0.65 and value
    0.95. "d1" is hue 22°, #f28f55."""
    hue = (zlib.crc32(entity_id.encode()) % 360) / 360
    r, g, b = colorsys.hsv_to_rgb(hue, 0.65, 0.95)
    return f"#{round(r * 255):02x}{round(g * 255):02x}{round(b * 255):02x}"


class DotWindow:
    """A window with a black canvas, for drawing labeled dots. Subclasses draw
    in `redraw`, which runs whenever the window changes size.

    It has no close button: the control plane decides when an instance goes.
    """

    def __init__(self, title: str, width: int = 600, height: int = 600) -> None:
        self.top = tk.Toplevel()
        self.top.title(title)
        self.top.geometry(f"{width}x{height}")
        self.top.protocol("WM_DELETE_WINDOW", lambda: None)
        self.canvas = tk.Canvas(self.top, background=BACKGROUND, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _: self.redraw())
        self.radius = 8.0
        self.labels = True
        # A window opened by a process in the background appears behind the
        # others; float it to the top for a moment so it shows.
        self.top.lift()
        self.top.attributes("-topmost", True)
        self.top.after(500, lambda: self.top.attributes("-topmost", False))

    @property
    def size(self) -> tuple[int, int]:
        return self.canvas.winfo_width(), self.canvas.winfo_height()

    def pixels(self, x: float, y: float) -> tuple[float, float]:
        return to_pixels(x, y, *self.size)

    def unit(self, px: float, py: float) -> tuple[float, float]:
        return to_unit(px, py, *self.size)

    def draw_dot(self, entity_id: str, x: float, y: float) -> None:
        px, py = self.pixels(x, y)
        r = self.radius
        color = color_for(entity_id)
        self.canvas.create_oval(px - r, py - r, px + r, py + r, fill=color, outline="")
        if self.labels:
            self.canvas.create_text(px, py + r + 2, text=entity_id, fill=HINT_COLOR, anchor="n", font=("TkDefaultFont", 10))

    def draw_hint(self, text: str) -> None:
        width, height = self.size
        self.canvas.create_text(width / 2, height / 2, text=text, fill=HINT_COLOR, font=("TkDefaultFont", 12))

    def redraw(self) -> None:
        raise NotImplementedError

    def close(self) -> None:
        self.top.destroy()
