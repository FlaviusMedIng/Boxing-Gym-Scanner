"""Sites ajoutés le 2027-01-02 (3e vague) : maison.work et petites régies.

Mêmes règles que scrapers/regies.py : lecture simple, robots.txt vérifié (aucun
ne vise nos robots ni les pages lues), Crawl-delay de 10 s repris dans la config.

Deux logiciels équipent beaucoup de régies genevoises (Realforce et Immomig) :
une seule classe chacun, une adresse par régie dans config.yaml. Une régie de
plus = une ligne de config, pas de code.
"""
from __future__ import annotations

import json
import re
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from scrapers.base_scraper import BaseScraper
from scrapers.regies import RegieScraper
from scrapers.regies2 import _amount
from utils.parser import NPA_TO_DISTRICT, clean_text
from utils.pricing import TO_CHECK

COMMERCIAL = re.compile(
    r"d[ée]p[ôo]t|entrep[ôo]t|bureau|arcade|local\b|locaux|atelier|commerc|magasin|boutique|surface|industri"
    r"|artisan|fabrique|laboratoire|salle\b|stockage|showroom", re.I)
HOUSING = re.compile(
    r"appartement|studio|villa\b|maison|duplex|attique|chambre|parking|\bbox\b|garage|places? (de|pour) |\bmoto", re.I)
# Commerces liés à un métier, et ce qui n'est pas une pièce.
OTHER_TRADE = re.compile(
    r"restaurant|restauration|\bcaf[ée]|\bbar\b|boulangerie|h[oô]tel|pizz|tea[- ]room|coiff|institut|cabinet"
    r"|enseigne|publicitaire|parking|\bbox\b|garage", re.I)
TAKEOVER = re.compile(
    r"fonds de commerce|(?<!\w)[àa] (?:remettre|reprendre|c[ée]der)\b|(?<!sans )(?<!pas de )pas[- ]de[- ]porte"
    r"|(?<!sans )(?<!pas de )reprise (?:du|de) (?:bail|commerce|fonds)|chiffre d['’]affaire", re.I)


def _surface(text: str | None) -> float | None:
    m = re.search(r"(\d[\d'’]*(?:[.,]\d+)?)\s*m\s?[²2](?!\s*/)", text or "")
    return float(re.sub(r"['’]", "", m.group(1)).replace(",", ".")) if m else None


class MaisonWorkScraper(RegieScraper):
    """Portail suisse des surfaces commerciales. Les annonces sont en JSON dans la page."""

    name = "maison_work"
    max_pages = 25
    KINDS = {"Office": "Bureau", "Retail Space": "Arcade", "Storage room": "Dépôt", "Industry": "Industriel",
             "Commercial Space": "Local commercial", "Hobby room": "Local", "Workshop": "Atelier",
             "Hospitality": "Local commercial"}

    def build_page_url(self, start_url, page_num):
        return f"{start_url}?page={page_num}"

    def scrape(self):
        # Filtre après la pagination : une page de cafés seulement l'arrêterait.
        listings = BaseScraper.scrape(self)
        return [x for x in listings if not x.pop("skip")]

    def parse_list_page(self, soup, base_url):
        data = json.loads(soup.select_one("script#__NEXT_DATA__").string)
        queries = data["props"]["pageProps"]["dehydratedState"]["queries"]
        items = next(q["state"]["data"]["data"] for q in queries if q["queryKey"][0] == "listings")
        links = {}
        for a in soup.select("a[href*='/louer/']"):
            m = re.search(r"/(\d+)$", a["href"])
            if m:
                links[int(m.group(1))] = self.absolutize(base_url, a["href"])
        return [self._to_listing(x, links[x["id"]]) for x in items if x["id"] in links]

    def _to_listing(self, item: dict, url: str) -> dict:
        name = clean_text(item.get("metaTitle"))
        kind = self.KINDS.get(item.get("officeType"), "Local")
        if "dépôt" in name.lower():
            kind = "Dépôt"
        npa, town = item.get("postalCode") or "", item.get("placeName") or ""
        street = re.sub(r",?\s*12\d\d\b.*$", "", clean_text(item.get("addressOffice")))
        address = ", ".join(x for x in (street, f"{npa} {town}".strip()) if x)
        # La description n'est jamais stockée (noms, téléphones), seulement ses chiffres.
        details = clean_text(BeautifulSoup(item.get("overview") or "", "html.parser").get_text(" "))
        surface = item.get("totalArea") or _surface(name) or _surface(details)
        unit, amount = item.get("priceFor"), item.get("priceInput")
        price, price_text = None, "Prix sur demande"
        if unit == "M2_YEARLY" and amount:
            price_text = f"CHF {round(amount)}.-/m²/an"  # le loyer se calcule avec la surface
        elif unit in ("MONTHLY", "YEARLY") and amount:
            price = round(amount if unit == "MONTHLY" else amount / 12)
            price_text = f"CHF {price}.-/mois"
            # « 280 CHF/mois » pour 83 m² de bureaux : impossible à Genève, unité
            # mal saisie. Sous 2 CHF/m²/mois, utils/pricing.py sait corriger.
            if surface and surface >= 30 and 2 <= price / surface < 70 / 12:
                price, price_text = None, TO_CHECK
        elif unit == "BY_REQUEST":
            m = re.search(r"\bloyer[^\d]{0,25}CHF\.?\s*([\d'’]{3,7})(?!\d)(?![^a-z]{0,8}(?:m\s?[²2]|par m))", details, re.I)
            if m and _amount(m.group(1)) >= 300:
                price = _amount(m.group(1))
                price_text = f"CHF {price}.-/mois"
        text = f"{kind} · {name} · {price_text} · {address}"
        if TAKEOVER.search(f"{name} {details}"):
            text += " · À remettre"
        listing = self.make_listing(
            url=url, title=f"{name or kind} · {address}"[:150], text_blob=text, site=self.name,
            location_hint=address, price_chf=price, surface_m2=float(surface) if surface else None,
        )
        # Code postal d'abord ; 1200 n'existe pas : adresse cachée par l'annonceur.
        listing["district"] = NPA_TO_DISTRICT.get(npa, listing["district"])
        listing["city_only"] = npa in ("", "1200") and not listing["district"]
        listing["skip"] = bool(unit == "BY_DESK" or item.get("officeType") == "Coworking" or OTHER_TRADE.search(name))
        return listing


