import pytest

from tributaries_base.plumbing import Bounds, FactorySpec, Port, Sink, variant_name, variants


class _Drop(Sink):
    def consume(self, frame):
        pass


def _spec(key_kind, dimension):
    return FactorySpec(
        name=variant_name("drop", key_kind, dimension),
        description="",
        behavior=_Drop,
        input=Port(key_kind, dimension),
    )


def test_variants_make_one_spec_per_type():
    specs = variants(_spec, {"single": [1, 2], "symmetric": [1], "asymmetric": [1]})
    assert [s.name for s in specs] == [
        "drop/single/1",
        "drop/single/2",
        "drop/symmetric/1",
        "drop/asymmetric/1",
    ]
    assert specs[1].input == Port("single", 2)


def test_variants_reject_unknown_kinds_and_dimensions():
    with pytest.raises(ValueError, match="key kind"):
        variants(_spec, {"pair": [1]})  # type: ignore[dict-item]
    with pytest.raises(ValueError, match="outside"):
        variants(_spec, {"single": [17]})


def test_upstream_bounds_default_from_input():
    assert _spec("single", 1).upstream_bounds == Bounds(1, 1)
    source = FactorySpec(name="s", description="", behavior=_Drop, output=Port("single", 1))
    assert source.upstream_bounds == Bounds(0, 0)
