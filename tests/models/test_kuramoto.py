import json
import math

import pytest

from tributaries_base.models.kuramoto import MAX_STEP_S, SCHEMA, TAU, Kuramoto, factories
from tributaries_base.plumbing import Port, Snapshot
from tributaries_base.plumbing.config import parse_config


def kuramoto(key_kind="symmetric", **config) -> Kuramoto:
    model = Kuramoto(key_kind)
    model.configure(parse_config(SCHEMA, json.dumps({"seed": 7, **config})))
    return model


def weights(entries) -> Snapshot:
    return Snapshot(1, 0.0, entries)


def run(model: Kuramoto, frame: Snapshot, seconds: float, start: float = 1000.0):
    """Step at the model's rate for `seconds`; return the last output."""
    period = model.period()
    out = None
    for n in range(round(seconds / period) + 1):
        out = model.step(start + n * period, [frame])
    return out


def phase_gap(out, a, b) -> float:
    """|θa − θb|, folded into [0, π]."""
    d = (out[a][0] - out[b][0]) % TAU
    return min(d, TAU - d)


def test_defaults():
    config = parse_config(SCHEMA, "{}")
    assert config == {
        "coupling": 0.1,
        "normalize": True,
        "frequency_hz": 1.0,
        "frequency_spread_hz": 0.1,
        "rate_hz": 60,
        "seed": None,
    }


def test_nothing_until_there_is_input():
    assert kuramoto().step(1000.0, [None]) is None


def test_one_per_id_including_ones_only_in_self_pairs():
    out = kuramoto().step(1000.0, [weights({("a", "a"): (1.0,), ("b", "b"): (1.0,), ("b", "c"): (2.0,)})])
    assert out is not None
    assert set(out) == {"a", "b", "c"}
    assert all(len(values) == 2 for values in out.values())


def test_no_input_ids_means_an_empty_frame():
    assert kuramoto().step(1000.0, [weights({})]) == {}


def test_uncoupled_phase_grows_at_the_natural_frequency_and_is_unwrapped():
    model = kuramoto(frequency_hz=2.0, frequency_spread_hz=0)
    frame = weights({("a", "a"): (1.0,)})
    first = model.step(1000.0, [frame])
    last = run(model, frame, 3.0 - model.period(), start=1000.0 + model.period())  # ends at 1003.0
    assert first is not None and last is not None
    assert last["a"][1] == pytest.approx(TAU * 2.0)
    # Three seconds at 2 Hz is six cycles: well past 2π, because θ doesn't wrap.
    assert last["a"][0] - first["a"][0] == pytest.approx(TAU * 2.0 * 3.0, rel=1e-6)
    assert last["a"][0] > TAU * 6


def test_strong_coupling_locks_two_together():
    model = kuramoto(coupling=5.0)
    frame = weights({("a", "a"): (1.0,), ("a", "b"): (1.0,), ("b", "b"): (1.0,)})
    start = model.step(1000.0, [frame])
    assert start is not None and phase_gap(start, "a", "b") > 1.0  # they start well apart
    out = run(model, frame, 10.0, start=1000.0 + model.period())
    assert out["a"][1] == pytest.approx(out["b"][1], abs=1e-6)  # the same speed once locked
    # Locked at a steady offset, the faster one ahead: with N = 2, the gap φ
    # obeys dφ/dt = Δω − K·w·sin φ, so it settles where sin φ = Δω / (K·w).
    omegas = model._omegas()  # noqa: SLF001
    expected = math.asin(abs(omegas["a"] - omegas["b"]) / (5.0 * 1.0))
    assert phase_gap(out, "a", "b") == pytest.approx(expected, abs=1e-6)


def test_without_coupling_they_drift_at_their_own_speeds():
    out = run(kuramoto(coupling=0), weights({("a", "b"): (100.0,)}), 1.0)
    assert out["a"][1] != pytest.approx(out["b"][1])


