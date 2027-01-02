"""Erreurs de lecture trouvées le 2027-01-02 sur de vraies annonces (textes réels)."""
import pytest
from bs4 import BeautifulSoup

from filters.gym_filter import matches_criteria
from scrapers.base_scraper import BaseScraper
from storage.database import Database
from utils.dedupe import find_duplicates
from utils.nature import is_not_a_room, is_takeover
from utils.parser import (compute_monthly_rent, detect_district, find_districts, find_npa, npa_from_street,
                          parse_price_chf_month, parse_surface_m2)

CRITERIA = {"criteria": {"min_surface_m2": 30, "max_rent_chf_month": 2501, "allowed_districts": [
    "Champel", "Eaux-Vives", "Rive", "Plainpalais", "Jonction", "Carouge", "Acacias", "Cornavin", "Pâquis"]}}


# --- loyer ---

@pytest.mark.parametrize("text,expected", [
    ("1 2 CHF 600.-/an Dépôt Genève, Rue de Carouge 25BIS", 50),        # était 600 par mois
    ("CHF 240.-/an Dépôt Genève, Avenue Giuseppe Motta 18", 20),
    ("Loyer annuel 24'000", 2000),
    ("Loyer 2027 à convenir", None),
    ("CHF 1'500 1205 Genève", 1500),                                     # les deux nombres se collaient
    ("CHF 980 65 m²", 980),
    ("Loyer CHF 450.-/m²/an", None),
    ("CHF 1'426.-/mois (+226.- charges)", 1426),
])
def test_rent_unit_and_neighbour_numbers(text, expected):
    assert compute_monthly_rent(text) == expected


def test_address_is_never_glued_to_a_rent():
    assert parse_price_chf_month("Loyer sur demande Arcade 1201 Genève 217 m2") is None


@pytest.mark.parametrize("text,expected", [
    ("Prix sur demande CHF 1'485 m² / an Bureau à louer 1201 Genève", None),   # était 1485 m²
    ("Surface à louer 1205 Genève", None),
    ("Surface industrielle d'environ 1'029m2", 1029),
    ("Espace spacieux de 64m2", 64),
])
def test_surface_is_not_a_price_or_a_postcode(text, expected):
    assert parse_surface_m2(text) == expected


def test_surface_written_m_in_the_address(config, logger):
    make = BaseScraper({"start_urls": []}, config, logger).make_listing
    assert make(url="https://x.ch/geneve-paquis-deux-arcades-commerciales-renovees-217-m-ppe-1628911",
                text_blob="Loyer sur demande Arcade 1201 Genève")["surface_m2"] == 217
    assert make(url="https://x.ch/rare-surface-atelier-1-000-m-centre-geneve-1595857", text_blob="x")["surface_m2"] is None
    assert make(url="https://x.ch/arcade-brute-6480m2-1330565", text_blob="x")["surface_m2"] is None  # 64,80 m²


# --- quartier ---

@pytest.mark.parametrize("text,expected", [
    ("Arcade · 77 m² · 1205 Genève · GENÈVE PROCHE CAROUGE : ARCADE À REMETTRE", "Plainpalais"),
    ("GRANGE Carouge 36 m² Espace de stockage Avenue de Champel 8C, 1206 Genève", "Champel"),
    ("Local proche de Carouge, 1212 Grand-Lancy", None),
    ("Quartier de la Jonction, 1205 Genève", "Jonction"),
    ("Arcade Les Acacias, Route des Acacias 10", "Acacias"),
    ("CHF 1250 charges comprises, Dépôt aux Pâquis", "Pâquis"),           # 1250 n'est pas un code postal
])
def test_postcode_settles_the_district(text, expected):
    assert detect_district(text) == expected


