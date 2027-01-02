"""HTML et JSON courts tirés des vraies pages le 2027-01-02, sans nom ni téléphone."""
import json

import pytest
from bs4 import BeautifulSoup

from filters.gym_filter import matches_criteria
from scrapers.regies4 import CodhaScraper, GetTheKeyScraper, ProjektInterimScraper, _francs
from utils.dedupe import find_duplicates
from utils.nature import is_takeover

PI = "https://projekt-interim.com/fr/louer/"


def pi_page(cards="", total=0, page=1, pages=1, options=""):
    data = {"preload_data": {"facets": {"object_property": f"<select>{options}</select>"},
                             "settings": {"pager": {"page": page, "total_rows": total, "total_pages": pages}}}}
    return f'<script>window.FWP_JSON = {json.dumps(data)};</script><div class="facetwp-template">{cards}</div>'


def pi_card(ref="BUR.747", kind="Atelier/Bureau", price="2'335.02", surface="132m²", dates="Immédiatement - 31.12.2027",
            street="Av. Cardinal-Mermillod 36", town="1227 Carouge GE", badge=""):
    size = f"<li><div>{surface}</div></li>" if surface else ""
    slug = ref.lower().replace(".", "-")
    return (f'<div role="article"><div class="tile-base"><span class="uppercase">{kind}</span>{badge}'
            f'<a class="block" href="{PI}{slug}-2/"><figure></figure></a><a class="block" href="{PI}{slug}-2/">'
            f"<h3>{kind}: {ref}</h3><p>{street}<br/>{town}</p><ul><li><div>{price} <span>Par mois</span></div></li>"
            f"{size}<li><div>{dates}</div></li></ul></a></div></div>")


def pi(config, logger, cards):
    s = ProjektInterimScraper({"start_urls": [PI]}, config, logger)
    return s.parse_list_page(BeautifulSoup(pi_page(cards), "html.parser"), PI)


def test_projekt_interim_card(config, logger):
    [x] = pi(config, logger, pi_card())
    assert (x["price_chf"], x["surface_m2"], x["district"]) == (2335, 132.0, "Carouge")
    assert x["url"] == PI + "bur-747-2/" and x["location_hint"] == "Av. Cardinal-Mermillod 36, 1227 Carouge GE"
    assert x["title"] == "Atelier/Bureau BUR.747 · bail jusqu'au 31.12.2027"


def test_projekt_interim_missing_surface_stays_empty(config, logger):
    [x] = pi(config, logger, pi_card(ref="BUR.610", price="986.80", surface=None))
    assert (x["price_chf"], x["surface_m2"]) == (987, None)


def test_projekt_interim_skips_parking_housing_and_gone(config, logger):
    gone = '<span class="uppercase">Réservé</span>'
    assert not pi(config, logger, pi_card(kind="Parking") + pi_card(kind="Habiter") + pi_card(badge=gone))


def test_projekt_interim_group_tile_is_not_a_listing(config, logger):
    group = '<div class="tile-base" role="button">Groupé 67 Objets Av. Cardinal-Mermillod 36, 1227 Carouge GE</div>'
    single = pi_card(ref="BUR.54.501", kind="Entrepôt", price="788.-", surface="77m²",
                     street="Rue du Grand-Pré 54 et 58", town="1202 Genève").replace(' role="article"', "")
    [x] = pi(config, logger, group + single)
    assert (x["price_chf"], x["property_type"], x["location_hint"]) == (788, "Dépôt", "Rue du Grand-Pré 54 et 58, 1202 Genève")


def test_projekt_interim_start_date(config, logger):
    [x] = pi(config, logger, pi_card(dates="01.06.2027 - 30.06.2027"))
    assert x["title"].endswith("libre dès le 01.06.2027 · bail jusqu'au 30.06.2027")


OPTIONS = ('<option value="1">Avenue Louis Casaï 71, 1216 Cointrin</option><option value="2">Manteuffelstrasse 65, 12103 '
           'Berlin</option><option value="3">Av. Cardinal-Mermillod 36, 1227 Carouge GE</option>'
           '<option value="4">Ch. du Devin 66 à 74, 1012 Lausanne</option>')


