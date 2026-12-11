"""Log frames as text, for any port type."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterable, Mapping
from typing import Any

from ..plumbing import FactorySpec, KeyKind, Port, Sink, Snapshot, variant_name, variants

NAME = "log"

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "interval_s": {
            "type": "number",
            "minimum": 0,
            "default": 1.0,
            "description": "Seconds between log lines; frames in between are skipped. 0 logs every frame.",
        },
        "max_entries": {
            "type": "integer",
            "minimum": 0,
            "default": 10,
            "description": "Most entries shown per line; the rest are counted.",
        },
        "label": {
            "type": "string",
            "default": "",
            "description": "Text at the start of each line, to tell several loggers apart.",
        },
    },
}

log = logging.getLogger("tributaries.log")


class Log(Sink):
    """One line per frame (at most one per interval), such as:

    walkers seq=42 3 entries: w1=(0.12, 0.88) w2=(0.5, 0.31) w3=(0.07, 0.6)
    """

    def __init__(self) -> None:
        super().__init__()
        self._last_logged = float("-inf")
        self._last_seq: int | None = None

    def reset(self) -> None:
        self._last_logged = float("-inf")
        self._last_seq = None

    def consume(self, frame: Snapshot) -> None:
        now = time.monotonic()
        if now - self._last_logged < self.config["interval_s"]:
            return
        self._last_logged = now
        log.info("%s", format_frame(frame, self.config["max_entries"], self.config["label"]))


def format_frame(frame: Snapshot, max_entries: int, label: str = "") -> str:
    items = sorted(frame.entries.items(), key=lambda kv: str(kv[0]))
    shown = " ".join(f"{_key(k)}=({', '.join(f'{v:.4g}' for v in vs)})" for k, vs in items[:max_entries])
    more = f" ... and {len(items) - max_entries} more" if len(items) > max_entries else ""
    head = f"{label} " if label else ""
    return f"{head}seq={frame.seq} {len(items)} entries: {shown}{more}".rstrip()


def _key(key: object) -> str:
    return f"{key[0]}~{key[1]}" if isinstance(key, tuple) else str(key)


def _spec(key_kind: KeyKind, dimension: int) -> FactorySpec:
    port = Port(key_kind, dimension)
    return FactorySpec(
        name=variant_name(NAME, key_kind, dimension),
        description=f"Logs {port} frames as text, at most one line per interval.",
        behavior=Log,
        input=port,
        config_schema=SCHEMA,
    )


def factories(types: Mapping[KeyKind, Iterable[int]]) -> list[FactorySpec]:
    """One factory per port type, named like "log/single/2"."""
    return variants(_spec, types)
