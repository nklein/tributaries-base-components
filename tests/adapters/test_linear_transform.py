import json

import pytest

from tributaries_base.adapters.linear_transform import LinearTransform, schema
from tributaries_base.plumbing import Snapshot
from tributaries_base.plumbing.config import ConfigError, parse_config


def transform(dimension: int, text: str = "{}") -> LinearTransform:
    t = LinearTransform(dimension)
    t.configure(parse_config(schema(dimension), text))
    return t


def test_defaults_are_the_identity():
    t = transform(3)
    assert t.config == {
        "scale": 1,
        "matrix": [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]],
        "origin": [0, 0, 0],
        "offset": [0, 0, 0],
    }
    assert t.transform(Snapshot(1, 0.0, {"a": (1.0, -2.0, 3.5)})) == {"a": (1.0, -2.0, 3.5)}


def test_unit_square_to_minus_one_to_one():
    t = transform(2, json.dumps({"scale": 2, "origin": [0.5, 0.5]}))
    frame = Snapshot(1, 0.0, {"lo": (0.0, 0.0), "mid": (0.5, 0.5), "hi": (1.0, 1.0), "x": (0.75, 0.0)})
    assert t.transform(frame) == {"lo": (-1.0, -1.0), "mid": (0.0, 0.0), "hi": (1.0, 1.0), "x": (0.5, -1.0)}


def test_full_formula_with_offset_not_scaled():
    # v' = scale * M * (v - origin) + offset
    t = transform(2, json.dumps({"scale": 3, "matrix": [[0, -1], [1, 0]], "origin": [1, 1], "offset": [10, 20]}))
    # v - origin = (1, 0); rotated 90 degrees = (0, 1); times 3 = (0, 3); plus offset.
    assert t.transform(Snapshot(1, 0.0, {"p": (2.0, 1.0)})) == {"p": (10.0, 23.0)}


def test_one_dimension():
    t = transform(1, json.dumps({"scale": 2, "matrix": [[-1]], "origin": [1], "offset": [5]}))
    assert t.transform(Snapshot(1, 0.0, {"p": (4.0,)})) == {"p": (-1.0,)}


def test_singular_matrix_is_allowed():
    t = transform(2, json.dumps({"matrix": [[1, 0], [0, 0]]}))
    assert t.transform(Snapshot(1, 0.0, {"p": (2.0, 3.0)})) == {"p": (2.0, 0.0)}


def test_pair_keys_pass_through():
    t = transform(1, json.dumps({"scale": 2}))
    frame = Snapshot(1, 0.0, {("a", "a"): (0.0,), ("a", "b"): (1.5,)})
    assert t.transform(frame) == {("a", "a"): (0.0,), ("a", "b"): (3.0,)}


def test_empty_frame_stays_empty():
    assert transform(2).transform(Snapshot(1, 0.0, {})) == {}


@pytest.mark.parametrize(
    "config",
    [
        {"matrix": [[1, 0], [0, 1], [0, 0]]},  # too many rows
        {"matrix": [[1, 0, 0], [0, 1, 0]]},  # rows too long
        {"matrix": [[1], [0, 1]]},  # ragged
        {"matrix": [1, 0, 0, 1]},  # not rows
        {"origin": [0]},
        {"origin": [0, 0, 0]},
        {"offset": [0]},
        {"offset": [0, 0, 0]},
        {"scale": [2, 2]},
        {"shear": 1},
    ],
)
def test_wrong_shapes_are_rejected(config):
    with pytest.raises(ConfigError):
        parse_config(schema(2), json.dumps(config))


@pytest.mark.parametrize(
    "text",
    [
        '{"scale": NaN}',
        '{"scale": Infinity}',
        '{"scale": 1e400}',
        '{"matrix": [[1, 0], [0, -Infinity]]}',
        '{"origin": [NaN, 0]}',
        '{"offset": [0, 1e999]}',
    ],
)
def test_non_finite_numbers_are_rejected_and_old_config_kept(text):
    t = transform(2, json.dumps({"scale": 5}))
    with pytest.raises(ValueError):
        t.configure(parse_config(schema(2), text))
    assert t.config["scale"] == 5
    assert t.transform(Snapshot(1, 0.0, {"p": (1.0, 1.0)})) == {"p": (5.0, 5.0)}


def test_reconfiguring_reverts_omitted_fields_to_defaults():
    t = transform(2, json.dumps({"scale": 2, "offset": [1, 1]}))
    t.configure(parse_config(schema(2), json.dumps({"scale": 3})))
    assert t.transform(Snapshot(1, 0.0, {"p": (1.0, 1.0)})) == {"p": (3.0, 3.0)}
