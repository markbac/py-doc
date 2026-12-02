"""Looking at documentation rather than building it: ``techwright stats``, ``techwright check`` and ``techwright diff``."""

from .diff import SectionChange, diff_markdown, sections
from .stats import FileStats, file_stats

__all__ = ["FileStats", "SectionChange", "diff_markdown", "file_stats", "sections"]
