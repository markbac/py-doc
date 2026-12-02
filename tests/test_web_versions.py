"""techwright web and Git: changes, Save with message, page history, restore and cloning, through the page's API."""

from __future__ import annotations

import re
import subprocess
import time

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("multipart")

from fastapi.testclient import TestClient  # noqa: E402

from techwright.hub.git import git  # noqa: E402
from techwright.hub.store import Store  # noqa: E402
from techwright.web import versions  # noqa: E402
from techwright.web.app import Settings, create_app  # noqa: E402
from techwright.web.jobs import JobManager  # noqa: E402
from techwright.web.people import hub_file  # noqa: E402

PASSWORD = "correct horse"


def run(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def root(tmp_path):
    workspace = tmp_path / "ws"
    (workspace / "demo" / "design").mkdir(parents=True)
    (workspace / "demo" / "guide.md").write_text("# Guide\n\nHello.\n", encoding="utf-8")
    (workspace / "demo" / "design" / "arch.md").write_text("# Architecture\n", encoding="utf-8")
    (workspace / "demo" / "techwright.yml").write_text("spaces:\n  design:\n    path: design\n", encoding="utf-8")
    return workspace


def server(root, **settings):
    app = create_app(Settings(root=root, git_loop=False, **settings), JobManager(1, timeout=60))
    return TestClient(app)


def saver(client):
    return client.app.state.saver


def test_a_save_is_committed_when_quiet_and_shows_in_the_files_history(root):
    with server(root) as client:
        assert client.put(
            "/api/file", json={"path": "demo/guide.md", "text": "# Guide\n\nHello, pump.\n\n## New\n"}
        ).is_success
        assert client.get("/api/git", params={"project": "demo"}).json()["waiting"] == ["guide.md"]
        saver(client).quiet = 0
        saver(client).tick([])
        status = client.get("/api/git", params={"project": "demo"}).json()
        assert status["repository"] and status["waiting"] == [] and status["branch"] == "main"
        entries = client.get("/api/history", params={"path": "demo/guide.md"}).json()
        assert entries[0]["message"] == "Edit guide.md"
        assert any(s["kind"] == "added" for s in entries[0]["sections"])


def test_save_with_message_makes_a_checkpoint(root):
    with server(root) as client:
        client.put("/api/file", json={"path": "demo/guide.md", "text": "# Guide\n\nDone.\n"})
        assert client.post("/api/commit", json={"path": "demo/guide.md", "message": " "}).status_code == 400
        made = client.post("/api/commit", json={"path": "demo", "message": "Ready for review"})
        assert made.is_success
        entries = client.get("/api/history", params={"path": "demo/guide.md"}).json()
        assert entries[0]["message"] == "Ready for review" and entries[0]["checkpoint"]


def test_restore_brings_back_an_old_version_as_a_new_edit(root):
    with server(root) as client:
        client.put("/api/file", json={"path": "demo/guide.md", "text": "# Guide\n\nFirst.\n"})
        client.post("/api/commit", json={"path": "demo", "message": "First"})
        client.put("/api/file", json={"path": "demo/guide.md", "text": "# Guide\n\nSecond.\n"})
        client.post("/api/commit", json={"path": "demo", "message": "Second"})
        first = client.get("/api/history", params={"path": "demo/guide.md"}).json()[1]["commit"]
        old = client.get("/api/version", params={"path": "demo/guide.md", "commit": first}).json()
        assert "First." in old["text"]
        assert client.post("/api/restore", json={"path": "demo/guide.md", "commit": first}).is_success
        assert "First." in (root / "demo" / "guide.md").read_text(encoding="utf-8")
        client.post("/api/commit", json={"path": "demo", "message": "Back to the first"})
        assert len(client.get("/api/history", params={"path": "demo/guide.md"}).json()) == 3  # nothing rewritten
        assert client.get("/api/version", params={"path": "demo/guide.md", "commit": "no;rm"}).status_code == 400


def test_a_change_is_its_own_worktree_and_branch(root):
    with server(root) as client:
        client.put("/api/file", json={"path": "demo/guide.md", "text": "# Guide\n\nOn main.\n"})
        client.post("/api/commit", json={"path": "demo", "message": "Start"})
        change = client.post("/api/changes", json={"project": "demo", "space": "demo:design", "title": "New pump"})
        assert change.is_success and change.json()["branch"] == "docs/design/new-pump"
        name = change.json()["name"]
        assert name == "demo~new-pump"
        tree = client.get("/api/tree", params={"path": name}).json()
        assert {c["path"] for c in tree["children"]} >= {"demo~new-pump/guide.md", "demo~new-pump/design"}
        assert client.put("/api/file", json={"path": f"{name}/design/arch.md", "text": "# Pump\n"}).is_success
        client.post("/api/commit", json={"path": name, "message": "Pump"})
        assert git(root / "demo", "log", "-1", "--format=%s", "docs/design/new-pump").strip() == "Pump"
        assert (root / "demo" / "design" / "arch.md").read_text(
            encoding="utf-8"
        ) == "# Architecture\n"  # main untouched
        assert [c["name"] for c in client.get("/api/git", params={"project": "demo"}).json()["changes"]] == [name]
        assert client.delete(f"/api/changes/{name}").is_success
        assert client.get("/api/git", params={"project": "demo"}).json()["changes"] == []


def test_readers_cannot_start_changes_or_make_checkpoints(root):
    store = Store(hub_file(root))
    store.add_user("alice", "Alice", "alice@example.com", password=PASSWORD, admin=True)
    store.add_user("bob", "Bob", "bob@example.com", password=PASSWORD)
    with server(root, default_role="reader") as client:
        assert client.post("/auth/login", json={"login": "bob", "password": PASSWORD}).is_success
        assert client.post("/api/changes", json={"project": "demo", "title": "x"}).status_code == 403
        assert client.post("/api/commit", json={"path": "demo", "message": "x"}).status_code == 403
        assert client.post("/api/restore", json={"path": "demo/guide.md", "commit": "abc"}).status_code == 403


def test_leaving_the_page_commits_what_you_edited(root):
    with server(root) as client:
        client.put("/api/file", json={"path": "demo/guide.md", "text": "# Guide\n\nBye.\n"})
        assert client.post("/api/leave").is_success
        assert git(root / "demo", "log", "-1", "--format=%s").strip() == "Edit guide.md"


def test_a_project_is_cloned_and_can_check_out_only_its_spaces(root, tmp_path, monkeypatch):
    bare = tmp_path / "remote.git"
    run("init", "-q", "--bare", "-b", "main", str(bare), cwd=tmp_path)
    seed = tmp_path / "seed"
    run("clone", "-q", str(bare), str(seed), cwd=tmp_path)
    (seed / "userdocs").mkdir()
    (seed / "src").mkdir()
    (seed / "userdocs" / "index.md").write_text("# Docs\n", encoding="utf-8")
    (seed / "src" / "main.c").write_text("int main;\n", encoding="utf-8")
    (seed / "techwright.yml").write_text("spaces:\n  user:\n    path: userdocs\n", encoding="utf-8")
    run("add", "-A", cwd=seed)
    run("-c", "user.name=S", "-c", "user.email=s@example.com", "commit", "-qm", "Start", cwd=seed)
    run("push", "-q", "origin", "main", cwd=seed)
    monkeypatch.setattr(versions, "GIT_URL", re.compile(r"^file://"))  # a local remote, for the test only
    with server(root) as client:
        assert client.post("/api/clone", json={"name": "code", "url": "ftp://x"}).status_code == 400
        job = client.post("/api/clone", json={"name": "code", "url": bare.as_uri(), "sparse": True}).json()
        deadline = time.time() + 60
        while (state := client.get(f"/api/jobs/{job['id']}").json())["finished"] is None:
            assert time.time() < deadline
            time.sleep(0.1)
        assert state["state"] == "ok", state["log"]
        assert state["result"] == {"sparse": ["userdocs"]}
        assert (root / "code" / "userdocs" / "index.md").is_file() and not (root / "code" / "src").exists()
        assert client.post("/api/clone", json={"name": "code", "url": bare.as_uri()}).status_code == 409


def test_a_pasted_file_goes_to_assets_beside_its_page(root):
    with server(root) as client:
        files = {"file": ("Screen shot 1.PNG", b"\x89PNG\r\n\x1a\nxx", "image/png")}
        first = client.post("/api/attach", data={"page": "demo/design/arch.md"}, files=files).json()
        assert first == {"path": "demo/design/assets/Screen-shot-1.png", "link": "assets/Screen-shot-1.png"}
        second = client.post("/api/attach", data={"page": "demo/design/arch.md"}, files=files).json()
        assert second["link"] == "assets/Screen-shot-1-2.png"  # never over another
        assert client.app.state.saver.waiting(root / "demo") == [
            "design/assets/Screen-shot-1-2.png",
            "design/assets/Screen-shot-1.png",
        ]


def test_a_large_attachment_goes_through_git_lfs(root):
    if subprocess.run(["git", "lfs", "version"], capture_output=True).returncode != 0:
        pytest.skip("Git LFS is not installed")
    with server(root) as client:
        big = {"file": ("video.mp4", b"0" * (5 * 1024 * 1024 + 1), "video/mp4")}
        assert client.post("/api/attach", data={"page": "demo/guide.md"}, files=big).is_success
        client.post("/api/commit", json={"path": "demo", "message": "A video"})
        assert "assets/video.mp4 filter=lfs" in (root / "demo" / ".gitattributes").read_text(encoding="utf-8")
        lfs = subprocess.run(
            ["git", "lfs", "ls-files", "--name-only"], cwd=root / "demo", capture_output=True, text=True
        )
        assert lfs.stdout.split() == ["assets/video.mp4"]


def test_open_changes_are_listed_after_their_project(root):
    with server(root) as client:
        client.post("/api/commit", json={"path": "demo", "message": "Start"})
        client.post("/api/changes", json={"project": "demo", "title": "Pump"})
        listed = client.get("/api/projects").json()
        assert [p["name"] for p in listed] == ["demo", "demo~pump"]
        assert listed[1]["change"]["branch"] == "docs/demo/pump"


def test_a_backup_can_be_made_from_the_command_line(root, tmp_path, capsys):
    from techwright.web import cli as web_cli

    with server(root) as client:
        client.post("/api/commit", json={"path": "demo", "message": "Start"})
    assert web_cli.run_web(["backup", "--root", str(root), "--to", str(tmp_path / "b")]) == 0
    assert "demo" in capsys.readouterr().out and list((tmp_path / "b" / "demo").glob("*.bundle"))
