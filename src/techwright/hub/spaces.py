"""Spaces, and the role a user has in one.

Every project of the workspace is a space, named as its folder. Its ``techwright.yml`` may name folders of it as
spaces of their own, ``project:name``, with roles; one whose path is the project's folder gives the project's
own roles. A folder of the project with a ``techwright.yml`` of its own is a space too, named as the folder,
with the roles of that file's space whose path is ``.``. A project folder named ``@login`` is that user's
personal space: theirs alone unless they share it. A change's files (``project~change/...``) are in the
spaces of its project.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import yaml

from ..config import CONFIG_NAMES, ConfigError, _mapping, _parse_space
from .changes import SEP
from .roles import highest
from .store import Store, User

logger = logging.getLogger(__name__)

PERSONAL = "@"  # the first character of a personal space's folder
CACHE_SECONDS = 30  # a project's spaces are looked for again after this, or when its techwright.yml changes
NESTED_DEPTH = 3  # how deep below a project a folder with a techwright.yml of its own is looked for
SKIPPED = {"node_modules", "build", "dist", "site", "out", "__pycache__"}
DEFAULT_ROLES = ("none", "reader", "author")  # what a signed-in user may do in a shared space with no role given


@dataclass
class Space:
    id: str  # "demo", or "demo:design" for a space the project's techwright.yml names
    project: str
    folder: str  # below the workspace, with / separators
    roles: dict[str, list[str]] = field(default_factory=dict)  # from techwright.yml: role -> logins

    @property
    def owner(self) -> str | None:
        """The login whose personal space this is."""
        return self.project[1:] if self.project.startswith(PERSONAL) else None


class Spaces:
    def __init__(self, root: Path, store: Store, default_role: str = "author") -> None:
        self.root, self.store = Path(root), store
        self.default_role = None if default_role == "none" else default_role
        self._cache: dict[str, tuple[float, float, list[Space]]] = {}

    def of_project(self, project: str) -> list[Space]:
        """The project's own space first, then the spaces its techwright.yml names, deepest first."""
        config = _config_in(self.root / project)
        stamp = config.stat().st_mtime if config else 0.0
        cached = self._cache.get(project)
        if cached and cached[0] == stamp and time.monotonic() - cached[1] < CACHE_SECONDS:
            return cached[2]
        own = Space(project, project, project)
        named: list[Space] = []
        for folder in self._nested(self.root / project):
            name = folder.name
            settings = next((s for s in self._named(_config_in(folder)).values() if s.path == folder.resolve()), None)
            relative = folder.relative_to(self.root / project).as_posix()
            named.append(
                Space(f"{project}:{name}", project, f"{project}/{relative}", settings.roles if settings else {})
            )
        for name, settings in self._named(config).items():
            folder = settings.path.relative_to((self.root / project).resolve()).as_posix()
            if folder == ".":
                own.roles = settings.roles
            else:  # the project's techwright.yml names it: that wins over a nested file's space of the same name
                named = [s for s in named if s.id != f"{project}:{name}"]
                named.append(Space(f"{project}:{name}", project, f"{project}/{folder}", settings.roles))
        found = [own, *sorted(named, key=lambda s: s.folder.count("/"), reverse=True)]
        self._cache[project] = (stamp, time.monotonic(), found)
        return found

    def _nested(self, project: Path) -> list[Path]:
        """Folders below the project, not the project itself, with a techwright.yml of their own."""
        found, level = [], [project]
        for _ in range(NESTED_DEPTH):
            below = []
            for folder in level:
                try:
                    entries = [
                        e
                        for e in folder.iterdir()
                        if e.is_dir() and not e.name.startswith(".") and e.name not in SKIPPED
                    ]
                except OSError:
                    continue
                below += entries
                found += [e for e in entries if _config_in(e)]
            level = below
        return found

    def _named(self, config: Path | None) -> dict:
        if config is None:
            return {}
        try:
            data = _mapping(yaml.safe_load(config.read_text(encoding="utf-8-sig")) or {}, "the configuration")
            spaces = _mapping(data.get("spaces") or {}, "spaces")
            return {str(name): _parse_space(str(name), raw, config.parent.resolve()) for name, raw in spaces.items()}
        except (yaml.YAMLError, ConfigError, OSError, UnicodeDecodeError) as exc:
            logger.warning("%s: its spaces are left out: %s", config, exc)
            return {}

    def at(self, relative: str) -> Space:
        """The space a path of the workspace is in: the deepest that holds it."""
        path = PurePosixPath(relative.replace("\\", "/").strip("/"))
        project = path.parts[0].split(SEP, 1)[0]
        path = PurePosixPath(project, *path.parts[1:])  # a change's files are in its project's spaces
        spaces = self.of_project(project)
        for space in spaces[1:]:
            if path == PurePosixPath(space.folder) or PurePosixPath(space.folder) in path.parents:
                return space
        return spaces[0]

    def by_id(self, space_id: str) -> Space | None:
        project = space_id.split(":", 1)[0]
        if not project or not (self.root / project).is_dir():
            return None
        return next((space for space in self.of_project(project) if space.id == space_id), None)

    def role(self, user: User, space: Space) -> str | None:
        """What the user may do in the space: the highest of the roles techwright.yml and the server give."""
        if user.admin:
            return "admin"
        granted = self.store.granted(space.id, user.id)
        if space.owner is not None:
            return "admin" if user.login == space.owner else granted
        from_file = highest(*(role for role, logins in space.roles.items() if user.login in logins))
        return highest(from_file, granted, self.default_role)


def _config_in(folder: Path) -> Path | None:
    return next((folder / name for name in CONFIG_NAMES if (folder / name).is_file()), None)
