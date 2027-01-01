import pytest

from monitoring.source_health import format_alert, record_run
from storage.database import Database


@pytest.fixture
def conn(tmp_path):
    db = Database(str(tmp_path / "t.db"))
    db.init_db()
    return db.conn


def runs(conn, *counts, site="a", threshold=3):
    return [[s["site"] for s in record_run(conn, {site: c}, threshold)] for c in counts]


def test_alert_once_after_n_empty_runs(conn):
    assert runs(conn, 5, 0, 0, 0, 0, 0) == [[], [], [], ["a"], [], []]


def test_rearmed_after_recovery(conn):
    assert runs(conn, 5, 0, 0, 0, 7, 0, 0, 0) == [[], [], [], ["a"], [], [], [], ["a"]]


def test_isolated_zero_is_ignored(conn):
    assert runs(conn, 5, 0, 0, 5, 0, 0) == [[]] * 6


def test_source_that_never_worked_is_not_reported(conn):
    assert runs(conn, 0, 0, 0, 0) == [[]] * 4


def test_past_listings_count_as_history(conn):
    conn.execute("INSERT INTO listings (id, site, url) VALUES ('1', 'a', 'u')")
    assert runs(conn, 0, 0, 0) == [[], [], ["a"]]


def test_state_survives_reopening(tmp_path):
    path = str(tmp_path / "t.db")
    got = []
    for c in (5, 0, 0, 0, 0):
        db = Database(path)
        db.init_db()
        got += runs(db.conn, c)
        db.conn.close()
    assert got == [[], [], [], ["a"], []]


def test_message(conn):
    text = format_alert([{"site": "a", "zero_streak": 3, "last_nonzero_at": "2026-11-17 22:59:45"}])
    assert "a : 0 annonce depuis 3 passages" in text and "2026-11-17" in text
