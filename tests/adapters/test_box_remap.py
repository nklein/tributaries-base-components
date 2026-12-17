import json

import pytest

from tributaries_base.adapters.box_remap import BoxRemap, schema
from tributaries_base.plumbing import Snapshot
from tributaries_base.plumbing.config import ConfigError, parse_config


def remap(dimension: int, config: dict | str = "{}") -> BoxRemap:
    b = BoxRemap(dimension)
    b.configure(parse_config(schema(dimension), config if isinstance(config, str) else json.dumps(config)))
    return b


def test_defaults_are_unit_box_to_unit_box():
    b = remap(2)
    assert b.config == {"from": {"min": [0, 0], "max": [1, 1]}, "to": {"min": [0, 0], "max": [1, 1]}}
    assert b.transform(Snapshot(1, 0.0, {"p": (0.25, 2.0)})) == {"p": (0.25, 2.0)}


def test_unit_square_to_minus_one_to_one():
    b = remap(2, {"to": {"min": [-1, -1]}})
    frame = Snapshot(1, 0.0, {"lo": (0.0, 0.0), "mid": (0.5, 0.5), "hi": (1.0, 1.0)})
    assert b.transform(frame) == {"lo": (-1.0, -1.0), "mid": (0.0, 0.0), "hi": (1.0, 1.0)}


def test_each_axis_stretches_separately_in_three_dimensions():
    b = remap(3, {"from": {"min": [0, 0, 0], "max": [2, 4, 8]}, "to": {"min": [0, 10, -1], "max": [1, 11, 1]}})
    assert b.transform(Snapshot(1, 0.0, {"p": (1.0, 1.0, 4.0)})) == {"p": (0.5, 10.25, 0.0)}


def test_points_outside_are_mapped_not_clipped():
    b = remap(1, {"to": {"min": [0], "max": [10]}})
    assert b.transform(Snapshot(1, 0.0, {"p": (-0.5,), "q": (1.5,)})) == {"p": (-5.0,), "q": (15.0,)}


def test_swapped_corners_flip_an_axis():
    b = remap(2, {"to": {"min": [0, 1], "max": [1, 0]}})
    assert b.transform(Snapshot(1, 0.0, {"p": (0.25, 0.25)})) == {"p": (0.25, 0.75)}


def test_pair_keys_pass_through():
    b = remap(1, {"to": {"max": [2]}}).transform(Snapshot(1, 0.0, {("a", "b"): (0.5,)}))
    assert b == {("a", "b"): (1.0,)}


def test_flat_input_box_is_rejected_and_old_config_kept():
    b = remap(2, {"to": {"max": [2, 2]}})
    with pytest.raises(ValueError, match="axis 1"):
        b.configure(parse_config(schema(2), json.dumps({"from": {"min": [0, 3], "max": [1, 3]}})))
    assert b.transform(Snapshot(1, 0.0, {"p": (1.0, 1.0)})) == {"p": (2.0, 2.0)}


def test_flat_output_box_is_allowed():
    b = remap(2, {"to": {"min": [0, 5], "max": [1, 5]}})
    assert b.transform(Snapshot(1, 0.0, {"p": (0.5, 0.9)})) == {"p": (0.5, 5.0)}


@pytest.mark.parametrize("text", ['{"from": {"min": [NaN, 0]}}', '{"to": {"max": [1, 1e400]}}'])
def test_non_finite_numbers_are_rejected(text):
    with pytest.raises(ValueError):
        BoxRemap(2).configure(parse_config(schema(2), text))


@pytest.mark.parametrize(
    "config",
    [{"from": {"min": [0]}}, {"to": {"max": [1, 1, 1]}}, {"from": {"centre": [0, 0]}}, {"onto": {}}],
)
def test_wrong_shapes_are_rejected(config):
    with pytest.raises(ConfigError):
        parse_config(schema(2), json.dumps(config))
