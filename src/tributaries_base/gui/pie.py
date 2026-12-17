"""A window that shows the latest number per ID as a pie chart, one slice per ID
in the ID's color.

Slices are in ID order, so they don't change places as values change, and they
ease toward their new sizes. Negative values count as 0.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from typing import Any

from ..plumbing import FactorySpec, Port, Sink, Snapshot, variant_name
from .bridge import Shared, ui
from .view import HINT_COLOR, DotWindow, color_for

NAME = "pie"

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "smooth_s": {
            "type": "number",
            "minimum": 0,
            "maximum": 10,
            "default": 0.3,
            "description": "Time constant, in seconds, for slices easing to new sizes. 0 to jump.",
        },
        "labels": {
            "type": "boolean",
            "default": True,
            "description": "Show each slice's ID and percentage.",
        },
        "total": {
            "type": "boolean",
            "default": True,
            "description": "Show the total of every value.",
        },
    },
}

REFRESH_MS = 16

GONE = 1e-3
"""A slice that has eased below this share, with its ID gone, is removed."""

LABEL_COLOR = "#111111"
"""ID colors are bright, so labels on slices are nearly black."""

Values = dict[str, float]


class Slices:
    """Each ID's displayed share, easing toward its share of the latest frame."""

    def __init__(self) -> None:
        self.shown: dict[str, float] = {}
        self.target: dict[str, float] = {}
        self.total = 0.0

    def set(self, values: Values) -> None:
        clipped = {k: max(0.0, v) for k, v in values.items()}
        self.total = sum(clipped.values())
        self.target = {k: v / self.total for k, v in clipped.items()} if self.total > 0 else {}
        for k in self.target:
            self.shown.setdefault(k, 0.0)

    def ease(self, dt: float, smooth_s: float) -> None:
        k = 1.0 if smooth_s <= 0 else 1 - math.exp(-max(0.0, dt) / smooth_s)
        for entity_id in list(self.shown):
            goal = self.target.get(entity_id, 0.0)
            self.shown[entity_id] += (goal - self.shown[entity_id]) * k
            if entity_id not in self.target and self.shown[entity_id] < GONE:
                del self.shown[entity_id]

    def angles(self) -> list[tuple[str, float, float]]:
        """(id, start, extent) per slice in degrees, clockwise from 12 o'clock,
        in ID order. Extents add up to 360 when anything is shown."""
        total = sum(self.shown.values())
        if total <= 0:
            return []
        out, start = [], 0.0
        for entity_id in sorted(self.shown):
            extent = 360.0 * self.shown[entity_id] / total
            out.append((entity_id, start, extent))
            start += extent
        return out

    def clear(self) -> None:
        self.shown.clear()
        self.target.clear()
        self.total = 0.0


class PieWindow(DotWindow):
    """Runs on the Tk thread: takes in new frames and redraws while slices move."""

    def __init__(self, title: str, frames: Shared[Values | None], config: dict[str, Any]) -> None:
        self._frames = frames
        self._seen = -1
        self._started = False
        self._last_tick: float | None = None
        self.slices = Slices()
        self.config = config
        super().__init__(title, width=480, height=480)
        self.top.after(REFRESH_MS, self._refresh)

    def apply(self, config: dict[str, Any]) -> None:
        self.config = config
        self.redraw()

    def clear(self) -> None:
        self.slices.clear()
        self._started = False
        self.redraw()

    def _refresh(self) -> None:
        version, values = self._frames.get()
        now = time.monotonic()
        if version != self._seen:
            self._seen = version
            if values is not None:
                self._started = True
                self.slices.set(values)
        dt = now - self._last_tick if self._last_tick is not None else 0.0
        self._last_tick = now
        self.slices.ease(dt, float(self.config["smooth_s"]))
        self.redraw()
        self.top.after(REFRESH_MS, self._refresh)

    def redraw(self) -> None:
        self.canvas.delete("all")
        if not self._started:
            self.draw_hint("waiting for frames")
            return
        angles = self.slices.angles()
        if not angles:
            self.draw_hint("nothing to show")
            return
        width, height = self.size
        cx, cy = width / 2, height / 2
        r = max(1.0, min(width, height) / 2 - 28)
        box = (cx - r, cy - r, cx + r, cy + r)
        font = ("TkDefaultFont", 11)
        for entity_id, start, extent in angles:
            color = color_for(entity_id)
            if extent >= 359.99:
                self.canvas.create_oval(*box, fill=color, outline="")
            elif extent > 0:
                # Tk measures counterclockwise from 3 o'clock.
                self.canvas.create_arc(
                    *box, start=90 - start, extent=-extent, fill=color, outline="black", style="pieslice"
                )
        if self.config["labels"]:
            for entity_id, start, extent in angles:
                if extent < 12:
                    continue  # too thin to label
                mid = math.radians(start + extent / 2)
                lx, ly = cx + 0.62 * r * math.sin(mid), cy - 0.62 * r * math.cos(mid)
                text = f"{entity_id}\n{extent / 3.6:.0f}%"
                self.canvas.create_text(lx, ly, text=text, fill=LABEL_COLOR, justify="center", font=font)
        if self.config["total"]:
            self.canvas.create_text(
                8, 8, text=f"total {self.slices.total:.6g}", fill=HINT_COLOR, anchor="nw", font=font
            )


class Pie(Sink):
    """Hands each frame to the window. While paused, no frames arrive, so the
    pie holds still."""

    def __init__(self) -> None:
        super().__init__()
        self._frames: Shared[Values | None] = Shared(None)
        self._window: PieWindow | None = None
        self._ui = ui()
        self._ui.call_soon(self._open)

    def _with_window(self, fn: Callable[[PieWindow], object]) -> None:
        """Run `fn` on the window, on the Tk thread, once the window exists."""
        self._ui.call_soon(lambda: self._window is not None and fn(self._window))

    def _open(self) -> None:
        self._window = PieWindow(self.instance_id or NAME, self._frames, self.config)

    def configure(self, config: dict[str, Any]) -> None:
        super().configure(config)
        self._with_window(lambda w: w.apply(config))

    def reset(self) -> None:
        self._with_window(lambda w: w.clear())

    def consume(self, frame: Snapshot) -> None:
        self._frames.set({key: values[0] for key, values in frame.entries.items() if isinstance(key, str)})

    def close(self) -> None:
        self._with_window(lambda w: w.close())


def factories() -> list[FactorySpec]:
    return [
        FactorySpec(
            name=variant_name(NAME, "single", 1),
            description="Shows the latest number per ID as a pie chart, one slice per ID in the ID's "
            "color, in a window of its own. Negative values count as 0.",
            behavior=Pie,
            input=Port("single", 1),
            config_schema=SCHEMA,
        )
    ]
