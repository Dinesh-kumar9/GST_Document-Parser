"""Chooses the database and readers for a request.

With API keys there is one database, in data/. In demo mode every visitor gets a private
database in a temporary folder, found through a cookie, and the oldest are deleted.
"""

import secrets
import sqlite3
import tempfile
import threading
from collections import OrderedDict
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException, Request, Response

from gstcheck import modes, store
from gstcheck.config import DATABASE_PATH, Settings
from gstcheck.readers.base import Reader

COOKIE = "demo_session"
MAX_DEMO_VISITORS = 50


@dataclass(frozen=True)
class Workspace:
    database: Path
    readers: tuple[Reader, Reader]


class Workspaces:
    def __init__(self, settings: Settings, database: Path = DATABASE_PATH,
                 readers: tuple[Reader, Reader] | None = None) -> None:
        self.settings = settings
        self.demo = readers is None and modes.is_demo(settings)
        self._lock = threading.Lock()
        self._visitors: OrderedDict[str, Workspace] = OrderedDict()
        if self.demo:
            self._folder = tempfile.TemporaryDirectory(prefix="gstcheck-demo-", ignore_cleanup_errors=True)
        else:
            self._shared = Workspace(database, readers or modes.real_readers(settings))

    def start(self, request: Request, response: Response) -> None:
        """Give a new demo visitor a database."""
        if not self.demo or request.cookies.get(COOKIE) in self._visitors:
            return
        token = secrets.token_urlsafe(32)
        path = Path(self._folder.name) / f"{secrets.token_hex(16)}.db"
        with closing(store.connect(path)) as connection:
            workspace = Workspace(path, modes.demo_readers(connection))
        with self._lock:
            self._visitors[token] = workspace
            old = self._visitors.popitem(last=False)[1] if len(self._visitors) > MAX_DEMO_VISITORS else None
        if old:
            try:
                old.database.unlink(missing_ok=True)
            except OSError:  # still in use; the folder is deleted when the server stops
                pass
        secure = "https" in (request.url.scheme, request.headers.get("x-forwarded-proto"))
        response.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=secure)

    def find(self, request: Request) -> Workspace:
        if not self.demo:
            return self._shared
        with self._lock:
            token = request.cookies.get(COOKIE)
            if token not in self._visitors:
                raise HTTPException(410, "This demo session has ended. Reload the page to start again.")
            self._visitors.move_to_end(token)
            return self._visitors[token]

    def connect(self, request: Request) -> Iterator[sqlite3.Connection]:
        """One connection for each request, so requests can run at the same time."""
        with closing(store.connect(self.find(request).database)) as connection:
            yield connection
