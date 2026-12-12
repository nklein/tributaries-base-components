"""End-to-end tests of the plumbing over real gRPC, following the component
CLAUDE.md's "Done means" list."""

import asyncio
import logging

import grpc
import pytest
from support.fakes import SMALL_WINDOWS, Client, Counter, FakeRegistry, counter_spec, ids
from tributaries.v1 import factory_pb2, instance_pb2

CONNECTED = instance_pb2.CONNECTION_STATE_CONNECTED
CONNECTING = instance_pb2.CONNECTION_STATE_CONNECTING

from tributaries_base.adapters import rename
from tributaries_base.plumbing import Host, Port
from tributaries_base.sinks import log

SINGLE1 = Port("single", 1)


async def code_of(call) -> grpc.StatusCode:
    with pytest.raises(grpc.aio.AioRpcError) as info:
        await call
    return info.value.code()


# ---- Factories and registration ---------------------------------------------


async def test_registers_each_factory_and_unregisters_on_stop(registry):
    host = Host(
        [counter_spec(), *log.factories({"single": [1]})],
        listen="127.0.0.1:0",
        advertise_host="127.0.0.1",
        registry=registry.endpoint,
    )
    await host.start()
    assert host.registrar is not None
    await asyncio.wait_for(host.registrar.wait_registered(), 2)
    assert registry.names == ["counter", "log/single/1"]
    assert {endpoint for _, endpoint in registry.factories.values()} == {host.endpoint}
    await host.stop(grace=0)
    assert registry.factories == {}


async def test_stopping_after_the_registry_is_gone_is_quiet(registry, caplog):
    host = Host(
        [counter_spec(), *log.factories({"single": [1, 2]})],
        listen="127.0.0.1:0",
        advertise_host="127.0.0.1",
        registry=registry.endpoint,
    )
    await host.start()
    assert host.registrar is not None
    await asyncio.wait_for(host.registrar.wait_registered(), 2)

    await registry.stop()  # as when the control plane exits first
    caplog.set_level("DEBUG", logger="tributaries_base.plumbing.registration")
    await host.stop(grace=0)
    warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert warnings == []
    gone = [r.getMessage() for r in caplog.records if "is gone" in r.getMessage()]
    assert len(gone) == 1  # it stops trying after the first


async def test_registration_retries_until_the_registry_is_up(registry):
    endpoint = registry.endpoint
    await registry.stop()
    host = Host([counter_spec()], listen="127.0.0.1:0", advertise_host="127.0.0.1", registry=endpoint)
    await host.start()
    await asyncio.sleep(0.3)
    revived = FakeRegistry()  # the control plane comes up on the same port
    await revived.start(endpoint)
    try:
        assert host.registrar is not None
        await asyncio.wait_for(host.registrar.wait_registered(), 5)
        assert revived.names == ["counter"]
    finally:
        await host.stop(grace=0)
        await revived.stop()


def test_duplicate_factory_names_are_refused():
    with pytest.raises(ValueError, match="unique"):
        Host([counter_spec(), counter_spec()])


async def test_describe(serve):
    _, client = await serve([counter_spec()])
    response = await client.factory.Describe(factory_pb2.DescribeRequest(factory_name="counter"))
    assert response.info.name == "counter"
    assert response.info.output.type.dimension == 1
    unknown = client.factory.Describe(factory_pb2.DescribeRequest(factory_name="nope"))
    assert await code_of(unknown) == grpc.StatusCode.NOT_FOUND


async def test_create_instance_respects_max_instances(serve):
    host, client = await serve([counter_spec(max_instances=1)])
    first = await client.create("counter")
    assert first.control_endpoint == host.endpoint
    assert first.data_endpoint == host.endpoint
    assert await code_of(client.create("counter")) == grpc.StatusCode.RESOURCE_EXHAUSTED
    await client.exit(first.instance_id)
    await asyncio.sleep(0.05)
    await client.create("counter")  # a slot is free again


