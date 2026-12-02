"""techwright hub and Git: changes as worktrees, commits when quiet, pushes and pulls, and page history.

The remote is a bare repository in a temporary folder, so nothing leaves the machine.
"""

from __future__ import annotations

import subprocess

import pytest

from techwright.hub.changes import Changes
from techwright.hub.git import GitError, git, token_env
from techwright.hub.notify import Notifier
from techwright.hub.saving import Saver, history, version
from techwright.hub.store import Store

ALICE_PASSWORD = "correct horse"


def run(*args, cwd):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "hub.sqlite")


@pytest.fixture
def people(store):
    alice = store.add_user("alice", "Alice Smith", "alice@example.com", password=ALICE_PASSWORD)
    bob = store.add_user("bob", "Bob Jones", "bob@example.com", password=ALICE_PASSWORD)
    return alice, bob


@pytest.fixture
def saver(store):
    return Saver(store, Notifier(store, send=lambda url, message: None), quiet=0, poll=0)


@pytest.fixture
def remote(tmp_path):
    """A bare repository with one commit on main, and the project cloned from it into the workspace."""
    bare = tmp_path / "remote.git"
    run("init", "-q", "--bare", "-b", "main", str(bare), cwd=tmp_path)
    seed = tmp_path / "seed"
    run("clone", "-q", str(bare), str(seed), cwd=tmp_path)
    (seed / "guide.md").write_text("# Guide\n\nHello.\n\n## Install\n\nRun it.\n", encoding="utf-8")
    (seed / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
    run("add", "-A", cwd=seed)
    run("-c", "user.name=Seed", "-c", "user.email=seed@example.com", "commit", "-q", "-m", "Start", cwd=seed)
    run("push", "-q", "origin", "main", cwd=seed)
    workspace = tmp_path / "ws"
    workspace.mkdir()
    run("clone", "-q", str(bare), str(workspace / "demo"), cwd=tmp_path)
    return bare, seed, workspace


def last(folder, fmt="%an <%ae>%n%B"):
    return git(folder, "log", "-1", f"--format={fmt}").strip()


def test_quiet_edits_are_committed_by_who_changed_most_with_the_others_as_co_authors(remote, people, saver):
    _, _, workspace = remote
    alice, bob = people
    project = workspace / "demo"
    (project / "guide.md").write_text("# Guide\n\nHello, pump.\n", encoding="utf-8")
    saver.edited(project, project / "guide.md", alice)
    saver.edited(project, project / "guide.md", alice)
    (project / "notes.md").write_text("# Notes\n", encoding="utf-8")
    saver.edited(project, project / "notes.md", bob)
    (project / "main.c").write_text("int main(void) { return 1; }\n", encoding="utf-8")  # code, edited elsewhere
    saver.tick([])
    log = last(project)
    assert log.startswith("Alice Smith <alice@example.com>\nEdit ")
    assert "Co-authored-by: Bob Jones <bob@example.com>" in log
    committed = git(project, "show", "--name-only", "--format=", "HEAD").split()
    assert sorted(committed) == ["guide.md", "notes.md"]  # only what was edited here, never the code
    assert git(project, "status", "--porcelain").strip() == "M main.c"


def test_a_commit_is_pushed_and_the_remote_has_it(remote, people, saver):
    bare, _, workspace = remote
    project = workspace / "demo"
    (project / "guide.md").write_text("# Guide\n\nPushed.\n", encoding="utf-8")
    saver.edited(project, project / "guide.md", people[0])
    sha = saver.commit(project)
    assert git(bare, "rev-parse", "main").strip() == sha


def test_save_with_message_is_a_checkpoint_even_with_nothing_new(remote, people, saver):
    _, _, workspace = remote
    project = workspace / "demo"
    sha = saver.commit(project, "Ready for review", people[1])
    assert sha and last(project, "%s") == "Ready for review"
    assert "Techwright-Checkpoint: yes" in last(project)
    assert last(project, "%an") == "Bob Jones"


def test_nothing_to_commit_makes_no_commit(remote, saver):
    _, _, workspace = remote
    before = git(workspace / "demo", "rev-parse", "HEAD")
    assert saver.commit(workspace / "demo") is None
    assert git(workspace / "demo", "rev-parse", "HEAD") == before


def test_the_remotes_changes_come_in_and_a_clash_is_left_alone(remote, people, saver):
    _, seed, workspace = remote
    project = workspace / "demo"
    (seed / "guide.md").write_text("# Guide\n\nChanged on GitHub.\n", encoding="utf-8")
    run("-c", "user.name=Seed", "-c", "user.email=seed@example.com", "commit", "-qam", "Remote edit", cwd=seed)
    run("push", "-q", "origin", "main", cwd=seed)
    assert saver.pull(project) == "fast-forward"
    assert "Changed on GitHub" in (project / "guide.md").read_text(encoding="utf-8")

    (seed / "guide.md").write_text("# Guide\n\nTheirs.\n", encoding="utf-8")
    run("-c", "user.name=Seed", "-c", "user.email=seed@example.com", "commit", "-qam", "Theirs", cwd=seed)
    run("push", "-q", "origin", "main", cwd=seed)
    (project / "guide.md").write_text("# Guide\n\nOurs.\n", encoding="utf-8")
    saver.edited(project, project / "guide.md", people[0])
    saver.commit(project)  # the push is refused: the remote moved on
    assert saver.pull(project) == "clash"
    assert "Ours" in (project / "guide.md").read_text(encoding="utf-8")  # left as it was here
    assert not (project / ".git" / "MERGE_HEAD").exists()


def test_a_merge_without_a_clash_is_made_and_pushed(remote, people, saver):
    bare, seed, workspace = remote
    project = workspace / "demo"
    (seed / "other.md").write_text("# Other\n", encoding="utf-8")
    run("add", "other.md", cwd=seed)
    run("-c", "user.name=Seed", "-c", "user.email=seed@example.com", "commit", "-qm", "Other", cwd=seed)
    run("push", "-q", "origin", "main", cwd=seed)
    (project / "guide.md").write_text("# Guide\n\nOurs.\n", encoding="utf-8")
    saver.edited(project, project / "guide.md", people[0])
    saver.commit(project)
    assert saver.pull(project) == "merged"
    assert (project / "other.md").is_file()
    assert git(bare, "rev-parse", "main").strip() == git(project, "rev-parse", "HEAD").strip()


def test_edits_waiting_to_be_committed_are_not_pulled_over(remote, people, saver):
    _, _, workspace = remote
    project = workspace / "demo"
    saver.quiet = 3600
    (project / "guide.md").write_text("# Guide\n\nTyping.\n", encoding="utf-8")
    saver.edited(project, project / "guide.md", people[0])
    assert saver.pull(project) == "waiting"


def test_the_servers_own_files_are_never_committed(remote, people, saver):
    _, _, workspace = remote
    project = workspace / "demo"
    (project / ".techwright" / "web").mkdir(parents=True)
    (project / ".techwright" / "web" / "lint.json").write_text("{}", encoding="utf-8")
    saver.edited(project, project / ".techwright" / "web" / "lint.json", people[0])
    assert saver.waiting(project) == []


def test_a_folder_that_is_not_a_repository_becomes_one_with_outputs_left_out(tmp_path, people, saver):
    project = tmp_path / "ws" / "local"
    (project / "build").mkdir(parents=True)
    (project / "build" / "out.docx").write_bytes(b"x")
    (project / "a.md").write_text("# A\n", encoding="utf-8")
    saver.edited(project, project / "a.md", people[0])
    assert saver.commit(project)
    assert git(project, "ls-files").split() == ["a.md"]
    assert "build/" in (project / ".git" / "info" / "exclude").read_text(encoding="utf-8")


def test_changes_are_worktrees_on_their_own_branches(remote, people):
    _, _, workspace = remote
    changes = Changes(workspace)
    change = changes.start("demo", "design", "Pump limits!", "Alice Smith", "alice@example.com")
    assert change.name == "demo~pump-limits" and change.branch == "docs/design/pump-limits"
    assert (change.path / "guide.md").is_file()
    assert [c.slug for c in changes.list("demo")] == ["pump-limits"]
    with pytest.raises(GitError):
        changes.start("demo", "design", "pump limits", "Alice Smith", "alice@example.com")
    changes.close("demo", "pump-limits")
    assert changes.list("demo") == [] and not change.path.exists()
    assert "docs/design/pump-limits" in git(workspace / "demo", "branch", "--list")  # its commits are kept


def test_a_change_is_committed_and_pushed_to_its_own_branch(remote, people, saver):
    bare, _, workspace = remote
    change = Changes(workspace).start("demo", "design", "pump limits", "Alice Smith", "alice@example.com")
    (change.path / "guide.md").write_text("# Guide\n\nIn the change.\n", encoding="utf-8")
    saver.edited(change.path, change.path / "guide.md", people[0])
    sha = saver.commit(change.path)
    assert git(bare, "rev-parse", "docs/design/pump-limits").strip() == sha
    assert "In the change" not in (workspace / "demo" / "guide.md").read_text(encoding="utf-8")


def test_a_project_inside_another_repository_has_no_history_of_its_own(tmp_path, people):
    outer = tmp_path / "outer"
    (outer / "ws" / "demo").mkdir(parents=True)
    run("init", "-q", str(outer), cwd=tmp_path)
    with pytest.raises(GitError, match="inside the Git repository"):
        Changes(outer / "ws").start("demo", "demo", "x", "A", "a@example.com")


def test_page_history_lists_the_sections_each_commit_changed(remote, people, saver):
    _, _, workspace = remote
    project = workspace / "demo"
    (project / "guide.md").write_text(
        "# Guide\n\nHello.\n\n## Install\n\nRun it twice.\n\n## Use\n\nNew.\n", encoding="utf-8"
    )
    saver.edited(project, project / "guide.md", people[0])
    saver.commit(project)
    saver.commit(project, "Checked", people[1])  # a checkpoint that changed no file is not in the file's history
    entries = history(project, "guide.md")
    assert [e["message"] for e in entries] == ["Edit guide.md", "Start"]
    kinds = {(s["kind"], (s["new"] or s["old"])["section"]) for s in entries[0]["sections"]}
    assert ("added", "Guide > Use") in kinds and ("changed", "Guide > Install") in kinds
    assert entries[0]["author"] == "Alice Smith" and not entries[0]["checkpoint"]
    assert version(project, entries[1]["commit"], "guide.md").startswith("# Guide\n\nHello.")
    assert version(project, entries[1]["commit"], "missing.md") is None


def test_a_github_token_goes_in_a_header_and_never_on_the_command_line():
    env = token_env("ghu_secret")
    assert env["GIT_CONFIG_KEY_0"] == "http.https://github.com/.extraheader"
    assert "ghu_secret" not in env["GIT_CONFIG_VALUE_0"]  # base64 of x-access-token:<token>
    assert token_env(None) == {}


def test_an_expired_token_is_renewed_before_a_push(store, people, saver):
    from techwright.hub.github import GitHubApp

    calls = []

    def http(method, url, headers, data=None):
        calls.append(data)
        return 200, {"access_token": "new", "refresh_token": "r2", "expires_in": 28800}

    saver.github = GitHubApp("id", "secret", http=http)
    store.save_token(people[0].id, "old", "r1", expires=1)
    assert saver._token(people[0]) == "new"
    assert calls[0]["grant_type"] == "refresh_token" and calls[0]["refresh_token"] == "r1"
    assert store.token(people[0].id)["refresh"] == "r2"


def test_a_nightly_backup_bundles_local_only_projects_and_copies_the_servers_file(tmp_path, remote, people, saver):
    import datetime
    import sqlite3

    from techwright.hub.backup import KEEP, backup

    _, _, workspace = remote  # demo has a remote, so its remote is its backup
    local = workspace / "notes"
    local.mkdir()
    (local / "a.md").write_text("# A\n", encoding="utf-8")
    saver.edited(local, local / "a.md", people[0])
    saver.commit(local)
    hub = tmp_path / "hub.sqlite"  # the store of the fixture
    target = tmp_path / "backups"
    for day in range(KEEP + 2):
        written = backup(workspace, hub, target, day=datetime.date(2026, 1, 1) + datetime.timedelta(days=day))
    assert sorted(p.relative_to(target).as_posix() for p in written) == [
        "hub/2026-01-16.sqlite",
        "notes/2026-01-16.bundle",
    ]
    assert len(list((target / "notes").glob("*.bundle"))) == KEEP  # the oldest are removed
    assert not (target / "demo").exists()

    restored = tmp_path / "restored"
    run("clone", "-q", str(target / "notes" / "2026-01-16.bundle"), str(restored), cwd=tmp_path)
    assert (restored / "a.md").read_text(encoding="utf-8") == "# A\n"
    copy = sqlite3.connect(target / "hub" / "2026-01-16.sqlite")
    assert [row[0] for row in copy.execute("SELECT login FROM users ORDER BY login")] == ["alice", "bob"]
    copy.close()
