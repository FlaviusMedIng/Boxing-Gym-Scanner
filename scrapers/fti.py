from __future__ import annotations

import re

from scrapers.base_scraper import BaseScraper
from utils.parser import clean_text, detect_property_type


class FtiScraper(BaseScraper):
    """ftige.ch — Fondation pour les terrains industriels de Genève (public).

    Ateliers, dépôts et locaux administratifs en zone industrielle. HTML
    rendu côté serveur, pagination par ?pg=N.
    """

    name = "fti"
    max_pages = 12

    def _fetch_playwright(self, url: str) -> str:
        # HTML statique : pas besoin de lancer un navigateur.
        return self._fetch_requests(url)

    def build_page_url(self, start_url: str, page_num: int) -> str | None:
        base = re.sub(r"[?&]pg=\d+", "", start_url)
        return f"{base}{'&' if '?' in base else '?'}pg={page_num}"

    def parse_list_page(self, soup, base_url: str) -> list[dict]:
        listings: list[dict] = []
        for card in soup.select(".fti-card__content"):
            link = card.select_one("a.fti-card__link[href]")
            if not link:
                continue

            def field(name: str) -> str:
                el = card.select_one(f".fti-card__{name}")
                return clean_text(el.get_text(" ", strip=True)) if el else ""

            if "location" not in field("contract").lower():
                continue
            url = self.absolutize(base_url, link["href"])
            types, zone, commune = field("types"), field("zone"), field("commune")
            surface = self._number(field("surface"))
            # L'adresse n'est que dans l'URL (".../pav-jeunes-5d-geneve-plainpalais-atelier-a-louer-dyedc/")
            slug = url.rstrip("/").rsplit("/", 1)[-1]
            place = clean_text(re.sub(r"-[a-z0-9]+$", "", slug).replace("-", " "))

            listing = self.make_listing(
                url=url,
                title=clean_text(f"{types} · {field('surface')} · {zone}, {commune}")[:150],
                price_chf=self._monthly_rent(field("price"), surface),
                surface_m2=surface,
                text_blob=clean_text(
                    f"{types} · {field('surface')} · {zone}, {commune} · {field('price')} · {place}"
                ),
                site=self.name,
                location_hint=f"{zone} {commune}",
            )
            # Type lu dans son champ, pas dans l'adresse ou l'URL.
            listing["property_type"] = detect_property_type(types) or (
                "Bureau" if "administratif" in types.lower() else None
            )
            listings.append(listing)
        return listings

    @staticmethod
    def _number(text: str) -> float | None:
        m = re.search(r"\d[\d\s'’\u202f\u00a0]*(?:[.,]\d+)?", text)
        if not m:
            return None
        return float(re.sub(r"[\s'’]", "", m.group(0)).replace(",", "."))

    @classmethod
    def _monthly_rent(cls, text: str, surface: float | None) -> int | None:
        amount = cls._number(text)
        if not amount:
            return None
        unit = re.sub(r"\s", "", text.lower())
        per_m2 = "/m2" in unit or "/m²" in unit
        if per_m2 and not surface:
            return None
        total = amount * surface if per_m2 else amount
        if "/mois" in unit:
            return int(total)
        if "/an" in unit:
            return int(total / 12)
        return None
