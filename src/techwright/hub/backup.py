"""Nightly backups: a ``git bundle`` of every project with no remote, and a copy of the server's own file.

A project with a remote is backed up by its remote. One with none (a local-only space) would be lost with
the server's disk, so each night it is bundled into the backup folder, which should be on another disk or
a NAS. The server's users, sessions, roles and notifications (``hub.sqlite``) are copied there too. The
last ``KEEP`` of each are kept.

To restore a project: ``git clone BACKUP/<project>/<date>.bundle <project>`` in the workspace. To restore
the server's file: stop the server and copy ``BACKUP/hub/<date>.sqlite`` to ``.techwright/hub.sqlite``.
"""

from __future__ import annotations

import datetime
import logging
import sqlite3
import threading
from pathlib import Path

from .git import GitError, git, has_commits, remote_url, toplevel

logger = logging.getLogger(__name__)

KEEP = 14


def backup(root: Path, hub: Path, target: Path, *, day: datetime.date | None = None) -> list[Path]:
    """Back up the workspace ``root`` and the server's file ``hub`` into ``target``. Returns what it wrote."""
    stamp = (day or datetime.date.today()).isoformat()
    written = []
    for project in sorted(p for p in Path(root).iterdir() if p.is_dir() and not p.name.startswith(".")):
        if toplevel(project) != project.resolve() or not has_commits(project) or remote_url(project):
            continue
        bundle = target / project.name / f"{stamp}.bundle"
        bundle.parent.mkdir(parents=True, exist_ok=True)
        try:
            git(project, "bundle", "create", "-q", str(bundle), "--all")
        except GitError as exc:
            logger.warning("Could not back up %s: %s", project.name, exc)
            continue
        written.append(bundle)
        _prune(bundle.parent, "*.bundle")
    if hub.is_file():
        copy = target / "hub" / f"{stamp}.sqlite"
        copy.parent.mkdir(parents=True, exist_ok=True)
        source, destination = sqlite3.connect(hub), sqlite3.connect(copy)
        with destination:
            source.backup(destination)  # a consistent copy, even while the server writes
        source.close()
        destination.close()
        written.append(copy)
        _prune(copy.parent, "*.sqlite")
    return written


def _prune(folder: Path, pattern: str) -> None:
    for old in sorted(folder.glob(pattern))[:-KEEP]:
        old.unlink()


def nightly(root: Path, hub: Path, target: Path, hour: int, stop: threading.Event) -> None:
    """Back up once a day at ``hour`` (local time) until ``stop`` is set."""
    while True:
        now = datetime.datetime.now()
        due = now.replace(hour=hour, minute=0, second=0, microsecond=0)
        if due <= now:
            due += datetime.timedelta(days=1)
        if stop.wait((due - now).total_seconds()):
            return
        try:
            written = backup(root, hub, target)
            logger.info("Backed up %d file(s) to %s", len(written), target)
        except Exception:  # the next night tries again
            logger.exception("The nightly backup failed")
