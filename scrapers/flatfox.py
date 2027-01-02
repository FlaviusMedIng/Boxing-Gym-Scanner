from __future__ import annotations

import re
import time

import requests

from scrapers.base_scraper import BaseScraper
from utils.parser import clean_text, extract_possible_changing_room, parse_surface_m2
from utils.pricing import RENT_COMPUTED

# object_type de l'API -> libellé de utils.parser.PROPERTY_TYPES. Tout type
# absent de cette table (coiffeur, boulangerie, restaurant...) est un
# commerce : "Local commercial".
_TYPES = {
    "STORAGE_ROOM": "Dépôt",
    "ARCADE": "Arcade",
    "WORKSHOP": "Atelier",
    "FACTORY": "Industriel",
    "INDUSTRIAL_OBJECT": "Industriel",
    "OFFICE": "Bureau",
}
# Enseignes, vitrines et panneaux : classés INDUSTRY mais ce ne sont pas des
# locaux.
_NOT_PREMISES = {"DISPLAY_WINDOW", "ADVERTISING_AREA"}


class FlatfoxScraper(BaseScraper):
    """flatfox.ch via son API JSON ouverte (schéma publié par Flatfox :
    https://flatfox.ch/api/v1/schema/), sans navigateur.

    Flatfox appartient au même groupe que homegate.ch et immoscout24.ch et
    reprend une partie de leurs annonces (champ smg_id) : c'est la voie
    ouverte vers cet inventaire, dont les sites sont protégés. Ne pas essayer
    de lire les pages HTML de flatfox.ch : elles sont protégées (DataDome).
    """

    name = "flatfox"
    PAGE_SIZE = 100
    MAX_REQUESTS = 30

    def scrape(self) -> list[dict]:
        listings: list[dict] = []
        seen: set[str] = set()
        for start_url in self.urls:
            for page in range(self.MAX_REQUESTS):
                if page:
                    time.sleep(self.delay_seconds)
                data = self._fetch_json(start_url, page * self.PAGE_SIZE)
                results = data.get("results") or []
                for item in results:
                    listing = self._to_listing(item)
                    if listing and listing["url"] not in seen:
                        seen.add(listing["url"])
                        listings.append(listing)
                if not results or not data.get("next"):
                    break
            self.logger.info(
                f"[{self.name}] {len(listings)} annonces "
                f"(total annoncé par l'API : {data.get('count')})"
            )
        return listings

    def _fetch_json(self, url: str, offset: int) -> dict:
        for attempt in range(1, self.max_retries + 2):
            try:
                r = requests.get(
                    url,
                    params={"limit": self.PAGE_SIZE, "offset": offset},
                    headers={"User-Agent": self.user_agent, "Accept": "application/json"},
                    timeout=self.timeout,
                )
                r.raise_for_status()
                return r.json()
            except Exception as exc:
                if attempt > self.max_retries:
                    raise
                self.logger.warning(f"[{self.name}] Tentative {attempt} échouée ({exc})")
                time.sleep(3 * attempt)
        raise RuntimeError("unreachable")

    def _to_listing(self, item: dict) -> dict | None:
        object_type = item.get("object_type")
        if object_type in _NOT_PREMISES or not item.get("pk"):
            return None

        kind = _TYPES.get(object_type, "Local commercial")
        headline = clean_text(item.get("description_title"))
        surface = item.get("surface_usable") or item.get("space_display") or item.get("surface_living")
        # Lue avant le loyer : « 198 m² » n'est parfois que dans le titre, et sans
        # elle un prix de 596 CHF/m²/an (9'834 par mois) passait pour inconnu.
        surface = float(surface) if surface else self._surface_in_text(headline, item.get("description"))
        price, estimated = self._monthly_rent(item, surface)
        address = clean_text(item.get("public_address"))

        # La description complète n'est PAS mise dans text_blob : le filtre par
        # quartier cherche des sous-chaînes ("rive" est dans "arrive"), un
        # texte long donnerait des faux positifs. On n'en retient que la
        # présence des mots-clés vestiaires.
        keywords = self.config.get("criteria", {}).get("changing_room_keywords", [])
        description = clean_text(item.get("description"))
        found = [k for k in keywords if extract_possible_changing_room(description, [k])]

        parts = [kind, f"{surface:g} m²" if surface else "", address, headline]
        if price:
            charges = item.get("rent_charges") if item.get("rent_net") and item.get("price_unit") == "monthly" else None
            parts.append(f"CHF {price}.-/mois" + (f" (+{int(charges)}.- charges)" if charges else "")
                         + (f" ({RENT_COMPUTED})" if estimated else ""))
        elif item.get("price_unit") == "yearlym2" and (item.get("price_display") or 0) >= 50:
            parts.append(f"CHF {int(item['price_display'])}.-/m²/an")
        if found:
            parts.append("Mentionné : " + ", ".join(found))
        blob = clean_text(" · ".join(p for p in parts if p))

        listing = self.make_listing(
            # Adresse courte, sans le slug : celui-ci change si l'annonceur
            # corrige l'adresse, ce qui créerait une "nouvelle" annonce.
            url=f"https://flatfox.ch/{item['pk']}/",
            title=clean_text(" · ".join(p for p in parts[:4] if p))[:150],
            price_chf=price,
            surface_m2=surface,
            text_blob=blob,
            site=self.name,
            location_hint=address,
        )
        # Données structurées de l'API plutôt que devinées dans le texte.
        listing["property_type"] = kind
        if price is None:  # un montant lu dans le titre n'est pas un loyer
            listing["price_chf"] = None
        return listing

    @staticmethod
    def _surface_in_text(headline: str, description: str | None) -> float | None:
        """Titre d'abord ; sinon la description, si elle ne cite qu'une seule
        surface (les dépôts de la SPG : « Dépôt de 106 m2 environ »)."""
        found = parse_surface_m2(headline)
        if found:
            return found
        sizes = {m.replace("'", "").replace("’", "") for m in re.findall(
            r"(?<![\d.,'’])(\d[\d'’]*(?:[.,]\d+)?)\s*m\s?[2²](?!\s*/)", description or "")}
        return float(sizes.pop().replace(",", ".")) if len(sizes) == 1 else None

    @staticmethod
    def _monthly_rent(item: dict, surface: float | None) -> tuple[int | None, bool]:
        """Loyer mensuel en CHF, et True s'il est calculé depuis un prix au m²."""
        amount = item.get("price_display")
        unit = item.get("price_unit")
        # price_display comprend les charges ; les autres sites donnent le loyer
        # net. On compare la même chose (et les doublons se retrouvent).
        net, gross = item.get("rent_net"), item.get("rent_gross")
        if unit == "monthly" and net and gross and amount == gross and gross / 2 < net < gross:
            amount = net
        if not amount or amount < 10:  # 0, 1... = "prix sur demande"
            return None, False
        if unit == "monthly":
            # Erreur de saisie fréquente : un prix au m²/an publié comme loyer
            # mensuel (ex. "450 CHF/mois" pour 570 m²). En dessous de
            # 2 CHF/m²/mois, aucun local genevois n'existe.
            if surface and surface >= 30 and 100 <= amount <= 2000 and amount / surface < 2:
                return round(amount * surface / 12), True
            return int(amount), False
        if unit == "yearly":
            return (round(amount / 12), False) if amount >= 120 else (None, False)
        if unit == "yearlym2":
            return (round(amount * surface / 12), True) if surface else (None, False)
        if unit == "monthlym2":
            return (round(amount * surface), True) if surface else (None, False)
        return None, False
