"""Rename entry IDs, for any port type."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from typing import Any

from ..plumbing import Adapter, Entries, FactorySpec, Key, KeyKind, Port, Snapshot, Values, variant_name, variants

log = logging.getLogger(__name__)

NAME = "rename"

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "mapping": {
            "type": "object",
            "additionalProperties": {"type": "string", "minLength": 1},
            "default": {},
            "description": "New ID for each old ID. IDs not listed keep their name.",
        },
        "prefix": {
            "type": "string",
            "default": "",
            "description": "Added to the front of every ID, after the mapping.",
        },
        "drop_unmapped": {
            "type": "boolean",
            "default": False,
            "description": "Drop entries whose IDs aren't in the mapping.",
        },
    },
}


class Rename(Adapter):
    """Applies the mapping, then the prefix, to every ID. For pairs, both IDs
    are renamed. If two entries end up with the same key, the first in sorted
    order is kept. A symmetric pair of two IDs that renaming makes equal is
    dropped, since it isn't really a self-pair; a self-pair that came in as
    one stays."""

    def __init__(self, key_kind: KeyKind) -> None:
        super().__init__()
        self._pairs = key_kind != "single"
        self._symmetric = key_kind == "symmetric"

    def transform(self, frame: Snapshot) -> Entries:
        out: dict[Key, Values] = {}
        collisions = 0
        for key in sorted(frame.entries, key=str):
            new_key = self._rename_key(key)
            if new_key is None:
                continue
            if self._symmetric and isinstance(new_key, tuple) and isinstance(key, tuple):
                a, b = new_key
                if a == b and key[0] != key[1]:
                    continue  # two different IDs renamed to one
                new_key = (min(a, b), max(a, b))
            if new_key in out:
                collisions += 1
                continue
            out[new_key] = frame.entries[key]
        if collisions:
            log.debug("rename: %d entries collided with an earlier one and were dropped", collisions)
        return out

    def _rename_key(self, key: Key) -> Key | None:
        if isinstance(key, tuple):
            a, b = self._rename(key[0]), self._rename(key[1])
            return None if a is None or b is None else (a, b)
        return self._rename(key)

    def _rename(self, old: str) -> str | None:
        mapping: Mapping[str, str] = self.config["mapping"]
        if old in mapping:
            return self.config["prefix"] + mapping[old]
        return None if self.config["drop_unmapped"] else self.config["prefix"] + old


def _spec(key_kind: KeyKind, dimension: int) -> FactorySpec:
    port = Port(key_kind, dimension)
    return FactorySpec(
        name=variant_name(NAME, key_kind, dimension),
        description=f"Renames the IDs in {port} frames, leaving their values unchanged.",
        behavior=lambda: Rename(key_kind),
        input=port,
        output=port,
        config_schema=SCHEMA,
    )


def factories(types: Mapping[KeyKind, Iterable[int]]) -> list[FactorySpec]:
    """One factory per port type, named like "rename/single/2"."""
    return variants(_spec, types)
