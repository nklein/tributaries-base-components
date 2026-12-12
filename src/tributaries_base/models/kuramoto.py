"""Kuramoto oscillators: one per entity, pulled into step by coupling weights.

Each oscillator i has a phase θᵢ, how far it is through its cycle, and a
natural frequency ωᵢ. Every step,

    dθᵢ/dt = ωᵢ + (K / N) Σⱼ wⱼᵢ sin(θⱼ − θᵢ)

where wⱼᵢ is how strongly j pulls i, from the input frame, K is `coupling`,
and N is the number of oscillators (or 1, with `normalize` off).

The output is (θ, dθ/dt) for each oscillator. θ is unwrapped: it keeps
growing instead of wrapping at 2π, so a renderer can count cycles or ticks
directly and predict ahead with θ + (dθ/dt)·Δt. A metronome would show
θ as an arm at angle A·sin θ and tick each time θ crosses a multiple of π.
"""

from __future__ import annotations

import hashlib
import math
import random
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..plumbing import Entries, FactorySpec, KeyKind, Model, Port, Snapshot, variant_name, variants

NAME = "kuramoto"

TAU = 2 * math.pi

MAX_STEP_S = 0.1
"""The most simulated time one step covers, so that a stall or a pause doesn't
make every oscillator jump."""

MAX_SUBSTEPS = 1000
"""Cap on substeps per step, however strong the coupling."""

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "coupling": {
            "type": "number",
            "minimum": 0,
            "default": 0.1,
            "description": "K: how strongly the weights pull oscillators into step. 0 lets each run free.",
        },
        "normalize": {
            "type": "boolean",
            "default": True,
            "description": "Divide the coupling by the number of oscillators, as in the classic model, "
            "so adding people doesn't make everyone pull harder.",
        },
        "frequency_hz": {
            "type": "number",
            "minimum": 0,
            "default": 1.0,
            "description": "Mean natural frequency, in cycles per second. A metronome ticking twice per "
            "cycle at 1 Hz ticks 120 times a minute.",
        },
        "frequency_spread_hz": {
            "type": "number",
            "minimum": 0,
            "default": 0.1,
            "description": "Standard deviation of the natural frequencies around the mean. Each "
            "oscillator keeps its own frequency for as long as its entity is in view.",
        },
        "rate_hz": {
            "type": "number",
            "exclusiveMinimum": 0,
            "maximum": 1000,
            "default": 60,
            "description": "Steps (and output frames) per second.",
        },
        "seed": {
            "type": ["integer", "null"],
            "default": None,
            "description": "Seed for natural frequencies and starting phases, applied at the next reset. "
            "With a seed, an ID always gets the same ones. Null for different ones every time.",
        },
    },
}


@dataclass
class _Oscillator:
    theta: float
    """Unwrapped phase, in radians."""
    z: float
    """Its natural frequency in standard deviations from the mean, so a change
    to frequency_hz or frequency_spread_hz applies at once and keeps the order."""


