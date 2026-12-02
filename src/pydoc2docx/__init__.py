"""Compatibility alias for the old import name. Use `techwright` in new code."""

from techwright import ConversionError, DocxConverter, __version__

__all__ = ["ConversionError", "DocxConverter", "__version__"]
