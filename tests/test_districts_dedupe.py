import pytest
from filters.gym_filter import matches_criteria
from storage.database import Database
from utils.dedupe import find_duplicates
from utils.parser import detect_district, find_npa, mentions_district


@pytest.mark.parametrize("text,url,expected", [
    ("Arcade rive droite, 1217 Meyrin", None, None),
    ("GENÈVE : RIVE-DROITE SALON", None, None),
    ("Cours de Rive 11, 1204 Genève", None, "Rive"),
    ("Heure d'arrivée", None, None),
    ("Bureau 1202 Genève", None, "Pâquis"),
    ("Bureau 1203 Genève", None, "Charmilles"),
    ("Bureau 1204 Genève", None, "Rive"),
    ("Bureau 1209 Genève", None, "Petit-Saconnex"),
    ("Dépôt Cité-Rues Basses, Genève", None, "Rive"),
    ("Dépôt Florissant, Genève", None, "Champel"),
    ("Route de Florissant, 1231 Conches", None, None),
    ("Rue de Lausanne", "https://www.naef.ch/location/bureaux/1202/rue-de-lausanne-80-geneve/CP.1/", "Pâquis"),
    ("Local aux Paquis, 1201 Genève", None, "Pâquis"),
    ("Rue de Carouge 57, 1205 Genève", None, "Plainpalais"),
    ("Rue Ancienne 23, 1227 Carouge", None, "Carouge"),
])
def test_detect_district(text, url, expected):
    assert detect_district(text, url) == expected


def test_npa_is_not_a_price_or_surface():
    assert find_npa("CHF 1204.- par mois, 1205 m2") is None
    assert mentions_district("Eaux Vives", "Eaux-Vives")


def test_filter_rejects_rive_droite():
    config = {"criteria": {"allowed_districts": ["Rive"]}}
    assert not matches_criteria({"text_blob": "Arcade rive droite, Meyrin"}, config)
    assert matches_criteria({"text_blob": "Cours de Rive 11"}, config)


def item(id_, site, price=2000, surface=57.0, npa="1205"):
    return {"id": id_, "site": site, "price_chf": price, "surface_m2": surface, "location_hint": f"{npa} Genève"}


def test_same_place_on_two_sites_is_merged():
    assert find_duplicates([item("a", "immobilier_ch"), item("b", "flatfox")]) == {"a": "b"}


def test_known_listing_stays_the_kept_one():
    assert find_duplicates([item("a", "immobilier_ch"), item("b", "flatfox")], {"a"}) == {"b": "a"}


def test_never_merge_same_site_other_npa_or_missing_data():
    assert find_duplicates([item("a", "flatfox"), item("b", "flatfox")]) == {}
    assert find_duplicates([item("a", "flatfox"), item("b", "naef", npa="1201")]) == {}
    assert find_duplicates([item("a", "flatfox", price=None), item("b", "naef", price=None)]) == {}


def test_two_plus_two_keeps_two():
    d = find_duplicates([item("a", "flatfox"), item("b", "flatfox"), item("c", "naef"), item("d", "naef")])
    assert d == {"c": "a", "d": "b"}


def test_duplicates_table_is_rewritten(tmp_path):
    db = Database(str(tmp_path / "x.db")); db.init_db()
    db.save_duplicates({"a": "b"}); db.save_duplicates({"c": "d"})
    assert db.load_duplicates() == {"c": "d"}