@pytest.mark.parametrize("text,npa", [
    ("Dépôt Genève, Rue Hugo-de-Senger 10 113 m 2", "1205"),
    ("Arcade Genève, 86, rue du Rhône 345 m 2", "1204"),
    ("Dépôt Genève, Rue de Lyon 109 83 m 2", "1203"),
    ("Dépôt Genève, Rue de Lausanne 69", "1202"),
    ("Industrie Genève, La Voie-Creuse 14 1000 m 2", "1202"),
    ("Commerce Genève, av. d'Aïre 93", "1203"),
    ("Arcade Genève, Rue de Lausanne 32 m 2", None),                      # 32 m², et la rue en traverse deux
    ("Lancy, Genève, Rue de Lausanne 69", None),
    ("Rue de Lyon 109, Lausanne", None),
])
def test_street_gives_the_postcode(text, npa):
    assert npa_from_street(text) == npa


def test_filter_uses_the_postcode():
    good = {"text_blob": "CHF 951.-/mois Dépôt Genève, Rue Hugo-de-Senger 10", "price_chf": 951, "surface_m2": 113}
    assert matches_criteria(good, CRITERIA)                                # écarté à tort avant
    assert not matches_criteria({"text_blob": "Arcade proche de Carouge, 1212 Grand-Lancy"}, CRITERIA)
    assert find_districts("Rue de la Servette 34, 1202 Genève") == ["Servette"]


# --- nature ---

@pytest.mark.parametrize("title,url", [
    ("Local commercial · 1204 Genève · SUISSE ROMANDE : SITE INTERNET VENTE SCOOTERS, VELOS ELECTRIQUES A VENDRE", ""),
    ("Local commercial · 1204 Genève · VALAIS : ENTREPRISE DE LOISIRS DE MONTAGNE.", ""),
    ("Local commercial · 1207 Genève · ACTEUR ÉTABLI DU SABLAGE ET DE LA RÉNOVATION DURABLE EN VALAIS", ""),
    ("Local commercial · 1204 Genève · A reprendre : Entreprise active dans la logistique industrielle", ""),
    ("Loyer sur demande Commerce 1204 Genève", "https://x.ch/suisse-marque-e-commerce-bebe-allaitement-vendre-1486767"),
    ("Loyer sur demande Commerce 1227 Carouge GE", "https://x.ch/geneve-marque-costumes-mesure-100-ligne-reprendre-1612614"),
    ("Loyer sur demande Industrie 1201 Genève", "https://x.ch/surfaces-commerciales-artisanales-louer-suisse-romande-1510765"),
    ("Bureau · 50 m² · Place de la Fusterie 12, 1204 Geneva · Bureau privé pour 1 à Signature Rhone", ""),
    ("CHF 300.-/mois Garage Genève, Route de Florissant 70", ""),
    ("CHF 900.-/mois (+73.- charges) Commerce", "https://x.ch/enseigne-lumineuse-toiture-1539428"),
    ("Parking intérieur voiture · Rue de Malatrex 14, 1201 Genève", ""),
    ("2 postes de travail à louer", ""),
])
def test_nothing_to_rent_for_a_gym(title, url):
    assert is_not_a_room({"title": title, "text_blob": title, "url": url})


@pytest.mark.parametrize("title,url", [
    ("Un écrin de 345 m² sur 3 niveaux pour une enseigne d’exception", "https://x.ch/ecrin-pour-une-enseigne-dexception-9097"),
    ("Arcade commerciale à remettre · Rue du Mont-Blanc 14, 1201 Genève", ""),
    ("GENÈVE : STUDIO DE COACHING SPORTIF À REPRENDRE", ""),
    ("Local commercial · 120 m² · 1204 Genève · GRAND GENEVE : GARAGE SPÉCIALISÉ À REMETTRE", ""),
    ("VIEILLE-VILLE - Bureaux Plug & Play d'environ 50 m²", ""),
])
def test_real_premises_are_kept(title, url):
    assert not is_not_a_room({"title": title, "text_blob": title, "url": url})


