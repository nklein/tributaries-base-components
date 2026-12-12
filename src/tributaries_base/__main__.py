"""Serve some or all of the base components and register them.

    uv run tributaries-base --registry localhost:5700 --only random-walk,log
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import signal
import sys

from .catalog import all_factories, select
from .plumbing import Host


def parse_args(
    argv: list[str] | None = None, prog: str = "tributaries-base", description: str = __doc__.split("\n")[0]
) -> argparse.Namespace:
    env = os.environ.get
    parser = argparse.ArgumentParser(prog=prog, description=description)
    parser.add_argument(
        "--registry",
        default=env("TRIBUTARIES_REGISTRY", "localhost:5700"),
        help="control plane's RegistryService endpoint (env TRIBUTARIES_REGISTRY; default %(default)s)",
    )
    parser.add_argument(
        "--listen",
        default=env("TRIBUTARIES_LISTEN", "[::]:0"),
        help="address to serve on; port 0 picks a free one (env TRIBUTARIES_LISTEN; default %(default)s)",
    )
    parser.add_argument(
        "--advertise-host",
        default=env("TRIBUTARIES_ADVERTISE_HOST", "localhost"),
        help="host name the control plane should use to reach us (env TRIBUTARIES_ADVERTISE_HOST; "
        "default %(default)s)",
    )
    parser.add_argument(
        "--only",
        default=env("TRIBUTARIES_ONLY", ""),
        help="comma-separated factories to serve; a base name like 'log' means all its variants "
        "(env TRIBUTARIES_ONLY; default all)",
    )
    parser.add_argument("--list", action="store_true", help="list the factories and exit")
    parser.add_argument("--log-level", default=env("TRIBUTARIES_LOG_LEVEL", "INFO"))
    return parser.parse_args(argv)


async def serve(args: argparse.Namespace) -> None:
    specs = all_factories()
    if args.only:
        specs = select(specs, args.only.split(","))
    host = Host(specs, listen=args.listen, advertise_host=args.advertise_host, registry=args.registry)
    await host.start()

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    await stop.wait()

    logging.getLogger(__name__).info("Shutting down")
    await host.stop()


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    logging.basicConfig(level=args.log_level.upper(), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if args.list:
        specs = all_factories()
        if args.only:
            specs = select(specs, args.only.split(","))
        for spec in specs:
            print(f"{spec.name:24} {spec.description}")
        return
    try:
        asyncio.run(serve(args))
    except ValueError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
