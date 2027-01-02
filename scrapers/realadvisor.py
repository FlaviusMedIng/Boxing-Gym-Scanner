from __future__ import annotations
from scrapers.base_scraper import BaseScraper
from utils.parser import clean_text
import re

class RealAdvisorScraper(BaseScraper):
    name = "realadvisor"
    use_playwright = True
    load_strategy = "networkidle"

    # URLs qui sont des pages de navigation, pas des annonces
    _NAV_PATTERNS = [
        "/louer/quartier-", "/louer/ville-", "/louer/canton-",
        "/louer/commercial$", "/louer/commercial/geneve",
        r"/louer/1\d{3}-",   # codes postaux ex: /louer/1227-les-acacias
    ]

    def parse_list_page(self, soup, base_url: str) -> list[dict]:
        listings = []
        seen = set()

        # Les vraies annonces RealAdvisor ont une URL type:
        # /fr/louer/commercial/NOM-ADRESSE-CODEID
        # où CODEID est un identifiant alphanum ex: MXG4-7ZER
        cards = soup.select("a[href*='/fr/louer/commercial/']")

        for link in cards:
            href = link.get("href", "")
            if not href:
                continue

            # Filtrer les liens de navigation
            if self._is_nav_url(href):
                continue

            # Une vraie annonce a un ID alphanum en fin d'URL (ex: -MXG4-7ZER)
            if not re.search(r"-[A-Z0-9]{4}-[A-Z0-9]{4}$", href):
                continue

            url = self.absolutize(base_url, href)
            if url in seen:
                continue
            seen.add(url)

            # Remonter au conteneur de la carte pour avoir tout le texte
            container = link
            for _ in range(6):
                parent = container.parent
                if not parent:
                    break
                text = parent.get_text(" ", strip=True)
                # Arrêter quand on a assez de contenu (prix + surface + desc)
                if len(text) > 200:
                    container = parent
                    break
                container = parent

            fields = self._read_card(link) or {
                "title": clean_text(link.get_text(" ", strip=True))[:200],
                "text_blob": clean_text(container.get_text(" ", strip=True)),
                "location_hint": clean_text(container.get_text(" ", strip=True)),
            }
            listings.append(self.make_listing(url=url, site=self.name, **fields))

        return listings

    @staticmethod
    def _read_card(link) -> dict | None:
        """Champs de la carte, sans l'âge de l'annonce ni l'agence : « GRANGE
        Carouge » plaçait à Carouge un dépôt de Champel, et le titre était
        « Aucune photo il y a 3 mois maison.work 45 m²... ».
        """
        parts = [clean_text(x) for x in link.stripped_strings]
        start = next((i for i, x in enumerate(parts) if x.endswith(" à louer") and i + 2 < len(parts)
                      and re.search(r"\b\d{4} \S", parts[i + 1])), None)
        if start is None:
            return None
        kind, address, rest = parts[start].removesuffix(" à louer"), parts[start + 1], parts[start + 2:]
        # Nom du portail d'origine, parfois avant le titre ("immobilier.ch").
        rest = [x for x in rest if not re.fullmatch(r"[\w-]+\.(?:ch|com|work)|-", x)]
        if not rest:
            return None
        title, details = rest[0], parts[:start] + rest[1:]
        rent = next((x for x in details if re.fullmatch(r"CHF [\d'’]+", x)), None)
        per_m2 = next((x for x in details if re.fullmatch(r"CHF [\d'’]+ m² / an", x)), None)
        size = next((m for m in (re.search(r"(?:^|• )(\d+(?:\.\d+)?) m² •", x) for x in details) if m), None)
        skip = re.compile(r"CHF|•|Prix sur demande|^il y a |^Aucune photo|^\d+$|terrasse|balcon|parking", re.I)
        features = [x for x in dict.fromkeys(rest[1:]) if not skip.search(x) and x != kind]
        blob = [kind, f"{size.group(1)} m²" if size else "", address, title,
                f"{rent}.-/mois" if rent else "Prix sur demande", per_m2.replace(" m²", ".-/m²") if per_m2 else "", *features]
        return {"title": f"{title} · {address}"[:200], "text_blob": " · ".join(x for x in blob if x),
                "location_hint": address, "surface_m2": float(size.group(1)) if size else None}

    def _is_nav_url(self, href: str) -> bool:
        for pat in self._NAV_PATTERNS:
            if re.search(pat, href):
                return True
        return False
