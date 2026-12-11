import pytest

from tributaries_base.adapters.distances import SCHEMA, Distances, factories
from tributaries_base.plumbing import Port, Snapshot
from tributaries_base.plumbing.config import parse_config


def distances(config: str = "{}") -> Distances:
    d = Distances()
    d.configure(parse_config(SCHEMA, config))
    return d


def test_one_entry_per_unordered_pair_including_self_pairs():
    frame = Snapshot(1, 0.0, {"b": (3.0, 4.0), "a": (0.0, 0.0), "c": (0.0, 1.0)})
    out = distances().transform(frame)
    assert out.keys() == {("a", "a"), ("a", "b"), ("a", "c"), ("b", "b"), ("b", "c"), ("c", "c")}
    assert out[("a", "b")] == pytest.approx((5.0,))
    assert out[("a", "c")] == pytest.approx((1.0,))
    assert out[("b", "b")] == (0.0,)


def test_squared():
    out = distances('{"squared": true}').transform(Snapshot(1, 0.0, {"a": (0.0, 0.0), "b": (3.0, 4.0)}))
    assert out[("a", "b")] == pytest.approx((25.0,))


def test_one_point_gives_its_self_pair():
    # Not an empty frame, which would say nobody is there.
    assert distances().transform(Snapshot(1, 0.0, {"only": (1.0, 1.0)})) == {("only", "only"): (0.0,)}


def test_no_points_gives_an_empty_frame():
    assert distances().transform(Snapshot(1, 0.0, {})) == {}


def test_one_factory_per_dimension():
    specs = factories([1, 3])
    assert [s.name for s in specs] == ["distances/single/1", "distances/single/3"]
    assert specs[1].input == Port("single", 3)
    assert specs[1].output == Port("symmetric", 1)
