from storage.database import Database


def listing(id_, site):
    return {"id": id_, "site": site, "title": id_, "url": f"https://{site}/{id_}", "matches": True, "score": 0}


def active(db):
    return {r[0] for r in db.conn.execute("SELECT id FROM listings WHERE status='active'")}


def test_one_failed_evening_does_not_remove_listings(tmp_path):
    db = Database(str(tmp_path / "t.db"))
    db.init_db()
    for id_, site in (("a", "panne"), ("b", "ok"), ("c", "ok")):
        db.upsert_listing(listing(id_, site))
    db.mark_missing_as_removed({"b"}, {"panne"})
    assert active(db) == {"a", "b"}
    db.conn.execute("UPDATE listings SET last_seen_at=datetime('now', '-4 days')")
    db.mark_missing_as_removed({"b"}, {"panne"})
    assert active(db) == {"b"}