async def test_sinks_have_no_data_endpoint(serve):
    _, client = await serve(log.factories({"single": [1]}))
    created = await client.create("log/single/1")
    assert created.data_endpoint == ""
    assert await client.subscribe(created.instance_id).status_code() == grpc.StatusCode.FAILED_PRECONDITION


# ---- Run states and frames ----------------------------------------------------


async def test_starts_paused_then_streams_complete_frames(serve):
    _, client = await serve([counter_spec()])
    iid = (await client.create("counter")).instance_id
    assert (await client.status(iid)).state == instance_pb2.RUN_STATE_PAUSED

    stream = client.subscribe(iid)
    assert await stream.nothing_within(0.15)

    await client.start(iid)
    await client.start(iid)  # starting twice is harmless
    frames = await stream.take(5)
    seqs = [f.seq for f in frames]
    assert seqs == list(range(seqs[0], seqs[0] + 5))
    assert all(ids(f) == ["a", "b"] for f in frames)
    assert all(f.time.seconds > 0 for f in frames)

    status = await client.status(iid)
    assert status.state == instance_pb2.RUN_STATE_RUNNING
    assert status.entry_count == 2


async def test_pause_stops_frames(serve):
    _, client = await serve([counter_spec()])
    iid = (await client.create("counter")).instance_id
    await client.start(iid)
    stream = client.subscribe(iid)
    await stream.take(2)
    await client.pause(iid)
    await asyncio.sleep(0.05)  # let any frame already sent arrive
    stream.cancel()
    stream = client.subscribe(iid)
    assert await stream.nothing_within(0.15)


async def test_a_slow_subscriber_skips_frames_and_does_not_slow_a_fast_one(serve):
    host, client = await serve([counter_spec()])
    iid = (await client.create("counter")).instance_id
    # Big frames (about 20 KB) and small HTTP/2 windows, so the slow reader's
    # transport buffers fill after a frame or two. Otherwise HTTP/2 buffers
    # megabytes and the server never needs to skip. (Real components avoid
    # that by draining each stream continuously into a latest slot.)
    await client.configure(iid, {"rate_hz": 200, "ids": [f"id{i}" for i in range(1000)]})
    await client.start(iid)

    slow_client = Client(host.endpoint, SMALL_WINDOWS)

    async def slow():
        seen: list[int] = []
        stream = slow_client.subscribe(iid)
        await asyncio.sleep(0.5)  # let the buffers fill
        while len(seen) < 4:
            seen.append((await stream.take(1))[0].seq)
            await asyncio.sleep(0.2)
        stream.cancel()
        return seen

    slow_task = asyncio.create_task(slow())
    fast = await client.subscribe(iid).take(60, timeout=1.0)
    try:
        slow_seen = await asyncio.wait_for(slow_task, 3)
    finally:
        await slow_client.close()

    assert len(fast) == 60  # 200 Hz for well under a second
    # The first frame or two may come from the transport's buffer.
    gaps = [b - a for a, b in zip(slow_seen[1:], slow_seen[2:])]
    assert all(g > 10 for g in gaps), f"slow subscriber should skip frames, saw {slow_seen}"


async def test_entities_appear_and_disappear_including_an_empty_frame(serve):
    _, client = await serve([counter_spec()])
    iid = (await client.create("counter")).instance_id
    await client.start(iid)
    stream = client.subscribe(iid)

    async def wait_for_ids(expected):
        for _ in range(50):
            (frame,) = await stream.take(1)
            if ids(frame) == expected:
                return frame
        pytest.fail(f"never saw {expected}")

    await wait_for_ids(["a", "b"])
    await client.configure(iid, {"ids": ["b", "c"]})
    await wait_for_ids(["b", "c"])
    await client.configure(iid, {"ids": []})
    empty = await wait_for_ids([])
    assert empty.WhichOneof("payload") == "entries"


