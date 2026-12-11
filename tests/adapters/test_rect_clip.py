import json

import pytest

from tributaries_base.adapters.rect_clip import SCHEMA, RectClip
from tributaries_base.plumbing import Snapshot
from tributaries_base.plumbing.config import parse_config

FRAME = Snapshot(seq=1, time=0.0, entries={"in": (0.5, 0.5), "left": (-1.0, 0.5), "high": (0.5, 2.0)})


def clip(**config) -> RectClip:
    c = RectClip()
    c.configure(parse_config(SCHEMA, json.dumps(config)))
    return c


def test_drop_keeps_only_points_inside():
    assert clip().transform(FRAME) == {"in": (0.5, 0.5)}


def test_edges_count_as_inside():
    assert clip().transform(Snapshot(1, 0.0, {"corner": (1.0, 0.0)})) == {"corner": (1.0, 0.0)}


def test_clamp_moves_points_to_the_nearest_edge():
    assert clip(mode="clamp").transform(FRAME) == {"in": (0.5, 0.5), "left": (0.0, 0.5), "high": (0.5, 1.0)}


def test_custom_rectangle():
    assert clip(x_min=-2, x_max=0).transform(FRAME) == {"left": (-1.0, 0.5)}


def test_inverted_rectangle_is_rejected_and_old_config_kept():
    c = clip()
    with pytest.raises(ValueError):
        c.configure(parse_config(SCHEMA, '{"x_min": 2, "x_max": 1}'))
    assert c.config["x_min"] == 0
