"""Régies genevoises et storabble, lues sur leur propre site (2027-01-01).

Toutes rendent leurs annonces sans blocage et leur robots.txt l'autorise. Les
listes ne donnent souvent que « Genève » : pour les annonces de la ville qui
passent loyer et surface, on ouvre la fiche (avec un plafond) afin d'y lire
l'adresse. Si elle n'a pas de code postal, l'annonce est gardée avec
`city_only` : quartier inconnu, comme un prix inconnu, n'écarte rien.
"""
from __future__ import annotations

import re
import time

from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

from scrapers.base_scraper import BaseScraper
from utils.parser import clean_text


class RegieScraper(BaseScraper):
    card_selector = ""
    max_details = 25

    def _fetch_playwright(self, url: str) -> str:
        return self._fetch_requests(url)

    def read_card(self, card, url: str) -> dict | None:
        """Champs propres au site. None = annonce à ignorer."""
        return {}

    def parse_list_page(self, soup, base_url: str) -> list[dict]:
        listings = []
        for card in soup.select(self.card_selector):
            links = [card] if card.name == "a" else card.select("a[href]")
            href = next((a["href"] for a in links if a.get("href") and not a["href"].startswith("#")), None)
            if not href:
                continue
            url = self.absolutize(base_url, href)
            fields = self.read_card(card, url)
            if fields is None:
                continue
            text = clean_text(fields.pop("text", None) or card.get_text(" ", strip=True))
            listing = self.make_listing(
                url=url, title=(clean_text(fields.pop("title", None)) or text)[:150],
                text_blob=text, site=self.name, **fields,
            )
            listings.append(listing)
        return listings

    def scrape(self) -> list[dict]:
        listings = super().scrape()
        self._locate(listings)
        return listings

    def _locate(self, listings: list[dict]) -> None:
        criteria = self.config.get("criteria", {})
        budget = self.max_details
        for listing in listings:
            if listing["district"] or not re.search(r"gen[eè]ve", listing.get("location_hint") or "", re.I):
                continue
            price, surface = listing["price_chf"], listing["surface_m2"]
            if (price and price > criteria.get("max_rent_chf_month", 10**9)) or (
                surface and surface < criteria.get("min_surface_m2", 0)
            ):
                continue
            listing["city_only"] = True
            if budget <= 0:
                continue
            budget -= 1
            try:
                time.sleep(self.delay_seconds)
                address = self.find_address(self.fetch_html(listing["url"]))
            except Exception as exc:
                self.logger.warning("[%s] fiche illisible %s : %s", self.name, listing["url"], exc)
                continue
            if not address:
                continue
            located = self.make_listing(
                url=listing["url"], title=listing["title"], text_blob=listing["text_blob"],
                site=self.name, location_hint=address, price_chf=price, surface_m2=surface,
            )
            listing.update(located)
            listing["city_only"] = located["district"] is None and not re.search(r"\b12\d\d\b", address)

    @staticmethod
    def find_address(html: str) -> str | None:
        soup = BeautifulSoup(html, "html.parser")
        for junk in soup.select("header,footer,nav,script,style"):
            junk.decompose()
        text = clean_text(soup.get_text(" ", strip=True))
        # L'adresse de l'agence elle-même (souvent "..., CP 1539, 1211 Genève 1").
        text = re.sub(r"\b1211 Gen[eè]ve(?: \d+)?", "", text)
        street = r"((?:Rue|Avenue|Av\.|Boulevard|Bd|Route|Chemin|Ch\.|Place|Quai|Cours|Passage)\s[^:|]{2,45}?)"
        m = re.search(street + r",?\s*(?:-\s*)?Gen[eè]ve\s*,\s*(12\d\d)\b", text)
        if m:
            return f"{m.group(1)}, {m.group(2)} Genève"
        m = re.search(street + r",?\s*(12\d\d)\s*(?:-\s*)?Gen[eè]ve", text)
        if m:
            return f"{m.group(1)}, {m.group(2)} Genève"
        m = re.search(r"Adresse\s+" + street + r",\s*(Gen[eè]ve)", text)
        return f"{m.group(1)}, Genève" if m else None


class DaudinScraper(RegieScraper):
    name = "daudin"
    card_selector = "a.annonce[data-type=indus]"

    def read_card(self, card, url):
        number = lambda key: float(card.get(key) or 0) or None
        price = number("data-prix")
        return {"price_chf": int(price) if price else None, "surface_m2": number("data-surface"),
                "location_hint": card.get("data-quartier") or ("Genève" if "Genève" in card.get_text() else None)}


class ComptoirScraper(RegieScraper):
    name = "comptoir_immo"
    card_selector = "article.teaser"
    max_pages = 12

    def build_page_url(self, start_url, page_num):
        return f"{start_url}?page={page_num}"

    def scrape(self):
        # Toute la Suisse romande est listée : on filtre après la pagination,
        # sinon une page sans annonce genevoise l'arrêterait trop tôt.
        listings = [x for x in BaseScraper.scrape(self) if "/canton-de-geneve/" in x["url"]]
        self._locate(listings)
        return listings

    def read_card(self, card, url):
        text = re.sub(r"(Ajouter aux|Retirer des) favoris|Découvrir", "", card.get_text(" ", strip=True))
        kind, town = (url.split("/location/")[-1].split("/") + ["", "", ""])[0:3:2]
        return {"text": f"{kind} {text}", "location_hint": "Genève" if town == "geneve-geneve" else town}