def test_projekt_interim_asks_only_geneva_and_reads_every_page(config, logger):
    s = ProjektInterimScraper({"start_urls": [PI], "max_pages": 6, "crawl_delay_seconds": 0}, config, logger)
    asked = []
    pages = [pi_page(options=OPTIONS), pi_page(pi_card("BUR.1"), 2, 1, 2), pi_page(pi_card("BUR.2"), 2, 2, 2)]
    s.fetch_html = lambda url: asked.append(url) or pages[len(asked) - 1]
    # Même loyer et même surface : deux locaux, deux annonces.
    listings = s.scrape()
    assert len(listings) == 2 and not find_duplicates(listings)
    assert asked == [PI, PI + "?_object_property=1%2C3", PI + "?_object_property=1%2C3&_paged=2"]


def test_projekt_interim_refusal_is_not_retried(config, logger, monkeypatch):
    calls = []

    class Refused:
        def raise_for_status(self):
            raise RuntimeError("429")
    monkeypatch.setattr("scrapers.regies4.requests.get", lambda *a, **k: calls.append(a) or Refused())
    config["runtime"]["max_retries"] = 2
    with pytest.raises(RuntimeError):
        ProjektInterimScraper({"start_urls": [PI]}, config, logger).scrape()
    assert len(calls) == 1


CODHA = "https://www.codha.ch/fr/a-louer"
ONEX = """<div class="container_page"><div class="span-4"><h2>23.12.2026</h2></div><div class="span-8">
<h3><strong>Galeries du Loup - Onex</strong><br/><strong>Av. Bois-de-la-Chapelle 106</strong></h3>
<p>Arcade commerciale refaite à neuf (bureau ou atelier) d'environ 42 m2 au rez-de-chaussée.</p>
<p>Disponible en bail précaire de 30 mois (reconductible).</p><ul><li>Disponibilité : 15.01.2027</li>
<li>Loyer par mois CHF 800.00</li><li>Charges par mois : CHF 90.00</li><li>Garantie bancaire : CHF 2'400.00</li></ul>
<p>Délai pour l'envoi des candidatures : 8 janvier 2027.</p></div></div><footer>Chemin du 23 Août 7 1205 Genève</footer>"""
VERSOIX = """<div class="container_page"><div class="span-8"><h2>Projet Codha – Route de Suisse 105-107 – Versoix GE</h2>
<p>La maison 105 d'une surface d'environ 225 m² ; la maison 107 d'environ 225 m². Loyer 225 m² à 280.- CHF/m²
63'000.- 5'250.- Total loyer 70'500.- 5'875.-</p></div></div>"""


def codha(config, logger):
    return CodhaScraper({"start_urls": [CODHA], "crawl_delay_seconds": 0}, config, logger)


def test_codha_rent_is_not_the_charges_or_the_deposit(config, logger):
    x = codha(config, logger).read_detail(ONEX, CODHA + "/onex", "Galeries du Loup à Onex")
    assert (x["price_chf"], x["surface_m2"], x["property_type"], x["district"]) == (800, 42.0, "Arcade", None)
    assert x["location_hint"] == "Av. Bois-de-la-Chapelle 106, Onex"
    assert x["title"] == "Galeries du Loup à Onex · bail précaire de 30 mois · dossier avant le 08.01.2027"


def test_codha_ambiguous_rent_stays_empty(config, logger):
    x = codha(config, logger).read_detail(VERSOIX, CODHA + "/v", "Maisons de maître à louer - projet Versoix")
    assert (x["price_chf"], x["surface_m2"]) == (None, 225.0)
    several = VERSOIX.replace("107 d'environ 225", "107 d'environ 98")
    assert codha(config, logger).read_detail(several, CODHA + "/v", "projet Versoix")["surface_m2"] is None


def test_codha_outside_geneva_is_left_out(config, logger):
    html = '<div class="container_page"><div class="span-8"><h3>Route des Plaines-du-Loup - Lausanne</h3><p>178 m²</p></div></div>'
    assert codha(config, logger).read_detail(html, CODHA + "/l", "Arcade à louer à Lausanne") is None


