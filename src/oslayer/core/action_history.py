"""Store completed action metadata and serialize history operations off the UI thread."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from queue import Empty, Full, Queue
from threading import Event, Lock, Thread
from time import time
from typing import TYPE_CHECKING, Literal

from oslayer.utils.logging import log_event

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

HISTORY_RETENTION_SECONDS = 30 * 24 * 60 * 60
HISTORY_MAX_ENTRIES = 1_000
_LOG = logging.getLogger(__name__)
_ORDER = "occurred_at DESC, rowid DESC"


@dataclass(frozen=True, slots=True)
class ActionEntry:
    request_id: str
    occurred_at: float
    action: str
    target: str = field(repr=False)
    approval: str
    source: str
    outcome: str


class ActionHistory:
    def __init__(self, path: Path, *, clock: Callable[[], float] = time) -> None:
        self._path = path
        self._clock = clock

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self._path, timeout=1)) as connection, connection:
            connection.execute("PRAGMA secure_delete = ON")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS action_history (
                    request_id TEXT PRIMARY KEY NOT NULL,
                    occurred_at REAL NOT NULL,
                    action TEXT NOT NULL,
                    target TEXT NOT NULL,
                    approval TEXT NOT NULL,
                    source TEXT NOT NULL,
                    outcome TEXT NOT NULL
                )
            """)
            yield connection

    def record(self, entry: ActionEntry) -> None:
        with self._transaction() as db:
            db.execute(
                """
                INSERT INTO action_history
                (request_id, occurred_at, action, target, approval, source, outcome)
                VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(request_id) DO NOTHING
            """,
                (
                    entry.request_id,
                    entry.occurred_at,
                    entry.action,
                    entry.target,
                    entry.approval,
                    entry.source,
                    entry.outcome,
                ),
            )
            self._prune(db)

    def recent(self) -> tuple[ActionEntry, ...]:
        with self._transaction() as db:
            self._prune(db)
            rows = db.execute(f"""
                SELECT request_id, occurred_at, action, target, approval, source, outcome
                FROM action_history ORDER BY {_ORDER}
            """).fetchall()
        return tuple(ActionEntry(*row) for row in rows)

    def clear(self) -> None:
        with self._transaction() as db:
            db.execute("DELETE FROM action_history")

    def _prune(self, db: sqlite3.Connection) -> None:
        db.execute(
            "DELETE FROM action_history WHERE occurred_at < ?",
            (self._clock() - HISTORY_RETENTION_SECONDS,),
        )
        db.execute(
            f"""
            DELETE FROM action_history WHERE rowid IN (
                SELECT rowid FROM action_history ORDER BY {_ORDER} LIMIT -1 OFFSET ?
            )
        """,
            (HISTORY_MAX_ENTRIES,),
        )


@dataclass(frozen=True, slots=True)
class HistoryEvent:
    kind: Literal["recent", "clear", "saved", "save_failed"]
    token: int
    entries: tuple[ActionEntry, ...] = field(default=(), repr=False)
    message: str = ""
    failed: bool = False


class HistoryWorker:
    """Process SQLite operations in the order in which the desktop accepts them."""

    def __init__(self, store: ActionHistory, publish: Callable[[HistoryEvent], None]) -> None:
        self._store = store
        self._publish = publish
        self._jobs: Queue[Callable[[], None]] = Queue(maxsize=64)
        self._gate = Lock()
        self._closed = Event()
        self._thread = Thread(target=self._run, daemon=True, name="oslayer-activity")

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        with self._gate:
            self._closed.set()
        if self._thread.ident is not None:
            # Give already accepted records a chance to commit during normal Quit.
            self._thread.join(timeout=1)

    def record(self, token: int, entry: ActionEntry) -> None:
        failure = HistoryEvent("save_failed", token, message="Activity history could not be saved.")
        self._submit(lambda: self._save(token, entry), failure)

    def recent(self, token: int) -> None:
        failure = HistoryEvent(
            "recent", token, message="Could not load Activity history. Try again.", failed=True
        )
        self._submit(
            lambda: self._publish(HistoryEvent("recent", token, self._store.recent())), failure
        )

    def clear(self, token: int) -> None:
        failure = HistoryEvent(
            "clear", token, message="Could not clear Activity history. Try again.", failed=True
        )
        self._submit(lambda: self._clear(token), failure)

    def _save(self, token: int, entry: ActionEntry) -> None:
        self._store.record(entry)
        self._publish(HistoryEvent("saved", token))

    def _clear(self, token: int) -> None:
        self._store.clear()
        self._publish(HistoryEvent("clear", token, message="Activity history cleared."))

    def _submit(self, action: Callable[[], None], failure: HistoryEvent) -> None:
        def run() -> None:
            try:
                action()
            except (sqlite3.Error, OSError) as exc:
                log_event(
                    _LOG,
                    logging.WARNING,
                    "activity_storage_failed",
                    operation=failure.kind,
                    error_type=type(exc).__name__,
                )
                self._publish(failure)

        with self._gate:
            if self._closed.is_set():
                return
            try:
                self._jobs.put_nowait(run)
            except Full:
                self._publish(failure)

    def _run(self) -> None:
        while not self._closed.is_set() or not self._jobs.empty():
            try:
                action = self._jobs.get(timeout=0.1)
            except Empty:
                continue
            action()
