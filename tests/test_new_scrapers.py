import pytest
from bs4 import BeautifulSoup

from scrapers.flatfox import FlatfoxScraper
from scrapers.fti import FtiScraper
from scrapers.gim import GimScraper
from utils.parser import detect_district


def item(**kw):
    return {"pk": 1, "object_type": "STORAGE_ROOM", "surface_usable": 31, "price_display": 564,
            "price_unit": "monthly", "public_address": "Avenue de la Praille 26, 1227 Carouge GE",
            "description_title": "Stockage", "description": "Accès, arrivée, douche.", **kw}


def test_flatfox_listing(config, logger):
    x = FlatfoxScraper({}, config, logger)._to_listing(item())
    assert (x["price_chf"], x["surface_m2"], x["property_type"], x["district"]) == (564, 31.0, "Dépôt", "Carouge")
    assert x["url"] == "https://flatfox.ch/1/"
    # le texte libre ne doit pas polluer le filtre par quartier ("arrivée" contient "rive")
    assert "rive" not in x["text_blob"].lower()
    assert x["possible_changing_room"] and "douche" in x["text_blob"]


def test_flatfox_ignores_signs(config, logger):
    assert FlatfoxScraper({}, config, logger)._to_listing(item(object_type="DISPLAY_WINDOW")) is None


@pytest.mark.parametrize("amount,unit,surface,expected", [
    (2400, "monthly", 75, (2400, False)),
    (450, "monthly", 570, (21375, True)),   # prix au m²/an saisi comme loyer mensuel
    (708, "monthly", 100, (708, False)),    # vrai dépôt bon marché
    (360, "yearlym2", 100, (3000, True)),
    (360, "yearlym2", None, (None, False)),
    (24000, "yearly", 50, (2000, False)),
    (1, "monthly", 50, (None, False)),
    (None, "monthly", 50, (None, False)),
])
def test_flatfox_rent(amount, unit, surface, expected):
    assert FlatfoxScraper._monthly_rent({"price_display": amount, "price_unit": unit}, surface) == expected


def test_flatfox_pagination(config, logger, monkeypatch):
    s = FlatfoxScraper({"start_urls": ["u"]}, config, logger)
    pages = {0: {"count": 2, "next": "x", "results": [item(pk=1)]},
             100: {"count": 2, "next": None, "results": [item(pk=2), item(pk=1)]}}
    monkeypatch.setattr(s, "_fetch_json", lambda url, offset: pages[offset])
    assert [x["url"][-2:] for x in s.scrape()] == ["1/", "2/"]


FTI = """<div class="fti-card__content"><a class="fti-card__link" href="https://ftige.ch/bien-immobilier/pav-jeunes-5d-geneve-plainpalais-atelier-a-louer-dyedc/"></a>
<span class="fti-card__surface">1 250 m²</span><span class="fti-card__contract">{contract}</span>
<p class="fti-card__zone">Pav</p><p class="fti-card__commune">Genève</p>
<p class="fti-card__types">{types}</p><p class="fti-card__price">{price}</p></div>"""


def fti(config, logger, contract="LOCATION", types="Atelier", price="2 200 CHF/mois"):
    html = FTI.format(contract=contract, types=types, price=price)
    return FtiScraper({}, config, logger).parse_list_page(BeautifulSoup(html, "html.parser"), "https://ftige.ch/")


def test_fti(config, logger):
    x = fti(config, logger)[0]
    assert (x["price_chf"], x["surface_m2"], x["property_type"], x["district"]) == (2200, 1250.0, "Atelier", "Plainpalais")
    assert fti(config, logger, contract="ACHAT") == []
    assert fti(config, logger, types="Local administratif")[0]["property_type"] == "Bureau"
    assert fti(config, logger, price="240 CHF/m²/an")[0]["price_chf"] == 25000
    assert fti(config, logger, price="Sur demande")[0]["price_chf"] is None


def test_gim(config, logger):
    base = "/themes/x/portail-location-gerance-immobiliere-municipale"
    html = f"""<div><a href="{base}/depot-7-m2-chf-9100">Dépôt d'environ 7 m2</a> Loyer CHF 91.- Grottes</div>
    <div><a href="{base}/arcade-94-m2-chf-364700">Arcade de 94 m²</a> Loyer CHF 3'647.- Eaux-Vives</div>
    <div><a href="{base}/appartement-3p">Appartement 60 m2</a> CHF 1'000.-</div>"""
    got = GimScraper({}, config, logger).parse_list_page(BeautifulSoup(html, "html.parser"), "https://www.geneve.ch/")
    assert [(x["price_chf"], x["surface_m2"], x["property_type"]) for x in got] == [(91, 7.0, "Dépôt"), (3647, 94.0, "Arcade")]


def test_npa_1201_is_cornavin():
    assert detect_district("Rue de Lausanne 16, 1201 Genève") == "Cornavin"


def test_immobilier_ch_keeps_sort_when_paging(config, logger):
    from scrapers.immobilier_ch import ImmobilierChScraper
    build = ImmobilierChScraper({}, config, logger).build_page_url
    assert build("https://x/geneve/page-1?t=rent&so=DateSortDesc", 3) == "https://x/geneve/page-3?t=rent&so=DateSortDesc"
    assert build("https://x/geneve/canton", 2) == "https://x/geneve/canton/page-2"
