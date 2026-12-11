"""Distance between every pair of points."""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterable
from typing import Any

from ..plumbing import Adapter, Entries, FactorySpec, Key, Port, Snapshot, Values, variant_name

NAME = "distances"

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "squared": {
            "type": "boolean",
            "default": False,
            "description": "Output the squared distance, skipping the square root.",
        },
    },
}


class Distances(Adapter):
    """One entry per unordered pair of input IDs. With fewer than two inputs,
    the output is empty."""

    def transform(self, frame: Snapshot) -> Entries:
        squared = self.config["squared"]
        out: dict[Key, Values] = {}
        for (a, p), (b, q) in itertools.combinations(sorted(frame.entries.items()), 2):
            d2 = sum((pi - qi) ** 2 for pi, qi in zip(p, q))
            out[(str(a), str(b))] = (d2 if squared else math.sqrt(d2),)
        return out


def factories(dimensions: Iterable[int] = (2,)) -> list[FactorySpec]:
    """One factory per input dimension, named like "distances/single/2"."""
    return [
        FactorySpec(
            name=variant_name(NAME, "single", d),
            description=f"Euclidean distance between every pair of {d}D points.",
            behavior=Distances,
            input=Port("single", d),
            output=Port("symmetric", 1),
            config_schema=SCHEMA,
        )
        for d in dimensions
    ]
