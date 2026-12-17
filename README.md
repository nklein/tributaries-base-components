# tributaries-base-components

Basic [Tributaries](https://github.com/nklein/tributaries-proto) components, mostly for testing
a control plane: a source, a few adapters, a model, and a sink. They all run in one
Python process that serves every factory on one port and registers each with the
control plane. Two more, with windows, run in a second process: see
[Components with windows](#components-with-windows).

| Factory | Kind | Input | Output |
|---|---|---|---|
| `random-walk` | source | | single/2 |
| `rect-clip` | adapter | single/2 | single/2 |
| `distances/single/2` | adapter | single/2 | symmetric/1 |
| `proximity-weights/<n>` | adapter | single/2 | single/n, for n = 2…8 |
| `inverse-square/<kind>/1` | adapter | symmetric/1 or asymmetric/1 | same as input |
| `kuramoto/<kind>/1` | model | symmetric/1 or asymmetric/1 weights | single/2: (θ, dθ/dt) |
| `ess-ode` | model | single/6 trait weights | single/1: population |
| `linear-transform/<kind>/<dim>` | adapter | any kind, dimension 1–3 | same as input |
| `box-remap/<kind>/<dim>` | adapter | any kind, dimension 1–3 | same as input |
| `one-euro/<kind>/<dim>` | adapter | any kind, dimension 1–3 | same as input, smoothed |
| `rename/<kind>/<dim>` | adapter | any | same as input |
| `log/<kind>/<dim>` | sink | any | |

Components that work on any port type are registered once per type, as
`name/kind/dimension`. Which types are covered is set in
`src/tributaries_base/catalog.py`; by default single/1, single/2, single/6, symmetric/1,
and asymmetric/1.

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

## Components with windows

| Factory | Also as | Kind | Input | Output |
|---|---|---|---|---|
| `dots` | `python/dots` | source | | single/2 |
| `plot` | `python/plot` | sink | single/2 | |
| `timeseries/single/1` | `python/timeseries/single/1` | sink | single/1 | |
| `pie/single/1` | `python/pie/single/1` | sink | single/1 | |

Each is registered under both names. Other implementations, such as the Swift ones in
[tributaries-swift-base](https://github.com/nklein/tributaries-swift-base), register the
plain names too, with their own prefix. So ask the control plane for `dots` to get
any `dots`, or for `python/dots` to get this one. `--only python` serves just the
`python/` names.

```sh
uv run tributaries-gui --registry localhost:5700
```

It takes the same flags as `tributaries-base`. Each instance opens its own window.

- **`dots`**: click to add a dot, drag one to move it, and right-click or
  Control-click one to delete it. It emits every dot's position, so it can stand in
  for `random-walk`. Its settings are `rate_hz` and `radius_px`. Reset deletes every
  dot.
- **`plot`**: draws each ID's position as a dot in the ID's color. Its settings are
  `radius_px`, `labels`, and `trail_s`, the seconds of each dot's recent path to draw
  behind it (3 by default; 0 for none). A trail fades as it goes back, to a tenth of
  its dot's brightness at `trail_s` ago.
- **`timeseries/single/1`**: graphs each ID's number over the last `window_s` seconds,
  as a line in the ID's color. The y axis fits the data unless `y_min` or `y_max` is
  set. An ID that leaves the frame ends its line, and a new line starts if it comes
  back. Its other settings are `line_px` and `labels`. Reset clears the graph.
- **`pie/single/1`**: shows each ID's latest number as a slice in the ID's color, in ID
  order. Negative values count as 0. Its settings are `smooth_s` (how quickly slices
  ease to new sizes), `labels`, and `total`.

Both use the unit square, like `random-walk`. The origin is at the top left, with y
going down, and the window's longer side spans 0 to 1. Pixel (px, py) is the point
(px/s, py/s), where s = max(width, height). Resizing a window never changes a dot's
coordinates, only where it's drawn. Changing the longer side moves every dot on
screen in proportion. Changing only the shorter side moves nothing, but shows more or
less of the square, so shrinking it can leave some dots off the edge.

From the tributaries-ctrl REPL:

```ts
const [walk, plot] = await registry.createInstances(["random-walk", "plot"], 30)
await plot.configure({ trail_s: 3 })
await plot.connect(walk)
await Promise.all([walk.start(), plot.start()])
```

## Layout

```
src/tributaries_base/
  plumbing/     gRPC, protobuf, run states, subscriptions, configuration
  sources/      random_walk
  adapters/     rect_clip, distances, inverse_square, rename, proximity_weights,
                linear_transform, box_remap, one_euro
  models/       kuramoto, ess_ode
  sinks/        log
  gui/          dots, plot, timeseries, and pie, and the tributaries-gui command line
  catalog.py    every factory, and which port types each variant covers
  __main__.py   the command line
tests/          mirrors src/tributaries_base/
```

## Testing

```sh
uv run pytest
uv run mypy
```
