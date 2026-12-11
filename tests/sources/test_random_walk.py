import pytest

from tributaries_base.plumbing.config import parse_config
from tributaries_base.sources.random_walk import SCHEMA, RandomWalk, _reflect


def walk(**config) -> RandomWalk:
    w = RandomWalk()
    import json

    w.configure(parse_config(SCHEMA, json.dumps({"seed": 1, **config})))
    return w


def test_makes_count_walkers_in_the_unit_square():
    w = walk(count=4)
    entries = w.produce(0.0)
    assert sorted(entries) == ["w1", "w2", "w3", "w4"]
    for _ in range(200):
        for x, y in w.produce(0.0).values():
            assert 0.0 <= x <= 1.0 and 0.0 <= y <= 1.0


def test_ids_are_stable_while_walkers_move():
    w = walk(count=3)
    first = w.produce(0.0)
    second = w.produce(0.0)
    assert first.keys() == second.keys()
    assert first != second


def test_changing_count_adds_new_ids_and_removes_the_newest():
    w = walk(count=2)
    w.produce(0.0)
    w.configure(parse_config(SCHEMA, '{"seed": 1, "count": 4}'))
    assert sorted(w.produce(0.0)) == ["w1", "w2", "w3", "w4"]
    w.configure(parse_config(SCHEMA, '{"seed": 1, "count": 1}'))
    assert list(w.produce(0.0)) == ["w1"]
    w.configure(parse_config(SCHEMA, '{"seed": 1, "count": 0}'))
    assert w.produce(0.0) == {}


def test_churn_replaces_walkers_with_never_reused_ids():
    w = walk(count=3, churn=1.0)
    seen: set[object] = set()
    previous = set(w.produce(0.0))
    for _ in range(20):
        current = set(w.produce(0.0))
        assert len(current) == 3
        new = current - previous
        assert len(new) == 1
        assert not (new & seen), "an ID came back"
        seen |= previous
        previous = current


def test_reset_with_a_seed_repeats_the_walk():
    w = walk(count=2)
    first = [w.produce(0.0) for _ in range(5)]
    w.reset()
    assert [w.produce(0.0) for _ in range(5)] == first


@pytest.mark.parametrize(("x", "folded"), [(0.5, 0.5), (1.2, 0.8), (-0.3, 0.3), (2.1, 0.1)])
def test_reflect(x, folded):
    assert _reflect(x) == pytest.approx(folded)
