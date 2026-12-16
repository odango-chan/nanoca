"""NanoCA product package.

Stage A established the upstream host and extension contracts. No CA business
runtime is shipped yet; Stage A fixtures and engineering tools live outside
this product package.
"""

from .version import __version__

__all__ = ["__version__"]
