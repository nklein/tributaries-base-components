"""Describing a factory, and making one factory per port type."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from .behavior import Behavior
from .types import KEY_KINDS, Bounds, KeyKind, Port


@dataclass(frozen=True)
class FactorySpec:
    """Everything a factory announces, plus how to make an instance's behavior."""

    name: str
    description: str
    behavior: Callable[[], Behavior]
    input: Port | None = None
    output: Port | None = None
    upstreams: Bounds | None = None
    """None means the protocol default: exactly one with an input, else zero."""
    max_instances: int | None = None
    config_schema: Mapping[str, Any] | None = None
    """A JSON Schema for the configuration, as a dict."""

    @property
    def upstream_bounds(self) -> Bounds:
        if self.upstreams is not None:
            return self.upstreams
        return Bounds(1, 1) if self.input else Bounds(0, 0)


def variant_name(base: str, key_kind: KeyKind, dimension: int) -> str:
    """The name of one type's variant, such as "log/single/2"."""
    return f"{base}/{key_kind}/{dimension}"


def variants(
    make: Callable[[KeyKind, int], FactorySpec],
    types: Mapping[KeyKind, Iterable[int]],
) -> list[FactorySpec]:
    """One factory per port type, for components that work on any type.

        variants(make_log_spec, {"single": [1, 2], "symmetric": [1], "asymmetric": [1]})

    calls `make(key_kind, dimension)` for each pair. Give each a distinct
    name; `variant_name` makes the usual one.
    """
    specs = []
    for key_kind, dimensions in types.items():
        if key_kind not in KEY_KINDS:
            raise ValueError(f"Unknown key kind {key_kind!r}; expected one of {', '.join(KEY_KINDS)}")
        for dimension in dimensions:
            if not 1 <= dimension <= 16:
                raise ValueError(f"Dimension {dimension} for {key_kind!r} is outside 1..16")
            specs.append(make(key_kind, dimension))
    return specs
