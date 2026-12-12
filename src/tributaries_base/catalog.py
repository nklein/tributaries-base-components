"""Every factory this package offers, and which port types each variant covers."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from .adapters import distances, inverse_square, rect_clip, rename
from .models import kuramoto
from .plumbing import FactorySpec, KeyKind
from .sinks import log
from .sources import random_walk

# Port types for components that work on any type. Add to these as needed.
ANY_TYPE: Mapping[KeyKind, Iterable[int]] = {
    "single": [1, 2],
    "symmetric": [1],
    "asymmetric": [1],
}
DISTANCE_DIMENSIONS = [2]
PAIRS_OF_ONE: Mapping[KeyKind, Iterable[int]] = {"symmetric": [1], "asymmetric": [1]}


def all_factories() -> list[FactorySpec]:
    return [
        *random_walk.factories(),
        *rect_clip.factories(),
        *distances.factories(DISTANCE_DIMENSIONS),
        *inverse_square.factories(PAIRS_OF_ONE),
        *kuramoto.factories(PAIRS_OF_ONE),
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
