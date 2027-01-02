"""HTML court tiré des vraies pages le 2027-01-02, sans nom ni téléphone."""
import json

import pytest
from bs4 import BeautifulSoup

from scrapers.regies3 import ImmomigScraper, MaisonWorkScraper, RealforceScraper, RegimoScraper, ZimmermannScraper


def parse(cls, html, config, logger, url="https://regie.test/louer"):
    scraper = cls({"start_urls": [url]}, config, logger)
    return scraper, scraper.parse_list_page(BeautifulSoup(html, "html.parser"), url)


def work_item(**kw):
    return {"id": 1, "addressOffice": "Rue Ancienne 23, 1227 Carouge", "priceInput": 2000, "priceFor": "MONTHLY",
            "totalArea": None, "officeType": "Storage room", "metaTitle": "Local-atelier d'environ 122.5 m2",
            "overview": "", "placeName": "Carouge", "postalCode": "1227", **kw}


def maison(config, logger, **kw):
    return MaisonWorkScraper({}, config, logger)._to_listing(work_item(**kw), "https://www.maison.work/fr/ch/louer/depot/x/1")


def test_maison_work_page_links_to_the_listing(config, logger):
    data = {"props": {"pageProps": {"dehydratedState": {"queries": [
        {"queryKey": ["interlinking", 1], "state": {"data": None}},
        {"queryKey": ["listings", {}], "state": {"data": {"data": [work_item(id=27935)]}}}]}}}}
    html = ('<a href="/fr/ch/louer/depot/carouge/27935">x</a>'
            f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script>')
    _, [x] = parse(MaisonWorkScraper, html, config, logger, "https://www.maison.work/fr/ch/louer/carouge")
    assert x["url"] == "https://www.maison.work/fr/ch/louer/depot/carouge/27935"
    assert (x["price_chf"], x["surface_m2"], x["district"], x["property_type"]) == (2000, 122.5, "Carouge", "Dépôt")
    assert x["location_hint"] == "Rue Ancienne 23, 1227 Carouge" and not x["skip"]


@pytest.mark.parametrize("fields,expected", [
    ({"priceInput": 284, "priceFor": "M2_YEARLY", "metaTitle": "Dépôt d'env. 45m2"}, 1065),
    ({"priceInput": 24000, "priceFor": "YEARLY", "totalArea": 50}, 2000),
    ({"priceInput": 980, "metaTitle": "Dépôt", "overview": "Chauffé, 64m2 - 980.-"}, 980),
    ({"priceInput": 280, "totalArea": 83}, None),                          # unité mal saisie
    ({"priceInput": 396, "totalArea": 303}, 9999),                         # prix au m² saisi comme loyer
    ({"priceInput": None, "priceFor": "BY_REQUEST"}, None),                # 1227 n'est pas un loyer
    ({"priceInput": None, "priceFor": "BY_REQUEST", "totalArea": 67,
      "overview": "Loyer net : CHF. 3'200.-, soit CHF 575.-/m2/an"}, 3200),
    ({"priceInput": None, "priceFor": "BY_REQUEST", "totalArea": 67, "overview": "Loyer : CHF 575.-/m2/an"}, None),
])
def test_maison_work_rent_is_monthly(config, logger, fields, expected):
    assert maison(config, logger, **fields)["price_chf"] == expected


def test_maison_work_place_and_nature(config, logger):
    x = maison(config, logger, postalCode="1205", placeName="Genève", addressOffice="Rue de Carouge 57")
    assert x["district"] == "Plainpalais" and x["city_only"] is False
    assert maison(config, logger, postalCode="1200", placeName="Genève", addressOffice=None)["city_only"] is True
    assert maison(config, logger, metaTitle="Bar café aux Eaux-Vives")["skip"]
    assert maison(config, logger, metaTitle="Emplacement publicitaire pour une enseigne")["skip"]
    assert "À remettre" in maison(config, logger, overview="Arcade à remettre, fonds de commerce")["text_blob"]
    assert "remettre" not in maison(config, logger, overview="PAS DE REPRISE DE BAIL")["text_blob"]


def realforce(name, price, place, slug, area="", ribbon=""):
    ribbon = f'<div class="realforce_property_ribbon">{ribbon}</div>' if ribbon else ""
    return (f'<div class="realforce_catalog-list__item" data-object-area="{area}" data-object-name="{name}" '
            f'data-object-price="{price}"><a class="realforce_object__img-link" href="https://regie.test/rental-listings/{slug}/">'
            f'{ribbon}</a><div class="realforce_object__location">{place}</div></div>')


def test_realforce(config, logger):
    depot = realforce("Dépôt d'env. 34.30m2 au 1er s/sol", "CHF 400.-", "Genève | Genève", "depot")
    html = depot + depot + "".join([
        realforce("Arcade de 200m2", "CHF 12'000.-", "Genève | Vieille ville", "arcade", "200", "LOUÉ"),
        realforce("Bureaux au PAV", "Prix sur demande", "Carouge", "bureau"),
        realforce("Appartement de 4 pièces avec dépôt", "CHF 3'000.-", "Genève", "appartement", "90"),
    ]) + '<a href="https://regie.test/louer/page/2/">2</a>'
    scraper, found = parse(RealforceScraper, html, config, logger)
    assert [x["url"].split("/")[-2] for x in found] == ["depot", "bureau", "appartement"]
    assert [scraper.is_commercial(x) for x in found] == [True, True, False]
    assert (found[0]["price_chf"], found[0]["surface_m2"]) == (400, 34.3)
    assert found[1]["price_chf"] is None and found[1]["district"] == "Carouge"
    assert scraper.build_page_url("https://regie.test/louer", 2) == "https://regie.test/louer/page/2/"
    parse_last = BeautifulSoup(depot + '<a href="https://regie.test/louer/">1</a>', "html.parser")
    scraper.parse_list_page(parse_last, "https://regie.test/louer/page/2/")
    assert scraper.build_page_url("https://regie.test/louer", 3) is None


def test_realforce_detail_address():
    page = "<p>Référence: D-1 Loyer mensuel : CHF 450.00 Adresse 1206 Genève Sur la carte CHF 450.-</p>"
    assert RealforceScraper.find_address(page) == "1206 Genève"
    assert RealforceScraper.find_address("<p>Adresse Rue X, 1211 Genève 1</p>") is None


def immomig(slug, title, place, price, surface="", slogan=""):
    return (f'<article class="box_object_item">{slogan}<a class="object_title_link" href="/fr/o/{slug}?of=list&s=1">{title}</a>'
            f'<div class="caract_location"><div class="value">{place}</div></div><div class="caract_price">{price}</div>'
            f'<div class="value_wrapper">{surface}</div><div class="description">Proche de Rive, 30 m²</div></article>')


def test_immomig(config, logger):
    html = "".join([
        immomig("a-louer-local-commercial-rue-ancienne-6395701", "Jolie arcade", "Carouge GE", "CHF 2'325.-/mois", "~ 65 m²"),
        immomig("a-louer-atelier-vernier-6264075", "Atelier", "Vernier", "CHF 250.-/m²/an + ch. CHF 25.-/an", "~ 255 m²"),
        immomig("a-louer-depot-avenue-x-6190569", "Dépôts souterrains", "Genève", "CHF 100.-/m²/an"),
        immomig("a-louer-bureau-mie-6150711", "Bureau", "Genève", "CHF 6'844.-/an", "20.6 m²"),
        immomig("a-louer-place-pour-moto-interieure-bernex-4859713", "Place", "Bernex", "CHF 70.-/mois"),
        immomig("a-louer-bureau-x-361", "Bureau", "Genève", "CHF 900.-/mois", slogan="<div>Réservé</div>"),
    ])
    scraper, found = parse(ImmomigScraper, html, config, logger)
    assert found[0]["url"] == "https://regie.test/fr/o/a-louer-local-commercial-rue-ancienne-6395701"
    assert [x["price_chf"] for x in found] == [2325, 5312, None, 570, 70]
    assert [x["surface_m2"] for x in found[:4]] == [65, 255, None, 20.6]
    assert found[0]["district"] == "Carouge" and found[2]["district"] is None  # « Rive » n'est que dans le texte
    assert [scraper.is_commercial(x) for x in found] == [True, True, True, True, False]


def test_immomig_address_is_not_the_agency():
    page = "<p>Local ch- 1206 Genève Rue Monnier 9 CHF 1'300.-/mois Descriptif Calme. Agence, 1227 Carouge</p>"
    assert ImmomigScraper.find_address(page) == "1206 Genève"
    assert ImmomigScraper.find_address("<p>Rue Ancienne Descriptif Agence, 1227 Carouge</p>") is None


def zimmermann(ref, place, label, details):
    link = f'<a class="title" href="fiche-location.html?ref={ref}"><p>{place}</p><p><b>{label}</b></p></a>'
    return f'<div class="block">{link}<div>{details}</div></div><div class="divBlockTitleObjectDetail">{link}</div>'


def test_zimmermann(config, logger):
    html = (zimmermann("3042-824", "Genève - Champel", "Dépôt Rue Michel-Servet - 1206 Genève", "CHF 775.-/mois 62 m²")
            + zimmermann("3d4a", "Meyrin", "Fabrique Rue des Ateliers - 1217 Meyrin", "CHF 225.-/mois 180 m²")
            + zimmermann("46", "Genève", "Arcade Rue X - 1201 Genève", "CHF 2 200.-/mois 32 m²")
            + zimmermann("7676", "Genève", "Enseigne Place X - 1201 Genève", "CHF 3 000.-/mois 10 m²"))
    _, found = parse(ZimmermannScraper, html, config, logger, "https://zimmo.ch/rent.html?search-state-ge=on")
    rents = {x["url"].split("=")[-1]: (x["price_chf"], x["surface_m2"], x["district"]) for x in found}
    # 225 CHF pour 180 m² est un prix au m² par an.
    assert rents == {"3042-824": (775, 62, "Champel"), "3d4a": (3375, 180, None), "46": (2200, 32, "Cornavin")}
    assert found[0]["url"].startswith("https://zimmo.ch/fiche-location.html?ref=")


def test_regimo(config, logger):
    def card(name, *details):
        inner = "".join(f'<div class="card-text-inner">{x}</div>' for x in details)
        return f'<a href="/mietinteressenten/mietinteressentendetail/{name}-1"><h5>{name}</h5>{inner}</a>'

    html = (card("bureaux", "Rue du Cendrier 12/14, 1201 Genève", "Bureau", "55 m²", "<b>CHF/mois <b>2'520 .–</b></b>")
            + card("sans-caution", "Bd X 24, 1205 Genève", "Dernier étage", "88 m²", "4.0", "CHF/mois 3'500 .–"))
    _, [x] = parse(RegimoScraper, html, config, logger)
    assert (x["price_chf"], x["surface_m2"], x["district"]) == (2520, 55, "Cornavin")
    assert x["url"] == "https://regie.test/mietinteressenten/mietinteressentendetail/bureaux-1"