def test_takeover_read_in_the_address():
    text = "CHF 339.-/m 2 /an CHF 1'300.-/mois Arcade 1205 Genève"
    assert is_takeover({"text_blob": text, "url": "https://x.ch/fr/louer/geneve-tabac-kiosque-remettre-1530089"})
    assert not is_takeover({"text_blob": text, "url": "https://x.ch/fr/louer/arcade-louer-ou-vendre-1530089"})


def test_rent_too_low_for_the_minimum_surface():
    assert not matches_criteria({"text_blob": "Dépôt 1202 Genève", "price_chf": 50}, CRITERIA)   # 2 m² dans la fiche
    assert matches_criteria({"text_blob": "Dépôt 1202 Genève", "price_chf": 275, "surface_m2": 33}, CRITERIA)


# --- sources ---

def flatfox(config, logger, **item):
    from scrapers.flatfox import FlatfoxScraper
    base = {"pk": 1, "object_type": "OFFICE", "public_address": "Rue Jean-Petitot 2, 1204 Genève"}
    return FlatfoxScraper({}, config, logger)._to_listing({**base, **item})


def test_flatfox_surface_only_in_the_title(config, logger):
    x = flatfox(config, logger, price_display=596, price_unit="yearlym2",
                description_title="198 m2 - Surfaces de haut standing au cœur du quartier des banques")
    assert (x["price_chf"], x["surface_m2"]) == (9834, 198)               # « prix inconnu » avant


def test_flatfox_surface_only_in_the_description(config, logger):
    item = dict(price_display=758, price_unit="monthly", description_title="Dépôt - Carouge")
    assert flatfox(config, logger, **item, description="Dépôt de 106 m2 environ au 5ème étage")["surface_m2"] == 106
    assert flatfox(config, logger, **item, description="De 50 m2 à 300 m2")["surface_m2"] is None


def test_flatfox_rent_without_charges(config, logger):
    x = flatfox(config, logger, price_display=1426, rent_net=1200, rent_charges=226, rent_gross=1426,
                price_unit="monthly", surface_usable=75)
    assert x["price_chf"] == 1200 and "CHF 1200.-/mois (+226.- charges)" in x["text_blob"]


CARD_IMMOBILIER = """<div class="filter-item"><a href="/fr/louer/bureau-commerce-industrie/geneve/geneve/pilet-renaud-locations-443/jolie-arcade-situee-1635153">
<div class="filter-carousel"><img alt="{alt}"><ul class="slick-dots"><li>1</li><li>2</li><li>3</li></ul></div>
<div class="filter-item-content"><strong class="title">CHF 101.-/m<sup>2</sup>/an</strong><span>CHF 951.-/mois</span>
<p class="object-type">Dépôt</p><p>Genève, Rue Hugo-de-Senger 10</p></div>
<div class="filter-item-characteristic"><ul class="characteristic-list"><li>113 m<sup>2</sup></li><li>1</li></ul></div></a></div>"""


@pytest.mark.parametrize("alt,title", [
    ("Dépôt - image - 1", "Jolie arcade situee · Genève, Rue Hugo-de-Senger 10"),
    ("Dépôt de 113 m² à Plainpalais", "Dépôt de 113 m² à Plainpalais · Genève, Rue Hugo-de-Senger 10"),
])
def test_immobilier_ch_card(config, logger, alt, title):
    from scrapers.immobilier_ch import ImmobilierChScraper
    soup = BeautifulSoup(CARD_IMMOBILIER.format(alt=alt), "html.parser")
    x, = ImmobilierChScraper({}, config, logger).parse_list_page(soup, "https://www.immobilier.ch/fr/")
    assert x["title"] == title
    assert (x["price_chf"], x["surface_m2"], x["district"], x["city_only"]) == (951, 113, "Plainpalais", False)
    assert not x["text_blob"].startswith("1 2 3")