@pytest.mark.parametrize("text,price,surface", [
    ("CHF 100.- CHF 152.-/ m2 / an Dépôt - Genève Dépôts à louer 7.9m 2", 100, 7.9),
    ("CHF 10'545.- CHF 495.-/ m2 / an Bureaux - Genève Bureau 5", 10545, 256),
    ("CHF 86.-/m 2 /an CHF 758.-/mois Dépôt Carouge GE, Place d'Armes 12", 758, 106),
    ("CHF 284.-/m 2 /an CHF 24.-/mois Industrie Carouge GE", None, None),
    ("CHF 450.-/m2/an - Arcade de 85m² Loyer CHF 3’187.-", 3187, 85),
    ("3 CHF 1’210.- / mois Bureaux 58 m2 Le Lignon 57.7 m 2", 1210, 58),
    ("Dépôt de 138 m² Genève CHF 1'095.- Dépôt de 138 m²", 1095, 138),
    ("Dépôt CHF 1'505.00 / mois 119 m² Rue de Lausanne", 1505, 119),
    ("CHF 284.- / m² / an Dépôt 45 m 2 Carouge", 1065, 45),
    ("CHF 450 / m2 Bureau", None, None),
    ("CHF 50'667.- CHF 475.-/ m2 / an Bureaux de 1280 m² 1'280m 2", 50667, 1280),
])
def test_price_and_surface(text, price, surface):
    import logging
    from scrapers.base_scraper import BaseScraper
    config = {"criteria": {}, "runtime": {"request_timeout_seconds": 1, "user_agent": "x"}}
    listing = BaseScraper({"start_urls": []}, config, logging.getLogger("t")).make_listing(url="u", text_blob=text)
    assert (listing["price_chf"], listing["surface_m2"]) == (price, surface)


def test_regie_detail_address():
    from scrapers.regies import RegieScraper
    f = RegieScraper.find_address
    assert f("<p>Adresse Avenue de Chamonix 5-7, Genève, 1207 Surface 70 m²</p>") == "Avenue de Chamonix 5-7, 1207 Genève"
    assert f("<p>Emplacement - Rue Hoffmann 9, 1202 - Genève, Suisse</p>") == "Rue Hoffmann 9, 1202 Genève"
    assert f("<p>Agence Place de Cornavin 3, CP 1539, 1211 Genève 1</p>") is None


def test_unknown_district_in_geneva_is_kept():
    config = {"criteria": {"allowed_districts": ["Rive"]}}
    assert matches_criteria({"text_blob": "Dépôt Genève", "city_only": True}, config)
    assert not matches_criteria({"text_blob": "Dépôt Genève"}, config)


def at(id_, site, place, price=None, surface=None, type_="Dépôt"):
    return {"id": id_, "site": site, "price_chf": price, "surface_m2": surface,
            "location_hint": place, "property_type": type_}


def test_merge_by_street():
    from utils.dedupe import street_key
    a = at("a", "daudin", "Genève Bd d'Yvoy 11", 850, 68.0)
    assert street_key(a) == street_key({"url": "https://x.ch/boulevard-d-yvoy-11-1205-geneve"}) == "boulevard yvoy 11"
    assert find_duplicates([a, at("b", "realadvisor", "Boulevard d'Yvoy 11, 1205 Genève", None, 68.0)]) == {"b": "a"}
    # même immeuble, autre surface ou autre loyer : deux locaux
    assert find_duplicates([a, at("b", "realadvisor", "Boulevard d'Yvoy 11, 1205 Genève", 850, 30.0)]) == {}
    # rien de commun à part l'adresse : on ne conclut pas
    assert find_duplicates([a, at("b", "realadvisor", "Boulevard d'Yvoy 11, 1205 Genève")]) == {}


def test_merge_without_npa_needs_same_type():
    a = at("a", "comptoir_immo", "Genève", 2335, 73.0, "Bureau")
    assert find_duplicates([a, at("b", "immobilier_ch", "1201 Genève", 2335, 73.0, "Bureau")]) == {"b": "a"}
    assert find_duplicates([a, at("b", "immobilier_ch", "1201 Genève", 2335, 73.0, "Arcade")]) == {}
    # rues différentes : jamais
    assert find_duplicates([at("a", "spg", "Rue de Berne 9", 900, 40.0), at("b", "naef", "Rue de Bâle 9", 900, 40.0)]) == {}
