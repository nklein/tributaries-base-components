"""Species competing through a payoff matrix: the equation version of the ESS demo.

Each input ID is a species. Its six values are trait weights, such as
proximity-weights/6 gives: T1–T5 shape how it fares against others through the
payoff matrix A, and T6 (cohesion) only matters in the creature version, so
here it's ignored except that it takes weight from T1–T5. The payoff mix xₖ is
T1–T5 rescaled to sum to 1.

Every step, with x̄ the population-weighted average mix of everyone alive,

    dNₖ/dt = Nₖ · (xₖᵀ A x̄ − crowding · N_total / capacity)

which is Lotka–Volterra competition with a payoff matrix inside. The default
matrix has two evolutionarily stable mixes: an even blend of T1–T3, which
form a rock–paper–scissors cycle, and about half T4 (a producer) and half T5
(a scrounger).

Output is each species' population, keyed by its ID.

Species come and go like this:
- A new ID starts with `founders` individuals.
- An ID that leaves the input keeps its species going, with its last traits,
  until it dies out. Then its entry goes.
- A species that dies out while its ID is still in the input stays in the
  output at 0, and isn't brought back. Its ID must leave and a new one come.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..plumbing import Entries, FactorySpec, Model, Port, Snapshot

NAME = "ess-ode"

TRAITS = 5
"""Traits that enter the payoff matrix: T1–T5. The input's sixth value is cohesion."""

# The same matrix as tributaries-ess's creatures use. There, wins and losses
# much bigger than these starve a creature within moments of meeting what
# beats it, and the cycle breaks up and dies out.
DEFAULT_PAYOFF = [
    [-0.1, 1.0, -0.4, -0.2, -0.2],
    [-0.4, -0.1, 1.0, -0.2, -0.2],
    [1.0, -0.4, -0.1, -0.2, -0.2],
    [-0.2, -0.2, -0.2, 0.15, 0.05],
    [-0.2, -0.2, -0.2, 0.60, -0.40],
]

MAX_STEP_S = 0.1
"""The most wall-clock time one step covers, so a stall or a pause doesn't make
populations jump."""

MAX_DT = 0.005
"""The largest Euler substep, in model time."""

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "payoff": {
            "type": "array",
            "minItems": TRAITS,
            "maxItems": TRAITS,
            "items": {"type": "array", "minItems": TRAITS, "maxItems": TRAITS, "items": {"type": "number"}},
            "default": DEFAULT_PAYOFF,
            "description": "A[i][j]: how much trait i gains (or loses, if negative) per unit of growth "
            "from sharing the world with trait j. Rows and columns are T1–T5.",
        },
        "crowding": {
            "type": "number",
            "minimum": 0,
            "default": 0.1,
            "description": "How much growth every species loses at full capacity.",
        },
        "capacity": {
            "type": "number",
            "exclusiveMinimum": 0,
            "default": 1000,
            "description": "The total population at which crowding costs `crowding`.",
        },
        "founders": {
            "type": "number",
            "exclusiveMinimum": 0,
            "default": 20,
            "description": "A new species' starting population.",
        },
        "extinct_below": {
            "type": "number",
            "minimum": 0,
            "default": 1,
            "description": "A population below this has died out, and stays at 0.",
        },
        "speed": {
            "type": "number",
            "exclusiveMinimum": 0,
            "maximum": 100,
            "default": 2,
            "description": "Model time units per second.",
        },
        "rate_hz": {
            "type": "number",
            "exclusiveMinimum": 0,
            "maximum": 1000,
            "default": 30,
            "description": "Steps (and output frames) per second.",
        },
    },
}


def payoff_mix(traits: Sequence[float]) -> tuple[float, ...]:
    """T1–T5 rescaled to sum to 1. All zeros gives an even mix."""
    head = [max(0.0, float(t)) for t in traits[:TRAITS]]
    total = sum(head)
    if total <= 0:
        return tuple(1.0 / TRAITS for _ in range(TRAITS))
    return tuple(t / total for t in head)


@dataclass
class _Species:
    population: float
    mix: tuple[float, ...]
    present: bool = True
    """Whether its ID is in the latest input."""
    extinct: bool = False


class EssOde(Model):
    def __init__(self) -> None:
        super().__init__()
        self._species: dict[str, _Species] = {}
        self._last: float | None = None

    def reset(self) -> None:
        self._species = {}
        self._last = None

    def step(self, now: float, inputs: Sequence[Snapshot | None]) -> Entries | None:
        if not inputs or inputs[0] is None:
            return None  # no input yet: nothing to say, not "nobody is there"
        return self.advance(now, inputs)

    def advance(self, now: float, inputs: Sequence[Snapshot | None]) -> Entries:
        frame = inputs[0]
        assert frame is not None, "step() only calls this with an input frame"
        wall = min(MAX_STEP_S, max(0.0, now - self._last)) if self._last is not None else self.period()
        self._last = now

        self._match(frame)
        self._integrate(wall * float(self.config["speed"]))
        self._bury()
        return {sid: (s.population,) for sid, s in sorted(self._species.items())}

    def _match(self, frame: Snapshot) -> None:
        for s in self._species.values():
            s.present = False
        for key, values in frame.entries.items():
            if not isinstance(key, str):
                continue  # can't happen: the input port is single
            known = self._species.get(key)
            if known is None:
                self._species[key] = _Species(float(self.config["founders"]), payoff_mix(values))
            else:
                known.present = True
                known.mix = payoff_mix(values)  # gone species keep their last mix

    def _integrate(self, duration: float) -> None:
        alive = [s for s in self._species.values() if not s.extinct]
        if duration <= 0 or not alive:
            return
        a = self.config["payoff"]
        crowding = float(self.config["crowding"]) / float(self.config["capacity"])
        substeps = max(1, math.ceil(duration / MAX_DT))
        h = duration / substeps
        for _ in range(substeps):
            total = sum(s.population for s in alive)
            if total <= 0:
                return
            mean = [sum(s.population * s.mix[i] for s in alive) / total for i in range(TRAITS)]
            a_mean = [sum(a[i][j] * mean[j] for j in range(TRAITS)) for i in range(TRAITS)]
            for s in alive:
                growth = sum(s.mix[i] * a_mean[i] for i in range(TRAITS)) - crowding * total
                s.population = max(0.0, s.population * (1 + h * growth))

    def _bury(self) -> None:
        threshold = float(self.config["extinct_below"])
        for sid, s in list(self._species.items()):
            if not s.extinct and s.population < threshold:
                s.extinct = True
                s.population = 0.0
            if s.extinct and not s.present:
                del self._species[sid]


def factories() -> list[FactorySpec]:
    return [
        FactorySpec(
            name=NAME,
            description="One species per ID, competing through a 5×5 payoff matrix (Lotka–Volterra). "
            "Takes six trait weights per ID, such as proximity-weights/6's (the sixth, cohesion, is "
            "ignored here), and outputs each species' population.",
            behavior=EssOde,
            input=Port("single", 6),
            output=Port("single", 1),
            config_schema=SCHEMA,
        )
    ]
