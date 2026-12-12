"""Plain types that component code works with. Nothing here is protobuf."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Mapping

KeyKind = Literal["single", "symmetric", "asymmetric"]
"""How entries are keyed: one ID, an unordered pair, or an ordered pair."""

KEY_KINDS: tuple[KeyKind, ...] = ("single", "symmetric", "asymmetric")

Key = str | tuple[str, str]
"""An entry's key: one ID for "single", a pair of IDs for the pair kinds."""

Values = tuple[float, ...]
"""An entry's values: exactly the port's dimension of them."""

Entries = Mapping[Key, Values]
"""Every entry in a frame, by key."""


@dataclass(frozen=True)
class Bounds:
    """A count range. `max` is None when unbounded."""

    min: int = 0
    max: int | None = None

    def __contains__(self, n: object) -> bool:
        return isinstance(n, int) and n >= self.min and (self.max is None or n <= self.max)

    def __str__(self) -> str:
        return f"{self.min}..{'*' if self.max is None else self.max}"


@dataclass(frozen=True)
class Port:
    """One side of a component: the type of its entries, and how many it handles."""

    key_kind: KeyKind
    dimension: int
    entries: Bounds = field(default_factory=Bounds)

    def same_type(self, other: Port) -> bool:
        return self.key_kind == other.key_kind and self.dimension == other.dimension

    def __str__(self) -> str:
        return f"{self.key_kind}/{self.dimension}"


@dataclass(frozen=True)
class Snapshot:
    """One frame as component code sees it."""

    seq: int
    time: float
    """When the data was true, in seconds since the epoch."""
    entries: Entries
