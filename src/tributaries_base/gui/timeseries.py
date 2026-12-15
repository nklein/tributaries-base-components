"""A window that graphs one number per ID over time, as a line in the ID's color.

Points are placed at the time each frame arrived, and the graph scrolls so the
right edge is now. An ID that leaves the frame ends its line there; if it comes
back, a new line starts, so a gap shows where it was missing.
"""

from __future__ import annotations

import math
import time
from collections import deque
from collections.abc import Callable
from typing import Any

from ..plumbing import FactorySpec, Port, Sink, Snapshot, variant_name
from .bridge import Shared, ui
from .view import HINT_COLOR, DotWindow, color_for

NAME = "timeseries"

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "window_s": {
            "type": "number",
            "minimum": 1,
            "maximum": 3600,
            "default": 60,
            "description": "How many seconds of history the graph shows.",
        },
        "y_min": {
            "type": ["number", "null"],
            "default": None,
            "description": "The bottom of the y axis. Null to fit the data.",
        },
        "y_max": {
            "type": ["number", "null"],
            "default": None,
            "description": "The top of the y axis. Null to fit the data.",
        },
        "line_px": {
            "type": "number",
            "minimum": 1,
            "maximum": 20,
            "default": 2,
            "description": "Line width, in pixels.",
        },
        "labels": {
            "type": "boolean",
            "default": True,
            "description": "Show each ID at the right end of its line.",
        },
    },
}

REFRESH_MS = 33
"""How often the window redraws. The graph scrolls even when no frames arrive."""

SHRINK_S = 3.0
"""Time constant for a fitted axis to shrink back once large values scroll off.
It grows at once."""

MARGIN_LEFT, MARGIN_RIGHT, MARGIN_TOP, MARGIN_BOTTOM = 56, 48, 12, 24

Values = dict[str, float]
Segment = deque[tuple[float, float]]


class History:
    """Each ID's recent (time, value) points, split into segments wherever the
    ID was missing from a frame."""

    def __init__(self) -> None:
        self._segments: dict[str, list[Segment]] = {}
        self._open: set[str] = set()

    def add(self, now: float, values: Values) -> None:
        for entity_id, value in values.items():
            segments = self._segments.setdefault(entity_id, [])
            if entity_id not in self._open or not segments:
                segments.append(deque())
            segments[-1].append((now, value))
        self._open = set(values)

    def prune(self, now: float, keep_s: float) -> None:
        cutoff = now - keep_s
        for entity_id in list(self._segments):
            kept = []
            for segment in self._segments[entity_id]:
                # Keep one point before the cutoff, so the line runs to the left edge.
                while len(segment) > 1 and segment[1][0] < cutoff:
                    segment.popleft()
                if segment and (len(segment) > 1 or segment[0][0] >= cutoff):
                    kept.append(segment)
            if kept:
                self._segments[entity_id] = kept
            else:
                del self._segments[entity_id]
                self._open.discard(entity_id)

    def segments(self, entity_id: str) -> list[list[tuple[float, float]]]:
        return [list(s) for s in self._segments.get(entity_id, [])]

    def ids(self) -> list[str]:
        return sorted(self._segments)

    def is_open(self, entity_id: str) -> bool:
        return entity_id in self._open

    def value_range(self) -> tuple[float, float] | None:
        values = [v for segs in self._segments.values() for s in segs for _, v in s]
        return (min(values), max(values)) if values else None

    def clear(self) -> None:
        self._segments.clear()
        self._open.clear()


class AxisFit:
    """A y range that fits the data: it grows at once to take in new values and
    shrinks back slowly, so the lines don't jump about."""

    def __init__(self) -> None:
        self.lo: float | None = None
        self.hi: float | None = None

    def update(self, data: tuple[float, float], dt: float) -> tuple[float, float]:
        lo, hi = data
        if self.lo is None or self.hi is None:
            self.lo, self.hi = lo, hi
        else:
            k = 1 - math.exp(-max(0.0, dt) / SHRINK_S)
            self.lo = lo if lo < self.lo else self.lo + (lo - self.lo) * k
            self.hi = hi if hi > self.hi else self.hi + (hi - self.hi) * k
        return self.lo, self.hi

    def clear(self) -> None:
        self.lo = self.hi = None


def y_range(fit_lo: float, fit_hi: float, y_min: float | None, y_max: float | None) -> tuple[float, float]:
    """The axis to draw: the configured ends, the fitted ones padded by 5%
    where not configured, and never empty."""
    pad = 0.05 * (fit_hi - fit_lo)
    lo = y_min if y_min is not None else fit_lo - pad
    hi = y_max if y_max is not None else fit_hi + pad
    if hi > lo:
        return lo, hi
    # Flat data, or data entirely beyond a configured end. (Configure refuses
    # y_min >= y_max, so both ends can't be configured here.)
    if y_min is not None:
        return lo, lo + max(abs(lo), 1.0)
    if y_max is not None:
        return hi - max(abs(hi), 1.0), hi
    half = 0.5 * max(abs(lo), 1.0)
    return lo - half, lo + half


def nice_ticks(lo: float, hi: float, count: int = 5) -> list[float]:
    """Round-numbered ticks between lo and hi, about `count` of them."""
    if hi <= lo:
        return [lo]
    raw = (hi - lo) / max(1, count)
    magnitude = 10 ** math.floor(math.log10(raw))
    step = next(m * magnitude for m in (1, 2, 5, 10) if m * magnitude >= raw)
    first = math.ceil(lo / step) * step
    return [first + i * step for i in range(int((hi - first) / step + 1e-9) + 1)]


LABEL_SPACING_PX = 14


