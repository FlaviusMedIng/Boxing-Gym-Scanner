import pytest

from utils.parser import parse_price_chf_month
from scrapers.base_scraper import BaseScraper
from utils.pricing import RENT_COMPUTED, SURFACE_COMPUTED, TO_CHECK, per_m2_year, reconcile


@pytest.mark.parametrize("rent,surface,per_m2,expected", [
    (1500, 60, 300, (1500, 60, None)),                     # les trois concordent
    (None, 60, 300, (1500, 60, RENT_COMPUTED)),            # une valeur manque
    (1500, None, 300, (1500, 60.0, SURFACE_COMPUTED)),
    (25, 595, 295, (14627, 595, RENT_COMPUTED)),           # « loyer » = prix au m² par mois
    (200, 656, 200, (10933, 656, RENT_COMPUTED)),          # « loyer » = prix au m² par an
    (300, 12, 300, (300, 12, None)),                       # 12 m² : les deux sont égaux, à raison
    (25, None, 295, (None, None, TO_CHECK)),               # on ne sait pas : on ne l'invente pas
    (380, 1200, None, (38000, 1200, RENT_COMPUTED)),
    (17, 165, None, (2805, 165, RENT_COMPUTED)),
    (269, 155, 21, (269, 155, None)),                      # très bas mais confirmé
    (9700, 141, 1200, (9700, 141, TO_CHECK)),              # contradiction : signalée, pas corrigée
    (30000, 100, None, (30000, 100, TO_CHECK)),            # loyer annuel publié comme mensuel ?
    (950, 112, None, (950, 112, None)),
    (950, None, None, (950, None, None)),
])
def test_reconcile(rent, surface, per_m2, expected):
    assert reconcile(rent, surface, per_m2) == expected


def test_per_m2_year():
    assert per_m2_year(1000, 60) == 200
    assert per_m2_year(None, 60) is None


def test_note_is_written_once(config, logger):
    scraper = BaseScraper({"start_urls": []}, config, logger)
    first = scraper.make_listing(url="u", text_blob="CHF 295.-/m 2 /an CHF 25.-/mois Arcade 595 m 2")
    assert (first["price_chf"], first["surface_m2"]) == (14627, 595)
    again = scraper.make_listing(url="u", text_blob=first["text_blob"],
                                 price_chf=first["price_chf"], surface_m2=first["surface_m2"])
    assert again["price_chf"] == 14627
    assert again["text_blob"].count(RENT_COMPUTED) == 1


@pytest.mark.parametrize("url,expected", [
    ("https://x.ch/depot-louer-env-45m2-1er-sous-sol-1588427", (1065, 45)),
    ("https://x.ch/depot-louer-env-10-1er-sous-sol-1563583", (None, None)),
])
def test_surface_read_in_the_address(config, logger, url, expected):
    listing = BaseScraper({"start_urls": []}, config, logger).make_listing(
        url=url, text_blob="CHF 284.-/m 2 /an CHF 24.-/mois Industrie Carouge GE, Avenue de la Praille 55")
    assert (listing["price_chf"], listing["surface_m2"]) == expected


@pytest.mark.parametrize("text,expected", [
    ("Loyer sur demande Arcade 1202 Genève, Contactez l'agence pour l'adresse 250 m 2", None),
    ("Arcade à louer, loyer à discuter, 1205 Genève", None),
    ("Loyer mensuel : 1'250 charges comprises", 1250),
    ("Loyer CHF 1200 par mois", 1200),
])
def test_postcode_is_not_a_rent(text, expected):
    assert parse_price_chf_month(text) == expected
