"""Compatibility alias for the old import name. Use `techwright.lint` in new code."""

from techwright import __version__

from .linter import DocLinter, LintIssue

__all__ = ["DocLinter", "LintIssue", "__version__"]
