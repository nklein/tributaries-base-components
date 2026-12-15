"""How near each 2D point is to each of n fixed points, as weights that sum to 1.

For a point p and fixed points t₁ … tₙ, the weights are

    wᵢ = softmax(−|p − tᵢ|² / τ)

so standing on tᵢ gives wᵢ close to 1, and standing far from all of them gives
weights close to even. τ (`tau`) sets how sharply the weights change: smaller
is sharper.

Value i of each output entry is the weight of point i, in the order the points
are configured. IDs pass through unchanged.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from typing import Any

from ..plumbing import Adapter, Entries, FactorySpec, Key, Port, Snapshot, Values

NAME = "proximity-weights"

# The R2 low-discrepancy sequence: points spread evenly but irregularly, so the
# default layout doesn't give itself away as a grid or a circle.
_R2 = (0.7548776662466927, 0.5698402909980532)


def default_points(n: int) -> list[list[float]]:
    """n fixed points scattered over [0.1, 0.9]², the same for every run."""
    return [
        [round(0.1 + 0.8 * ((0.5 + (i + 1) * _R2[0]) % 1), 3), round(0.1 + 0.8 * ((0.5 + (i + 1) * _R2[1]) % 1), 3)]
        for i in range(n)
    ]


def schema(n: int) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "points": {
                "type": "array",
                "minItems": n,
                "maxItems": n,
                "items": {"type": "array", "minItems": 2, "maxItems": 2, "items": {"type": "number"}},
                "default": default_points(n),
                "description": f"The {n} fixed points, as [x, y] in the same space as the input. "
                "Output value i is the weight of point i.",
            },
            "tau": {
                "type": "number",
                "exclusiveMinimum": 0,
                "default": 0.02,
                "description": "Softness, in squared distance units. Smaller makes each point's "
                "pull sharper, so a person can get closer to a pure weight of 1.",
            },
            "torus": {
                "type": "boolean",
                "default": False,
                "description": "Measure distances on the unit square with its edges wrapped around.",
            },
        },
    }


def weights(p: Sequence[float], points: Sequence[Sequence[float]], tau: float, torus: bool = False) -> Values:
    """softmax(−|p − tᵢ|² / τ) over the points."""
    logits = []
    for t in points:
        dx, dy = p[0] - t[0], p[1] - t[1]
        if torus:
            dx -= round(dx)
            dy -= round(dy)
        logits.append(-(dx * dx + dy * dy) / tau)
    top = max(logits)  # subtracting the largest keeps exp from underflowing to all zeros
    exps = [math.exp(z - top) for z in logits]
    total = sum(exps)
    return tuple(e / total for e in exps)


class ProximityWeights(Adapter):
    def transform(self, frame: Snapshot) -> Entries:
        points, tau, torus = self.config["points"], float(self.config["tau"]), bool(self.config["torus"])
        out: dict[Key, Values] = {}
        for key, values in frame.entries.items():
            out[key] = weights(values, points, tau, torus)
        return out


def factories(counts: Iterable[int] = (6,)) -> list[FactorySpec]:
    """One factory per number of fixed points, named like "proximity-weights/6"."""
    return [
        FactorySpec(
            name=f"{NAME}/{n}",
            description=f"Turns each 2D point into {n} weights summing to 1: how near it is to each of "
            f"{n} configured points, as softmax(−d²/τ).",
            behavior=ProximityWeights,
            input=Port("single", 2),
            output=Port("single", n),
            config_schema=schema(n),
        )
        for n in counts
    ]
