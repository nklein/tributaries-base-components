"""Checking a configuration against a factory's JSON Schema."""

from __future__ import annotations

import copy
import json
from collections.abc import Mapping
from typing import Any

import jsonschema


class ConfigError(ValueError):
    """The configuration is not valid JSON or doesn't fit the schema."""


def check_schema(schema: Mapping[str, Any]) -> None:
    """Raise if `schema` is not itself a valid JSON Schema, or its defaults
    don't fit it. Called when a host starts, so mistakes show up early."""
    jsonschema.Draft202012Validator.check_schema(schema)
    try:
        parse_config(schema, "{}")
    except ConfigError as e:
        raise ValueError(f"Schema defaults don't fit the schema: {e}") from e


def parse_config(schema: Mapping[str, Any] | None, text: str) -> dict[str, Any]:
    """Parse a JSON configuration, fill in the schema's defaults, and check it.

    Defaults come from `default` on each property, including properties of
    nested objects. Raises ConfigError, leaving nothing changed.
    """
    try:
        config = json.loads(text) if text.strip() else {}
    except json.JSONDecodeError as e:
        raise ConfigError(f"Configuration is not valid JSON: {e}") from e
    if not isinstance(config, dict):
        raise ConfigError("Configuration must be a JSON object")
    if schema is None:
        return config

    config = _with_defaults(schema, config)
    errors = sorted(jsonschema.Draft202012Validator(schema).iter_errors(config), key=lambda e: list(e.path))
    if errors:
        raise ConfigError("; ".join(_describe(e) for e in errors))
    return config


def _with_defaults(schema: Mapping[str, Any], value: dict[str, Any]) -> dict[str, Any]:
    result = dict(value)
    for name, prop in schema.get("properties", {}).items():
        if not isinstance(prop, Mapping):
            continue
        if name not in result and "default" in prop:
            result[name] = copy.deepcopy(prop["default"])
        if isinstance(result.get(name), dict) and prop.get("type") == "object":
            result[name] = _with_defaults(prop, result[name])
    return result


def _describe(error: jsonschema.ValidationError) -> str:
    where = ".".join(str(p) for p in error.path)
    return f"{where}: {error.message}" if where else error.message