CARD_REALADVISOR = """<div><a href="/fr/louer/commercial/8c-avenue-de-champel-1206-geneve-QPQM-ADGM"><span>Aucune photo</span>
<time>il y a 23 jours</time><p>GRANGE Carouge</p><p>{size}</p><p>Avenue de Champel 8C, 1206 Genève</p>
<li>Accessible en véhicule</li><li>Terrasse de 40 m²</li><div>{rent}</div><div>{per}</div><div>immobilier.ch</div><div>GRANGE Carouge</div>
<div>Espace de stockage à louer</div><p>Avenue de Champel 8C, 1206 Genève</p><p>immobilier.ch</p><p>Local d'archivage</p>
<p>{size}</p></a></div>"""


@pytest.mark.parametrize("size,rent,per,expected", [
    ("36 m² • Espace de stockage", "CHF 500", "CHF 167 m² / an", (500, 36)),
    ("Espace de stockage", "CHF 91", "-", (91, None)),                    # loyer sous 300 CHF perdu avant
    ("Espace de stockage", "Prix sur demande", "CHF 1'485 m² / an", (None, None)),
])
def test_realadvisor_card(config, logger, size, rent, per, expected):
    from scrapers.realadvisor import RealAdvisorScraper
    soup = BeautifulSoup(CARD_REALADVISOR.format(size=size, rent=rent, per=per), "html.parser")
    x, = RealAdvisorScraper({}, config, logger).parse_list_page(soup, "https://realadvisor.ch/")
    assert x["title"] == "Local d'archivage · Avenue de Champel 8C, 1206 Genève"
    assert (x["price_chf"], x["surface_m2"], x["district"]) == (*expected, "Champel")


def test_moservernet_skips_what_is_already_let(config, logger):
    from scrapers.moservernet import MoserVernetScraper
    card = '<div data-id="1"><span>{}</span><a class="property-card__title" href="/a">Bureaux 540 m2</a> Carouge</div>'
    read = lambda label: MoserVernetScraper({}, config, logger).parse_list_page(
        BeautifulSoup(card.format(label), "html.parser"), "https://www.moservernet.ch/")
    assert read("Loué 13") == [] and len(read("13")) == 1


def regie(name, config, logger, html):
    import scrapers.regies as regies
    scraper = getattr(regies, name)({"start_urls": []}, {**config, **CRITERIA}, logger)
    scraper.fetch_html = lambda url: html
    return scraper


def test_comptoir_surface_rent_and_address_from_the_page(config, logger):
    scraper = regie("ComptoirScraper", config, logger, "<main>CHF 170.- / m² / an charges comprises Adresse Rue du Mont-Blanc 16, "
                    "Genève Loyer CHF 129.- / m² / an Charges CHF 41.- Etage -1 Surface utile 64 m² Ascenseur Oui</main>")
    x = scraper.make_listing(url="u", title="t", text_blob="depot CHF 170.- / m² / an dépôt à louer", location_hint="Genève")
    scraper._locate([x])
    assert (x["price_chf"], x["surface_m2"], x["district"], x["city_only"]) == (688, 64, "Cornavin", False)


def test_comptoir_total_surface_replaces_the_one_in_the_title(config, logger):
    scraper = regie("ComptoirScraper", config, logger, "<main>Adresse Rue Pierre-Fatio 15, Genève Loyer CHF 104.- / m² / an "
                    "Etage -1 Surface utile 138 m²</main>")
    x = scraper.make_listing(url="u", title="t", location_hint="Genève",
                             text_blob="depot CHF 104.- / m² / an Dépôt de 96,5m2 et 41,5m2.")
    scraper._locate([x])
    assert (x["price_chf"], x["surface_m2"]) == (1196, 138)


