from __future__ import annotations

import re

from scrapers.base_scraper import BaseScraper
from utils.parser import clean_text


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
            blob = clean_text(card.get_text(" ", strip=True))

            # La commune apparaît dans l'URL: .../geneve/{commune}/{agence}/{slug}
            commune = None
            m = re.search(r"/fr/louer/bureau-commerce-industrie/geneve/([a-z0-9\-]+)/", href)
            if m:
                commune = m.group(1).replace("-", " ")

            title = blob[:150]
            location_hint = " ".join(filter(None, [blob, commune]))

            listings.append(self.make_listing(
                url=url,
                title=title,
                text_blob=blob,
                site=self.name,
                location_hint=location_hint,
            ))

        return listings

    def build_page_url(self, start_url: str, page_num: int) -> str | None:
        # ex: .../geneve/geneve/page-1?t=rent&...&so=DateSortDesc
        #  -> .../geneve/geneve/page-2?t=rent&...&so=DateSortDesc
        path, _, query = start_url.partition("?")
        base = re.sub(r"/page-\d+$", "", path.rstrip("/"))
        return f"{base}/page-{page_num}" + (f"?{query}" if query else "")
