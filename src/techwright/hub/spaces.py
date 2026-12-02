"""Spaces, and the role a user has in one.

Every project of the workspace is a space, named as its folder. Its ``techwright.yml`` may name folders of it as
spaces of their own, ``project:name``, with roles; one whose path is the project's folder gives the project's
own roles. A project folder named ``@login`` is that user's personal space: theirs alone unless they share it.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import yaml

from ..config import CONFIG_NAMES, ConfigError, _mapping, _parse_space
from .roles import highest
from .store import Store, User

logger = logging.getLogger(__name__)

PERSONAL = "@"  # the first character of a personal space's folder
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
        self._cache: dict[str, tuple[float, list[Space]]] = {}

    def of_project(self, project: str) -> list[Space]:
        """The project's own space first, then the spaces its techwright.yml names, deepest first."""
        config = next((self.root / project / name for name in CONFIG_NAMES if (self.root / project / name).is_file()),
                      None)  # fmt: skip
        stamp = config.stat().st_mtime if config else 0.0
        cached = self._cache.get(project)
        if cached and cached[0] == stamp:
            return cached[1]
        own = Space(project, project, project)
        named: list[Space] = []
        for name, settings in self._named(config).items():
            folder = settings.path.relative_to((self.root / project).resolve()).as_posix()
            if folder == ".":
                own.roles = settings.roles
            else:
                named.append(Space(f"{project}:{name}", project, f"{project}/{folder}", settings.roles))
        found = [own, *sorted(named, key=lambda s: s.folder.count("/"), reverse=True)]
        self._cache[project] = (stamp, found)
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
        spaces = self.of_project(path.parts[0])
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
