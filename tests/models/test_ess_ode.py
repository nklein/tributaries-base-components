import json

import pytest

from tributaries_base.models.ess_ode import SCHEMA, EssOde, factories, payoff_mix
from tributaries_base.plumbing import Snapshot
from tributaries_base.plumbing.config import parse_config

T1 = (1.0, 0, 0, 0, 0, 0)
T2 = (0, 1.0, 0, 0, 0, 0)
T3 = (0, 0, 1.0, 0, 0, 0)
T4 = (0, 0, 0, 1.0, 0, 0)
T5 = (0, 0, 0, 0, 1.0, 0)
CYCLE_MIDDLE = (1 / 3, 1 / 3, 1 / 3, 0, 0, 0)
EVEN = (1 / 6,) * 6


def model(**config) -> EssOde:
    m = EssOde()
    m.configure(parse_config(SCHEMA, json.dumps({"speed": 50, **config})))
    return m


def run(m: EssOde, entries, seconds: float, start: float = 1000.0):
    """Step at the model's rate for `seconds` of wall time; return the last output."""
    period = m.period()
    out = None
    for n in range(round(seconds / period) + 1):
        out = m.step(start + n * period, [Snapshot(n, 0.0, entries)])
    return out


def test_payoff_mix_drops_cohesion_and_rescales():
    assert payoff_mix((0.2, 0.2, 0, 0, 0, 0.6)) == pytest.approx((0.5, 0.5, 0, 0, 0))
    assert payoff_mix((0, 0, 0, 0, 0, 1.0)) == pytest.approx((0.2,) * 5)


def test_nothing_until_there_is_input():
    assert model().step(1000.0, [None]) is None


def test_new_species_start_with_founders():
    out = model(founders=7, speed=0.1).step(1000.0, [Snapshot(1, 0.0, {"a": T4})])
    assert out is not None and out["a"][0] == pytest.approx(7, rel=0.05)


def test_middle_of_the_cycle_holds_steady():
    out = run(model(), {"a": CYCLE_MIDDLE}, 10)
    assert out["a"][0] > 500


def test_lone_cycle_corner_dies_out_and_stays_at_zero():
    out = run(model(), {"a": T1}, 10)
    assert out == {"a": (0.0,)}


def test_three_corners_survive_together():
    out = run(model(), {"a": T1, "b": T2, "c": T3}, 10)
    assert all(out[k][0] > 100 for k in "abc")


def test_lone_scrounger_crashes_but_producer_and_scrounger_coexist():
    assert run(model(), {"s": T5}, 5) == {"s": (0.0,)}
    out = run(model(), {"p": T4, "s": T5}, 10)
    assert out["p"][0] > 100 and out["s"][0] > 100


def test_even_mix_dwindles():
    assert run(model(), {"a": EVEN}, 20) == {"a": (0.0,)}


def test_species_outlives_its_id_until_it_dies_out():
    m = model()
    run(m, {"p": T4}, 2)
    out = m.step(2000.0, [Snapshot(1, 0.0, {})])
    assert out is not None and out["p"][0] > 100  # gone from the input, still alive


def test_dead_species_without_an_id_is_dropped():
    m = model()
    run(m, {"a": T1}, 10)
    assert m.step(5000.0, [Snapshot(1, 0.0, {})]) == {}


def test_dead_species_is_not_reseeded_while_its_id_stays():
    m = model()
    run(m, {"a": T1}, 10)
    assert run(m, {"a": CYCLE_MIDDLE}, 5, start=5000.0) == {"a": (0.0,)}


def test_reset_starts_over():
    m = model()
    run(m, {"a": T1}, 10)
    m.reset()
    out = m.step(9000.0, [Snapshot(1, 0.0, {"a": T4})])
    assert out is not None and out["a"][0] > 10


def test_factory_ports():
    (spec,) = factories()
    assert spec.input is not None and spec.output is not None
    assert (spec.input.dimension, spec.output.dimension) == (6, 1)
