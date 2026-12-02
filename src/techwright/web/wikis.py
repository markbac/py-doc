"""The page's wiki: search, the page picker, backlinks, links to pages that are not there yet, renames that
update the links, tasks, daily pages and the inbox."""

from __future__ import annotations

import datetime
import re
from pathlib import Path, PurePosixPath

from importlib import resources

from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from .. import wiki
from ..hub.index import Index
from ..hub.spaces import PERSONAL
from .people import People
from .workspace import Workspace, WorkspaceError

DAILY = "daily"
INBOX = "inbox.md"


class NewPageBody(BaseModel):
    source: str  # the page with the link
    link: str  # the link's text inside [[...]]


class RenameBody(BaseModel):
    path: str
    to: str  # the new path, below the workspace


class CaptureBody(BaseModel):
    text: str


def install(app: FastAPI, people: People, workspace: Workspace, index: Index, edited) -> None:
    """``edited(request, *paths)`` records files changed here, as the other routes do."""

    def readable(request: Request, path: str) -> bool:
        return people.readable(request.state.user, path)

    def resolver_for(path: str) -> wiki.Resolver:
        return wiki.Resolver(workspace.project_of(path))

    def parse_link(text: str) -> wiki.Link:
        found = next(wiki.links(f"[[{text}]]"), None)
        if found is None:
            raise WorkspaceError("That is a directive, not a link to a page")
        return found

    @app.get("/api/search")
    def search(request: Request, q: str = Query(...), project: str = Query("")):
        hits = [hit for hit in index.search(q, 200) if readable(request, hit["path"])]
        if project:
            hits = [hit for hit in hits if hit["path"].split("/", 1)[0] == project]
        return hits[:50]

    @app.get("/api/pages")
    def pages(request: Request):
        return [page for page in index.pages() if readable(request, page["path"])]

    @app.get("/api/backlinks")
    def backlinks(request: Request, path: str = Query(...)):
        people.need(request, path)
        full = workspace.resolve(path, must_exist=True)
        found = index.backlinks(full, resolver_for(path))
        return [hit for hit in found if readable(request, hit["path"])]

    @app.get("/api/resolve")
    def resolve(request: Request, source: str = Query(...), link: str = Query(...)):
        """Where a link in a page goes: a page, several (ambiguous), or nowhere yet."""
        people.need(request, source)
        found = parse_link(link)
        full = workspace.resolve(source, must_exist=True)
        pages = resolver_for(source).resolve(found, full)
        return {"pages": [workspace.relative(p.path) for p in pages], "heading": found.heading}

    @app.post("/api/pages/new")
    def new_page(body: NewPageBody, request: Request):
        """The page a link names, made in the link's space, titled as the link names it."""
        found = parse_link(body.link)
        full = workspace.resolve(body.source, must_exist=True)
        resolver = resolver_for(body.source)
        if resolver.resolve(found, full):
            raise WorkspaceError(f"There is already a page called {found.page}", 409)
        folder = resolver.spaces.get(found.space) if found.space else resolver.scope(full)
        if folder is None:
            raise WorkspaceError(f"There is no space {found.space}", 404)
        name = found.page.strip("/")
        relative = name if "/" in name else _slug(name)
        target = folder / f"{relative}.md"
        path = workspace.relative(target)
        people.need(request, path, "author")
        title = PurePosixPath(name).name
        full_target = workspace.write_text(path, f"# {title}\n\n")
        edited(request, full_target)
        index.update(full_target)
        return {"path": path}

    @app.post("/api/rename")
    def rename(body: RenameBody, request: Request):
        """Move a page, and change every link to it in its project to name it as it is now called."""
        people.need(request, body.path, "author")
        people.need(request, body.to, "author")
        old = workspace.resolve(body.path, must_exist=True)
        if old.suffix.lower() not in wiki.MARKDOWN or not body.to.lower().endswith(wiki.MARKDOWN):
            raise WorkspaceError("Rename a page to another .md name")
        resolver = resolver_for(body.path)
        linked = index.backlinks(old, resolver)
        moved = workspace.move(body.path, body.to)
        changed = [moved]
        new_name = moved.stem
        for source in sorted({hit["path"] for hit in linked}):
            source_path = moved if source == body.path else workspace.resolve(source)
            text = source_path.read_text(encoding="utf-8")
            fresh = wiki.Resolver(workspace.project_of(body.to))

            def renamed(link: wiki.Link, source_path: Path = source_path, fresh: wiki.Resolver = fresh) -> str | None:
                if [p.path.resolve() for p in fresh.resolve(link, source_path)] == [moved.resolve()]:
                    return None  # still finds it, as written
                space = f"{link.space}:" if link.space else ""
                heading = f"#{link.heading}" if link.heading else ""
                label = f"|{link.label}" if link.label else ""
                return f"[[{space}{new_name}{heading}{label}]]"

            new_text = _relink(text, renamed, {hit["line"] for hit in linked if hit["path"] == source})
            if new_text != text:
                source_path.write_text(new_text, encoding="utf-8", newline="")
                changed.append(source_path)
        edited(request, old, *changed)
        for path in [old, *changed]:
            index.update(path)
        return {"path": body.to, "updated": [workspace.relative(p) for p in changed[1:]]}

    @app.get("/api/tasks")
    def tasks(request: Request, project: str = Query(""), done: bool = Query(False)):
        prefix = f"{project}/" if project else ""
        return [task for task in index.tasks(prefix, done) if readable(request, task["path"])]

    def personal(request: Request) -> str:
        """The user's personal space, made when it is not there yet."""
        name = PERSONAL + request.state.user.login
        if not workspace.resolve(name).is_dir():
            workspace.resolve(name).mkdir(parents=True)
            if not people.single_user:
                people.store.grant(name, request.state.user.id, "admin")
        return name

    @app.post("/api/daily")
    def daily(request: Request):
        """Today's daily page in your personal space, made from the template the first time."""
        day = datetime.date.today()
        path = f"{personal(request)}/{DAILY}/{day.isoformat()}.md"
        if not workspace.resolve(path).is_file():
            full = workspace.write_text(path, f"# {day:%A %d %B %Y}\n\n## Notes\n\n## Tasks\n\n- [ ] \n")
            edited(request, full)
            index.update(full)
        return {"path": path}

    @app.get("/capture", response_class=HTMLResponse)
    def capture_page():
        """A small page for capturing a note from a phone; it can be added to the home screen as an app."""
        page = resources.files("techwright.web").joinpath("static", "capture.html").read_text(encoding="utf-8")
        return HTMLResponse(page, headers={"Cache-Control": "no-store"})

    @app.post("/api/capture")
    def capture(body: CaptureBody, request: Request):
        """A note for later, at the end of your inbox page."""
        text = " ".join(body.text.split())
        if not text:
            raise WorkspaceError("Write something to capture")
        path = f"{personal(request)}/{INBOX}"
        full = workspace.resolve(path)
        before = full.read_text(encoding="utf-8") if full.is_file() else "# Inbox\n\nNotes to sort out later.\n\n"
        stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        full = workspace.write_text(path, before.rstrip("\n") + f"\n- [ ] {text} ({stamp})\n")
        edited(request, full)
        index.update(full)
        return {"path": path}


def _slug(name: str) -> str:
    return re.sub(r"[^\w]+", "-", name.strip().lower()).strip("-") or "page"


def _relink(text: str, renamed, lines: set[int]) -> str:
    """The text with the links on the given lines that renamed() gives a new form for written that way."""
    out = text.splitlines(keepends=True)
    for link in reversed([link for link in wiki.links(text) if link.line in lines]):
        new = renamed(link)
        if new:
            line = out[link.line - 1]
            out[link.line - 1] = line[: link.start] + new + line[link.end :]
    return "".join(out)