def test_only_surface_of_the_page_without_the_other_ads(config, logger):
    scraper = regie("GerofinanceScraper", config, logger, "<main>Ce bureau lumineux de 14 m² offre un cadre de travail moderne. "
                    "AUTRES BIENS AUX ALENTOURS Bureau 26 m² Bureau 367 m²</main>")
    x = scraper.make_listing(url="u", title="Bureau privatif aux Acacias", text_blob="Bureau privatif aux Acacias CHF 1'600.-",
                             location_hint="Genève")
    scraper._locate([x])
    assert (x["price_chf"], x["surface_m2"]) == (1600, 14)


def test_pilet_renaud_thousands(config, logger):
    from scrapers.pilet_renaud import PiletRenaudScraper
    read = PiletRenaudScraper({}, config, logger)._parse_surface
    assert read("CHF 230.-/m2/an - Surface industrielle d'environ 1'029m2") == 1029        # était 29
    assert read("CHF 384.-/m2/an - Bureaux d'environ 50 m²") == 50


def test_remicom_rent_only_in_the_page(config, logger):
    from scrapers.regies2 import RemicomScraper
    scraper = RemicomScraper({"start_urls": []}, config, logger)
    scraper.fetch_html = lambda url: "<main>Loyer des surfaces : CHF 553.-/m2/an. + Charges.</main>"
    x = scraper.make_listing(url="u", title="Genève proche gare", text_blob="bureau · 380 m²", surface_m2=380.0)
    x["city_only"] = True
    scraper._read_rents([x])
    assert x["price_chf"] == 17512 and x["city_only"]


# --- doublons, historique ---

def test_same_room_with_and_without_charges():
    a = {"id": "a", "site": "barnes", "price_chf": 1728, "surface_m2": 32, "location_hint": "Rue des Voisins 2, 1205 Genève",
         "property_type": "Arcade"}
    assert find_duplicates([a, {**a, "id": "b", "site": "realadvisor", "price_chf": 1838}]) == {"b": "a"}
    assert find_duplicates([a, {**a, "id": "b", "site": "realadvisor", "price_chf": 2900}]) == {}


def test_takeover_published_twice_on_one_site():
    a = {"id": "a", "site": "flatfox", "title": "VIEUX CAROUGE : BELLE ARCADE PROCHE TRAM À REPRENDRE", "price_chf": 1750,
         "surface_m2": 59.0, "location_hint": "1227 Carouge GE"}
    assert find_duplicates([a, {**a, "id": "b"}]) == {"b": "a"}
    assert find_duplicates([{**a, "title": "Dépôt"}, {**a, "id": "b", "title": "Dépôt"}]) == {}


def test_a_corrected_reading_is_not_a_price_drop(tmp_path):
    def scan(price):
        db = Database(str(tmp_path / "x.db")); db.init_db()
        db.upsert_listing({"id": "a", "site": "flatfox", "url": "u", "price_chf": price})
        if db._correcting and price == 1426:
            return db                                                       # base d'avant la correction
        db.mark_missing_as_removed({"a"})
        return db
    scan(1426)
    assert not scan(1200).price_history_summary()["a"]["price_dropped"]
    assert scan(1100).price_history_summary()["a"]["price_dropped"]         # une vraie baisse, ensuite


def test_same_ad_title_on_two_sites_is_one_place():
    """Praille 26 (31 m²) : 470 net chez Flatfox, 564 charges comprises et sans type chez RealAdvisor."""
    from utils.dedupe import find_duplicates
    flat = {"id": "a", "site": "flatfox", "url": "https://flatfox.ch/86531102/", "price_chf": 470, "surface_m2": 31.0,
            "property_type": "Dépôt", "location_hint": "Avenue de la Praille 26, 1227 Carouge GE", "text_blob": "",
            "title": "Dépôt · 31 m² · Avenue de la Praille 26, 1227 Carouge GE · Surface de stockage archives - secteur la Praille"}
    real = {**flat, "id": "b", "site": "realadvisor", "url": "https://realadvisor.ch/x", "price_chf": 564, "property_type": None,
            "title": "Surface de stockage archives - secteur la Praille · Avenue de la Praille 26, 1227 Carouge GE"}
    assert find_duplicates([flat, real]) == {"b": "a"}
    assert find_duplicates([flat, {**real, "surface_m2": 75.0}]) == {}


