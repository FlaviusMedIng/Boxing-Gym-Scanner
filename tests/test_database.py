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


def test_old_removed_listings_are_deleted_and_never_shown(tmp_path):
    db = Database(str(tmp_path / "t.db"))
    db.init_db()
    for id_ in ("en_ligne", "retiree_hier", "retiree_ancienne"):
        db.upsert_listing(listing(id_, "s"))
    db.mark_missing_as_removed({"en_ligne"})
    db.conn.execute("UPDATE listings SET last_seen_at=datetime('now', '-31 days') WHERE id='retiree_ancienne'")
    assert list(db.dataframe()["id"]) == ["en_ligne"]
    assert db.purge_removed() == 1
    assert {r[0] for r in db.conn.execute("SELECT id FROM listings")} == {"en_ligne", "retiree_hier"}


def test_a_reading_cut_in_half_is_not_an_emptied_site(tmp_path):
    db = Database(str(tmp_path / "t.db"))
    db.init_db()
    for i in range(20):
        db.upsert_listing(listing(f"grand{i}", "grand"))
    db.upsert_listing(listing("petit0", "petit"))
    assert db.incomplete_sites({"grand": 9, "petit": 1, "muet": 0}) == {"grand", "muet"}
    assert db.incomplete_sites({"grand": 10, "petit": 1}) == set()
