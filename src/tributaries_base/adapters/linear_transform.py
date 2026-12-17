"""Apply an affine map to every entry's values, for any port type:
v' = scale * matrix * (v - origin) + offset."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..plumbing import Adapter, Entries, FactorySpec, KeyKind, Port, Snapshot, Values, variant_name, variants

NAME = "linear-transform"


def vector_schema(dimension: int, fill: float, description: str) -> dict[str, Any]:
    """A JSON Schema for a vector of exactly `dimension` numbers, defaulting
    to `fill` in every place."""
    return {
        "type": "array",
        "items": {"type": "number"},
        "minItems": dimension,
        "maxItems": dimension,
        "default": [fill] * dimension,
        "description": description,
    }


def identity(dimension: int) -> list[list[float]]:
    return [[1.0 if i == j else 0.0 for j in range(dimension)] for i in range(dimension)]


def schema(dimension: int) -> dict[str, Any]:
    """The configuration schema for one dimension, with every size fixed."""
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "scale": {
                "type": "number",
                "default": 1,
                "description": "Multiplies the result of the matrix. Applied before offset, so it doesn't stretch offset.",
            },
            "matrix": {
                "type": "array",
                "items": {
                    "type": "array",
                    "items": {"type": "number"},
                    "minItems": dimension,
                    "maxItems": dimension,
                },
                "minItems": dimension,
                "maxItems": dimension,
                "default": identity(dimension),
                "description": f"A {dimension}x{dimension} matrix, as a list of rows. Need not be invertible.",
            },
            "origin": vector_schema(dimension, 0, "The input point that lands on offset. In input units."),
            "offset": vector_schema(dimension, 0, "Where origin lands in the output. In output units."),
        },
    }


def require_finite(config: Mapping[str, Any]) -> None:
    """Raise ValueError if any number anywhere in `config` is NaN or infinite.
    Python's JSON parser accepts NaN and Infinity, and reads 1e400 as infinity."""

    def walk(value: Any, where: str) -> None:
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(f"{where} must be finite, not {value}")
        if isinstance(value, Mapping):
            for k, v in value.items():
                walk(v, f"{where}.{k}" if where else str(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, f"{where}[{i}]")

    walk(config, "")


@dataclass(frozen=True)
class Affine:
    """v' = scale * matrix * (v - origin) + offset."""

    matrix: Sequence[Sequence[float]]
    scale: float
    origin: Sequence[float]
    offset: Sequence[float]

    @classmethod
    def identity(cls, dimension: int) -> Affine:
        return cls(identity(dimension), 1.0, [0.0] * dimension, [0.0] * dimension)

    def apply(self, values: Values) -> Values:
        d = [v - o for v, o in zip(values, self.origin, strict=True)]
        return tuple(
            self.scale * sum(m * x for m, x in zip(row, d, strict=True)) + off
            for row, off in zip(self.matrix, self.offset, strict=True)
        )


class AffineAdapter(Adapter):
    """Applies `self.affine` to every entry's values, keeping every key.
    Subclasses set `affine` in `configure`."""

    def __init__(self, dimension: int) -> None:
        super().__init__()
        self.affine = Affine.identity(dimension)

    def transform(self, frame: Snapshot) -> Entries:
        return {key: self.affine.apply(values) for key, values in frame.entries.items()}


class LinearTransform(AffineAdapter):
    def configure(self, config: dict[str, Any]) -> None:
        require_finite(config)
        affine = Affine(
            matrix=[[float(m) for m in row] for row in config["matrix"]],
            scale=float(config["scale"]),
            origin=[float(o) for o in config["origin"]],
            offset=[float(o) for o in config["offset"]],
        )
        super().configure(config)
        self.affine = affine


def _spec(key_kind: KeyKind, dimension: int) -> FactorySpec:
    port = Port(key_kind, dimension)
    return FactorySpec(
        name=variant_name(NAME, key_kind, dimension),
        description=f"Maps the values in {port} frames by v' = scale * matrix * (v - origin) + offset, keeping IDs.",
        behavior=lambda: LinearTransform(dimension),
        input=port,
        output=port,
        config_schema=schema(dimension),
    )


def factories(types: Mapping[KeyKind, Iterable[int]]) -> list[FactorySpec]:
    """One factory per port type, named like "linear-transform/single/2"."""
    return variants(_spec, types)
