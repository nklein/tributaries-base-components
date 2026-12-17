"""A window that plots positions as dots, with optional trails.

Takes (x, y) per ID in the unit square, such as random-walk's or dots' output,
and draws each as a dot in its ID's color.
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable
from typing import Any

from ..plumbing import FactorySpec, Port, Sink, Snapshot
from .bridge import Shared, ui
from .view import DotWindow, color_for

NAME = "plot"

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "radius_px": {
            "type": "number",
            "minimum": 1,
            "maximum": 100,
            "default": 6,
            "description": "How big the dots are drawn, in pixels.",
        },
        "trail_s": {
            "type": "number",
            "minimum": 0,
            "maximum": 60,
            "default": 3,
            "description": "Seconds of each dot's recent path to draw behind it, fading as it "
            "goes back. 0 for none.",
        },
        "labels": {
            "type": "boolean",
            "default": True,
            "description": "Show each dot's ID under it.",
        },
    },
}

REFRESH_MS = 16
"""How often the window checks for a new frame."""

Positions = dict[str, tuple[float, float]]

TRAIL_END_BRIGHTNESS = 0.1
"""How bright a trail is at its oldest end, `trail_s` ago, relative to its dot."""


def trail_brightness(age_s: float, trail_s: float) -> float:
    """How bright a trail is `age_s` back: 1 at the dot, fading linearly to
    TRAIL_END_BRIGHTNESS at `trail_s` ago."""
    if trail_s <= 0:
        return 1.0
    return 1.0 - (1.0 - TRAIL_END_BRIGHTNESS) * min(max(age_s / trail_s, 0.0), 1.0)


def dimmed(color: str, brightness: float) -> str:
    """`color`, a "#rrggbb", blended toward the black background. Tk has no
    transparency, so this stands in for it."""
    channels = (int(color[i : i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(c * brightness):02x}" for c in channels)


class Trails:
    """Each ID's recent positions. An ID that leaves a frame loses its trail."""

    def __init__(self) -> None:
        self._points: dict[str, deque[tuple[float, float, float]]] = {}

    def add(self, now: float, positions: Positions) -> None:
        for gone in self._points.keys() - positions.keys():
            del self._points[gone]
        for entity_id, (x, y) in positions.items():
            self._points.setdefault(entity_id, deque()).append((now, x, y))

    def prune(self, now: float, keep_s: float) -> None:
        for points in self._points.values():
            while len(points) > 1 and points[0][0] < now - keep_s:
                points.popleft()

    def path(self, entity_id: str) -> list[tuple[float, float]]:
        return [(x, y) for _, x, y in self._points.get(entity_id, ())]

    def timed_path(self, entity_id: str) -> list[tuple[float, float, float]]:
        """The path with each point's time: (t, x, y), oldest first."""
        return list(self._points.get(entity_id, ()))

    def clear(self) -> None:
        self._points.clear()


class PlotWindow(DotWindow):
    """Runs on the Tk thread, redrawing whenever a new frame has arrived."""

    def __init__(self, title: str, frames: Shared[Positions | None], config: dict[str, Any]) -> None:
        self._frames = frames
        self._seen = -1
        self._positions: Positions | None = None
        self.trails = Trails()
        self.trail_s = 3.0
        super().__init__(title)
        self.apply(config)
        self.top.after(REFRESH_MS, self._refresh)

    def apply(self, config: dict[str, Any]) -> None:
        self.radius = float(config["radius_px"])
        self.trail_s = float(config["trail_s"])
        self.labels = bool(config["labels"])
        self.redraw()

    def clear(self) -> None:
        self.trails.clear()
        self.redraw()

    def _refresh(self) -> None:
        version, positions = self._frames.get()
        now = time.monotonic()
        changed = version != self._seen
        if changed:
            self._seen = version
            self._positions = positions
            if positions is not None:
                self.trails.add(now, positions)
        if changed or self.trail_s > 0:  # trails shrink even when nothing moves
            self.trails.prune(now, self.trail_s)
            self.redraw()
        self.top.after(REFRESH_MS, self._refresh)

    def redraw(self) -> None:
        self.canvas.delete("all")
        if self._positions is None:
            self.draw_hint("waiting for frames")
            return
        if self.trail_s > 0:
            now = time.monotonic()
            for entity_id in self._positions:
                color = color_for(entity_id)
                path = self.trails.timed_path(entity_id)
                # One line per step, each as bright as its middle's age.
                for (t0, x0, y0), (t1, x1, y1) in zip(path, path[1:]):
                    fill = dimmed(color, trail_brightness(now - (t0 + t1) / 2, self.trail_s))
                    self.canvas.create_line(*self.pixels(x0, y0), *self.pixels(x1, y1), fill=fill, width=2)
        for entity_id, (x, y) in sorted(self._positions.items()):
            self.draw_dot(entity_id, x, y)


class Plot(Sink):
    """Hands each frame to the window. While paused, no frames arrive, so the
    plot holds still."""

    def __init__(self) -> None:
        super().__init__()
        self._frames: Shared[Positions | None] = Shared(None)
        self._window: PlotWindow | None = None
        self._ui = ui()
        self._ui.call_soon(self._open)

    def _with_window(self, fn: Callable[[PlotWindow], object]) -> None:
        """Run `fn` on the window, on the Tk thread, once the window exists."""
        self._ui.call_soon(lambda: self._window is not None and fn(self._window))

    def _open(self) -> None:
        self._window = PlotWindow(self.instance_id or NAME, self._frames, self.config)

    def configure(self, config: dict[str, Any]) -> None:
        super().configure(config)
        self._with_window(lambda w: w.apply(config))

    def reset(self) -> None:
        self._with_window(lambda w: w.clear())

    def consume(self, frame: Snapshot) -> None:
        positions: Positions = {}
        for key, values in frame.entries.items():
            if isinstance(key, str):
                positions[key] = (values[0], values[1])
        self._frames.set(positions)

    def close(self) -> None:
        self._with_window(lambda w: w.close())


def factories() -> list[FactorySpec]:
    return [
        FactorySpec(
            name=NAME,
            description="Plots (x, y) per ID as dots in a window of its own, such as random-walk's or "
            "dots' output. The unit square's origin is at the top left, and the window's longer "
            "side spans 0 to 1.",
            behavior=Plot,
            input=Port("single", 2),
            config_schema=SCHEMA,
        )
    ]
