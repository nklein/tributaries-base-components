"""Everything a component needs, without touching gRPC or protobuf.

Components subclass Source, Adapter, Model, or Sink, and describe themselves
with a FactorySpec. A Host serves a list of specs on one port.
"""

from .behavior import Adapter, Behavior, Model, Sink, Source
from .host import Host
from .spec import FactorySpec, variant_name, variants
from .types import KEY_KINDS, Bounds, Entries, Key, KeyKind, Port, Snapshot, Values

__all__ = [
    "KEY_KINDS",
    "Adapter",
    "Behavior",
    "Bounds",
    "Entries",
    "FactorySpec",
    "Host",
    "Key",
    "KeyKind",
    "Model",
    "Port",
    "Sink",
    "Snapshot",
    "Source",
    "Values",
    "variant_name",
    "variants",
]
