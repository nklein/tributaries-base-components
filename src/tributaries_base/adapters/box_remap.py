"""Map one axis-aligned box onto another, for any port type."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from ..plumbing import FactorySpec, KeyKind, Port, variant_name, variants
from .linear_transform import Affine, AffineAdapter, require_finite, vector_schema

NAME = "box-remap"


def _box_schema(dimension: int, side: str) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "min": vector_schema(dimension, 0, f"The {side} box's minimum corner."),
            "max": vector_schema(dimension, 1, f"The {side} box's maximum corner."),
        },
        "default": {},
        "description": f"The {side} box. Defaults to the unit box.",
    }


def schema(dimension: int) -> dict[str, Any]:
    """The configuration schema for one dimension, with every size fixed."""
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "from": _box_schema(dimension, "input"),
            "to": _box_schema(dimension, "output"),
        },
    }


class BoxRemap(AffineAdapter):
    """Each axis is mapped linearly so that from.min lands on to.min and
    from.max on to.max. Points outside the box are mapped too, not clipped.
    A min larger than its max is allowed: swapping one box's corners on an
    axis flips that axis. Only an input box with no width on some axis is
    rejected."""

    def configure(self, config: dict[str, Any]) -> None:
        require_finite(config)
        src, dst = config["from"], config["to"]
        flat = [i for i, (lo, hi) in enumerate(zip(src["min"], src["max"], strict=True)) if lo == hi]
        if flat:
            raise ValueError(f"The input box has no width on axis {', '.join(map(str, flat))}")
        ratios = [
            (t_hi - t_lo) / (f_hi - f_lo)
            for f_lo, f_hi, t_lo, t_hi in zip(src["min"], src["max"], dst["min"], dst["max"], strict=True)
        ]
        n = len(ratios)
        affine = Affine(
            matrix=[[ratios[i] if i == j else 0.0 for j in range(n)] for i in range(n)],
            scale=1.0,
            origin=[float(v) for v in src["min"]],
            offset=[float(v) for v in dst["min"]],
        )
        super().configure(config)
        self.affine = affine


def _spec(key_kind: KeyKind, dimension: int) -> FactorySpec:
    port = Port(key_kind, dimension)
    return FactorySpec(
        name=variant_name(NAME, key_kind, dimension),
        description=f"Maps the values in {port} frames from one box onto another, axis by axis, keeping IDs.",
        behavior=lambda: BoxRemap(dimension),
        input=port,
        output=port,
        config_schema=schema(dimension),
    )


def factories(types: Mapping[KeyKind, Iterable[int]]) -> list[FactorySpec]:
    """One factory per port type, named like "box-remap/single/2"."""
    return variants(_spec, types)
