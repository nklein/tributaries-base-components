"""A real Tk root and bridge for the window tests, skipped where Tk can't run."""

from __future__ import annotations

import time
import tkinter as tk
from collections.abc import Callable, Iterator

import pytest

from tributaries_base.gui import bridge


@pytest.fixture(scope="session")
def tk_root() -> Iterator[tk.Tk]:
    bridge.fix_tcl_library()
    try:
        root = tk.Tk()
    except tk.TclError as e:
        pytest.skip(f"Tk can't run here: {e}")
    root.withdraw()
    bridge.install(root)
    yield root
    root.destroy()


@pytest.fixture
def pump(tk_root: tk.Tk) -> Callable[..., bool]:
    """Run Tk's event loop until `condition()` holds, for up to `seconds`."""

    def run(condition: Callable[[], object] = lambda: False, seconds: float = 2.0) -> bool:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            tk_root.update()
            if condition():
                return True
            time.sleep(0.005)
        return bool(condition())

    return run
