"""Signing in with GitHub, through the server's GitHub App, and what a user may do in a space's repository.

The App's client id and secret are the server's settings. Signing in is GitHub's web flow: the page sends
the browser to GitHub, GitHub sends it back with a code, and the server swaps the code for the user's token.
"""

from __future__ import annotations

import json
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

AUTHORIZE = "https://github.com/login/oauth/authorize"
TOKEN = "https://github.com/login/oauth/access_token"
API = "https://api.github.com"
TIMEOUT = 20
REMOTE = re.compile(r"github\.com[:/]([\w.-]+)/([\w.-]+?)(?:\.git)?/?$")


class GitHubError(Exception):
    """GitHub refused, or could not be reached."""


def _request(method: str, url: str, headers: dict, data: dict | None = None) -> tuple[int, dict]:
    body = urllib.parse.urlencode(data).encode() if data else None
    request = urllib.request.Request(url, data=body, headers={"Accept": "application/json", **headers}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, {}
    except (OSError, ValueError) as exc:
        raise GitHubError(f"GitHub could not be reached: {exc}") from exc


@dataclass
class GitHubApp:
    client_id: str
    client_secret: str
    http: object = _request  # http(method, url, headers, data) -> (status, json); replaced in tests

    def authorize_url(self, state: str, redirect_uri: str) -> str:
        query = {"client_id": self.client_id, "redirect_uri": redirect_uri, "state": state}
        return AUTHORIZE + "?" + urllib.parse.urlencode(query)

    def user_token(self, code: str, redirect_uri: str) -> dict:
        """The user's token for a sign-in's code: access, refresh, and expires (a time, or 0 for never)."""
        data = {"client_id": self.client_id, "client_secret": self.client_secret, "code": code,
                "redirect_uri": redirect_uri}  # fmt: skip
        return self._token(data, "GitHub did not accept the sign-in")

    def refresh(self, refresh_token: str) -> dict:
        """A new token for an expired one, as user_token gives."""
        data = {"client_id": self.client_id, "client_secret": self.client_secret, "grant_type": "refresh_token",
                "refresh_token": refresh_token}  # fmt: skip
        return self._token(data, "GitHub did not renew the token: sign in with GitHub again")

    def _token(self, data: dict, refused: str) -> dict:
        status, answer = self.http("POST", TOKEN, {}, data)
        if status != 200 or "access_token" not in answer:
            raise GitHubError(answer.get("error_description") or refused)
        expires = time.time() + int(answer["expires_in"]) if answer.get("expires_in") else 0
        return {"access": answer["access_token"], "refresh": answer.get("refresh_token", ""), "expires": expires}

    def profile(self, token: str) -> dict:
        """The user's id, login, name, and the noreply email their commits are authored with."""
        status, user = self.http("GET", API + "/user", _auth(token))
        if status != 200:
            raise GitHubError("GitHub did not say who signed in")
        return {"id": user["id"], "login": user["login"], "name": user.get("name") or user["login"],
                "email": f"{user['id']}+{user['login']}@users.noreply.github.com"}  # fmt: skip

    def can_push(self, token: str, owner: str, repo: str) -> bool:
        """Whether the user can push to the repository through the App. Not when the App is not installed on it."""
        status, data = self.http("GET", f"{API}/repos/{owner}/{repo}", _auth(token))
        return status == 200 and bool(data.get("permissions", {}).get("push"))


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "X-GitHub-Api-Version": "2022-11-28"}


def repository(folder: Path) -> tuple[str, str] | None:
    """The GitHub repository a folder's Git clone pushes to, as (owner, name), or None."""
    try:
        url = subprocess.run(["git", "-C", str(folder), "remote", "get-url", "origin"], capture_output=True,
                             text=True, timeout=10).stdout.strip()  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return None
    found = REMOTE.search(url)
    return (found.group(1), found.group(2)) if found else None