class SharedSoftwareScraper(RegieScraper):
    """Plusieurs régies, même logiciel : une adresse par régie dans la config."""

    def scrape(self):
        listings = [x for x in BaseScraper.scrape(self) if self.is_commercial(x)]
        self._locate(listings)
        return listings

    def is_commercial(self, listing: dict) -> bool:
        raise NotImplementedError

    def parse_list_page(self, soup, base_url):
        # Le silence d'une seule régie ne déclenche pas l'alerte « source muette ».
        if base_url in self.urls and not soup.select(self.card_selector):
            self.logger.warning("[%s] aucune annonce lisible sur %s", self.name, base_url)
        return super().parse_list_page(soup, base_url)


class RealforceScraper(SharedSoftwareScraper):
    name = "regies_realforce"
    card_selector = ".realforce_catalog-list__item"
    max_pages = 4
    _next_page: str | None = None

    def build_page_url(self, start_url, page_num):
        return self._next_page  # une adresse au-delà de la dernière page rend 404

    def parse_list_page(self, soup, base_url):
        current = int((re.search(r"/page/(\d+)", base_url) or [0, 1])[1])
        link = next((a for a in soup.select("a[href*='/page/']") if f"/page/{current + 1}/" in a["href"]), None)
        self._next_page = self.absolutize(base_url, link["href"]) if link else None
        # argecil.ch affiche la même liste deux fois (liste et carte).
        return list({x["url"]: x for x in super().parse_list_page(soup, base_url)}.values())

    def read_card(self, card, url):
        ribbon = card.select_one(".realforce_property_ribbon")
        if ribbon and re.search(r"lou[ée]|r[ée]serv|vendu", ribbon.get_text(), re.I):
            return None
        name, price = clean_text(card.get("data-object-name")), clean_text(card.get("data-object-price"))
        place = card.select_one(".realforce_object__location")
        place = clean_text(place.get_text(" ", strip=True)).replace(" | ", ", ") if place else ""
        monthly = re.fullmatch(r"CHF ([\d'’ ]+)\.-", price)
        area = re.match(r"\d+(\.\d+)?", card.get("data-object-area") or "")
        return {"title": f"{name} · {place}", "text": f"{name} · {price} · {place} · {urlparse(url).netloc}",
                "location_hint": place, "price_chf": _amount(monthly.group(1)) if monthly else None,
                "surface_m2": float(area.group(0)) if area else _surface(name)}

    def is_commercial(self, listing):
        name = listing["title"]
        return bool(COMMERCIAL.search(name)) and not HOUSING.search(name)

    @staticmethod
    def find_address(html):
        text = clean_text(BeautifulSoup(html, "html.parser").get_text(" ", strip=True))
        m = re.search(r"\bAdresse\s+([^:@]{0,60}?\b12(?!11)\d\d\s+[A-ZÀ-Ý][\w\-]+)", text)
        return m.group(1) if m else None


