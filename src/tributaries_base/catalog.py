"""Every factory this package offers, and which port types each variant covers."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from .adapters import (
    box_remap,
    distances,
    inverse_square,
    linear_transform,
    one_euro,
    proximity_weights,
    rect_clip,
    rename,
)
from .models import ess_ode, kuramoto
from .plumbing import FactorySpec, KeyKind
from .sinks import log
from .sources import random_walk

# Port types for components that work on any type. Add to these as needed.
ANY_TYPE: Mapping[KeyKind, Iterable[int]] = {
    "single": [1, 2, 6],
    "symmetric": [1],
    "asymmetric": [1],
}
DISTANCE_DIMENSIONS = [2]
PROXIMITY_COUNTS = range(2, 9)
PAIRS_OF_ONE: Mapping[KeyKind, Iterable[int]] = {"symmetric": [1], "asymmetric": [1]}
# Port types for linear-transform, box-remap, and one-euro: points in 1, 2, or 3 dimensions,
# and values on pairs.
SPATIAL_TYPES: Mapping[KeyKind, Iterable[int]] = {
    "single": [1, 2, 3],
    "symmetric": [1, 2, 3],
    "asymmetric": [1, 2, 3],
}


def all_factories() -> list[FactorySpec]:
    return [
        *random_walk.factories(),
        *rect_clip.factories(),
        *distances.factories(DISTANCE_DIMENSIONS),
        *proximity_weights.factories(PROXIMITY_COUNTS),
        *inverse_square.factories(PAIRS_OF_ONE),
        *kuramoto.factories(PAIRS_OF_ONE),
        *ess_ode.factories(),
        *linear_transform.factories(SPATIAL_TYPES),
        *box_remap.factories(SPATIAL_TYPES),
        *one_euro.factories(SPATIAL_TYPES),
        *rename.factories(ANY_TYPE),
        *log.factories(ANY_TYPE),
    ]


def select(specs: list[FactorySpec], only: Iterable[str]) -> list[FactorySpec]:
    """The specs named in `only`. Each name matches a factory exactly, or every
    variant of a base name: "log" matches "log/single/2" and the rest."""
    wanted = [w.strip() for w in only if w.strip()]
    chosen = [s for s in specs if any(s.name == w or s.name.startswith(w + "/") for w in wanted)]
    unknown = [w for w in wanted if not any(s.name == w or s.name.startswith(w + "/") for s in specs)]
    if unknown:
        names = ", ".join(sorted({s.name.split("/")[0] for s in specs}))
        raise ValueError(f"Unknown factories: {', '.join(unknown)}. Available: {names}")
    return chosen
