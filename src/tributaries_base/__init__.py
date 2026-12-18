"""Base components for Tributaries."""

import os

# gRPC's default DNS resolver (c-ares) can't look up mDNS names such as
# "my-mac.local", which is what a host advertises to reach other devices on the
# network, so instances here couldn't subscribe to each other at that name. The
# system's resolver can. Set before anything imports grpc; a value already in
# the environment wins.
os.environ.setdefault("GRPC_DNS_RESOLVER", "native")
