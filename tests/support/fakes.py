"""Test helpers: a fake control plane, a predictable source, and RPC clients."""

from __future__ import annotations

import asyncio
import itertools
import json
from collections.abc import Sequence
from typing import Any

import grpc
from tributaries.v1 import (
    factory_pb2,
    factory_pb2_grpc,
    frame_pb2,
    instance_pb2,
    instance_pb2_grpc,
    registry_pb2,
    registry_pb2_grpc,
    stream_pb2,
    stream_pb2_grpc,
)

from tributaries_base.plumbing import FactorySpec, Port, Source
from tributaries_base.plumbing.convert import port_to_proto


class FakeRegistry(registry_pb2_grpc.RegistryServiceServicer):
    """A stand-in control plane that records registrations."""

    def __init__(self) -> None:
        self.factories: dict[str, tuple[str, str]] = {}  # id -> (name, endpoint)
        self._ids = itertools.count(1)
        self._server: grpc.aio.Server | None = None
        self.endpoint = ""

    async def start(self, listen: str = "127.0.0.1:0") -> None:
        self._server = grpc.aio.server()
        registry_pb2_grpc.add_RegistryServiceServicer_to_server(self, self._server)
        port = self._server.add_insecure_port(listen)
        await self._server.start()
        self.endpoint = f"127.0.0.1:{port}"

    async def stop(self) -> None:
        if self._server:
            await self._server.stop(0)

    async def RegisterFactory(self, request, context):  # type: ignore[override]
        factory_id = f"f{next(self._ids)}"
        self.factories[factory_id] = (request.info.name, request.factory_endpoint)
        return registry_pb2.RegisterFactoryResponse(factory_id=factory_id)

    async def UnregisterFactory(self, request, context):  # type: ignore[override]
        self.factories.pop(request.factory_id, None)
        return registry_pb2.UnregisterFactoryResponse()

    @property
    def names(self) -> list[str]:
        return sorted(name for name, _ in self.factories.values())


class Counter(Source):
    """Every tick, emits each configured ID with the tick count as its value."""

    def __init__(self) -> None:
        super().__init__()
        self.ticks = 0
        self.closed = 0

    def reset(self) -> None:
        self.ticks = 0

    def close(self) -> None:
        self.closed += 1

    def produce(self, now: float):
        self.ticks += 1
        return {i: (float(self.ticks),) for i in self.config["ids"]}


COUNTER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "ids": {"type": "array", "items": {"type": "string"}, "default": ["a", "b"]},
        "rate_hz": {"type": "number", "exclusiveMinimum": 0, "default": 200},
    },
}


def counter_spec(name: str = "counter", max_instances: int | None = None) -> FactorySpec:
    return FactorySpec(
        name=name,
        description="counts",
        behavior=Counter,
        output=Port("single", 1),
        max_instances=max_instances,
        config_schema=COUNTER_SCHEMA,
    )


# Keeps HTTP/2's receive buffers small, so a slow reader backs up to the
# server quickly instead of the transport buffering thousands of frames.
SMALL_WINDOWS = [("grpc.http2.bdp_probe", 0), ("grpc.http2.lookahead_bytes", 1024)]


class Client:
    """The control plane's side: raw gRPC calls to a host."""

    def __init__(self, endpoint: str, options: Sequence[tuple[str, Any]] = ()) -> None:
        self.channel = grpc.aio.insecure_channel(endpoint, options=list(options))
        self.factory = factory_pb2_grpc.FactoryServiceStub(self.channel)
        self.instance = instance_pb2_grpc.InstanceServiceStub(self.channel)
        self.stream = stream_pb2_grpc.StreamServiceStub(self.channel)

    async def close(self) -> None:
        await self.channel.close()

    async def create(self, factory_name: str) -> factory_pb2.CreateInstanceResponse:
        return await self.factory.CreateInstance(factory_pb2.CreateInstanceRequest(factory_name=factory_name))

    async def start(self, instance_id: str) -> None:
        await self.instance.Start(instance_pb2.StartRequest(instance_id=instance_id))

    async def pause(self, instance_id: str) -> None:
        await self.instance.Pause(instance_pb2.PauseRequest(instance_id=instance_id))

    async def configure(self, instance_id: str, config: dict[str, Any]) -> None:
        await self.instance.Configure(
            instance_pb2.ConfigureRequest(instance_id=instance_id, configuration=json.dumps(config))
        )

    async def configuration(self, instance_id: str) -> dict[str, Any]:
        response = await self.instance.GetConfiguration(instance_pb2.GetConfigurationRequest(instance_id=instance_id))
        return json.loads(response.configuration)

    async def status(self, instance_id: str) -> instance_pb2.GetStatusResponse:
        return await self.instance.GetStatus(instance_pb2.GetStatusRequest(instance_id=instance_id))

    async def connect(self, instance_id: str, upstreams: Sequence[tuple[str, str, Port]]) -> None:
        await self.instance.Connect(
            instance_pb2.ConnectRequest(
                instance_id=instance_id,
                upstreams=[
                    instance_pb2.Upstream(data_endpoint=endpoint, instance_id=uid, port=port_to_proto(port))
                    for endpoint, uid, port in upstreams
                ],
            )
        )

    async def exit(self, instance_id: str) -> None:
        await self.instance.Exit(instance_pb2.ExitRequest(instance_id=instance_id))

    def subscribe(self, instance_id: str) -> Frames:
        return Frames(self.stream.Subscribe(stream_pb2.SubscribeRequest(instance_id=instance_id)))


class Frames:
    """Reads a Subscribe stream. Waiting with a timeout doesn't cancel the
    call: grpc.aio cancels the whole RPC if a read() is cancelled, so one read
    stays pending across timeouts."""

    def __init__(self, call) -> None:
        self._call = call
        self._pending: asyncio.Task | None = None

    async def _next(self, timeout: float):
        if self._pending is None:
            self._pending = asyncio.ensure_future(self._call.read())
        done, _ = await asyncio.wait({self._pending}, timeout=timeout)
        if not done:
            raise TimeoutError
        response, self._pending = self._pending.result(), None
        return response

    async def take(self, n: int, timeout: float = 2.0) -> list[frame_pb2.Frame]:
        """The next n frames."""
        deadline = asyncio.get_running_loop().time() + timeout
        frames: list[frame_pb2.Frame] = []
        while len(frames) < n:
            response = await self._next(max(0.0, deadline - asyncio.get_running_loop().time()))
            if response is grpc.aio.EOF:
                raise AssertionError(f"stream ended after {len(frames)} frames")
            frames.append(response.frame)
        return frames

    async def nothing_within(self, seconds: float) -> bool:
        """True if no frame arrives for `seconds`."""
        try:
            response = await self._next(seconds)
        except TimeoutError:
            return True
        return response is grpc.aio.EOF

    async def ends_within(self, seconds: float) -> None:
        """Wait for the server to end the stream, discarding frames."""
        deadline = asyncio.get_running_loop().time() + seconds
        while await self._next(max(0.0, deadline - asyncio.get_running_loop().time())) is not grpc.aio.EOF:
            pass

    async def status_code(self) -> grpc.StatusCode:
        """Read until the call fails, and return its status code."""
        try:
            await self._next(2.0)
        except grpc.aio.AioRpcError as e:
            return e.code()
        raise AssertionError("expected the stream to fail")

    def cancel(self) -> None:
        self._call.cancel()


def ids(frame: frame_pb2.Frame) -> list[str]:
    if frame.WhichOneof("payload") == "entries":
        return [e.key.value for e in frame.entries.entries]
    return [f"{e.a.value}~{e.b.value}" for e in frame.paired_entries.entries]
