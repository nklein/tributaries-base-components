# tributaries-base-components

Basic Tributaries components in Python, mostly for testing a control plane. One
process (`uv run tributaries-base`) serves every factory on one port and registers
each with the control plane. See `README.md` for running it.

The first part of this file covers this project. The second part,
"Building a Tributaries component", is copied unchanged from
`templates/component/CLAUDE.md` in the protocol repo,
<https://github.com/nklein/tributaries-proto>: the protocol rules every
component must follow. When the two disagree, the `.proto` files win; point out the
conflict.

Use `uv`: `uv run pytest`, `uv run mypy`, `uv run tributaries-base --list`. The
generated protocol code comes from the Buf Schema Registry's Python index
(`[[tool.uv.index]]` in `pyproject.toml`).

## Layout

```
src/tributaries_base/
  plumbing/       everything gRPC and protobuf
    __init__.py   the public API for components
    types.py      plain types: Port, Bounds, Snapshot, Key, Values, Entries
    behavior.py   Source, Adapter, Model, Sink base classes
    spec.py       FactorySpec, variants(), variant_name()
    config.py     JSON Schema checking, with defaults filled in
    convert.py    protobuf <-> plain types, protovalidate
    instance.py   one instance: run state, upstreams, compute loop, subscribers
    host.py       serves Factory/Instance/StreamService for a list of specs
    registration.py  RegisterFactory with retry; UnregisterFactory on stop
  sources/  adapters/  models/  sinks/    one module per component
  gui/            components with windows, served by their own process
    bridge.py     TkBridge (work for the Tk thread), Shared slots, the Tcl fix
    view.py       unit-square <-> pixel mapping, colors, DotWindow
    dots.py       the dots source: a window you draw dots in
    plot.py       the plot sink
    timeseries.py the timeseries sink: one line per ID over a sliding window
    pie.py        the pie sink: one slice per ID
    catalog.py    the GUI process's factories, each also with a python/ prefix
    app.py        tributaries-gui: Tk on the main thread, asyncio on another
  catalog.py      every factory, and which port types each variant covers
  __main__.py     the command line
tests/            mirrors src/tributaries_base/
  support/        fakes: a registry, a counting source, gRPC clients
```

## Rules

### Components never see gRPC or protobuf

Modules in `sources/`, `adapters/`, `models/`, `sinks/`, and `gui/` import only from
`..plumbing` (the package, not its modules), the standard library, and ordinary
packages: never `grpc`, `google.protobuf`, `protovalidate`, or the generated
`tributaries.v1`. Frames reach components as `Snapshot`s whose entries map a `Key`
(an ID, or a pair of IDs) to a tuple of floats. `tests/test_import_boundaries.py`
checks this.

### Writing a component

1. Subclass `Source` (clocked, no input), `Adapter` (one new output per new input),
   `Model` (clocked, uses its latest input), or `Sink` (consumes input). Override
   `configure` to reject bad settings with `ValueError` before changing anything,
   and `reset` to clear state.
2. Give it a `SCHEMA` (JSON Schema, with `default` and `description` on every
   property) and a `factories()` function returning its `FactorySpec`s.
3. Add it to `catalog.py`.
4. Add tests in the matching `tests/` directory. Test the logic directly; the
   plumbing tests in `tests/plumbing/test_host.py` cover the protocol.

Behavior methods run on the one asyncio event loop that serves every instance, so
they need no locks but must be quick: a slow `step` delays everything in the
process. `self.instance_id` is set before the first `configure`, and `close()` is
called once when the instance exits, to free things such as a window.

### Components with windows

`tributaries-gui` is a separate process, because Tk must own the main thread
(macOS insists) and `tributaries-base` runs asyncio there. In `gui/app.py`, Tk runs
on the main thread and the plumbing's asyncio loop on a second one.

- Behavior methods still run on the asyncio thread, and must never touch a widget.
  They hand Tk work with `ui().call_soon(fn)`, which Tk runs within 10 ms.