def test_same_figures_in_two_districts_are_two_places():
    """Régie Brun (Pâquis) était cachée derrière une arcade de Carouge : 2'200 CHF et 65 m² toutes les deux."""
    from utils.dedupe import find_duplicates
    brun = {"id": "a", "site": "regiebrun", "url": "https://regiebrun.ch/arcade", "price_chf": 2200, "surface_m2": 65.0,
            "property_type": "Arcade", "district": "Pâquis", "title": "Arcade brute de 64 80m2 · Genève Pâquis", "text_blob": ""}
    carouge = {**brun, "id": "b", "site": "immobilier_ch", "url": "https://www.immobilier.ch/x", "district": "Carouge",
               "title": "Jolie arcade situee rue commerante vieux carouge · Carouge GE, Rue Ancienne"}
    assert find_duplicates([brun, carouge]) == {}
    assert find_duplicates([brun, {**carouge, "district": None}]) != {}


@pytest.mark.parametrize("text", [
    "Bureau CHF 24'000.-/an", "CHF 24'000.- par an", "CHF 24'000.-/année", "CHF 24’000.00 par année",
    "CHF 24'000.- p.a.", "CHF 24'000 p. a.", "CHF 24'000 annuel", "24'000 CHF/an", "24'000.- CHF par an",
    "Loyer annuel : CHF 24'000.-", "Loyer annuel CHF 24'000.-", "CHF 24'000.-/an (CHF 2'000.-/mois)",
])
def test_yearly_rent_is_divided_by_twelve(text):
    from utils.parser import compute_monthly_rent
    assert compute_monthly_rent(text, 50) == 2000


@pytest.mark.parametrize("text, rent", [
    ("CHF 2'000.- par mois", 2000), ("CHF 480.-/m2/an", 2000), ("CHF 2'000.- Paquis", 2000),
    ("Loyer annuel CHF 480.-/m²", None),
])
def test_yearly_reading_leaves_other_units_alone(text, rent):
    from utils.parser import compute_monthly_rent
    assert compute_monthly_rent(text, 50) == rent


def test_spg_address_in_lower_case():
    """« Beaux bureaux » et « Grand arcade » (SPG) restaient « Genève, quartier inconnu »."""
    from scrapers.regies import RegieScraper
    page = "<main>Prix sur demande Adresse {} Surface utile 147 m² Agence</main>"
    assert RegieScraper.find_address(page.format("rue de Moillebeau 58, Genève, 1209")) == "rue de Moillebeau 58, 1209 Genève"
    assert RegieScraper.find_address(page.format("rue de lyon 55 bis, Genève, 1203")) == "rue de lyon 55 bis, 1203 Genève"


def test_same_ad_with_accents_and_small_words_lost():
    from utils.dedupe import find_duplicates
    def ad(id_, site, title, surface=250.0, price=None, npa="1202"):
        return {"id": id_, "site": site, "title": title, "url": f"https://{site}.ch/{id_}", "surface_m2": surface,
                "price_chf": price, "location_hint": f"{npa} Genève", "property_type": "arcade", "matches": True}
    sport = ad("a", "immobilier_ch", "Geneve surface salle sport louer · 1202 Genève")
    same = ad("b", "flatfox", "Arcade · 250 m² · 1202 Genève · GENÈVE : SURFACE POUR SALLE DE SPORT À LOUER")
    assert len(find_duplicates([sport, same])) == 1
    assert not find_duplicates([sport, ad("c", "flatfox", "Salle de sport à louer", surface=180.0)])
    assert not find_duplicates([sport, ad("d", "flatfox", "Salle de sport à louer", npa="1205")])
    assert not find_duplicates([sport, ad("e", "flatfox", "Grande arcade avec vitrine")])
