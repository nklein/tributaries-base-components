"""One running instance: its run state, upstream subscriptions, compute loop,
and output subscribers.

Everything runs on one asyncio event loop. Following the component CLAUDE.md:

- each upstream has its own task, which overwrites a single-slot "latest" input;
- the compute loop reads the latest inputs and never waits on the network;
- each subscriber has its own single-slot "latest" output, so a slow one only
  skips frames and never slows anything else.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Generic, Literal, TypeVar

import grpc
from google.protobuf.timestamp_pb2 import Timestamp
from tributaries.v1 import frame_pb2, instance_pb2, stream_pb2, stream_pb2_grpc

from .config import parse_config
from .convert import FrameError, from_frame, port_from_proto, to_frame
from .spec import FactorySpec
from .types import Snapshot

log = logging.getLogger(__name__)

RunState = Literal["paused", "running", "exiting"]

T = TypeVar("T")

RETRY_FIRST_S = 0.25
RETRY_MAX_S = 5.0


class Latest(Generic[T]):
    """A single slot. `put` overwrites; `take` waits for a value put since the
    last take. Never holds more than one value."""

    def __init__(self) -> None:
        self._value: T | None = None
        self._ready = asyncio.Event()

    def put(self, value: T) -> None:
        self._value = value
        self._ready.set()

    async def take(self) -> T:
        await self._ready.wait()
        self._ready.clear()
        return self._value  # type: ignore[return-value]


_CLOSED = object()
"""Put in a subscriber's slot to end its stream."""

UpstreamKey = tuple[str, str]
"""(data_endpoint, instance_id)."""


def _copy_upstream(upstream: instance_pb2.Upstream) -> instance_pb2.Upstream:
    copy = instance_pb2.Upstream()
    copy.CopyFrom(upstream)
    return copy


@dataclass
class _Link:
    task: asyncio.Task[None] | None = None
    latest: Snapshot | None = None
    connected: bool = False
    last_frame_received: float | None = None
    """time.time() when the latest frame arrived."""


@dataclass(eq=False)  # compared by identity, so it can go in a set
class _Subscriber:
    instance_id: str = ""
    peer: str = ""
    since: float = field(default_factory=time.time)
    slot: Latest[Any] = field(default_factory=Latest)


def _timestamp(seconds: float) -> Timestamp:
    stamp = Timestamp()
    stamp.FromNanoseconds(round(seconds * 1e9))
    return stamp


