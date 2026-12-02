"""The server's own records, in one SQLite file: users, sign-in sessions, granted roles and notifications.

Pages stay plain files in the workspace. This file holds only what is about people.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .roles import ROLES

SESSION_DAYS = 30
SCRYPT = {"n": 2**14, "r": 8, "p": 1}

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    login TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    password TEXT,
    github_id INTEGER UNIQUE,
    admin INTEGER NOT NULL DEFAULT 0,
    ntfy_topic TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS grants (
    space TEXT NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    PRIMARY KEY (space, user_id)
);
CREATE TABLE IF NOT EXISTS tokens (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    access TEXT NOT NULL,
    refresh TEXT NOT NULL DEFAULT '',
    expires REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    link TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL,
    read INTEGER NOT NULL DEFAULT 0
);
"""


class StoreError(Exception):
    """A change the store refuses, such as a login that is taken."""


@dataclass
class User:
    id: int
    login: str
    name: str
    email: str
    admin: bool = False
    github_id: int | None = None
    ntfy_topic: str = ""

    def public(self) -> dict:
        return {"id": self.id, "login": self.login, "name": self.name, "email": self.email, "admin": self.admin,
                "github": self.github_id is not None, "ntfy_topic": self.ntfy_topic}  # fmt: skip


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **SCRYPT)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


def password_matches(password: str, stored: str | None) -> bool:
    if not stored or not stored.startswith("scrypt$"):
        return False
    _, salt, digest = stored.split("$")
    given = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), **SCRYPT)
    return hmac.compare_digest(given, base64.b64decode(digest))


