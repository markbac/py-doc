"""Changes: a shared branch, ``docs/<space>/<change>``, checked out in a Git worktree of its own.

The project folder keeps its branch (normally main). Each change is a worktree under the server's
``.techwright/changes/<project>/<change>``, so several changes can be open at once, and everyone who joins one
edits the same files. The page addresses a change's files as ``<project>~<change>/...``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .git import GitError, author_env, ensure_repository, git, has_commits

SEP = "~"
FOLDER = Path(".techwright") / "changes"
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,59}$")


@dataclass
class Change:
    project: str
    slug: str
    branch: str
    path: Path

    @property
    def name(self) -> str:
        """How the page addresses the change: project~slug."""
        return f"{self.project}{SEP}{self.slug}"

    def public(self) -> dict:
        return {"name": self.name, "project": self.project, "slug": self.slug, "branch": self.branch,
                "title": self.slug.replace("-", " ")}  # fmt: skip


def slugify(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60].strip("-")
    if not SLUG.match(slug):
        raise GitError("Name the change with letters or digits, such as 'pump limits'")
    return slug


class Changes:
    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()

    def folder(self, project: str, slug: str) -> Path:
        return self.root / FOLDER / project / slug

    def list(self, project: str) -> list[Change]:
        main = self.root / project
        if not (main / ".git").exists():
            return []
        found, path = [], None
        for line in git(main, "worktree", "list", "--porcelain").splitlines():
            if line.startswith("worktree "):
                path = Path(line[9:]).resolve()
            elif line.startswith("branch ") and path is not None and path.parent == self.folder(project, "x").parent:
                found.append(Change(project, path.name, line[7:].removeprefix("refs/heads/"), path))
        return sorted(found, key=lambda c: c.slug)

    def get(self, project: str, slug: str) -> Change | None:
        return next((c for c in self.list(project) if c.slug == slug), None)

    def start(self, project: str, space: str, title: str, name: str, email: str) -> Change:
        """A new change of ``space`` (its name, such as design), branched from the project's checked-out branch."""
        main = self.root / project
        slug = slugify(title)
        if self.get(project, slug):
            raise GitError(f"There is already a change {slug} in {project}")
        ensure_repository(main)
        if not has_commits(main):  # a worktree needs a commit to start from: the files as they are (as Saver does)
            git(main, "add", "-A")
            git(
                main,
                "commit",
                "-q",
                "--allow-empty",
                "-m",
                "The project's files as they were",
                env=author_env(name, email),
            )
        branch = f"docs/{space}/{slug}"
        target = self.folder(project, slug)
        target.parent.mkdir(parents=True, exist_ok=True)
        git(main, "worktree", "add", "-q", "-b", branch, str(target))
        return Change(project, slug, branch, target)

    def close(self, project: str, slug: str) -> None:
        """Remove the change's worktree. Its branch stays, with every commit, so nothing is lost."""
        change = self.get(project, slug)
        if change is None:
            raise GitError(f"No change {slug} in {project}")
        git(self.root / project, "worktree", "remove", "--force", str(change.path))
