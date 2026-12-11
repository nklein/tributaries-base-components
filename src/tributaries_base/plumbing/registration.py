"""Announcing factories to the control plane's RegistryService."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence

import grpc
from tributaries.v1 import factory_pb2, registry_pb2, registry_pb2_grpc

log = logging.getLogger(__name__)

RETRY_FIRST_S = 0.5
RETRY_MAX_S = 10.0
CALL_TIMEOUT_S = 5.0


class Registrar:
    """Registers each factory, retrying until the control plane answers, and
    unregisters them on stop."""

    def __init__(self, registry: str, infos: Sequence[factory_pb2.FactoryInfo], factory_endpoint: str) -> None:
        self.registry = registry
        self._infos = list(infos)
        self._factory_endpoint = factory_endpoint
        self._channel = grpc.aio.insecure_channel(registry)
        self._stub = registry_pb2_grpc.RegistryServiceStub(self._channel)
        self.factory_ids: dict[str, str] = {}
        self._task: asyncio.Task[None] | None = None
        self._done = asyncio.Event()

    def start(self) -> None:
        self._task = asyncio.create_task(self._register_all(), name="register factories")

    async def wait_registered(self) -> None:
        """Wait until every factory has been registered (or rejected)."""
        await self._done.wait()

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        for name, factory_id in list(self.factory_ids.items()):
            try:
                await self._stub.UnregisterFactory(
                    registry_pb2.UnregisterFactoryRequest(factory_id=factory_id), timeout=CALL_TIMEOUT_S
                )
            except grpc.aio.AioRpcError as e:
                # The registry is gone (UNAVAILABLE), or has already forgotten
                # the factory (NOT_FOUND), for example because it exited before
                # we did. Either way there's nothing to unregister from.
                if e.code() == grpc.StatusCode.UNAVAILABLE:
                    log.debug("Registry at %s is gone; not unregistering: %s", self.registry, e.details())
                    break  # the rest would fail the same way
                if e.code() == grpc.StatusCode.NOT_FOUND:
                    log.debug("Registry has already forgotten %s", name)
                    continue
                log.warning("Couldn't unregister %s: %s", name, e.details())
        self.factory_ids.clear()
        await self._channel.close()

    async def _register_all(self) -> None:
        pending = list(self._infos)
        delay = RETRY_FIRST_S
        reported = False
        while pending:
            info = pending[0]
            try:
                response = await self._stub.RegisterFactory(
                    registry_pb2.RegisterFactoryRequest(info=info, factory_endpoint=self._factory_endpoint),
                    timeout=CALL_TIMEOUT_S,
                )
            except grpc.aio.AioRpcError as e:
                if e.code() == grpc.StatusCode.INVALID_ARGUMENT:
                    log.error("Registry rejected %s: %s", info.name, e.details())
                    pending.pop(0)
                    continue
                if not reported:
                    log.warning("Can't reach the registry at %s (%s); retrying", self.registry, e.code().name)
                    reported = True
                await asyncio.sleep(delay)
                delay = min(delay * 2, RETRY_MAX_S)
                continue
            self.factory_ids[info.name] = response.factory_id
            log.info("Registered %s", info.name)
            pending.pop(0)
            delay, reported = RETRY_FIRST_S, False
        self._done.set()
