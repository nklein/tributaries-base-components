import json

import pytest

from tributaries_base.adapters.proximity_weights import ProximityWeights, default_points, factories, schema, weights
from tributaries_base.plumbing import Snapshot
from tributaries_base.plumbing.config import parse_config

POINTS = [[0.2, 0.2], [0.8, 0.2], [0.5, 0.8]]


def adapter(n: int = 3, **config) -> ProximityWeights:
    a = ProximityWeights()
    a.configure(parse_config(schema(n), json.dumps(config)))
    return a


def test_weights_sum_to_one():
    w = weights((0.3, 0.6), POINTS, 0.02)
    assert len(w) == 3
    assert sum(w) == pytest.approx(1.0)


def test_standing_on_a_point_gives_it_nearly_all_the_weight():
    w = weights((0.8, 0.2), POINTS, 0.02)
    assert w[1] > 0.99


def test_equidistant_gives_equal_weights():
    w = weights((0.5, 0.0), [[0.4, 0.0], [0.6, 0.0]], 0.02)
    assert w[0] == pytest.approx(w[1])


def test_smaller_tau_is_sharper():
    assert weights((0.4, 0.3), POINTS, 0.005)[0] > weights((0.4, 0.3), POINTS, 0.05)[0]


def test_far_away_does_not_underflow():
    w = weights((100.0, 100.0), POINTS, 0.001)
    assert sum(w) == pytest.approx(1.0)


def test_torus_wraps_distances():
    points = [[0.05, 0.5], [0.5, 0.5]]
    assert weights((0.95, 0.5), points, 0.02, torus=False)[1] > 0.5
    assert weights((0.95, 0.5), points, 0.02, torus=True)[0] > 0.99


def test_transform_passes_ids_through():
    out = adapter(points=POINTS).transform(Snapshot(1, 0.0, {"a": (0.2, 0.2), "b": (0.5, 0.8)}))
    assert set(out) == {"a", "b"}
    assert out["a"][0] > 0.9 and out["b"][2] > 0.9


def test_empty_in_gives_empty_out():
    assert adapter().transform(Snapshot(1, 0.0, {})) == {}


def test_wrong_number_of_points_is_rejected():
    with pytest.raises(ValueError):
        parse_config(schema(3), json.dumps({"points": [[0, 0], [1, 1]]}))


def test_default_points_are_distinct_and_inside():
    for n in range(2, 9):
        pts = default_points(n)
        assert len({tuple(p) for p in pts}) == n
        assert all(0.1 <= c <= 0.9 for p in pts for c in p)


def test_one_factory_per_count():
    specs = factories([2, 6])
    assert [s.name for s in specs] == ["proximity-weights/2", "proximity-weights/6"]
    assert specs[1].output is not None and specs[1].output.dimension == 6
