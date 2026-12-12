"""Keep only the 2D points inside a rectangle, or clamp them into it."""

from __future__ import annotations

from typing import Any

from ..plumbing import Adapter, Entries, FactorySpec, Key, Port, Snapshot, Values

NAME = "rect-clip"

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "x_min": {"type": "number", "default": 0, "description": "Left edge."},
        "x_max": {"type": "number", "default": 1, "description": "Right edge."},
        "y_min": {"type": "number", "default": 0, "description": "Bottom edge."},
        "y_max": {"type": "number", "default": 1, "description": "Top edge."},
        "mode": {
            "enum": ["drop", "clamp"],
            "default": "drop",
            "description": "drop: points outside disappear. clamp: they move to the nearest edge.",
        },
    },
}


class RectClip(Adapter):
    def configure(self, config: dict[str, Any]) -> None:
        if config["x_min"] > config["x_max"] or config["y_min"] > config["y_max"]:
            raise ValueError("The rectangle's minimums must not exceed its maximums")
        super().configure(config)

    def transform(self, frame: Snapshot) -> Entries:
        c = self.config
        out: dict[Key, Values] = {}
        for key, (x, y) in frame.entries.items():
            inside = c["x_min"] <= x <= c["x_max"] and c["y_min"] <= y <= c["y_max"]
            if inside:
                out[key] = (x, y)
            elif c["mode"] == "clamp":
                out[key] = (
                    min(max(x, c["x_min"]), c["x_max"]),
                    min(max(y, c["y_min"]), c["y_max"]),
                )
        return out


def factories() -> list[FactorySpec]:
    return [
        FactorySpec(
            name=NAME,
            description="Keeps the 2D points inside a rectangle, dropping the rest or clamping them to its edges.",
            behavior=RectClip,
            input=Port("single", 2),
            output=Port("single", 2),
            config_schema=SCHEMA,
        )
    ]
