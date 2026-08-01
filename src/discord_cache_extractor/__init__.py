"""Identify extension-less browser cache files by content and rename them."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("discord-cache-extractor")
except PackageNotFoundError:  # running from a source checkout
    __version__ = "0.0.0+dev"