class ImmomigScraper(SharedSoftwareScraper):
    """Sites de régies faits avec Immomig (l'éditeur du portail dreamo.ch)."""

    name = "regies_immomig"
    card_selector = "article.box_object_item"
    max_pages = 8
    max_details = 12

    def build_page_url(self, start_url, page_num):
        return f"{start_url}?page={page_num}"

    def parse_list_page(self, soup, base_url):
        # « ?of=list&s=... » change selon la recherche : l'annonce paraîtrait nouvelle.
        for a in soup.select(f"{self.card_selector} a[href*='/o/']"):
            a["href"] = a["href"].split("?")[0]
        return super().parse_list_page(soup, base_url)

    def read_card(self, card, url):
        if re.match(r"\W*(r[ée]serv[ée]|lou[ée]|vendu)\b", clean_text(card.get_text(" ", strip=True)), re.I):
            return None
        get = lambda css: clean_text(" ".join(x.get_text(" ", strip=True) for x in card.select(css)))
        kind = re.sub(r"-\d+$", "", url.rsplit("/o/", 1)[-1]).removeprefix("a-louer-").replace("-", " ")
        name = get(".object_title_link")
        address = re.sub(r"\s*,\s*", ", ", get(".caract_location .value") or get(".h3")).strip(" ,")
        text = clean_text(card.get_text(" ", strip=True).split(get(".description") or "\0")[0])
        m = re.search(r"(?<!ch\. )CHF ([\d'’]+)\.-/(m²/an|m²/mois|mois|an)\b", text)
        price = f"CHF {m.group(1)}.-/{m.group(2)}" if m else "Prix sur demande"
        if m and m.group(2) == "an":  # utils/parser.py lirait ce montant annuel comme mensuel
            price = f"CHF {round(_amount(m.group(1)) / 12)}.-/mois"
        return {"title": f"{name} · {address}", "location_hint": address, "surface_m2": _surface(text),
                "text": f"{kind} · {name} · {price} · {address} · {urlparse(url).netloc}"}

    def is_commercial(self, listing):
        # Le type est dans l'adresse de la page : /fr/o/a-louer-depot-geneve-123.
        kind = listing["text_blob"].split(" · ")[0]
        return bool(COMMERCIAL.search(kind)) and not HOUSING.search(kind)

    @staticmethod
    def find_address(html):
        soup = BeautifulSoup(html, "html.parser")
        for junk in soup.select("header,footer,nav,script,style,form"):
            junk.decompose()
        # Après le descriptif vient l'adresse de la régie, pas celle du local.
        text = clean_text(soup.get_text(" ", strip=True)).split("Descriptif")[0]
        m = re.search(r"\b(12(?!11)\d\d) (Gen[eè]ve|Carouge)\b", text)
        return m.group(0) if m else None


class ZimmermannScraper(RegieScraper):
    name = "zimmermann"
    card_selector = "a.title[href*='fiche-location']"

    def parse_list_page(self, soup, base_url):
        # Chaque annonce est plusieurs fois dans la page (liste, carte), pas
        # toujours avec son loyer.
        listings = sorted(super().parse_list_page(soup, base_url), key=lambda x: x["price_chf"] is not None)
        return list({x["url"]: x for x in listings}.values())

    def read_card(self, card, url):
        place, _, label = clean_text(card.get_text(" | ", strip=True)).partition(" | ")
        text = clean_text(card.parent.get_text(" ", strip=True))
        surface = _surface(text)
        if not COMMERCIAL.match(label) or (surface and surface < 5):
            return None
        price = re.search(r"CHF ([\d ]+)\.-/mois", text)
        street = re.sub(r"^\S+ ", "", label)
        return {"title": label, "text": f"{label} · {place} · {text.split(label)[-1]}", "location_hint": street,
                "price_chf": _amount(price.group(1)) if price else None, "surface_m2": surface}


class RegimoScraper(RegieScraper):
    name = "regimo"
    card_selector = "a[href*='mietinteressentendetail']"

    def read_card(self, card, url):
        name = clean_text(card.h5.get_text(" ", strip=True)) if card.h5 else ""
        details = [clean_text(x.get_text(" ", strip=True)) for x in card.select(".card-text-inner")]
        if len(details) < 2 or not COMMERCIAL.search(details[1]):
            return None
        text = " · ".join(details)
        price = re.search(r"CHF/mois ([\d'’ ]+)", text)
        return {"title": f"{name} · {details[0]}", "text": f"{details[1]} · {name} · {text}", "location_hint": details[0],
                "price_chf": _amount(price.group(1)) if price else None, "surface_m2": _surface(text)}


SCRAPERS = {c.name: c for c in (MaisonWorkScraper, RealforceScraper, ImmomigScraper, ZimmermannScraper, RegimoScraper)}
