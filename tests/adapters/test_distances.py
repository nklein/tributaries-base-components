import pytest

from tributaries_base.adapters.distances import SCHEMA, Distances, factories
from tributaries_base.plumbing import Port, Snapshot
from tributaries_base.plumbing.config import parse_config


def distances(config: str = "{}") -> Distances:
    d = Distances()
    d.configure(parse_config(SCHEMA, config))
    return d


def test_one_entry_per_unordered_pair():
    frame = Snapshot(1, 0.0, {"b": (3.0, 4.0), "a": (0.0, 0.0), "c": (0.0, 1.0)})
    out = distances().transform(frame)
    assert out.keys() == {("a", "b"), ("a", "c"), ("b", "c")}
    assert out[("a", "b")] == pytest.approx((5.0,))
    assert out[("a", "c")] == pytest.approx((1.0,))


def test_squared():
    out = distances('{"squared": true}').transform(Snapshot(1, 0.0, {"a": (0.0, 0.0), "b": (3.0, 4.0)}))
    assert out[("a", "b")] == pytest.approx((25.0,))


@pytest.mark.parametrize("entries", [{}, {"only": (1.0, 1.0)}])
def test_fewer_than_two_points_gives_an_empty_frame(entries):
    assert distances().transform(Snapshot(1, 0.0, entries)) == {}


def test_one_factory_per_dimension():
    specs = factories([1, 3])
    assert [s.name for s in specs] == ["distances/single/1", "distances/single/3"]
    assert specs[1].input == Port("single", 3)
    assert specs[1].output == Port("symmetric", 1)
