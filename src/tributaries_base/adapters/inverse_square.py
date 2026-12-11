"""Inverse-square weights from distances: alpha / (epsilon² + d²)."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from typing import Any

from ..plumbing import Adapter, Entries, FactorySpec, Key, KeyKind, Port, Snapshot, Values, variant_name, variants

NAME = "inverse-square"

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "alpha": {
            "type": "number",
            "default": 1,
            "description": "Scale: the numerator.",
        },
        "epsilon": {
            "type": "number",
            "default": 0.000001,
            "description": "Softening: epsilon² is added to the denominator, so a distance of 0 "
            "gives alpha / epsilon² rather than dividing by zero.",
        },
        "square": {
            "type": "boolean",
            "default": True,
            "description": "Square the input first. Turn off when the input is already a squared distance.",
        },
    },
}


class InverseSquare(Adapter):
    """Replaces each value d with alpha / (epsilon² + d²), or alpha /
    (epsilon² + d) when `square` is off. Keys pass through unchanged. A
    denominator of exactly 0 gives an infinite value (NaN if alpha is 0)
    rather than failing the frame."""

    def transform(self, frame: Snapshot) -> Entries:
        alpha = float(self.config["alpha"])
        epsilon = float(self.config["epsilon"])
        square = self.config["square"]
        out: dict[Key, Values] = {}
        for key, (d,) in frame.entries.items():
            out[key] = (_divide(alpha, epsilon * epsilon + (d * d if square else d)),)
        return out


def _divide(numerator: float, denominator: float) -> float:
    if denominator != 0:
        return numerator / denominator
    if numerator == 0 or math.isnan(numerator):
        return math.nan
    # IEEE 754 division by a signed zero, which Python raises on instead.
    return math.copysign(math.inf, numerator) * math.copysign(1.0, denominator)


def _spec(key_kind: KeyKind, dimension: int) -> FactorySpec:
    port = Port(key_kind, dimension)
    return FactorySpec(
        name=variant_name(NAME, key_kind, dimension),
        description=f"alpha / (epsilon² + d²) for each value d in {port} frames, such as coupling weights from distances.",
        behavior=InverseSquare,
        input=port,
        output=port,
        config_schema=SCHEMA,
    )


def factories(types: Mapping[KeyKind, Iterable[int]] = {"symmetric": [1], "asymmetric": [1]}) -> list[FactorySpec]:
    """One factory per port type, named like "inverse-square/symmetric/1". Only
    dimension 1 makes sense: each entry is one distance."""
    for key_kind, dimensions in types.items():
        if key_kind == "single" or any(d != 1 for d in dimensions):
            raise ValueError(f"{NAME} takes pairs with one value each, not {key_kind}/{list(dimensions)}")
    return variants(_spec, types)