def test_huge_weights_stay_stable():
    # Two people almost on top of each other: inverse-square gives ~10⁴.
    out = run(kuramoto(coupling=1.0), weights({("a", "b"): (10_000.0,)}), 2.0)
    assert phase_gap(out, "a", "b") < 1e-3
    assert out["a"][1] == pytest.approx(TAU * 1.0, abs=TAU * 0.5)  # near the mean, not flung off
    assert all(math.isfinite(v) for values in out.values() for v in values)


def test_asymmetric_a_b_means_a_pulls_b():
    model = kuramoto("asymmetric", coupling=5.0)
    frame = weights({("a", "b"): (1.0,)})
    first = model.step(1000.0, [frame])
    out = run(model, frame, 10.0, start=1000.0 + model.period())
    assert first is not None and out is not None
    omegas = model._omegas()  # noqa: SLF001
    assert out["a"][1] == pytest.approx(omegas["a"])  # nobody pulls a
    assert out["b"][1] == pytest.approx(omegas["a"], abs=1e-6)  # b is dragged to a's speed
    # Only b moves: dφ/dt = Δω − (K/N)·w·sin φ, so sin φ = Δω / (K·w / 2).
    expected = math.asin(abs(omegas["a"] - omegas["b"]) / (5.0 * 1.0 / 2))
    assert phase_gap(out, "a", "b") == pytest.approx(expected, abs=1e-6)


def test_newcomers_join_and_the_departed_are_dropped():
    model = kuramoto()
    first = model.step(1000.0, [weights({("a", "b"): (1.0,)})])
    later = model.step(1000.1, [weights({("b", "c"): (1.0,)})])
    assert first is not None and later is not None
    assert set(later) == {"b", "c"}
    assert later["b"][0] > first["b"][0]  # b carried on


def test_a_long_gap_advances_at_most_max_step():
    model = kuramoto(frequency_spread_hz=0)
    frame = weights({("a", "a"): (1.0,)})
    first = model.step(1000.0, [frame])
    after_pause = model.step(1060.0, [frame])  # a minute later, as after a pause
    assert first is not None and after_pause is not None
    assert after_pause["a"][0] - first["a"][0] == pytest.approx(TAU * MAX_STEP_S)


def test_a_seed_gives_each_id_the_same_frequency_and_start_every_time():
    frame = weights({("a", "b"): (1.0,)})
    one = kuramoto(seed=3, coupling=0).step(1000.0, [frame])
    two = kuramoto(seed=3, coupling=0).step(1000.0, [frame])
    other = kuramoto(seed=4, coupling=0).step(1000.0, [frame])
    assert one == two
    assert one != other
    assert one is not None and one["a"][1] != one["b"][1]  # spread: different frequencies


def test_changing_the_frequency_applies_at_once():
    model = kuramoto(frequency_spread_hz=0)
    frame = weights({("a", "a"): (1.0,)})
    model.step(1000.0, [frame])
    model.configure(parse_config(SCHEMA, json.dumps({"seed": 7, "frequency_hz": 3.0, "frequency_spread_hz": 0})))
    out = model.step(1000.0 + model.period(), [frame])
    assert out is not None and out["a"][1] == pytest.approx(TAU * 3.0)


def test_reset_starts_the_phases_over():
    model = kuramoto(frequency_spread_hz=0)
    frame = weights({("a", "a"): (1.0,)})
    first = model.step(1000.0, [frame])
    run(model, frame, 2.0, start=1000.0 + model.period())
    model.reset()
    again = model.step(2000.0, [frame])
    assert first == again  # same seed: same starting phase


def test_one_factory_per_weight_type():
    specs = factories()
    assert [s.name for s in specs] == ["kuramoto/symmetric/1", "kuramoto/asymmetric/1"]
    assert specs[0].input == Port("symmetric", 1)
    assert specs[0].output == Port("single", 2)
    with pytest.raises(ValueError, match="pairs with one weight"):
        factories({"single": [1]})