class Instance:
    def __init__(self, instance_id: str, spec: FactorySpec, on_gone: Callable[[Instance], None]) -> None:
        self.id = instance_id
        self.spec = spec
        self.state: RunState = "paused"
        self.behavior = spec.behavior()
        self.behavior.instance_id = instance_id
        self.config = parse_config(spec.config_schema, "{}")
        self.behavior.configure(self.config)

        self._on_gone = on_gone
        self._links: dict[UpstreamKey, _Link] = {}
        self._order: list[UpstreamKey] = []
        self._upstreams: list[instance_pb2.Upstream] = []
        self._subscribers: set[_Subscriber] = set()
        self._wake = asyncio.Event()
        self._fresh = False
        self._seq = 0
        self._last_frame: frame_pb2.Frame | None = None
        self._task = asyncio.create_task(self._run(), name=f"compute {instance_id}")
        self._shutdown_task: asyncio.Task[None] | None = None

    # ---- Control: all return promptly, signalling the compute loop. --------

    def start(self) -> None:
        self.state = "running"
        self._wake.set()

    def pause(self) -> None:
        self.state = "paused"

    def reset(self) -> None:
        self.behavior.reset()

    def configure(self, text: str) -> None:
        """Replace the configuration. Raises ValueError, changing nothing."""
        config = parse_config(self.spec.config_schema, text)
        self.behavior.configure(config)
        self.config = config
        self._wake.set()

    def connect(self, upstreams: Sequence[instance_pb2.Upstream]) -> None:
        """Replace every upstream. Raises ValueError, changing nothing."""
        bounds = self.spec.upstream_bounds
        if len(upstreams) not in bounds:
            raise ValueError(f"{len(upstreams)} upstreams given; {self.spec.name} takes {bounds}")
        keys: list[UpstreamKey] = []
        for upstream in upstreams:
            port = port_from_proto(upstream.port)
            if self.spec.input is None or not self.spec.input.same_type(port):
                raise ValueError(
                    f"upstream {upstream.instance_id} outputs {port}; {self.spec.name} takes {self.spec.input}"
                )
            if not upstream.data_endpoint:
                raise ValueError(f"upstream {upstream.instance_id} has no data_endpoint")
            key = (upstream.data_endpoint, upstream.instance_id)
            if key in keys:
                raise ValueError(f"upstream {upstream.instance_id} at {upstream.data_endpoint} is listed twice")
            keys.append(key)

        for key in set(self._links) - set(keys):
            link = self._links.pop(key)
            if link.task:
                link.task.cancel()
        for key in keys:
            if key not in self._links:
                link = self._links[key] = _Link()
                link.task = asyncio.create_task(self._follow(key), name=f"{self.id} <- {key[1]}")
        self._order = keys
        self._upstreams = [_copy_upstream(u) for u in upstreams]
        self._fresh = any(self._links[k].latest is not None for k in keys)
        self._wake.set()

    @property
    def upstreams(self) -> list[instance_pb2.Upstream]:
        return list(self._upstreams)

    def upstream_statuses(self) -> list[instance_pb2.UpstreamStatus]:
        """Each upstream from the last Connect, in order, with how its subscription is doing."""
        statuses = []
        for key, upstream in zip(self._order, self._upstreams):
            link = self._links.get(key, _Link())
            status = instance_pb2.UpstreamStatus(
                upstream=upstream,
                state=instance_pb2.CONNECTION_STATE_CONNECTED
                if link.connected
                else instance_pb2.CONNECTION_STATE_CONNECTING,
            )
            if link.last_frame_received is not None:
                status.last_frame_received.CopyFrom(_timestamp(link.last_frame_received))
            statuses.append(status)
        return statuses

    def subscribers(self) -> list[instance_pb2.Subscriber]:
        """Every open stream of this instance's output, oldest first."""
        return [
            instance_pb2.Subscriber(instance_id=s.instance_id, peer=s.peer, subscribed_at=_timestamp(s.since))
            for s in sorted(self._subscribers, key=lambda s: s.since)
        ]

    @property
    def entry_count(self) -> int:
        """Entries in the most recent output frame."""
        frame = self._last_frame
        if frame is None:
            return 0
        payload = frame.WhichOneof("payload")
        return len(frame.entries.entries) if payload == "entries" else len(frame.paired_entries.entries)

    def begin_exit(self) -> asyncio.Task[None]:
        """Mark the instance exiting and clean up after the caller responds."""
        if self._shutdown_task is None:
            self.state = "exiting"
            self._shutdown_task = asyncio.create_task(self._shutdown(), name=f"exit {self.id}")
        return self._shutdown_task

    # ---- Output ------------------------------------------------------------

    async def frames(self, subscriber_instance_id: str = "", peer: str = "") -> AsyncIterator[frame_pb2.Frame]:
        """This instance's output frames, for one subscriber, until it exits.
        The subscriber is listed in `subscribers()` meanwhile."""
        subscriber = _Subscriber(instance_id=subscriber_instance_id, peer=peer)
        if self.state == "running" and self._last_frame is not None:
            subscriber.slot.put(self._last_frame)
        self._subscribers.add(subscriber)
        try:
            while True:
                item = await subscriber.slot.take()
                if item is _CLOSED:
                    return
                yield item
        finally:
            self._subscribers.discard(subscriber)

    def _publish(self, frame: frame_pb2.Frame) -> None:
        self._last_frame = frame
        for subscriber in self._subscribers:
            subscriber.slot.put(frame)

    # ---- Compute -----------------------------------------------------------

    async def _run(self) -> None:
        loop = asyncio.get_running_loop()
        next_tick = loop.time()
        while True:
            if self.behavior.clocked:
                try:
                    await asyncio.wait_for(self._wake.wait(), max(0.0, next_tick - loop.time()))
                except TimeoutError:
                    pass
                self._wake.clear()
                now = loop.time()
                if now < next_tick:
                    continue  # woken early, by new input or a control call
                # Skip missed ticks rather than bursting to catch up.
                next_tick = max(next_tick + self.behavior.period(), now)
                if self.state == "running":
                    self._step()
            else:
                await self._wake.wait()
                self._wake.clear()
                if self.state == "running" and self._fresh:
                    self._fresh = False
                    self._step()

    def _step(self) -> None:
        now = time.time()
        inputs = [self._links[k].latest for k in self._order]
        try:
            entries = self.behavior.step(now, inputs)
            if entries is None or self.spec.output is None:
                return
            frame = to_frame(self._seq + 1, self.behavior.output_time(now, inputs), entries, self.spec.output)
        except Exception:
            log.exception("%s: step failed; emitting nothing", self.id)
            return
        self._seq += 1
        self._publish(frame)

    # ---- Upstreams ---------------------------------------------------------

    async def _follow(self, key: UpstreamKey) -> None:
        endpoint, upstream_id = key
        assert self.spec.input is not None
        delay = RETRY_FIRST_S
        reported = False
        while True:
            try:
                async with grpc.aio.insecure_channel(endpoint) as channel:
                    stream = stream_pb2_grpc.StreamServiceStub(channel).Subscribe(
                        stream_pb2.SubscribeRequest(instance_id=upstream_id, subscriber_instance_id=self.id)
                    )
                    # The headers arrive once the upstream accepts the stream,
                    # which may be well before its first frame.
                    await stream.initial_metadata()
                    if not stream.done():  # a call that failed at once has no headers
                        self._set_connected(key, True)
                    async for response in stream:
                        delay, reported = RETRY_FIRST_S, False
                        link = self._links.get(key)
                        if link is None:
                            return
                        link.connected = True
                        link.last_frame_received = time.time()
                        try:
                            snapshot = from_frame(response.frame, self.spec.input)
                        except FrameError as e:
                            log.warning("%s: dropping bad frame from %s: %s", self.id, upstream_id, e)
                            continue
                        link.latest = snapshot
                        self._fresh = True
                        self._wake.set()
                problem = "ended its stream"
            except grpc.aio.AioRpcError as e:
                problem = f"failed: {e.code().name} {e.details()}"
            self._set_connected(key, False)
            # Keep the last input; a failed upstream is not an empty frame.
            if not reported:
                log.warning("%s: upstream %s at %s %s; retrying", self.id, upstream_id, endpoint, problem)
                reported = True
            await asyncio.sleep(delay)
            delay = min(delay * 2, RETRY_MAX_S)

    def _set_connected(self, key: UpstreamKey, connected: bool) -> None:
        link = self._links.get(key)
        if link is not None:
            link.connected = connected

    # ---- Exit --------------------------------------------------------------

    async def _shutdown(self) -> None:
        await asyncio.sleep(0)  # let the Exit response go out first
        tasks = [self._task, *(link.task for link in self._links.values() if link.task)]
        for task in tasks:
            task.cancel()
        for subscriber in self._subscribers:
            subscriber.slot.put(_CLOSED)
        await asyncio.gather(*tasks, return_exceptions=True)
        self._links.clear()
        try:
            self.behavior.close()
        except Exception:
            log.exception("%s: close failed", self.id)
        self._on_gone(self)
