from __future__ import annotations

import re

from scrapers.base_scraper import BaseScraper
from utils.parser import clean_text


class GimScraper(BaseScraper):
    """geneve.ch — portail de la Gérance immobilière municipale (Ville de
    Genève). Peu d'objets, mais loyers bas et centre-ville. HTML statique."""

    name = "gim"

    def _fetch_playwright(self, url: str) -> str:
        return self._fetch_requests(url)

    def parse_list_page(self, soup, base_url: str) -> list[dict]:
        listings: list[dict] = []
        seen: set[str] = set()
        for link in soup.select("a[href*='/portail-location-gerance-immobiliere-municipale/']"):
            href = link["href"].split("?")[0]
            # Appartements et villas partagent le même portail.
            if href in seen or re.search(r"/(appartement|villa|studio|maison)", href):
                continue
            # La carte est le plus petit conteneur qui porte le loyer.
            card = link
            while card is not None and "CHF" not in card.get_text():
                card = card.parent
            if card is None:
                continue
            others = {
                a["href"].split("?")[0]
                for a in card.select("a[href*='/portail-location-gerance-immobiliere-municipale/']")
            }
            if others - {href}:
                continue  # conteneur de plusieurs annonces : loyer ambigu
            seen.add(href)
            blob = clean_text(card.get_text(" ", strip=True))
            # Lecteurs d'écran et vignette : texte répété avant le vrai titre.
            blob = re.sub(r"^Titre \(affichage FO\).*? Image ", "", blob)
            # Surface lue ici : parse_surface_m2 ignore tout ce qui est sous
            # 20 m² (donc "inconnu", donc jamais filtré), or c'est la taille
            # de la plupart des dépôts municipaux.
            s = re.search(r"(\d+(?:[.,]\d+)?)\s*m[²2]", blob)
            m = re.search(r"CHF\s*([\d'’\s]+)", blob)
            price = int(re.sub(r"\D", "", m.group(1))) if m else None
            listings.append(self.make_listing(
                url=self.absolutize(base_url, href),
                title=blob[:150],
                price_chf=price,
                surface_m2=float(s.group(1).replace(",", ".")) if s else None,
                text_blob=blob,
                site=self.name,
                location_hint=blob,
            ))
        return listings
