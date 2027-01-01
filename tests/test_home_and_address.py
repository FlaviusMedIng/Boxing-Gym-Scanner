import json
from datetime import datetime, timedelta, timezone

import pytest

from scrapers import build_home_scrapers, build_scrapers
from scrapers.home import HomeSource
from scripts.collect_home import merge
from utils.address import find_address


@pytest.mark.parametrize("text,expected", [
    ("Dépôt Carouge GE, Avenue de la Praille 26 75 m 2", "Avenue de la Praille 26"),
    ("Local 86 m² Rue de Jargonnant 1, 1207 Genève", "Rue de Jargonnant 1, 1207 Genève"),
    ("Dépôt · 49 m² · Rue Docteur - Alfred - Vincent, 1201 Genève · Dépôt", None),
    ("Arcade 1202 Genève, Contactez l'agence pour l'adresse 250 m 2", None),
    ("Bureau · rue de Berne 9, 1201 Genève", "rue de Berne 9, 1201 Genève"),
])
def test_find_address(text, expected):
    assert find_address(text) == expected


def write(path, age):
    when = (datetime.now(timezone.utc) - age).isoformat()
    path.write_text(json.dumps({"dreamo": {"collected_at": when, "listings": [{"url": "u"}]}}), encoding="utf-8")


def test_home_source_refuses_old_readings(tmp_path, logger):
    path = tmp_path / "home.json"
    write(path, timedelta(days=1))
    assert HomeSource("dreamo", logger, path).scrape() == [{"url": "u"}]
    write(path, timedelta(days=8))
    with pytest.raises(RuntimeError):
        HomeSource("dreamo", logger, path).scrape()


def test_failed_site_keeps_its_last_reading():
    old = {"gim": {"collected_at": "hier", "listings": [1]}}
    assert merge(old, {"gim": [], "dreamo": [2]}, "now") == old | {"dreamo": {"collected_at": "now", "listings": [2]}}


def test_home_sites_are_never_fetched_from_github(logger):
    config = {"sites": {"dreamo": {"enabled": True, "home": True}, "daudin": {"enabled": True}}}
    assert {s.name: type(s) is HomeSource for s in build_scrapers(config, logger)} == {"dreamo": True, "daudin": False}
    assert [s.name for s in build_home_scrapers(config, logger)] == ["dreamo"]
