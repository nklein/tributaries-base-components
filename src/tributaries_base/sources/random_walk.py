"""Walkers wandering randomly in the unit square."""

from __future__ import annotations

import itertools
import random
from typing import Any

from ..plumbing import Entries, FactorySpec, Port, Source

NAME = "random-walk"

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "count": {
            "type": "integer",
            "minimum": 0,
            "maximum": 1000,
            "default": 5,
            "description": "How many walkers there are. Raising it adds walkers; lowering it removes the newest.",
        },
        "step": {
            "type": "number",
            "minimum": 0,
            "maximum": 1,
            "default": 0.01,
            "description": "Standard deviation of each walker's move per tick, along each axis.",
        },
        "rate_hz": {
            "type": "number",
            "exclusiveMinimum": 0,
            "maximum": 1000,
            "default": 30,
            "description": "Ticks per second.",
        },
        "churn": {
            "type": "number",
            "minimum": 0,
            "maximum": 1,
            "default": 0,
            "description": "Chance per tick that one walker leaves and a new one, with a new ID, takes its place.",
        },
        "seed": {
            "type": ["integer", "null"],
            "default": None,
            "description": "Random seed, applied at the next reset. Null for a different walk every time.",
        },
    },
}


class RandomWalk(Source):
    """Each walker has an ID ("w1", "w2", ...) that it keeps until it leaves.
    IDs are never reused. Walkers bounce off the edges of [0, 1] x [0, 1]."""

    def __init__(self) -> None:
        super().__init__()
        self._rng = random.Random()
        self._ids = itertools.count(1)
        self._walkers: dict[str, list[float]] = {}

    def configure(self, config: dict[str, Any]) -> None:
        first = not self.config
        super().configure(config)
        if first:
            self.reset()

    def reset(self) -> None:
        self._rng = random.Random(self.config.get("seed"))
        self._ids = itertools.count(1)
        self._walkers = {}

    def produce(self, now: float) -> Entries:
        self._match_count()
        if self._walkers and self._rng.random() < self.config["churn"]:
            del self._walkers[self._rng.choice(list(self._walkers))]
            self._add()

        step = self.config["step"]
        for position in self._walkers.values():
            for axis in range(2):
                position[axis] = _reflect(position[axis] + self._rng.gauss(0.0, step))
        return {walker: (p[0], p[1]) for walker, p in self._walkers.items()}

    def _match_count(self) -> None:
        count = self.config["count"]
        while len(self._walkers) < count:
            self._add()
        while len(self._walkers) > count:
            del self._walkers[next(reversed(self._walkers))]

    def _add(self) -> None:
        self._walkers[f"w{next(self._ids)}"] = [self._rng.random(), self._rng.random()]


def _reflect(x: float) -> float:
    """Fold x back into [0, 1], as if bouncing off the edges."""
    x = x % 2.0
    return 2.0 - x if x > 1.0 else x


def factories() -> list[FactorySpec]:
    return [
        FactorySpec(
            name=NAME,
            description="Walkers wandering randomly in the unit square, as 2D positions.",
            behavior=RandomWalk,
            output=Port("single", 2),
            config_schema=SCHEMA,
        )
    ]