class Kuramoto(Model):
    """Oscillators come and go with the IDs in the input. A new one starts at
    its own starting phase; one whose ID is gone is dropped. Self-pairs, such
    as (a, a), add an oscillator but no pull. Until the first input frame
    arrives, nothing is output."""

    def __init__(self, key_kind: KeyKind) -> None:
        super().__init__()
        self._symmetric = key_kind == "symmetric"
        self._oscillators: dict[str, _Oscillator] = {}
        self._salt = ""
        self._last: float | None = None

    def configure(self, config: dict[str, Any]) -> None:
        first = not self.config
        super().configure(config)
        if first:
            self.reset()

    def reset(self) -> None:
        seed = self.config.get("seed")
        self._salt = str(seed) if seed is not None else f"random:{random.getrandbits(64)}"
        self._oscillators = {}
        self._last = None

    def step(self, now: float, inputs: Sequence[Snapshot | None]) -> Entries | None:
        if not inputs or inputs[0] is None:
            return None  # no input yet: nothing to say, not "nobody is there"
        return self.advance(now, inputs)

    def advance(self, now: float, inputs: Sequence[Snapshot | None]) -> Entries:
        frame = inputs[0]
        assert frame is not None, "step() only calls this with an input frame"
        dt = min(MAX_STEP_S, max(0.0, now - self._last)) if self._last is not None else self.period()
        self._last = now

        pulls = self._pulls(frame)
        self._match(pulls)
        omegas = self._omegas()
        n = len(self._oscillators) if self.config["normalize"] else 1
        scale = float(self.config["coupling"]) / max(1, n)

        # Explicit Euler, split into enough substeps that strong coupling
        # (close neighbors can have weights in the thousands) can't overshoot.
        stiffness = 2 * scale * max((sum(w for _, w in p) for p in pulls.values()), default=0.0)
        substeps = min(MAX_SUBSTEPS, max(1, math.ceil(dt * stiffness)))
        h = dt / substeps
        rates = self._rates(omegas, pulls, scale)
        for _ in range(substeps):
            for i, oscillator in self._oscillators.items():
                oscillator.theta += h * rates[i]
            rates = self._rates(omegas, pulls, scale)
        return {i: (o.theta, rates[i]) for i, o in self._oscillators.items()}

    def _pulls(self, frame: Snapshot) -> dict[str, list[tuple[str, float]]]:
        """For each ID in the frame, who pulls it and how hard: [(j, wⱼᵢ)]."""
        pulls: dict[str, list[tuple[str, float]]] = {}
        for key, (w,) in frame.entries.items():
            if not isinstance(key, tuple):
                continue  # can't happen: the input port is a pair type
            a, b = key
            pulls.setdefault(a, [])
            pulls.setdefault(b, [])
            if a == b:
                continue
            pulls[b].append((a, w))  # (a, b): a pulls b
            if self._symmetric:
                pulls[a].append((b, w))
        return pulls

    def _match(self, ids: Iterable[str]) -> None:
        wanted = set(ids)
        for gone in set(self._oscillators) - wanted:
            del self._oscillators[gone]
        for new in sorted(wanted - set(self._oscillators)):
            rng = random.Random(_digest(self._salt, new))
            self._oscillators[new] = _Oscillator(theta=rng.uniform(0, TAU), z=rng.gauss(0.0, 1.0))

    def _omegas(self) -> dict[str, float]:
        mean, spread = float(self.config["frequency_hz"]), float(self.config["frequency_spread_hz"])
        return {i: TAU * (mean + spread * o.z) for i, o in self._oscillators.items()}

    def _rates(
        self, omegas: Mapping[str, float], pulls: Mapping[str, list[tuple[str, float]]], scale: float
    ) -> dict[str, float]:
        thetas = {i: o.theta for i, o in self._oscillators.items()}
        return {
            i: omegas[i] + scale * sum(w * math.sin(thetas[j] - thetas[i]) for j, w in pulls[i])
            for i in self._oscillators
        }


def _digest(salt: str, entity_id: str) -> int:
    """A stable number for (salt, id). Python's hash() differs between runs."""
    return int.from_bytes(hashlib.blake2b(f"{salt}\0{entity_id}".encode(), digest_size=8).digest(), "big")


def _spec(key_kind: KeyKind, dimension: int) -> FactorySpec:
    port = Port(key_kind, dimension)
    pull = "each pair pulls both ways" if key_kind == "symmetric" else "(a, b) is how strongly a pulls b"
    return FactorySpec(
        name=variant_name(NAME, key_kind, dimension),
        description=f"Kuramoto oscillators, one per ID, coupled by {port} weights ({pull}). "
        "Outputs (unwrapped phase, phase velocity) per ID.",
        behavior=lambda: Kuramoto(key_kind),
        input=port,
        output=Port("single", 2),
        config_schema=SCHEMA,
    )


def factories(types: Mapping[KeyKind, Iterable[int]] = {"symmetric": [1], "asymmetric": [1]}) -> list[FactorySpec]:
    """One factory per weight type, named like "kuramoto/symmetric/1"."""
    for key_kind, dimensions in types.items():
        if key_kind == "single" or any(d != 1 for d in dimensions):
            raise ValueError(f"{NAME} takes pairs with one weight each, not {key_kind}/{list(dimensions)}")
    return variants(_spec, types)
