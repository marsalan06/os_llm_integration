import sqlite3
import sys
from contextlib import closing
from queue import Queue
from types import SimpleNamespace

import pytest

from oslayer.core import action_history
from oslayer.core.action_history import (
    HISTORY_RETENTION_SECONDS,
    ActionEntry,
    ActionHistory,
    HistoryEvent,
    HistoryWorker,
)
from oslayer.ui.activity_panel import ActivityPanel


def entry(request_id, stamp=100, outcome="success"):
    return ActionEntry(
        request_id, stamp, "read_file", "/private/notes.txt", "allow_once", "user", outcome
    )


def test_history_persists_metadata_once_per_request_and_orders_newest_first(tmp_path):
    path = tmp_path / "profile" / "actions.db"
    store = ActionHistory(path, clock=lambda: 101)
    first = entry("first", 100)
    second = entry("second", 101, "denied")
    store.record(first)
    store.record(second)
    store.record(entry("first", 101, "timed_out"))

    reopened = ActionHistory(path, clock=lambda: 101)
    assert reopened.recent() == (second, first)
    with closing(sqlite3.connect(path)) as db:
        assert [row[1] for row in db.execute("PRAGMA table_info(action_history)")] == [
            "request_id",
            "occurred_at",
            "action",
            "target",
            "approval",
            "source",
            "outcome",
        ]


def test_retention_prunes_on_write_and_read_with_stable_count_order(tmp_path, monkeypatch):
    monkeypatch.setattr(action_history, "HISTORY_MAX_ENTRIES", 2)
    path = tmp_path / "actions.db"
    now = HISTORY_RETENTION_SECONDS + 100
    clock = SimpleNamespace(now=now)
    store = ActionHistory(path, clock=lambda: clock.now)
    store.record(entry("old", 99))
    store.record(entry("boundary", 100))
    assert [row.request_id for row in store.recent()] == ["boundary"]
    store.record(entry("first", now))
    store.record(entry("last", now))

    # Inspect SQLite immediately after the write to distinguish write pruning
    # from the cleanup performed when the user opens Activity.
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT count(*) FROM action_history").fetchone() == (2,)
    assert [row.request_id for row in store.recent()] == ["last", "first"]
    clock.now += HISTORY_RETENTION_SECONDS + 1
    assert store.recent() == ()
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT count(*) FROM action_history").fetchone() == (0,)


def test_worker_orders_clear_and_later_records(tmp_path):
    events = Queue()
    store = ActionHistory(tmp_path / "actions.db", clock=lambda: 101)
    worker = HistoryWorker(store, events.put)
    worker.start()
    try:
        before = entry("before")
        after = entry("after", 101)
        worker.record(1, before)
        worker.clear(2)
        worker.record(3, after)
        worker.recent(4)
        assert [events.get(timeout=2).kind for _ in range(3)] == ["saved", "clear", "saved"]
        recent = events.get(timeout=2)
        assert recent.token == 4 and recent.entries == (after,)
    finally:
        worker.stop()


def test_worker_reports_storage_failures_and_keeps_processing(tmp_path, caplog):
    path = tmp_path / "actions.db"
    path.mkdir()
    events = Queue()
    worker = HistoryWorker(ActionHistory(path, clock=lambda: 101), events.put)
    worker.start()
    try:
        worker.record(11, entry("first"))
        failed = events.get(timeout=2)
        assert (failed.kind, failed.token, failed.message) == (
            "save_failed",
            11,
            "Activity history could not be saved.",
        )
        worker.recent(12)
        worker.clear(13)
        for kind in ("recent", "clear"):
            error = events.get(timeout=2)
            assert error.kind == kind and error.failed
        path.rmdir()
        worker.record(14, entry("second"))
        assert events.get(timeout=2).kind == "saved"
    finally:
        worker.stop()
    assert "activity_storage_failed" in caplog.text
    assert str(path) not in caplog.text
    assert "/private/notes.txt" not in caplog.text


@pytest.fixture
def activity_widgets(monkeypatch):
    controls = {}
    rows = []

    class Variable:
        value = ""

        def __init__(self, **kwargs): ...
        def set(self, value):
            self.value = value

    class Widget:
        def __init__(self, master, **kwargs):
            self.master = master
            self.options = kwargs
            self.bindings = {}
            self.columns = {}
            if "command" in kwargs and "text" in kwargs:
                controls[kwargs["text"]] = kwargs["command"]

        def pack(self, **kwargs): ...
        def pack_forget(self): ...
        def configure(self, **kwargs):
            self.options.update(kwargs)

        def heading(self, *args, **kwargs): ...
        def column(self, name, **kwargs):
            self.columns.setdefault(name, {}).update(kwargs)
        def yview(self, *args): ...
        def xview(self, *args): ...
        def set(self, item, column):
            assert column == "target"
            return rows[item][2]

        def bind(self, event, callback, **kwargs):
            self.bindings[event] = callback
        def tag_configure(self, *args, **kwargs): ...
        def selection(self):
            return (0,) if rows else ()

        def get_children(self):
            return tuple(range(len(rows)))

        def delete(self, *args):
            rows.clear()

        def insert(self, parent, index, *, values, tags=()):
            rows.append(values)

    ttk = SimpleNamespace(
        Frame=Widget, Button=Widget, Label=Widget, Treeview=Widget, Scrollbar=Widget, Entry=Widget
    )
    monkeypatch.setitem(sys.modules, "tkinter", SimpleNamespace(ttk=ttk, StringVar=Variable))
    return controls, rows


def test_activity_panel_confirms_clear_and_preserves_rows_if_clear_fails(activity_widgets):
    controls, rows = activity_widgets
    loads, clears = [], []
    choices = iter((False, True, True))
    panel = ActivityPanel(
        None, load=loads.append, clear=clears.append, confirm=lambda: next(choices)
    )
    panel.show()
    assert loads == [1]
    panel._rows.bindings["<Configure>"](SimpleNamespace(width=404))
    assert panel._rows.columns["target"]["width"] == 69
    assert panel._rows.columns["approval"]["width"] == 76
    panel.render(HistoryEvent("recent", 1, (entry("test"),)))
    assert rows[0][1:] == ("Read file", "/private/notes.txt", "Allow once", "Success")
    panel._show_target()
    assert panel._target.value == "/private/notes.txt"
    controls["Clear history"]()
    assert clears == [] and len(rows) == 1
    controls["Clear history"]()
    assert clears == [2]
    panel.render(HistoryEvent("clear", 2, message="Could not clear", failed=True))
    assert len(rows) == 1
    controls["Clear history"]()
    assert clears == [2, 3]
    panel.render(HistoryEvent("clear", 3, message="Cleared"))
    assert rows == []