- Data crosses in `Shared` slots, one side overwriting and the other reading the
  latest when it's ready, so neither thread ever waits on the other. `dots` publishes
  positions from the window and `produce` reads them; `plot`'s `consume` stores each
  frame and the window polls every 16 ms.
- Windows have no close button: the control plane decides when an instance goes.
- `tests/gui/` uses a real Tk root and synthetic mouse events. It's skipped where
  Tk can't start.

### One factory per port type

A component that works on any port type, such as `log` or `rename`, is registered
once per type, named `name/kind/dimension` (`log/single/2`). `variants(make_spec,
{"single": [1, 2], "symmetric": [1], "asymmetric": [1]})` makes them. Which types
are covered is chosen in `catalog.py` (`ANY_TYPE`), not by looping over every
possibility. `--only log` selects every variant of `log`.

### Things learned the hard way

- **Slow subscribers and HTTP/2.** The server's single-slot latest holder only
  starts skipping frames once the subscriber's HTTP/2 receive buffers are full, and
  those grow to megabytes. Until then a slow reader gets stale frames in order.
  So the receiving side matters most: each upstream task must read its stream
  continuously into a latest slot, as `Instance._follow` does, and never pause
  between reads.
- **Cancelling a grpc.aio `read()` cancels the whole call.** Don't wrap a stream
  read in `asyncio.wait_for`. `tests/support/fakes.py`'s `Frames` keeps one read
  pending across timeouts instead.
- **Don't mix iteration and `read()` on one grpc.aio stream**; gRPC refuses.
- **uv's Python can't find Tcl inside a virtual environment.** `tk.Tk()` fails with
  "Can't find a usable init.tcl". `bridge.fix_tcl_library()` points `TCL_LIBRARY`
  and `TK_LIBRARY` at the copies under `sys.base_prefix`.
- **gRPC's default DNS resolver can't look up `.local` names.** c-ares doesn't do
  mDNS, so with `--advertise-host my-mac.local` instances in this process couldn't
  subscribe to each other, while other devices reached them fine.
  `tributaries_base/__init__.py` sets `GRPC_DNS_RESOLVER=native` unless it's set.
- **Don't use double-click as a gesture in `dots`.** Clicking a dot and quickly
  grabbing it again counts as a double-click.

### Choices made where the protocol leaves room

- Instance IDs are `factory-name#n`, unique within the process.
- `GetStatus.entry_count` is the entry count of the last *output* frame, so it's 0
  for sinks.
- A new subscriber to a running instance gets the latest frame at once; while
  paused, it gets nothing until the next frame.
- `Connect` rejects listing the same upstream twice.

---

# Building a Tributaries component

This project is a **Tributaries component**: a small program that takes in and/or emits streams of numbers over gRPC. The protocol is defined in the `tributaries-proto` module (`buf.build/nklein/tributaries-proto`, package `tributaries.v1`). Generate code from those `.proto` files; never hand-write message types or edit the generated code.

The `.proto` files and their comments are the source of truth. If anything here disagrees with them, follow the `.proto` files and point out the conflict.

## What to implement

A component has three gRPC services to serve and one to call.

1. **`FactoryService`** (serve one per port)
   - A process may host several factories, such as a library of adapter types, behind one `FactoryService`. Every request carries `factory_name`, matching a `FactoryInfo.name`. Route by it, and answer unknown names with `NOT_FOUND`. Even a process with one factory must check it.
   - Factory names must be unique within the process.
   - `Describe` returns the named factory's `FactoryInfo`: name, description, `max_instances` (omit for unbounded), `input` port (omit for sources), `output` port (omit for sinks), and `upstreams` bounds (omit for the default: one if there is an input, zero otherwise).
   - `CreateInstance` creates an instance in the paused state and returns its `instance_id`, `control_endpoint`, and `data_endpoint` (empty for sinks).

