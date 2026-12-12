"""Running Tk alongside the asyncio thread that serves gRPC.

Tk must run on the main thread (macOS insists), and its widgets may be touched
only from that thread. The plumbing, and so every behavior method, runs on the
asyncio thread. So:

- A behavior hands Tk work with `ui().call_soon(fn)`. Tk runs it within a few
  milliseconds.
- Data crosses between the threads in `Shared` slots: one side overwrites, the
  other reads the latest when it's ready. Neither ever waits for the other.
"""

from __future__ import annotations

import logging
import os
import queue
import sys
import threading
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from typing import Generic, TypeVar

log = logging.getLogger(__name__)

POLL_MS = 10
"""How often Tk checks for work from the asyncio thread."""

T = TypeVar("T")


class TkBridge:
    """Runs callables on the Tk thread. Any thread may call `call_soon`."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self._queue: queue.SimpleQueue[Callable[[], object]] = queue.SimpleQueue()
        root.after(POLL_MS, self._drain)

    def call_soon(self, fn: Callable[[], object]) -> None:
        self._queue.put(fn)

    def _drain(self) -> None:
        while True:
            try:
                fn = self._queue.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except Exception:
                log.exception("Window update failed")
        self.root.after(POLL_MS, self._drain)


_current: TkBridge | None = None


def install(root: tk.Tk) -> TkBridge:
    """Make the bridge that GUI behaviors use. Call on the Tk thread."""
    global _current
    _current = TkBridge(root)
    return _current


def ui() -> TkBridge:
    """The bridge to the Tk thread."""
    if _current is None:
        raise RuntimeError("No Tk bridge: GUI components run only under tributaries-gui")
    return _current


class Shared(Generic[T]):
    """One slot shared between threads. `set` overwrites; `get` returns the
    latest value with a version number that goes up with every `set`, so a
    reader can tell whether anything changed."""

    def __init__(self, value: T) -> None:
        self._lock = threading.Lock()
        self._value = value
        self._version = 0

    def set(self, value: T) -> None:
        with self._lock:
            self._value = value
            self._version += 1

    def get(self) -> tuple[int, T]:
        with self._lock:
            return self._version, self._value


def fix_tcl_library() -> None:
    """Point Tk at its scripts if it can't find them itself.

    uv's Python builds look for Tcl's library inside the virtual environment
    instead of where Python is installed, so `tk.Tk()` fails with "Can't find a
    usable init.tcl". Setting TCL_LIBRARY and TK_LIBRARY to the installed copies
    fixes that. Variables already set are left alone.
    """
    lib = Path(sys.base_prefix) / "lib"
    for var, pattern, marker in (("TCL_LIBRARY", "tcl8*", "init.tcl"), ("TK_LIBRARY", "tk8*", "tk.tcl")):
        if var in os.environ:
            continue
        found = sorted(p for p in lib.glob(pattern) if (p / marker).exists())
        if found:
            os.environ[var] = str(found[-1])
