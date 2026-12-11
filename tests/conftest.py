from __future__ import annotations

import pytest
from support.fakes import Client, FakeRegistry

from tributaries_base.plumbing import Host


@pytest.fixture
async def registry():
    fake = FakeRegistry()
    await fake.start()
    yield fake
    await fake.stop()


@pytest.fixture
async def serve():
    """Start a Host on a free local port: `host, client = await serve(specs)`."""
    started: list[tuple[Host, Client]] = []

    async def start(specs, registry: str | None = None):
        host = Host(specs, listen="127.0.0.1:0", advertise_host="127.0.0.1", registry=registry)
        await host.start()
        client = Client(host.endpoint)
        started.append((host, client))
        return host, client

    yield start
    for host, client in reversed(started):
        await client.close()
        await host.stop(grace=0)