class SpgScraper(RegieScraper):
    name = "spg"
    card_selector = ".property-teaser"

    def read_card(self, card, url):
        if "/geneve/" not in url:
            return None
        text = clean_text(card.get_text(" ", strip=True))
        # data-search : "Bureaux – Genève 45914 Genève 70 Genève" (70 = m²)
        data = clean_text(card.get("data-search"))
        m = re.search(r"\d{4,6}\s+(\D+?)\s+(\d+(?:\.\d+)?)?\s*Gen[eè]ve$", data)
        price = re.search(r"([\d,']+)\s*CHF", text)
        kind = url.split("/location/")[-1].split("/")[0]
        return {
            "title": re.sub(r"\s\d{4,6}\s.*$", "", data) or text, "text": f"{kind} · {data} · {text}",
            "price_chf": int(re.sub(r"\D", "", price.group(1))) if price else None,
            "surface_m2": float(m.group(2)) if m and m.group(2) else None,
            "location_hint": m.group(1) if m else None,
        }


class BoryScraper(RegieScraper):
    name = "bory"
    card_selector = "article"

    def _fetch_playwright(self, url):
        # Le filtre « locaux commerciaux » n'existe que dans le navigateur et
        # s'applique quelques secondes après l'affichage de tous les biens.
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(user_agent=self.user_agent)
            page.goto(url, wait_until="domcontentloaded", timeout=self.timeout * 1000)
            page.wait_for_timeout(8000)
            html = page.content()
            browser.close()
        return html

    def read_card(self, card, url):
        slug = url.rsplit("/", 1)[-1].split("-", 1)[-1].replace("-", " ")
        slug = re.sub(r"\b(\d+) (\d) m2", r"\1.\2 m2", slug)  # "96-5-m2" = 96,5 m²
        if re.search(r"appartement|parking|parc |villa|studio|\d pieces?\b", slug):
            return None
        text = re.sub(r"^Détails\s*", "", clean_text(card.get_text(" ", strip=True)))
        return {"text": f"{slug} · {text}", "title": f"{slug.capitalize()} · {text}", "location_hint": text}


class GerofinanceScraper(RegieScraper):
    name = "gerofinance"
    card_selector = "article.bien-article"
    max_pages = 8

    def build_page_url(self, start_url, page_num):
        return f"{start_url}&p={page_num}"

    def read_card(self, card, url):
        # La commune suit les deux numéros de référence dans l'adresse.
        m = re.search(r"/\d+-\d+-(.+)$", url)
        slug = m.group(1) if m else ""
        town = "Genève" if slug.startswith("geneve") else "Carouge" if slug.startswith("carouge") else slug.split("-")[0]
        text = clean_text(card.get_text(" ", strip=True)).replace("Découvrir ce bien", "")
        price = re.search(r"CHF ([\d'’]+)\.-", text)
        return {"location_hint": town, "text": text,
                "price_chf": int(re.sub(r"\D", "", price.group(1))) if price else None}


class GpfScraper(RegieScraper):
    name = "gpf"
    card_selector = ".iwp__item"
    max_pages = 4

    def build_page_url(self, start_url, page_num):
        base, query = start_url.split("?")
        return f"{base.rstrip('/')}/page/{page_num}?{query}"

    def read_card(self, card, url):
        text = re.sub(r"(?<=\d)\s(?=\d{3}\s*/\s*mois)", "'", clean_text(card.get_text(" ", strip=True)))
        # Le site écrit "CHF 410 / an" pour 736 m² : c'est un prix au m².
        text = re.sub(r"(CHF \d{2,3}) / an", r"\1 / m2 / an", text)
        # "VALAIS 7" = rue du Valais 7, 1202 Genève.
        hint = "Rue du Valais 7, 1202 Genève" if "VALAIS 7" in text else "Genève" if "Genève" in text else None
        return {"text": text, "location_hint": hint}


class StorabbleScraper(RegieScraper):
    """Dépôts et locaux de stockage, souvent loués par des particuliers."""

    name = "storabble"
    card_selector = "article.listing-card"
    max_pages = 4

    def build_page_url(self, start_url, page_num):
        return f"{start_url}?page={page_num}"

    def read_card(self, card, url):
        text = re.sub(r"(Vorheriges|Nächstes) Bild für «[^»]*»|Kontaktieren|Erfahre mehr", "",
                      card.get_text(" ", strip=True))
        if re.search(r"Self Storage|Einstellplatz|Parkplatz|Garage", text):
            return None
        for german, french in (("Lagerraum", "Dépôt"), ("Kellerabteil", "Dépôt (cave)"), ("Hobbyraum", "Local"), ("Werkstatt", "Atelier"),
                               ("Preis auf Anfrage", "Prix sur demande"), ("Monat", "mois"), ("Geneva", "Genève")):
            text = text.replace(german, french)
        return {"text": text, "location_hint": text}
