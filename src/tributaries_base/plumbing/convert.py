"""Translation between protobuf messages and the plain types in types.py.

The only module, along with host.py, instance.py, and registration.py, that
touches protobuf.
"""

from __future__ import annotations

import json

import protovalidate
from tributaries.v1 import factory_pb2, frame_pb2, port_pb2

from .spec import FactorySpec
from .types import Bounds, Entries, Key, KeyKind, Port, Snapshot, Values

_TO_PROTO_KIND: dict[KeyKind, port_pb2.KeyKind] = {
    "single": port_pb2.KEY_KIND_SINGLE,
    "symmetric": port_pb2.KEY_KIND_PAIR_SYMMETRIC,
    "asymmetric": port_pb2.KEY_KIND_PAIR_ASYMMETRIC,
}
_FROM_PROTO_KIND: dict[port_pb2.KeyKind, KeyKind] = {v: k for k, v in _TO_PROTO_KIND.items()}


class FrameError(ValueError):
    """A frame doesn't fit its port, or breaks the protocol's rules."""


# ---- Factory descriptions ----------------------------------------------------


def bounds_to_proto(bounds: Bounds) -> port_pb2.Bounds:
    message = port_pb2.Bounds(min=bounds.min)
    if bounds.max is not None:
        message.max = bounds.max
    return message


def port_to_proto(port: Port) -> port_pb2.Port:
    return port_pb2.Port(
        type=port_pb2.PortType(key_kind=_TO_PROTO_KIND[port.key_kind], dimension=port.dimension),
        entries=bounds_to_proto(port.entries),
    )


def port_from_proto(message: port_pb2.Port) -> Port:
    key_kind = _FROM_PROTO_KIND.get(message.type.key_kind)
    if key_kind is None:
        raise FrameError("port has no key kind")
    entries = Bounds(
        message.entries.min,
        message.entries.max if message.entries.HasField("max") else None,
    )
    return Port(key_kind, message.type.dimension, entries)


def factory_info(spec: FactorySpec) -> factory_pb2.FactoryInfo:
    info = factory_pb2.FactoryInfo(name=spec.name, description=spec.description)
    if spec.max_instances is not None:
        info.max_instances = spec.max_instances
    if spec.input is not None:
        info.input.CopyFrom(port_to_proto(spec.input))
    if spec.output is not None:
        info.output.CopyFrom(port_to_proto(spec.output))
    if spec.upstreams is not None:
        info.upstreams.CopyFrom(bounds_to_proto(spec.upstreams))
    if spec.config_schema is not None:
        info.configuration_schema = json.dumps(spec.config_schema)
    protovalidate.validate(info)
    return info


# ---- Frames ------------------------------------------------------------------


def to_frame(seq: int, time: float, entries: Entries, port: Port) -> frame_pb2.Frame:
    """Build a frame for `port` from entries. Symmetric pairs may be given in
    either order; they are put in the order the protocol requires."""
    frame = frame_pb2.Frame(seq=seq)
    frame.time.FromNanoseconds(round(time * 1e9))

    if port.key_kind == "single":
        frame.entries.SetInParent()
        for key in sorted(entries, key=str):
            if not isinstance(key, str):
                raise FrameError(f"key {key!r} should be a single ID for a {port} port")
            entry = frame.entries.entries.add(values=_check_values(key, entries[key], port))
            entry.key.value = key
    else:
        symmetric = port.key_kind == "symmetric"
        frame.paired_entries.symmetric = symmetric
        pairs: dict[tuple[str, str], Values] = {}
        for key, values in entries.items():
            if not (isinstance(key, tuple) and len(key) == 2):
                raise FrameError(f"key {key!r} should be a pair of IDs for a {port} port")
            a, b = key
            if symmetric:
                if a == b:
                    raise FrameError(f"symmetric pair {key!r} pairs an ID with itself")
                a, b = min(a, b), max(a, b)
            if (a, b) in pairs:
                raise FrameError(f"pair {(a, b)!r} appears twice")
            pairs[(a, b)] = _check_values(key, values, port)
        for a, b in sorted(pairs):
            paired = frame.paired_entries.entries.add(values=pairs[(a, b)])
            paired.a.value = a
            paired.b.value = b

    _validate(frame)
    return frame


def from_frame(frame: frame_pb2.Frame, port: Port) -> Snapshot:
    """Read a frame that should fit `port`. Raises FrameError if it doesn't."""
    _validate(frame)
    entries: dict[Key, Values] = {}
    payload = frame.WhichOneof("payload")

    if port.key_kind == "single":
        if payload != "entries":
            raise FrameError(f"expected single entries for a {port} port, got {payload}")
        for entry in frame.entries.entries:
            if entry.key.value in entries:
                raise FrameError(f"key {entry.key.value!r} appears twice")
            entries[entry.key.value] = _check_values(entry.key.value, entry.values, port)
    else:
        if payload != "paired_entries":
            raise FrameError(f"expected paired entries for a {port} port, got {payload}")
        if frame.paired_entries.symmetric != (port.key_kind == "symmetric"):
            raise FrameError(f"symmetric flag doesn't match a {port} port")
        for paired in frame.paired_entries.entries:
            key = (paired.a.value, paired.b.value)
            if key in entries:
                raise FrameError(f"pair {key!r} appears twice")
            entries[key] = _check_values(key, paired.values, port)

    return Snapshot(seq=frame.seq, time=frame.time.ToNanoseconds() / 1e9, entries=entries)


def _check_values(key: Key, values: object, port: Port) -> Values:
    result = tuple(float(v) for v in values)  # type: ignore[attr-defined]
    if len(result) != port.dimension:
        raise FrameError(f"entry {key!r} has {len(result)} values; a {port} port needs {port.dimension}")
    return result


def _validate(frame: frame_pb2.Frame) -> None:
    try:
        protovalidate.validate(frame)
    except protovalidate.ValidationError as e:
        raise FrameError("; ".join(v.proto.message for v in e.violations)) from e
