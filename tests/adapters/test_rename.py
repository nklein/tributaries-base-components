import json

from tributaries_base.adapters.rename import SCHEMA, Rename, factories
from tributaries_base.plumbing import Port, Snapshot
from tributaries_base.plumbing.config import parse_config


def rename(key_kind="single", **config) -> Rename:
    r = Rename(key_kind)
    r.configure(parse_config(SCHEMA, json.dumps(config)))
    return r


def test_mapping_then_prefix():
    r = rename(mapping={"a": "alice"}, prefix="p-")
    out = r.transform(Snapshot(1, 0.0, {"a": (1.0,), "b": (2.0,)}))
    assert out == {"p-alice": (1.0,), "p-b": (2.0,)}


def test_drop_unmapped():
    r = rename(mapping={"a": "alice"}, drop_unmapped=True)
    assert r.transform(Snapshot(1, 0.0, {"a": (1.0,), "b": (2.0,)})) == {"alice": (1.0,)}


def test_collisions_keep_the_first_in_sorted_order():
    r = rename(mapping={"a": "x", "b": "x"})
    assert r.transform(Snapshot(1, 0.0, {"b": (2.0,), "a": (1.0,)})) == {"x": (1.0,)}


def test_pairs_rename_both_ids():
    r = rename("asymmetric", mapping={"a": "z"})
    out = r.transform(Snapshot(1, 0.0, {("a", "b"): (1.0,), ("b", "a"): (2.0,)}))
    assert out == {("z", "b"): (1.0,), ("b", "z"): (2.0,)}


def test_symmetric_pairs_are_reordered_and_collapsed_pairs_dropped():
    r = rename("symmetric", mapping={"a": "z", "c": "b"})
    out = r.transform(Snapshot(1, 0.0, {("a", "b"): (1.0,), ("b", "c"): (2.0,)}))
    assert out == {("b", "z"): (1.0,)}  # (b, c) became (b, b): dropped


def test_self_pairs_that_came_in_as_self_pairs_stay():
    r = rename("symmetric", mapping={"a": "z"}, prefix="p-")
    out = r.transform(Snapshot(1, 0.0, {("a", "a"): (0.0,), ("b", "b"): (0.0,), ("a", "b"): (1.0,)}))
    assert out == {("p-z", "p-z"): (0.0,), ("p-b", "p-b"): (0.0,), ("p-b", "p-z"): (1.0,)}


def test_one_factory_per_type_with_matching_ports():
    specs = factories({"single": [2], "symmetric": [1]})
    assert [s.name for s in specs] == ["rename/single/2", "rename/symmetric/1"]
    assert specs[0].input == specs[0].output == Port("single", 2)
    behavior = specs[1].behavior()
    assert isinstance(behavior, Rename)
