"""Serve the components with windows, and register them.

    uv run tributaries-gui --registry localhost:5700

Tk runs on the main thread; the plumbing's asyncio loop, with the gRPC server,
runs on a second thread. Ctrl-C, SIGTERM, and Quit from the menu all
unregister the factories and close every window.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import signal
import sys
import threading
import time
import tkinter as tk
from concurrent.futures import Future

from ..__main__ import parse_args
from ..catalog import select
from ..plumbing import Host
from . import bridge
from .catalog import all_factories

log = logging.getLogger(__name__)

STOP_TIMEOUT_S = 5.0


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv, prog="tributaries-gui", description=__doc__.split("\n")[0])
    logging.basicConfig(level=args.log_level.upper(), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        specs = all_factories()
        if args.only:
            specs = select(specs, args.only.split(","))
    except ValueError as e:
        sys.exit(str(e))
    if args.list:
        for spec in specs:
            print(f"{spec.name:24} {spec.description}")
        return
    run(args, specs)


def run(args: argparse.Namespace, specs: list) -> None:
    bridge.fix_tcl_library()
    root = tk.Tk()
    root.withdraw()  # only the instances' windows show
    bridge.install(root)

    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, name="asyncio", daemon=True)
    thread.start()

    try:
        host = Host(specs, listen=args.listen, advertise_host=args.advertise_host, registry=args.registry)
        asyncio.run_coroutine_threadsafe(host.start(), loop).result(STOP_TIMEOUT_S)
    except Exception as e:
        sys.exit(str(e))

    stopping: list[Future[None]] = []

    def stop() -> None:
        if stopping:
            return
        log.info("Shutting down")
        stopping.append(asyncio.run_coroutine_threadsafe(host.stop(), loop))
        finish(time.monotonic() + STOP_TIMEOUT_S)

    def finish(deadline: float) -> None:
        # Keep Tk running while the instances exit, so their windows can close.
        if stopping[0].done() or time.monotonic() > deadline:
            root.quit()
        else:
            root.after(20, lambda: finish(deadline))

    # Python runs signal handlers between bytecodes, and the bridge's polling
    # runs Python every few milliseconds, so these work during mainloop.
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: root.after(0, stop))
    root.createcommand("tk::mac::Quit", stop)  # Quit from the menu, or Cmd-Q

    root.mainloop()
    loop.call_soon_threadsafe(loop.stop)
    thread.join(timeout=1)


if __name__ == "__main__":
    main()
