"""Components with windows, served by their own process (`tributaries-gui`).

Tk has to run on the main thread, so this process runs Tk there and the
plumbing's asyncio loop on a second thread. `bridge` connects the two.
"""
