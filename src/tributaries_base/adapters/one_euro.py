"""The 1€ filter (Casiez, Roussel, and Vogel, 2012), for any port type.

See https://gery.casiez.net/1euro/. This follows the authors' reference
implementation, run once per value of each ID: each component of each entry is
filtered on its own, as the reference implementations are scalar.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from typing import Any

from ..plumbing import Adapter, Entries, FactorySpec, Key, KeyKind, Port, Snapshot, Values, variant_name, variants
from .linear_transform import require_finite

NAME = "one-euro"

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "min_cutoff": {
            "type": "number",
            "exclusiveMinimum": 0,
            "default": 1.0,
            "description": "Cutoff frequency in Hz when a value is still. Lower it to remove jitter, at the cost of lag.",
        },
        "beta": {
            "type": "number",
            "minimum": 0,
            "default": 0.0,
            "description": "How much the cutoff rises with speed. Raise it to cut lag in fast moves; try 0.001 to start.",
        },
        "d_cutoff": {
            "type": "number",
            "exclusiveMinimum": 0,
            "default": 1.0,
            "description": "Cutoff frequency in Hz for the filter on the speed estimate.",
        },
        "frequency": {
            "type": "number",
            "exclusiveMinimum": 0,
            "default": 30.0,
            "description": "Frames per second to assume for an ID until two of its frames give a time step.",
        },
    },
}


def _alpha(cutoff: float, freq: float) -> float:
    te = 1.0 / freq
    tau = 1.0 / (2 * math.pi * cutoff)
    return 1.0 / (1.0 + tau / te)


class _Component:
    """One scalar 1€ filter: the filtered value and the filtered speed."""

    def __init__(self) -> None:
        self.x: float | None = None
        self.dx = 0.0

    def filter(self, value: float, freq: float, config: Mapping[str, Any]) -> float:
        if self.x is None:
            self.x, self.dx = value, 0.0
            return value
        raw_dx = (value - self.x) * freq
        self.dx += _alpha(config["d_cutoff"], freq) * (raw_dx - self.dx)
        cutoff = config["min_cutoff"] + config["beta"] * abs(self.dx)
        self.x += _alpha(cutoff, freq) * (value - self.x)
        return self.x


class _Track:
    """The filters for one ID, and its own timing."""

    def __init__(self, dimension: int) -> None:
        self.components = [_Component() for _ in range(dimension)]
        self.last_time: float | None = None
        self.freq: float | None = None
        """Measured from this ID's frame times; None until two have arrived."""

    def filter(self, values: Values, time: float, config: Mapping[str, Any]) -> Values:
        # As in the reference: a time step that isn't positive leaves the rate
        # alone, but the new time still becomes the reference.
        if self.last_time is not None and time > self.last_time:
            self.freq = 1.0 / (time - self.last_time)
        self.last_time = time
        freq = self.freq if self.freq is not None else float(config["frequency"])
        out = []
        for component, value in zip(self.components, values, strict=True):
            if math.isfinite(value):
                out.append(component.filter(value, freq, config))
            else:
                # A NaN or infinity would poison the filter for good: pass it
                # through and start this component afresh on the next finite value.
                component.x = None
                out.append(value)
        return tuple(out)


class OneEuro(Adapter):
    """Smooths each ID's values, keeping every key. An ID that appears starts
    a new filter with its first value unchanged; an ID that disappears is
    forgotten. Timing comes from the frames' times."""

    def __init__(self, dimension: int) -> None:
        super().__init__()
        self._dimension = dimension
        self._tracks: dict[Key, _Track] = {}

    def configure(self, config: dict[str, Any]) -> None:
        require_finite(config)
        super().configure(config)

    def reset(self) -> None:
        self._tracks = {}

    def transform(self, frame: Snapshot) -> Entries:
        tracks = {key: self._tracks.get(key) or _Track(self._dimension) for key in frame.entries}
        self._tracks = tracks
        return {key: tracks[key].filter(values, frame.time, self.config) for key, values in frame.entries.items()}


def _spec(key_kind: KeyKind, dimension: int) -> FactorySpec:
    port = Port(key_kind, dimension)
    return FactorySpec(
        name=variant_name(NAME, key_kind, dimension),
        description=f"Smooths the values in {port} frames with a 1€ filter per ID, keeping IDs.",
        behavior=lambda: OneEuro(dimension),
        input=port,
        output=port,
        config_schema=SCHEMA,
    )


def factories(types: Mapping[KeyKind, Iterable[int]]) -> list[FactorySpec]:
    """One factory per port type, named like "one-euro/single/2"."""
    return variants(_spec, types)
