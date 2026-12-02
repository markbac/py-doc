"""Compatibility alias for the old import name. Use `techwright` in new code."""

from techwright import ConversionError, SlidesConverter, __version__

__all__ = ["ConversionError", "SlidesConverter", "__version__"]