async def test_reset_clears_state(serve):
    host, client = await serve([counter_spec()])
    iid = (await client.create("counter")).instance_id
    await client.start(iid)
    await client.subscribe(iid).take(5)
    behavior = host.instances[iid].behavior
    assert isinstance(behavior, Counter)
    await client.instance.Reset(instance_pb2.ResetRequest(instance_id=iid))
    assert behavior.ticks < 3


# ---- Configuration ------------------------------------------------------------


async def test_configuration_defaults_and_rejections(serve):
    _, client = await serve([counter_spec()])
    iid = (await client.create("counter")).instance_id
    assert await client.configuration(iid) == {"ids": ["a", "b"], "rate_hz": 200}

    await client.configure(iid, {"ids": ["x"]})
    assert await client.configuration(iid) == {"ids": ["x"], "rate_hz": 200}

    for bad in ({"rate_hz": -1}, {"unknown": 1}):
        assert await code_of(client.configure(iid, bad)) == grpc.StatusCode.INVALID_ARGUMENT
    bad_json = client.instance.Configure(instance_pb2.ConfigureRequest(instance_id=iid, configuration="{"))
    assert await code_of(bad_json) == grpc.StatusCode.INVALID_ARGUMENT
    assert await client.configuration(iid) == {"ids": ["x"], "rate_hz": 200}


# ---- Connect ------------------------------------------------------------------


async def test_connect_rewires_while_running(serve):
    host, client = await serve([counter_spec("left"), counter_spec("right"), *rename.factories({"single": [1]})])
    left = (await client.create("left")).instance_id
    right = (await client.create("right")).instance_id
    await client.configure(left, {"ids": ["L"]})
    await client.configure(right, {"ids": ["R"]})
    renamer = (await client.create("rename/single/1")).instance_id
    await client.configure(renamer, {"prefix": "x-"})
    for iid in (left, right, renamer):
        await client.start(iid)

    stream = client.subscribe(renamer)
    await client.connect(renamer, [(host.endpoint, left, SINGLE1)])
    (frame,) = await stream.take(1)
    assert ids(frame) == ["x-L"]

    await client.connect(renamer, [(host.endpoint, right, SINGLE1)])
    for _ in range(50):
        (frame,) = await stream.take(1)
        if ids(frame) == ["x-R"]:
            break
    else:
        pytest.fail("never switched to the right upstream")

    status = await client.status(renamer)
    assert [u.upstream.instance_id for u in status.upstreams] == [right]


async def test_connect_rejects_bad_upstreams(serve):
    host, client = await serve([counter_spec(), *rename.factories({"single": [1]})])
    up = (await client.create("counter")).instance_id
    renamer = (await client.create("rename/single/1")).instance_id

    wrong_type = client.connect(renamer, [(host.endpoint, up, Port("single", 2))])
    assert await code_of(wrong_type) == grpc.StatusCode.INVALID_ARGUMENT
    too_many = client.connect(renamer, [(host.endpoint, up, SINGLE1), (host.endpoint, "other", SINGLE1)])
    assert await code_of(too_many) == grpc.StatusCode.INVALID_ARGUMENT
    source = client.connect(up, [(host.endpoint, renamer, SINGLE1)])
    assert await code_of(source) == grpc.StatusCode.INVALID_ARGUMENT

    none = client.connect(renamer, [])  # rename takes exactly one upstream
    assert await code_of(none) == grpc.StatusCode.INVALID_ARGUMENT


async def test_a_vanished_upstream_is_not_an_empty_frame(serve):
    host, client = await serve([counter_spec(), *rename.factories({"single": [1]})])
    up = (await client.create("counter")).instance_id
    renamer = (await client.create("rename/single/1")).instance_id
    await client.start(up)
    await client.start(renamer)
    stream = client.subscribe(renamer)
    await client.connect(renamer, [(host.endpoint, up, SINGLE1)])
    await stream.take(2)

    await client.exit(up)
    await asyncio.sleep(0.1)
    # No more input, so no more output, and certainly no empty frame.
    assert await stream.nothing_within(0.3)
    assert (await client.status(renamer)).entry_count == 2  # the last frame, a and b


