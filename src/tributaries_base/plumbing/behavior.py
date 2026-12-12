"""Base classes for what a component instance does.

Subclass Source, Adapter, Model, or Sink. The plumbing calls these methods from
one asyncio event loop, never concurrently, so they need no locks. They must be
quick and must not block: a slow `step` delays every instance in the process.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import Any, ClassVar

from .types import Entries, Snapshot

DEFAULT_RATE_HZ = 30.0


class Behavior(ABC):
    """What one instance does. The plumbing makes one per instance."""

    clocked: ClassVar[bool]
    """True to step on a clock (sources, models); False to step on new input."""

    def __init__(self) -> None:
        self.config: dict[str, Any] = {}
        self.instance_id = ""
        """The instance's ID, set by the plumbing before `configure` is first called."""

    def configure(self, config: dict[str, Any]) -> None:
        """Take a new configuration, already checked against the schema and
        with defaults filled in. Raise ValueError to reject it; check
        everything before changing anything, so a rejection leaves the old
        configuration in effect."""
        self.config = config

    def reset(self) -> None:
        """Clear internal state, such as positions or phases."""

    def close(self) -> None:
        """The instance is exiting: free anything outside Python's reach, such
        as a window. Called once, after the Exit response has gone out."""

    def period(self) -> float:
        """Seconds between steps, for clocked behaviors. Reads `rate_hz` from
        the configuration if there is one."""
        return 1.0 / float(self.config.get("rate_hz", DEFAULT_RATE_HZ))

    @abstractmethod
    def step(self, now: float, inputs: Sequence[Snapshot | None]) -> Entries | None:
        """Compute one step. `inputs` holds the latest frame from each
        upstream, in Connect order, or None for an upstream that hasn't sent
        one yet. Return the output entries, or None to emit nothing."""

    def output_time(self, now: float, inputs: Sequence[Snapshot | None]) -> float:
        """When the output of this step was true. Input-driven behaviors pass
        on their newest input's time; clocked ones use `now`."""
        if self.clocked:
            return now
        times = [s.time for s in inputs if s is not None]
        return max(times) if times else now


class Source(Behavior):
    """Makes frames on a clock from nothing, such as a camera or a simulation."""

    clocked = True

    @abstractmethod
    def produce(self, now: float) -> Entries:
        """Return every entry that exists now."""

    def step(self, now: float, inputs: Sequence[Snapshot | None]) -> Entries | None:
        return self.produce(now)


class Model(Behavior):
    """Steps on its own clock, using whatever input is latest."""

    clocked = True

    @abstractmethod
    def advance(self, now: float, inputs: Sequence[Snapshot | None]) -> Entries:
        """Advance one time step and return every entry that exists now."""

    def step(self, now: float, inputs: Sequence[Snapshot | None]) -> Entries | None:
        return self.advance(now, inputs)


class Adapter(Behavior):
    """Turns each new input frame into an output frame. One upstream."""

    clocked = False

    @abstractmethod
    def transform(self, frame: Snapshot) -> Entries:
        """Return the output entries for this input frame."""

    def step(self, now: float, inputs: Sequence[Snapshot | None]) -> Entries | None:
        frame = inputs[0] if inputs else None
        return None if frame is None else self.transform(frame)


class Sink(Behavior):
    """Consumes each new input frame and outputs nothing."""

    clocked = False

    @abstractmethod
    def consume(self, frame: Snapshot) -> None:
        """Do something with this input frame."""

    def step(self, now: float, inputs: Sequence[Snapshot | None]) -> Entries | None:
        frame = inputs[0] if inputs else None
        if frame is not None:
            self.consume(frame)
        return None


def wall_clock() -> float:
    return time.time()
