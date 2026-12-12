"""A process hosting several factories on one port.

Serves FactoryService, InstanceService, and StreamService together, using the
"shared" layout: every instance's control and data endpoint is the host's
endpoint, and calls are routed by name or instance ID.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import logging
from collections.abc import Sequence

import grpc
from tributaries.v1 import (
    factory_pb2,
    factory_pb2_grpc,
    frame_pb2,
    instance_pb2,
    instance_pb2_grpc,
    stream_pb2,
    stream_pb2_grpc,
)

from .config import check_schema
from .convert import factory_info
from .instance import Instance, RunState
from .registration import Registrar
from .spec import FactorySpec

log = logging.getLogger(__name__)

_RUN_STATES: dict[RunState, instance_pb2.RunState] = {
    "paused": instance_pb2.RUN_STATE_PAUSED,
    "running": instance_pb2.RUN_STATE_RUNNING,
    "exiting": instance_pb2.RUN_STATE_EXITING,
}


class Host:
    """Serves the given factories on one port and registers them.

        host = Host(specs, registry="localhost:5700")
        await host.start()
        ...
        await host.stop()
    """

    def __init__(
        self,
        specs: Sequence[FactorySpec],
        *,
        listen: str = "[::]:0",
        advertise_host: str = "localhost",
        registry: str | None = None,
    ) -> None:
        names = [s.name for s in specs]
        duplicates = sorted({n for n in names if names.count(n) > 1})
        if duplicates:
            raise ValueError(f"Factory names must be unique; repeated: {', '.join(duplicates)}")
        for spec in specs:
            if spec.config_schema is not None:
                check_schema(spec.config_schema)

        self.specs = {s.name: s for s in specs}
        self._infos = {s.name: factory_info(s) for s in specs}
        self._listen = listen
        self._advertise_host = advertise_host
        self._registry = registry
        self.instances: dict[str, Instance] = {}
        self._ids = itertools.count(1)
        self._server: grpc.aio.Server | None = None
        self.registrar: Registrar | None = None
        self.endpoint = ""

    async def start(self) -> None:
        server = grpc.aio.server()
        factory_pb2_grpc.add_FactoryServiceServicer_to_server(_FactoryServicer(self), server)
        instance_pb2_grpc.add_InstanceServiceServicer_to_server(_InstanceServicer(self), server)
        stream_pb2_grpc.add_StreamServiceServicer_to_server(_StreamServicer(self), server)
        port = server.add_insecure_port(self._listen)
        await server.start()
        self._server = server
        self.endpoint = f"{self._advertise_host}:{port}"
        log.info("Serving %d factories at %s", len(self.specs), self.endpoint)

        if self._registry:
            self.registrar = Registrar(self._registry, list(self._infos.values()), self.endpoint)
            self.registrar.start()

    async def stop(self, grace: float = 1.0) -> None:
        """Unregister every factory, exit every instance, and stop serving."""
        if self.registrar:
            await self.registrar.stop()
            self.registrar = None
        exits = [i.begin_exit() for i in list(self.instances.values())]
        await asyncio.gather(*exits, return_exceptions=True)
        if self._server:
            await self._server.stop(grace)
            self._server = None

    # ---- Used by the servicers ---------------------------------------------

    def create_instance(self, spec: FactorySpec) -> Instance:
        live = sum(1 for i in self.instances.values() if i.spec is spec)
        if spec.max_instances is not None and live >= spec.max_instances:
            raise _Status(
                grpc.StatusCode.RESOURCE_EXHAUSTED,
                f"{spec.name} already has its maximum of {spec.max_instances} instances",
            )
        instance = Instance(f"{spec.name}#{next(self._ids)}", spec, self._forget)
        self.instances[instance.id] = instance
        log.info("Created %s", instance.id)
        return instance

    def _forget(self, instance: Instance) -> None:
        self.instances.pop(instance.id, None)
        log.info("%s exited", instance.id)

    def spec(self, name: str) -> FactorySpec:
        spec = self.specs.get(name)
        if spec is None:
            raise _Status(grpc.StatusCode.NOT_FOUND, f"no factory named {name!r} here")
        return spec

    def instance(self, instance_id: str, *, allow_exiting: bool = False) -> Instance:
        instance = self.instances.get(instance_id)
        if instance is None:
            raise _Status(grpc.StatusCode.NOT_FOUND, f"no instance {instance_id!r} here")
        if instance.state == "exiting" and not allow_exiting:
            raise _Status(grpc.StatusCode.FAILED_PRECONDITION, f"instance {instance_id!r} is exiting")
        return instance

    def info(self, name: str) -> factory_pb2.FactoryInfo:
        return self._infos[name]


class _Status(Exception):
    """Raised inside servicer code to answer with a gRPC status."""

    def __init__(self, code: grpc.StatusCode, details: str) -> None:
        super().__init__(details)
        self.code = code
        self.details = details


async def _abort(context: grpc.aio.ServicerContext, status: _Status) -> None:
    await context.abort(status.code, status.details)


class _FactoryServicer(factory_pb2_grpc.FactoryServiceServicer):
    def __init__(self, host: Host) -> None:
        self._host = host

    async def Describe(self, request, context):  # type: ignore[override]
        try:
            spec = self._host.spec(request.factory_name)
        except _Status as s:
            await _abort(context, s)
        return factory_pb2.DescribeResponse(info=self._host.info(spec.name))

    async def CreateInstance(self, request, context):  # type: ignore[override]
        try:
            instance = self._host.create_instance(self._host.spec(request.factory_name))
        except _Status as s:
            await _abort(context, s)
        endpoint = self._host.endpoint
        return factory_pb2.CreateInstanceResponse(
            instance_id=instance.id,
            control_endpoint=endpoint,
            data_endpoint=endpoint if instance.spec.output else "",
        )


class _InstanceServicer(instance_pb2_grpc.InstanceServiceServicer):
    def __init__(self, host: Host) -> None:
        self._host = host

    async def _live(self, instance_id: str, context, *, allow_exiting: bool = False) -> Instance:
        try:
            return self._host.instance(instance_id, allow_exiting=allow_exiting)
        except _Status as s:
            await _abort(context, s)
            raise  # unreachable: abort raises

    async def Start(self, request, context):  # type: ignore[override]
        (await self._live(request.instance_id, context)).start()
        return instance_pb2.StartResponse()

    async def Pause(self, request, context):  # type: ignore[override]
        (await self._live(request.instance_id, context)).pause()
        return instance_pb2.PauseResponse()

    async def Reset(self, request, context):  # type: ignore[override]
        (await self._live(request.instance_id, context)).reset()
        return instance_pb2.ResetResponse()

    async def Connect(self, request, context):  # type: ignore[override]
        instance = await self._live(request.instance_id, context)
        try:
            instance.connect(request.upstreams)
        except ValueError as e:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        return instance_pb2.ConnectResponse()

    async def GetStatus(self, request, context):  # type: ignore[override]
        instance = await self._live(request.instance_id, context, allow_exiting=True)
        return instance_pb2.GetStatusResponse(
            state=_RUN_STATES[instance.state],
            upstreams=instance.upstream_statuses(),
            entry_count=instance.entry_count,
            subscribers=instance.subscribers(),
        )

    async def GetConfiguration(self, request, context):  # type: ignore[override]
        instance = await self._live(request.instance_id, context)
        return instance_pb2.GetConfigurationResponse(configuration=json.dumps(instance.config))

    async def Configure(self, request, context):  # type: ignore[override]
        instance = await self._live(request.instance_id, context)
        try:
            instance.configure(request.configuration)
        except ValueError as e:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        return instance_pb2.ConfigureResponse()

    async def Exit(self, request, context):  # type: ignore[override]
        (await self._live(request.instance_id, context)).begin_exit()
        return instance_pb2.ExitResponse()


class _StreamServicer(stream_pb2_grpc.StreamServiceServicer):
    def __init__(self, host: Host) -> None:
        self._host = host

    async def Subscribe(self, request, context) -> None:  # type: ignore[override]
        try:
            instance = self._host.instance(request.instance_id)
        except _Status as s:
            await _abort(context, s)
            return
        if instance.spec.output is None:
            await context.abort(grpc.StatusCode.FAILED_PRECONDITION, f"{instance.id} has no output")
            return
        # Send the headers now, so the subscriber knows it's connected even
        # while this instance is paused and sends no frames.
        await context.send_initial_metadata(())
        frame: frame_pb2.Frame
        async for frame in instance.frames(request.subscriber_instance_id, context.peer()):
            try:
                await context.write(stream_pb2.SubscribeResponse(frame=frame))
            except Exception as e:  # the subscriber went away mid-send
                log.debug("%s: subscriber gone: %s", instance.id, e)
                return
