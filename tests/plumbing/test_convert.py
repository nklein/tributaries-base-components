import pytest
from tributaries.v1 import frame_pb2, port_pb2

from tributaries_base.plumbing import Bounds, FactorySpec, Port, Source
from tributaries_base.plumbing.convert import (
    FrameError,
    factory_info,
    from_frame,
    port_from_proto,
    port_to_proto,
    to_frame,
)

SINGLE2 = Port("single", 2)
SYM1 = Port("symmetric", 1)
ASYM1 = Port("asymmetric", 1)


def test_single_round_trip():
    frame = to_frame(7, 1234.5, {"b": (3.0, 4.0), "a": (1.0, 2.0)}, SINGLE2)
    assert frame.seq == 7
    assert [e.key.value for e in frame.entries.entries] == ["a", "b"]
    snapshot = from_frame(frame, SINGLE2)
    assert snapshot.seq == 7
    assert snapshot.time == pytest.approx(1234.5)
    assert snapshot.entries == {"a": (1.0, 2.0), "b": (3.0, 4.0)}


def test_empty_frame_still_has_a_payload():
    frame = to_frame(1, 0.0, {}, SINGLE2)
    assert frame.WhichOneof("payload") == "entries"
    assert from_frame(frame, SINGLE2).entries == {}


def test_symmetric_pairs_are_put_in_order():
    frame = to_frame(1, 0.0, {("z", "a"): (5.0,)}, SYM1)
    assert frame.paired_entries.symmetric
    (entry,) = frame.paired_entries.entries
    assert (entry.a.value, entry.b.value) == ("a", "z")
    assert from_frame(frame, SYM1).entries == {("a", "z"): (5.0,)}


def test_symmetric_rejects_both_orders():
    with pytest.raises(FrameError, match="twice"):
        to_frame(1, 0.0, {("a", "b"): (1.0,), ("b", "a"): (1.0,)}, SYM1)


def test_symmetric_allows_self_pairs():
    frame = to_frame(1, 0.0, {("a", "a"): (0.0,), ("a", "b"): (1.0,)}, SYM1)
    assert [(e.a.value, e.b.value) for e in frame.paired_entries.entries] == [("a", "a"), ("a", "b")]
    assert from_frame(frame, SYM1).entries == {("a", "a"): (0.0,), ("a", "b"): (1.0,)}


def test_asymmetric_keeps_both_directions():
    frame = to_frame(1, 0.0, {("a", "b"): (1.0,), ("b", "a"): (2.0,)}, ASYM1)
    assert not frame.paired_entries.symmetric
    assert from_frame(frame, ASYM1).entries == {("a", "b"): (1.0,), ("b", "a"): (2.0,)}


def test_wrong_number_of_values():
    with pytest.raises(FrameError, match="needs 2"):
        to_frame(1, 0.0, {"a": (1.0,)}, SINGLE2)


def test_wrong_key_shape():
    with pytest.raises(FrameError, match="single ID"):
        to_frame(1, 0.0, {("a", "b"): (1.0, 2.0)}, SINGLE2)
    with pytest.raises(FrameError, match="pair"):
        to_frame(1, 0.0, {"a": (1.0,)}, SYM1)


def test_incoming_frame_must_match_the_port():
    single = to_frame(1, 0.0, {"a": (1.0, 2.0)}, SINGLE2)
    with pytest.raises(FrameError, match="paired"):
        from_frame(single, SYM1)
    asym = to_frame(1, 0.0, {("a", "b"): (1.0,)}, ASYM1)
    with pytest.raises(FrameError, match="symmetric flag"):
        from_frame(asym, SYM1)


def test_incoming_frame_is_validated():
    with pytest.raises(FrameError):
        from_frame(frame_pb2.Frame(seq=1), SINGLE2)  # no payload
    unordered = frame_pb2.Frame(seq=1)
    unordered.paired_entries.symmetric = True
    entry = unordered.paired_entries.entries.add(values=[1.0])
    entry.a.value, entry.b.value = "b", "a"
    with pytest.raises(FrameError, match="a.value <= b.value"):
        from_frame(unordered, SYM1)


def test_port_round_trip():
    port = Port("asymmetric", 3, Bounds(1, 5))
    assert port_from_proto(port_to_proto(port)) == port
    unbounded = port_to_proto(Port("single", 1))
    assert not unbounded.entries.HasField("max")


def test_port_without_key_kind():
    with pytest.raises(FrameError):
        port_from_proto(port_pb2.Port())


class _Nothing(Source):
    def produce(self, now):
        return {}


def test_factory_info_leaves_defaults_unset():
    info = factory_info(
        FactorySpec(name="src", description="d", behavior=_Nothing, output=Port("single", 2), config_schema={"type": "object"})
    )
    assert info.name == "src"
    assert not info.HasField("max_instances")
    assert not info.HasField("input")
    assert not info.HasField("upstreams")
    assert info.configuration_schema == '{"type": "object"}'
