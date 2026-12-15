"""NanoCA: Connection Agent out-of-tree adapter distribution built on Nanobot.

NanoCA owns only Connection Agent code, the upstream pin, adapter/local-shim
code and a minimal generic patch set. Upstream Nanobot is consumed as the
pinned ``nanobot-ai`` distribution and is never vendored into this repository.
"""

from .version import __version__

__all__ = ["__version__"]
