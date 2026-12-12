import pytest

from tributaries_base.plumbing.config import ConfigError, check_schema, parse_config

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "rate": {"type": "number", "minimum": 0, "default": 30},
        "mode": {"enum": ["a", "b"], "default": "a"},
        "inner": {
            "type": "object",
            "default": {},
            "properties": {"gain": {"type": "number", "default": 1.5}},
        },
    },
}


def test_defaults_fill_in_including_nested_objects():
    assert parse_config(SCHEMA, "{}") == {"rate": 30, "mode": "a", "inner": {"gain": 1.5}}
    assert parse_config(SCHEMA, "") == {"rate": 30, "mode": "a", "inner": {"gain": 1.5}}


def test_given_values_win():
    assert parse_config(SCHEMA, '{"rate": 5, "inner": {"gain": 2}}') == {
        "rate": 5,
        "mode": "a",
        "inner": {"gain": 2},
    }


def test_defaults_are_copied_not_shared():
    first = parse_config(SCHEMA, "{}")
    first["inner"]["gain"] = 99
    assert parse_config(SCHEMA, "{}")["inner"]["gain"] == 1.5


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("{nope", "not valid JSON"),
        ("[1, 2]", "must be a JSON object"),
        ('{"rate": -1}', "rate"),
        ('{"mode": "c"}', "mode"),
        ('{"extra": 1}', "extra"),
    ],
)
def test_rejections(text, message):
    with pytest.raises(ConfigError, match=message):
        parse_config(SCHEMA, text)


def test_no_schema_accepts_any_object():
    assert parse_config(None, '{"x": 1}') == {"x": 1}


def test_check_schema_catches_bad_schemas_and_defaults():
    check_schema(SCHEMA)
    with pytest.raises(Exception):
        check_schema({"type": "nonsense"})
    with pytest.raises(ValueError, match="defaults"):
        check_schema({"type": "object", "properties": {"n": {"type": "integer", "default": "x"}}})