def _hashed(token: str) -> str:
    """Sessions are kept by the hash of their token, so the file alone signs no one in."""
    return hashlib.sha256(token.encode()).hexdigest()


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)

    def _run(self, sql: str, *args) -> list[sqlite3.Row]:
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    # --- users ---------------------------------------------------------------------------------

    def add_user(self, login: str, name: str, email: str, *, password: str | None = None, admin: bool = False,
                 github_id: int | None = None) -> User:  # fmt: skip
        if self.user_by_login(login):
            raise StoreError(f"There is already a user {login}")
        hashed = hash_password(password) if password else None
        with self.lock:
            cursor = self.db.execute(
                "INSERT INTO users (login, name, email, password, github_id, admin, created) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (login, name, email, hashed, github_id, int(admin), time.time()),
            )
        return self.user(cursor.lastrowid)

    def _user(self, rows: list[sqlite3.Row]) -> User | None:
        if not rows:
            return None
        row = rows[0]
        return User(row["id"], row["login"], row["name"], row["email"], bool(row["admin"]), row["github_id"],
                    row["ntfy_topic"])  # fmt: skip

    def user(self, user_id: int) -> User | None:
        return self._user(self._run("SELECT * FROM users WHERE id = ?", user_id))

    def user_by_login(self, login: str) -> User | None:
        return self._user(self._run("SELECT * FROM users WHERE login = ?", login))

    def user_by_github(self, github_id: int) -> User | None:
        return self._user(self._run("SELECT * FROM users WHERE github_id = ?", github_id))

    def users(self) -> list[User]:
        return [self._user([row]) for row in self._run("SELECT * FROM users ORDER BY login")]

    def has_users(self) -> bool:
        return bool(self._run("SELECT 1 FROM users LIMIT 1"))

    def update_user(self, user_id: int, **fields) -> User:
        allowed = {"name", "email", "admin", "ntfy_topic"}
        for key, value in fields.items():
            if key not in allowed:
                raise StoreError(f"A user has no setting {key}")
            self._run(f"UPDATE users SET {key} = ? WHERE id = ?", int(value) if key == "admin" else value, user_id)
        return self.user(user_id)

    def set_password(self, user_id: int, password: str) -> None:
        self._run("UPDATE users SET password = ? WHERE id = ?", hash_password(password), user_id)

    def check_password(self, login: str, password: str) -> User | None:
        rows = self._run("SELECT * FROM users WHERE login = ?", login)
        if rows and password_matches(password, rows[0]["password"]):
            return self._user(rows)
        return None

    def has_password(self, user_id: int) -> bool:
        """False for an account made for a GitHub user, who signs in with GitHub."""
        rows = self._run("SELECT password FROM users WHERE id = ?", user_id)
        return bool(rows) and rows[0]["password"] is not None

    def link_github(self, user_id: int, github_id: int) -> None:
        self._run("UPDATE users SET github_id = ? WHERE id = ?", github_id, user_id)

    def delete_user(self, user_id: int) -> None:
        self._run("DELETE FROM users WHERE id = ?", user_id)

    # --- sessions ------------------------------------------------------------------------------

    def new_session(self, user_id: int) -> str:
        token = secrets.token_urlsafe(32)
        self._run("DELETE FROM sessions WHERE expires < ?", time.time())
        self._run("INSERT INTO sessions VALUES (?, ?, ?)", _hashed(token), user_id, time.time() + SESSION_DAYS * 86400)
        return token

    def session_user(self, token: str | None) -> User | None:
        if not token:
            return None
        rows = self._run(
            "SELECT users.* FROM sessions JOIN users ON users.id = sessions.user_id WHERE token = ? AND expires > ?",
            _hashed(token), time.time(),
        )  # fmt: skip
        return self._user(rows)

    def end_session(self, token: str) -> None:
        self._run("DELETE FROM sessions WHERE token = ?", _hashed(token))

    # --- roles granted on the server -----------------------------------------------------------

    def grant(self, space: str, user_id: int, role: str | None) -> None:
        """Give a user a role in a space, or take it away with None."""
        if role is None:
            self._run("DELETE FROM grants WHERE space = ? AND user_id = ?", space, user_id)
            return
        if role not in ROLES:
            raise StoreError(f"A role is one of {', '.join(ROLES)}")
        self._run("INSERT OR REPLACE INTO grants VALUES (?, ?, ?)", space, user_id, role)

    def granted(self, space: str, user_id: int) -> str | None:
        rows = self._run("SELECT role FROM grants WHERE space = ? AND user_id = ?", space, user_id)
        return rows[0]["role"] if rows else None

    def grants(self, space: str) -> dict[int, str]:
        return {row["user_id"]: row["role"] for row in self._run("SELECT * FROM grants WHERE space = ?", space)}

    # --- GitHub tokens, to push as the person -------------------------------------------------------

    def save_token(self, user_id: int, access: str, refresh: str = "", expires: float = 0) -> None:
        """A GitHub user's token, with its refresh token and when it expires (0: never)."""
        self._run("INSERT OR REPLACE INTO tokens VALUES (?, ?, ?, ?)", user_id, access, refresh, expires)

    def token(self, user_id: int) -> dict | None:
        rows = self._run("SELECT * FROM tokens WHERE user_id = ?", user_id)
        return dict(rows[0]) if rows else None

    def tokens(self) -> list[dict]:
        return [dict(row) for row in self._run("SELECT * FROM tokens")]

    # --- notifications -------------------------------------------------------------------------

    def add_notification(self, user_id: int, kind: str, text: str, link: str = "") -> int:
        with self.lock:
            cursor = self.db.execute(
                "INSERT INTO notifications (user_id, kind, text, link, created) VALUES (?, ?, ?, ?, ?)",
                (user_id, kind, text, link, time.time()),
            )
        return cursor.lastrowid

    def has_unread(self, user_id: int, kind: str, text: str) -> bool:
        return bool(self._run("SELECT 1 FROM notifications WHERE user_id = ? AND kind = ? AND text = ? AND read = 0",
                              user_id, kind, text))  # fmt: skip

    def notifications(self, user_id: int, limit: int = 50) -> list[dict]:
        rows = self._run("SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT ?", user_id, limit)
        return [{"id": r["id"], "kind": r["kind"], "text": r["text"], "link": r["link"], "created": r["created"],
                 "read": bool(r["read"])} for r in rows]  # fmt: skip

    def unread(self, user_id: int) -> int:
        return self._run("SELECT COUNT(*) AS n FROM notifications WHERE user_id = ? AND read = 0", user_id)[0]["n"]

    def mark_read(self, user_id: int, ids: list[int] | None = None) -> None:
        if ids is None:
            self._run("UPDATE notifications SET read = 1 WHERE user_id = ?", user_id)
        else:
            for note in ids:
                self._run("UPDATE notifications SET read = 1 WHERE user_id = ? AND id = ?", user_id, note)
