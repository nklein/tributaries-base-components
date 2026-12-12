# tributaries-base-components

Basic [Tributaries](https://github.com/nklein/tributaries-proto) components, mostly for testing
a control plane: a source, a few adapters, and a sink. They all run in one Python
process that serves every factory on one port and registers each with the control
plane.

| Factory | Kind | Input | Output |
|---|---|---|---|
| `random-walk` | source | | single/2 |
| `rect-clip` | adapter | single/2 | single/2 |
| `distances/single/2` | adapter | single/2 | symmetric/1 |
| `inverse-square/<kind>/1` | adapter | symmetric/1 or asymmetric/1 | same as input |
| `kuramoto/<kind>/1` | model | symmetric/1 or asymmetric/1 weights | single/2: (θ, dθ/dt) |
| `rename/<kind>/<dim>` | adapter | any | same as input |
| `log/<kind>/<dim>` | sink | any | |

Components that work on any port type are registered once per type, as
`name/kind/dimension`. Which types are covered is set in
`src/tributaries_base/catalog.py`; by default single/1, single/2, symmetric/1, and
asymmetric/1.

## Running

Requires [uv](https://docs.astral.sh/uv/). The generated protocol code comes from
the Buf Schema Registry's Python index, configured in `pyproject.toml`.

```sh
uv run tributaries-base --list                       # what's available
uv run tributaries-base --registry localhost:5700    # serve and register everything
uv run tributaries-base --only random-walk,log       # just these ("log" = every log variant)
```

Every flag has an environment variable: `TRIBUTARIES_REGISTRY`, `TRIBUTARIES_LISTEN`,
`TRIBUTARIES_ADVERTISE_HOST`, `TRIBUTARIES_ONLY`, and `TRIBUTARIES_LOG_LEVEL`. If the
control plane isn't up yet, registration keeps retrying. Ctrl-C unregisters every
factory and exits every instance.

## Layout

```
src/tributaries_base/
  plumbing/     gRPC, protobuf, run states, subscriptions, configuration
  sources/      random_walk
  adapters/     rect_clip, distances, inverse_square, rename
  models/       kuramoto
  sinks/        log
  catalog.py    every factory, and which port types each variant covers
  __main__.py   the command line
tests/          mirrors src/tributaries_base/
```

## Testing

```sh
uv run pytest
uv run mypy
```
