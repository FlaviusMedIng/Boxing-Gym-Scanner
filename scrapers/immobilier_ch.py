from __future__ import annotations

import re

from scrapers.base_scraper import BaseScraper
from utils.parser import clean_text, find_npa


class ImmobilierChScraper(BaseScraper):
    name = "immobilier_ch"
    use_playwright = True
    # 1 page ≈ 20 annonces. Les URL de config.yaml demandent le tri par date
    # (so=DateSortDesc) : le tri par défaut ("Offres TOP") change d'une page à
    # l'autre, et paginer dessus faisait rater la moitié des annonces.
    max_pages = 6

    def parse_list_page(self, soup, base_url: str) -> list[dict]:
        listings: list[dict] = []
        cards = soup.select("div.filter-item")

        for card in cards:
            link = card.select_one("a[href*='/fr/louer/bureau-commerce-industrie/geneve/']")
            if not link:
                continue

            href = link.get("href", "")
            url = self.absolutize(base_url, href)
            # Seulement le texte utile : la carte entière commence par les points du
            # carrousel de photos ("1 2 3 4 5 Loyer sur demande...").
            parts = card.select(".filter-item-content > *, .characteristic-list li")
            parts = [clean_text(x.get_text(" ", strip=True)) for x in parts]
            blob = clean_text(" ".join(x for x in parts if not x.isdigit())) or clean_text(card.get_text(" ", strip=True))
            address = clean_text(" ".join(x.get_text(" ", strip=True) for x in card.select(".filter-item-content > p:last-of-type")))

            # La commune apparaît dans l'URL: .../geneve/{commune}/{agence}/{slug}
            commune = None
            m = re.search(r"/fr/louer/bureau-commerce-industrie/geneve/([a-z0-9\-]+)/", href)
            if m:
                commune = m.group(1).replace("-", " ")

            listing = self.make_listing(
                url=url,
                title=self._title(card, href, address) or blob[:150],
                text_blob=blob,
                site=self.name,
                location_hint=" ".join(filter(None, [address or blob, commune])),
            )
            # « Genève, Rue X » dont la rue n'est pas au répertoire : gardé.
            listing["city_only"] = commune == "geneve" and listing["district"] is None and not find_npa(blob)
            listings.append(listing)

        return listings

    @staticmethod
    def _title(card, href: str, address: str) -> str:
        """Le vrai titre est dans le texte de la photo ; à défaut, dans l'adresse
        de la page, sans accents ni petits mots."""
        image = card.select_one("img[alt]")
        title = clean_text(image["alt"]) if image else ""
        if not title or re.search(r" - image - \d+$|Aucune image", title):
            slug = re.sub(r"-?\d+$", "", href.rstrip("/").rsplit("/", 1)[-1])
            title = slug.replace("-", " ").strip().capitalize()
        kind = card.select_one(".object-type")
        title = title or (clean_text(kind.get_text(" ", strip=True)) if kind else "")
        place = re.sub(r",? Contactez l'agence pour l'adresse", "", address)
        return " · ".join(x for x in (title, place) if x)[:150]

    def build_page_url(self, start_url: str, page_num: int) -> str | None:
        # ex: .../geneve/geneve/page-1?t=rent&...&so=DateSortDesc
        #  -> .../geneve/geneve/page-2?t=rent&...&so=DateSortDesc
        path, _, query = start_url.partition("?")
        base = re.sub(r"/page-\d+$", "", path.rstrip("/"))
        return f"{base}/page-{page_num}" + (f"?{query}" if query else "")
