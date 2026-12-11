import json
import math

import pytest

from tributaries_base.adapters.inverse_square import SCHEMA, InverseSquare, factories
from tributaries_base.plumbing import Port, Snapshot
from tributaries_base.plumbing.config import parse_config


def inverse_square(**config) -> InverseSquare:
    adapter = InverseSquare()
    adapter.configure(parse_config(SCHEMA, json.dumps(config)))
    return adapter


def test_defaults():
    assert parse_config(SCHEMA, "{}") == {"alpha": 1, "epsilon": 0.000001, "square": True}


def test_alpha_over_epsilon_squared_plus_d_squared():
    out = inverse_square(alpha=2, epsilon=0.5).transform(Snapshot(1, 0.0, {("a", "b"): (1.0,), ("a", "c"): (2.0,)}))
    assert out[("a", "b")] == pytest.approx((2 / (0.25 + 1),))
    assert out[("a", "c")] == pytest.approx((2 / (0.25 + 4),))


def test_without_squaring_for_squared_distances():
    out = inverse_square(alpha=2, epsilon=0.5, square=False).transform(Snapshot(1, 0.0, {("a", "c"): (4.0,)}))
    assert out[("a", "c")] == pytest.approx((2 / (0.25 + 4),))


def test_a_self_pair_gives_alpha_over_epsilon_squared():
    out = inverse_square().transform(Snapshot(1, 0.0, {("a", "a"): (0.0,)}))
    assert out[("a", "a")] == pytest.approx((1e12,))


def test_keys_pass_through_including_both_directions():
    frame = Snapshot(1, 0.0, {("a", "b"): (1.0,), ("b", "a"): (3.0,)})
    assert inverse_square().transform(frame).keys() == {("a", "b"), ("b", "a")}


def test_empty_in_empty_out():
    assert inverse_square().transform(Snapshot(1, 0.0, {})) == {}


def test_a_zero_denominator_is_infinite_rather_than_an_error():
    frame = Snapshot(1, 0.0, {("a", "a"): (0.0,)})
    assert inverse_square(epsilon=0).transform(frame)[("a", "a")] == (math.inf,)
    assert inverse_square(alpha=-1, epsilon=0).transform(frame)[("a", "a")] == (-math.inf,)
    assert math.isnan(inverse_square(alpha=0, epsilon=0).transform(frame)[("a", "a")][0])


def test_settings_are_checked():
    with pytest.raises(ValueError):
        parse_config(SCHEMA, '{"alpha": "big"}')
    with pytest.raises(ValueError):
        parse_config(SCHEMA, '{"square": 1}')


def test_one_factory_per_pair_type():
    specs = factories()
    assert [s.name for s in specs] == ["inverse-square/symmetric/1", "inverse-square/asymmetric/1"]
    assert specs[0].input == specs[0].output == Port("symmetric", 1)


def test_refuses_types_it_cant_handle():
    with pytest.raises(ValueError, match="pairs with one value"):
        factories({"single": [1]})
    with pytest.raises(ValueError, match="pairs with one value"):
        factories({"symmetric": [2]})
