"""Importing the package picks gRPC's native resolver, which can look up .local names."""

import os
import subprocess
import sys


def test_importing_the_package_picks_the_native_resolver() -> None:
    # In a fresh interpreter, since this one has already imported the package.
    env = {k: v for k, v in os.environ.items() if k != "GRPC_DNS_RESOLVER"}
    code = "import os, tributaries_base; print(os.environ['GRPC_DNS_RESOLVER'])"
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "native"


def test_a_resolver_already_chosen_is_kept() -> None:
    env = {**os.environ, "GRPC_DNS_RESOLVER": "ares"}
    code = "import os, tributaries_base; print(os.environ['GRPC_DNS_RESOLVER'])"
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "ares"