# ---- Status -------------------------------------------------------------------


async def wait_for_status(client: Client, instance_id: str, check, timeout: float = 2.0):
    """Poll GetStatus until `check(status)` is true, and return that status."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while True:
        status = await client.status(instance_id)
        if check(status):
            return status
        if loop.time() > deadline:
            pytest.fail(f"status never matched: {status}")
        await asyncio.sleep(0.02)


async def test_status_shows_whether_each_upstream_is_connected(serve):
    host, client = await serve([counter_spec(), *rename.factories({"single": [1]})])
    up = (await client.create("counter")).instance_id
    renamer = (await client.create("rename/single/1")).instance_id
    await client.connect(renamer, [(host.endpoint, up, SINGLE1)])

    # Connected while the upstream is paused and sends nothing.
    status = await wait_for_status(client, renamer, lambda s: s.upstreams[0].state == CONNECTED)
    assert not status.upstreams[0].HasField("last_frame_received")

    await client.start(up)
    status = await wait_for_status(client, renamer, lambda s: s.upstreams[0].HasField("last_frame_received"))
    assert status.upstreams[0].state == CONNECTED

    await client.exit(up)
    status = await wait_for_status(client, renamer, lambda s: s.upstreams[0].state == CONNECTING)
    assert status.upstreams[0].upstream.instance_id == up
    assert status.upstreams[0].HasField("last_frame_received")  # kept from before


async def test_status_lists_subscribers_as_they_come_and_go(serve):
    host, client = await serve([counter_spec(), *rename.factories({"single": [1]})])
    up = (await client.create("counter")).instance_id
    renamer = (await client.create("rename/single/1")).instance_id
    assert list((await client.status(up)).subscribers) == []

    await client.connect(renamer, [(host.endpoint, up, SINGLE1)])
    status = await wait_for_status(client, up, lambda s: len(s.subscribers) == 1)
    (subscriber,) = status.subscribers
    assert subscriber.instance_id == renamer
    assert subscriber.peer
    assert subscriber.HasField("subscribed_at")

    # A subscriber that isn't an instance gives no ID.
    stream = client.subscribe(up)
    status = await wait_for_status(client, up, lambda s: len(s.subscribers) == 2)
    assert [s.instance_id for s in status.subscribers] == [renamer, ""]

    stream.cancel()
    await client.exit(renamer)
    await wait_for_status(client, up, lambda s: len(s.subscribers) == 0)


# ---- Exit ---------------------------------------------------------------------


async def test_exit_ends_streams_and_forgets_the_instance(serve):
    _, client = await serve([counter_spec()])
    iid = (await client.create("counter")).instance_id
    await client.start(iid)
    stream = client.subscribe(iid)
    await stream.take(1)

    await client.exit(iid)

    await stream.ends_within(1)  # the stream ends rather than hanging
    await asyncio.sleep(0.05)
    assert await code_of(client.status(iid)) == grpc.StatusCode.NOT_FOUND
    assert await code_of(client.start(iid)) == grpc.StatusCode.NOT_FOUND


async def test_exit_closes_the_behavior_once(serve):
    host, client = await serve([counter_spec()])
    iid = (await client.create("counter")).instance_id
    behavior = host.instances[iid].behavior
    assert isinstance(behavior, Counter)

    await client.exit(iid)
    await asyncio.sleep(0.05)
    assert behavior.closed == 1


async def test_stopping_the_host_closes_every_behavior(serve):
    host, client = await serve([counter_spec()])
    ids_made = [(await client.create("counter")).instance_id for _ in range(2)]
    behaviors = [host.instances[i].behavior for i in ids_made]

    await host.stop(grace=0)
    assert [b.closed for b in behaviors] == [1, 1]  # type: ignore[attr-defined]