def test_codha_reads_past_a_page_of_parkings(config, logger):
    def page(slug, title, category):
        return (f'<div class="item_listing_text"><h3>{title}</h3>{category}'
                f'<a class="btn_barre" href="/fr/a-louer/{slug}">Lire</a></div>')
    pages = {CODHA: page("p1", "Chêne-Bougeries : parking extérieur", "Parking"),
             CODHA + "?page=2": page("onex", "Galeries du Loup à Onex", "Arcades et locaux commerciaux"),
             CODHA + "?page=3": "", CODHA + "/onex": ONEX}
    s = codha(config, logger)
    s.fetch_html = pages.__getitem__
    assert [x["url"] for x in s.scrape()] == [CODHA + "/onex"]


def gtk_item(**kw):
    return {"ref": "GTK-BUR-1207", "category": "location", "status": "nouveau", "region": "Genève",
            "location": "Eaux-Vives, Genève (1207)", "type": {"fr": "Bureau"}, "price": 1621, "pricePeriod": "month",
            "title": {"fr": "Bureau de 53 m² avec cave aux Eaux-Vives, Genève – reprise de bail"}, "surface": 53,
            "chargesIncluded": True, "feeFixed": 2000, "features": {"fr": ["Kitchenette, WC et douche"]}, **kw}


def gtk(config, logger, **kw):
    item = gtk_item(**kw)
    link = f"https://getthekey.ch/annonces/x-{item['ref'].lower()}.html"
    return GetTheKeyScraper({}, config, logger).read_item(item, [link])


def test_getthekey_lease_takeover_is_an_ordinary_rent(config, logger):
    x = gtk(config, logger)
    assert (x["price_chf"], x["surface_m2"], x["district"]) == (1621, 53.0, "Eaux-Vives")
    assert x["url"].endswith("gtk-bur-1207.html") and x["location_hint"] == "Eaux-Vives, 1207 Genève"
    assert not is_takeover(x) and x["possible_changing_room"] and "charges comprises" in x["title"]
    config["criteria"].update(max_rent_chf_month=2501, min_surface_m2=30, allowed_districts=["Eaux-Vives"])
    assert matches_criteria(x, config)


@pytest.mark.parametrize("rent,features", [(1400, []), (None, ["Reprise du fonds de commerce : CHF 50’000.–",
                                                              "Loyer : CHF 1’400.– par mois"])])
def test_getthekey_takeover_price_is_never_the_rent(config, logger, rent, features):
    business = {"ref": "GTK-FDC-1002", "category": "fonds", "price": 50000, "pricePeriod": None, "surface": 55,
                "type": {"fr": "Salon de coiffure"}, "title": {"fr": "Fonds de commerce – Salon de coiffure"},
                "location": "Canton de Genève – zone commerciale", "chargesIncluded": None}
    x = gtk(config, logger, **business, rent=rent, features={"fr": features})
    assert x["price_chf"] == 1400 and is_takeover(x)
    assert "à remettre, reprise 50'000 francs en plus du loyer" in x["title"]
    # Loyer inconnu : il reste vide, le prix de reprise ne le remplace pas.
    assert gtk(config, logger, **business, rent=None, features={"fr": []})["price_chf"] is None


@pytest.mark.parametrize("change", [
    {"published": False}, {"status": "loue"}, {"status": "reserve"}, {"region": "France voisine"},
    {"type": {"fr": "Maison jumelée"}, "title": {"fr": "Maison jumelée avec bureau"}}, {"category": "vente"},
])
def test_getthekey_left_out(config, logger, change):
    assert gtk(config, logger, **change) is None


def test_getthekey_without_public_page_is_left_out(config, logger):
    assert GetTheKeyScraper({}, config, logger).read_item(gtk_item(), ["https://getthekey.ch/annonces/autre.html"]) is None


@pytest.mark.parametrize("text,value", [("2'335.02", 2335), ("CHF 1’621.–", 1621), ("CHF 800.00", 800), ("986.80 Par mois", 987),
                                        ("370.- Par mois", 370), ("Sur demande", None)])
def test_francs(text, value):
    assert _francs(text) == value