def spread(labels: list[tuple[float, float, str]], gap: float) -> list[tuple[float, float, str]]:
    """(y, x, text) labels moved apart vertically so that none are closer than
    `gap`, keeping their order and staying centered on where they were."""
    ordered = sorted(labels)
    placed: list[tuple[float, float, str]] = []
    for y, x, text in ordered:
        if placed and y < placed[-1][0] + gap:
            y = placed[-1][0] + gap
        placed.append((y, x, text))
    if placed:
        # Shift the stack back up by the average distance its labels were pushed down.
        drift = (sum(p[0] for p in placed) - sum(o[0] for o in ordered)) / len(placed)
        placed = [(y - drift, x, text) for y, x, text in placed]
    return placed


def tick_label(v: float) -> str:
    if v != 0 and (abs(v) >= 1e5 or abs(v) < 1e-3):
        return f"{v:.2g}"
    return f"{v:.6g}"


class TimeseriesWindow(DotWindow):
    """Runs on the Tk thread: takes in new frames and redraws on a timer."""

    def __init__(self, title: str, frames: Shared[Values | None], config: dict[str, Any]) -> None:
        self._frames = frames
        self._seen = -1
        self._started = False
        self._last_tick: float | None = None
        self.history = History()
        self.fit = AxisFit()
        self.config = config
        super().__init__(title, width=720, height=360)
        self.top.after(REFRESH_MS, self._refresh)

    def apply(self, config: dict[str, Any]) -> None:
        self.config = config
        self.redraw()

    def clear(self) -> None:
        self.history.clear()
        self.fit.clear()
        self._started = False
        self.redraw()

    def _refresh(self) -> None:
        version, values = self._frames.get()
        now = time.monotonic()
        if version != self._seen:
            self._seen = version
            if values is not None:
                self._started = True
                self.history.add(now, values)
        self.history.prune(now, float(self.config["window_s"]))
        dt = now - self._last_tick if self._last_tick is not None else 0.0
        self._last_tick = now
        data = self.history.value_range()
        if data is not None:
            self.fit.update(data, dt)
        self.redraw(now)
        self.top.after(REFRESH_MS, self._refresh)

    def redraw(self, now: float | None = None) -> None:
        self.canvas.delete("all")
        if not self._started:
            self.draw_hint("waiting for frames")
            return
        if self.fit.lo is None or self.fit.hi is None:
            self.draw_hint("nothing to show")
            return
        now = time.monotonic() if now is None else now
        width, height = self.size
        left, right = MARGIN_LEFT, max(MARGIN_LEFT + 1, width - MARGIN_RIGHT)
        top, bottom = MARGIN_TOP, max(MARGIN_TOP + 1, height - MARGIN_BOTTOM)
        window_s = float(self.config["window_s"])
        lo, hi = y_range(self.fit.lo, self.fit.hi, self.config["y_min"], self.config["y_max"])

        def px(t: float, v: float) -> tuple[float, float]:
            x = right - (now - t) / window_s * (right - left)
            y = bottom - (v - lo) / (hi - lo) * (bottom - top)
            return x, y

        font = ("TkDefaultFont", 10)
        for v in nice_ticks(lo, hi):
            _, y = px(now, v)
            self.canvas.create_line(left, y, right, y, fill="gray20")
            self.canvas.create_text(left - 6, y, text=tick_label(v), fill=HINT_COLOR, anchor="e", font=font)
        self.canvas.create_line(left, bottom, right, bottom, fill="gray40")
        self.canvas.create_text(left, bottom + 4, text=f"−{window_s:g} s", fill=HINT_COLOR, anchor="nw", font=font)
        self.canvas.create_text(right, bottom + 4, text="now", fill=HINT_COLOR, anchor="ne", font=font)

        line_px = float(self.config["line_px"])
        labels: list[tuple[float, float, str]] = []
        for entity_id in self.history.ids():
            color = color_for(entity_id)
            segments = self.history.segments(entity_id)
            for segment in segments:
                points = [c for t, v in segment for c in px(max(t, now - window_s), v)]
                if len(points) >= 4:
                    self.canvas.create_line(*points, fill=color, width=line_px)
                elif points:
                    x, y = points
                    r = line_px
                    self.canvas.create_oval(x - r, y - r, x + r, y + r, fill=color, outline="")
            if self.config["labels"] and self.history.is_open(entity_id) and segments:
                x, y = px(*segments[-1][-1])
                labels.append((y, x, entity_id))
        for y, x, entity_id in spread(labels, LABEL_SPACING_PX):
            self.canvas.create_text(x + 6, y, text=entity_id, fill=color_for(entity_id), anchor="w", font=font)


class Timeseries(Sink):
    """Hands each frame to the window. While paused, no frames arrive, so the
    lines stop and scroll off to the left."""

    def __init__(self) -> None:
        super().__init__()
        self._frames: Shared[Values | None] = Shared(None)
        self._window: TimeseriesWindow | None = None
        self._ui = ui()
        self._ui.call_soon(self._open)

    def _with_window(self, fn: Callable[[TimeseriesWindow], object]) -> None:
        """Run `fn` on the window, on the Tk thread, once the window exists."""
        self._ui.call_soon(lambda: self._window is not None and fn(self._window))

    def _open(self) -> None:
        self._window = TimeseriesWindow(self.instance_id or NAME, self._frames, self.config)

    def configure(self, config: dict[str, Any]) -> None:
        y_min, y_max = config["y_min"], config["y_max"]
        if y_min is not None and y_max is not None and y_min >= y_max:
            raise ValueError("y_min must be less than y_max")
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
            description="Graphs one number per ID over time, as a line in the ID's color, in a window "
            "of its own that scrolls over the last `window_s` seconds.",
            behavior=Timeseries,
            input=Port("single", 1),
            config_schema=SCHEMA,
        )
    ]