2. **Registration** (call, don't serve)
   - At startup, after `FactoryService` is listening, call `RegistryService.RegisterFactory` on the control plane once per factory, each with its own `FactoryInfo` and the same factory endpoint. Keep each returned `factory_id`.
   - On clean shutdown, call `UnregisterFactory` for each factory, then exit every instance.
   - Take the control plane's endpoint as configuration, such as a command-line flag or an environment variable. Don't hard-code it.

3. **`InstanceService`** (serve)
   Choose one layout and keep it consistent:
   - **Shared:** one server for all instances, routing each call by `instance_id`. `control_endpoint` is the same for every instance.
   - **Per instance:** one server (one port) per instance, each with its own `control_endpoint`.
   Instance IDs must be unique across every factory that shares the endpoint. Either way, check `instance_id` on every call, and answer unknown IDs with `NOT_FOUND`.

4. **`StreamService`** (serve, if the component has an output)
   - `Subscribe` streams this instance's output frames to one subscriber until it disconnects or the instance exits. Any number of subscribers may be connected at once.
   - Keep a record of each open stream, for `GetStatus`: the request's `subscriber_instance_id`, the peer address gRPC reports, and when it started. Remove it when the stream ends.
   - Send the response headers (initial metadata) as soon as the stream is accepted, before the first frame. A subscriber counts as connected once headers arrive, so a paused instance, which sends no frames, still shows its subscribers as `CONNECTED`.
   - When this instance subscribes to its own upstreams, set `subscriber_instance_id` to its own ID. Report an upstream as `CONNECTED` once its response headers arrive.
   - The shared-versus-per-instance choice applies here too. `data_endpoint` may equal `control_endpoint`.

## Instance behaviour

- **States:** an instance starts `PAUSED`. `Start` sets it to `RUNNING`, `Pause` sets it back to `PAUSED`, and `Exit` sets it to `EXITING` and then removes it. Calls that don't change the state, such as `Start` while running, succeed and do nothing.
- **`Reset`** clears internal state (for example, oscillator phases or filter history) without changing the run state.
- **`Connect`** replaces the *entire* upstream list. Cancel subscriptions to upstreams that are no longer listed, and subscribe to new ones. An empty list disconnects. Reject a list whose length is outside the `upstreams` bounds, or whose `Upstream.port` doesn't match this component's `input` port, with `INVALID_ARGUMENT`.
- **`Configure`** takes a JSON object that replaces the *entire* configuration; omitted fields revert to defaults. Accept it in any state except `EXITING`, and apply it while running without restarting, such as at the start of the next compute step. Parse and validate it before changing anything; reject invalid JSON, or configuration that fails the component's own schema, with `INVALID_ARGUMENT`, leaving the old configuration in place.
- **`GetStatus`** reports the run state; each upstream from the last `Connect`, in order, with whether its subscription is `CONNECTED` or `CONNECTING` (including waiting to retry) and when its last frame arrived; the entry count of the last output frame; and every open subscriber stream.
- **`GetConfiguration`** returns the configuration in effect, as a JSON object with defaults filled in, so that a UI can show it and send it back edited.
- **`configuration_schema`:** if the component has settings, publish a JSON Schema for them in `FactoryInfo`, with `minimum`, `maximum`, `enum`, `default`, and `description` where they apply. Keep it in sync with what `Configure` accepts.
- **`Exit`** responds first, then ends the instance's subscriber streams, cancels its upstream subscriptions, and frees its resources.
- **`max_instances`:** refuse a `CreateInstance` that would exceed it with `RESOURCE_EXHAUSTED`.
- **While paused:** emit no frames. Keep upstream subscriptions open, and keep only the latest input frame, so that work resumes on fresh data.
- If an upstream stream fails, keep the last input you received and retry with backoff. A failed or silent upstream is **not** the same as an empty frame.

## Frames

Every frame must satisfy the following:

- **Complete snapshot.** A frame lists every entry that exists *now*. An ID that is missing from a frame is gone. Never send partial or delta frames.
- **`payload` is always set**, even when the list is empty. An empty list means "nothing is there", such as a distance adapter with no one in view.
- **`seq`** increases by one per frame emitted by an instance. **`time`** is when the data was true (for example, the camera capture time), not when the frame was sent.
- **Stable IDs.** Keep an entity's `Key.value` unchanged for as long as it exists. Pass input IDs through unchanged unless the component's purpose is to create new ones.
- **Values:** each entry has exactly `dimension` values, as declared by the port.
- **Pairs:** `KEY_KIND_PAIR_SYMMETRIC` lists each unordered pair once, with `a.value <= b.value`, and sets `PairedEntryList.symmetric = true`. `KEY_KIND_PAIR_ASYMMETRIC` lists `(a, b)` and `(b, a)` separately.
- **Self-pairs:** a component that makes pairs from single entities, such as a distance adapter, includes `(a, a)` for each entity, such as a distance of 0. That way one entity alone gives a one-entry frame rather than an empty one, which would say nobody is there.
- **Appearing and disappearing entities:** compare the IDs in consecutive input frames. Create state for new IDs, and delete state for missing ones.
- **Validation:** run a protovalidate library on incoming and outgoing messages when one exists for this language. Drop an invalid incoming frame, log it, and keep the previous one.

## Concurrency: never block, keep only the latest

Use this language's idiomatic tools (threads, tasks, goroutines, async, actors, and so on), but keep this structure:

- **Inputs.** Give each upstream its own receiving task. It writes each frame into a **single-slot "latest" holder** for that upstream, overwriting whatever is there. Never queue input frames.
- **Compute.** The model or adapter loop reads the latest input or inputs, steps forward, and publishes one output frame. It must never wait on the network. A model with its own time step, such as an ODE integrator, runs on its own clock and uses whatever input is latest. A pure adapter may instead run once per new input frame.
- **Outputs.** Give each subscriber its own **single-slot "latest" holder** and its own sending task. Publishing a frame overwrites every subscriber's slot and returns immediately. Each sending task sends whatever is in its slot when the previous send finishes. A slow subscriber skips frames and never slows the compute loop or other subscribers.
- **No unbounded buffers anywhere.** If a buffer can grow, it is a bug.
- Control RPCs (`Start`, `Pause`, `Reset`, `Connect`, `Configure`, `Exit`) must return promptly. Signal the compute loop; don't wait for it to finish a step.
- Use gRPC's non-blocking or async APIs where the language has them. Where it doesn't, isolate blocking calls in their own threads so they can only stall themselves.

## Drawing IDs

A component that draws IDs, such as a visualizer, colors each one as every other
component does, so that an ID looks the same in every window. In HSV, the hue is the
CRC-32 (the zlib and PNG one) of the ID's UTF-8 bytes, mod 360, in degrees; the
saturation is 0.65; and the value is 0.95. Test that `d1` gives `#f28f55`, `w1`
gives `#89f255`, and `w2` gives `#55d8f2`. See "Colors" in the protocol's README.

## Errors

Use standard gRPC status codes: `NOT_FOUND` for an unknown `instance_id`, `INVALID_ARGUMENT` for bad requests or port mismatches, `RESOURCE_EXHAUSTED` for the instance limit, and `FAILED_PRECONDITION` for calls that are invalid in the current state, such as anything except `GetStatus` while `EXITING`. See <https://grpc.io/docs/guides/status-codes/>.

## Done means

- The component registers with a control plane, and `Describe` returns accurate ports and bounds.
- Two subscribers, one of them artificially slow, both receive frames, and the fast one isn't slowed down.
- Entities appear and disappear correctly when IDs come and go, including the transition to an empty frame.
- `Pause`, `Start`, `Reset`, `Connect` (including rewiring while running), `Configure` (including while running), and `Exit` behave as described above.
- `GetStatus` shows an upstream as `CONNECTING` while it's unreachable and `CONNECTED` once it's back, and lists subscribers as they come and go.
