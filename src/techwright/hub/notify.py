"""Notifications: kept for the page's unread list, and sent to the user's ntfy topic when they have one."""

from __future__ import annotations

import json
import logging
import threading
import urllib.request

from .store import Store

logger = logging.getLogger(__name__)

TIMEOUT = 10


class Notifier:
    def __init__(self, store: Store, ntfy_url: str = "https://ntfy.sh", page_url: str | None = None, send=None) -> None:
        self.store = store
        self.ntfy_url = ntfy_url.rstrip("/")
        self.page_url = page_url.rstrip("/") if page_url else None  # where a notification's link points
        self.send = send or _post  # send(url, message), replaced in tests

    def notify(self, user_id: int, kind: str, text: str, link: str = "", *, once: bool = False) -> None:
        """Tell a user something. With ``once``, not when the same is already unread."""
        if once and self.store.has_unread(user_id, kind, text):
            return
        self.store.add_notification(user_id, kind, text, link)
        user = self.store.user(user_id)
        if user and user.ntfy_topic:
            message = {"topic": user.ntfy_topic, "title": "techwright", "tags": [kind], "message": text}
            if self.page_url and link.startswith("/"):
                message["click"] = self.page_url + link
            threading.Thread(target=self._send, args=(message,), daemon=True).start()

    def _send(self, message: dict) -> None:
        try:
            self.send(self.ntfy_url, message)
        except OSError as exc:
            logger.warning("Could not send a notification to %s: %s", self.ntfy_url, exc)


def _post(url: str, message: dict) -> None:
    """Publish to ntfy as JSON, which carries any text (headers do not)."""
    data = json.dumps(message).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=TIMEOUT):
        pass
