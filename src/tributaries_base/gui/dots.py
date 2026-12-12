"""Dots you draw with the mouse, as a source of positions.

Click empty space to add a dot, drag one to move it, and right-click or
Control-click one to delete it. (Not double-click: clicking a dot and quickly
grabbing it again would delete it.) Positions are in the unit
square, like random-walk's, so it can stand in for the walkers.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import tkinter as tk

from ..plumbing import Entries, FactorySpec, Key, Port, Source, Values
from .bridge import Shared, ui
from .view import DotWindow

NAME = "dots"

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "rate_hz": {
            "type": "number",
            "exclusiveMinimum": 0,
            "maximum": 1000,
            "default": 30,
            "description": "Frames per second.",
        },
        "radius_px": {
            "type": "number",
            "minimum": 2,
            "maximum": 100,
            "default": 10,
            "description": "How big the dots are drawn, in pixels. Clicking within this distance grabs one.",
        },
    },
}

HINT = "click to add a dot · drag to move it · right-click to delete it"

Positions = dict[str, tuple[float, float]]


class DotsModel:
    """The dots, by ID ("d1", "d2", ...). IDs are never reused, even after a
    clear, so a new dot is always a new entity."""

    def __init__(self) -> None:
        self._dots: Positions = {}
        self._next = 1

    def add(self, x: float, y: float) -> str:
        dot_id = f"d{self._next}"
        self._next += 1
        self._dots[dot_id] = (x, y)
        return dot_id

    def move(self, dot_id: str, x: float, y: float) -> None:
        if dot_id in self._dots:
            self._dots[dot_id] = (x, y)

    def remove(self, dot_id: str) -> None:
        self._dots.pop(dot_id, None)

    def clear(self) -> None:
        self._dots.clear()

    def positions(self) -> Positions:
        return dict(self._dots)

    def hit(self, x: float, y: float, radius: float) -> str | None:
        """The dot within `radius` of (x, y), preferring the newest, which is
        drawn on top."""
        for dot_id, (dx, dy) in reversed(self._dots.items()):
            if (dx - x) ** 2 + (dy - y) ** 2 <= radius**2:
                return dot_id
        return None


class DotsWindow(DotWindow):
    """The editor. Runs on the Tk thread, and calls `publish` with every dot's
    position after each change."""

    def __init__(self, title: str, publish: Callable[[Positions], None], radius: float) -> None:
        self.model = DotsModel()
        self._publish = publish
        self._dragging: str | None = None
        super().__init__(title)
        self.radius = radius
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", lambda _: self._stop_dragging())
        # Right-click is Button-2 on macOS and Button-3 elsewhere.
        for gesture in ("<Button-2>", "<Button-3>", "<Control-Button-1>"):
            self.canvas.bind(gesture, self._delete)

    def _grab_radius(self) -> float:
        return self.radius / max(*self.size, 1)

    def _press(self, event: tk.Event) -> None:
        x, y = self.unit(event.x, event.y)
        self._dragging = self.model.hit(x, y, self._grab_radius()) or self.model.add(x, y)
        self._changed()

    def _drag(self, event: tk.Event) -> None:
        if self._dragging is not None:
            self.model.move(self._dragging, *self.unit(event.x, event.y))
            self._changed()

    def _stop_dragging(self) -> None:
        self._dragging = None

    def _delete(self, event: tk.Event) -> str:
        x, y = self.unit(event.x, event.y)
        dot_id = self.model.hit(x, y, self._grab_radius())
        if dot_id is not None:
            self.model.remove(dot_id)
            self._dragging = None
            self._changed()
        return "break"  # don't also treat it as a press

    def clear(self) -> None:
        self.model.clear()
        self._changed()

    def set_radius(self, radius: float) -> None:
        self.radius = radius
        self.redraw()

    def _changed(self) -> None:
        self._publish(self.model.positions())
        self.redraw()

    def redraw(self) -> None:
        self.canvas.delete("all")
        positions = self.model.positions()
        if not positions:
            self.draw_hint(HINT)
        for dot_id, (x, y) in positions.items():
            self.draw_dot(dot_id, x, y)


class Dots(Source):
    """Emits every dot's position on each tick. The window is the only way to
    change them; `reset` deletes them all."""

    def __init__(self) -> None:
        super().__init__()
        self._positions: Shared[Positions] = Shared({})
        self._window: DotsWindow | None = None
        self._ui = ui()
        self._ui.call_soon(self._open)

    def _with_window(self, fn: Callable[[DotsWindow], object]) -> None:
        """Run `fn` on the window, on the Tk thread, once the window exists."""
        self._ui.call_soon(lambda: self._window is not None and fn(self._window))

    def _open(self) -> None:
        self._window = DotsWindow(self.instance_id or NAME, self._positions.set, float(self.config["radius_px"]))

    def configure(self, config: dict[str, Any]) -> None:
        super().configure(config)
        radius = float(config["radius_px"])
        self._with_window(lambda w: w.set_radius(radius))

    def reset(self) -> None:
        self._positions.set({})
        self._with_window(lambda w: w.clear())

    def produce(self, now: float) -> Entries:
        _, positions = self._positions.get()
        entries: dict[Key, Values] = {dot_id: xy for dot_id, xy in positions.items()}
        return entries

    def close(self) -> None:
        self._with_window(lambda w: w.close())


def factories() -> list[FactorySpec]:
    return [
        FactorySpec(
            name=NAME,
            description="Dots you add, drag, and delete with the mouse, in a window of their own. "
            "Emits (x, y) per dot in the unit square, origin at the top left.",
            behavior=Dots,
            output=Port("single", 2),
            config_schema=SCHEMA,
        )
    ]
