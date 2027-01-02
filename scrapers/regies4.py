"""Sites ajoutés le 2027-01-02 (4e vague) : Projekt Interim, Codha, GetTheKey.

Lecture simple et sans se faire passer pour un navigateur ; robots.txt vérifié.
Les valeurs viennent des champs structurés de chaque site. Une valeur absente
ou double reste vide. L'écran ne montre que le titre : une fin de bail, un délai
de dossier ou un prix de reprise y sont donc écrits.
"""
from __future__ import annotations

import json
import re
import time

import requests
from bs4 import BeautifulSoup

from scrapers.base_scraper import BaseScraper
from scrapers.regies2 import OTHER_TOWNS
from scrapers.regies3 import COMMERCIAL, HOUSING
from utils.parser import NPA_TO_DISTRICT, clean_text, find_npa

GONE = re.compile(r"\b(?:lou[ée]e?s?|r[ée]serv[ée]e?s?|vendue?s?|attribu[ée]e?s?)\b(?! (?:à|au|en|dès))", re.I)
MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
          "novembre", "décembre")


def _francs(text: str | None) -> int | None:
    """"2'335.02", "1’621.–", "CHF 800.00" -> francs entiers."""
    m = re.search(r"\d{1,3}(?:['’ ]\d{3})+(?:\.\d{2})?|\d+(?:\.\d{2})?", text or "")
    return round(float(re.sub(r"['’ ]", "", m.group(0)))) if m else None


def _square_metres(text: str) -> float | None:
    """La surface, seulement si le texte n'en cite qu'une (« CHF/m² » n'en est pas une)."""
    found = set(re.findall(r"(?<![\d.,'’])(\d[\d'’]*(?:[.,]\d+)?)\s*m\s?[²2](?![\w/])", text))
    return float(re.sub(r"['’]", "", found.pop()).replace(",", ".")) if len(found) == 1 else None


class PlainScraper(BaseScraper):
    def fetch_html(self, url: str) -> str:
        # Un seul essai : après un refus (429), on n'insiste pas.
        r = requests.get(url, timeout=self.timeout)
        r.raise_for_status()
        return r.content.decode("utf-8")

    def listing(self, *, url, title, kind, price, surface, address, extra="") -> dict:
        rent = f"CHF {price}.-/mois" if price else "Loyer non indiqué"
        listing = self.make_listing(
            url=url, title=title[:150], site=self.name, location_hint=address, price_chf=price, surface_m2=surface,
            text_blob=" · ".join(x for x in (kind, title, rent, f"{surface:g} m²" if surface else "", address, extra) if x),
        )
        npa = find_npa(address)
        listing["district"] = listing["district"] or NPA_TO_DISTRICT.get(npa)
        listing["city_only"] = False
        return listing


class ProjektInterimScraper(PlainScraper):
    """Occupation temporaire d'immeubles, dans toute la Suisse (1493 objets).

    Le filtre « immeuble » de la page donne l'adresse de chaque immeuble : on
    demande ceux du canton d'un seul coup (2 pages au lieu de 10, sans ouvrir de
    fiche). Le site répond vite « trop de demandes » : longue pause entre deux pages.
    """

    name = "projekt_interim"
    NOT_PREMISES = re.compile(r"parking|habiter|appartement|logement", re.I)

    @staticmethod
    def page_data(html: str) -> dict:
        start = html.index("window.FWP_JSON = ") + len("window.FWP_JSON = ")
        return json.JSONDecoder().raw_decode(html[start:])[0]["preload_data"]

    @classmethod
    def geneva_buildings(cls, html: str) -> list[str]:
        options = BeautifulSoup(cls.page_data(html)["facets"]["object_property"], "html.parser").select("option[value]")
        # « 12103 Berlin » et « Bâle 4052 » n'ont pas de code postal genevois.
        return [o["value"] for o in options if o["value"] and re.search(r", 12\d\d ", o.get_text())
                and find_npa(o.get_text())]

    def scrape(self):
        # Une page manquante ferait croire que ses locaux sont loués : tout ou rien.
        listings: dict[str, dict] = {}
        for start_url in self.urls:
            buildings = self.geneva_buildings(self.fetch_html(start_url))
            if not buildings:
                self.logger.warning("[%s] aucun immeuble dans le canton", self.name)
                continue
            page, pages, cards = 1, 1, 0
            while page <= pages:
                time.sleep(self.delay_seconds)
                url = f"{start_url}?_object_property={'%2C'.join(buildings)}" + (f"&_paged={page}" if page > 1 else "")
                html = self.fetch_html(url)
                pager = self.page_data(html)["settings"]["pager"]
                pages = min(int(pager["total_pages"]), self.max_pages)
                soup = BeautifulSoup(html, "html.parser")
                cards += len(self.cards(soup))
                listings.update({x["url"]: x for x in self.parse_list_page(soup, url)})
                page += 1
            if cards != int(pager["total_rows"]):
                self.logger.warning("[%s] %s objets lus, %s annoncés", self.name, cards, pager["total_rows"])
        return list(listings.values())

    @staticmethod
    def cards(soup) -> list:
        # Les tuiles « Groupé » (un immeuble) n'ont pas de lien. Un immeuble à un
        # seul objet n'est pas groupé : même tuile, sans role="article".
        return [a.find_parent(class_="tile-base") for a in soup.select(".tile-base a[href]:has(h3)")]

    def parse_list_page(self, soup, base_url):
        return [x for x in (self.read_card(card, base_url) for card in self.cards(soup)) if x]

    def read_card(self, card, base_url):
        link = card.select_one("a[href]:has(h3)")
        badges = [clean_text(x.get_text()) for x in card.select("span.uppercase")]
        kind, _, ref = clean_text(link.h3.get_text()).partition(": ")
        if self.NOT_PREMISES.search(kind) or any(GONE.search(b) for b in badges):
            return None
        price = surface = None
        dates = ""
        for item in (clean_text(li.get_text(" ")) for li in link.select("li")):
            if re.search(r"Par mois$", item):
                price = _francs(item)
            elif re.fullmatch(r"[\d'’.,]+\s?m²", item):
                surface = _square_metres(item)
            elif re.search(r" - \d\d\.\d\d\.\d{4}$", item):
                dates = item
        begin, _, end = dates.partition(" - ")
        title = f"{kind} {ref}".strip()
        if re.match(r"\d", begin):
            title += f" · libre dès le {begin}"
        if end:
            title += f" · bail jusqu'au {end}"
        address = clean_text(link.p.get_text(", ", strip=True))
        label = {"Entrepôt": "Dépôt", "Pop-up/Retail": "Local commercial"}.get(kind, kind)
        return self.listing(url=self.absolutize(base_url, link["href"]), title=title, kind=label, price=price,
                            surface=surface, address=address)


class CodhaScraper(PlainScraper):
    """Coopérative. La liste mêle arcades et parkings, 2 par page, sur tout l'arc
    lémanique ; loyer, surface et adresse ne sont que dans la fiche."""

    name = "codha"
    max_pages = 20

    def build_page_url(self, start_url, page_num):
        return f"{start_url}?page={page_num}"

    def parse_list_page(self, soup, base_url):
        # Les parkings restent jusqu'à la fin : une page de parkings arrêterait la lecture.
        found = []
        for card in soup.select(".item_listing_text"):
            title, text = clean_text(card.h3.get_text()), clean_text(card.get_text(" "))
            keep = "arcades et locaux" in text.lower() and not re.search(r"parking|places? de parc", title, re.I)
            found.append({"url": self.absolutize(base_url, card.select_one("a.btn_barre")["href"]), "title": title,
                          "keep": keep and not GONE.search(title)})
        return found

    def scrape(self):
        listings = []
        for item in super().scrape():
            if not item["keep"]:
                continue
            time.sleep(self.delay_seconds)
            listing = self.read_detail(self.fetch_html(item["url"]), item["url"], item["title"])
            if listing:
                listings.append(listing)
        return listings

    def read_detail(self, html, url, title):
        body = BeautifulSoup(html, "html.parser").select_one(".container_page .span-8")
        head = []
        for x in body.find_all(recursive=False):
            if x.name not in ("h1", "h2", "h3"):
                break
            head.append(clean_text(x.get_text(" | ", strip=True)))
        head, text = " | ".join(head), clean_text(body.get_text(" ", strip=True))
        town = OTHER_TOWNS.search(f"{head} {title}") or re.search(r"gen[èe]ve|carouge", f"{head} {title}", re.I)
        if not town:
            return None  # Lausanne, Nyon, Rigaud...
        street = re.search(r"\b(?:Av\.|Avenue|Route|Rte|Rue|Ch\.|Chemin|Bd|Boulevard|Place|Quai|Esplanade)\s[^|–]{2,45}?"
                           r"\s\d+(?:\s?-\s?\d+)?\b", head)
        address = ", ".join(x for x in (street and street.group(0), town.group(0).title()) if x)
        # « Loyer par mois CHF 800.00 », pas la garantie ni les charges. Deux
        # scénarios de loyer (Versoix) : aucun n'est retenu.
        rents = {_francs(x) for x in re.findall(r"Loyer (?:net |brut )?par mois\s*:?\s*CHF\s*([\d'’.]+)", text)}
        extra = []
        m = re.search(r"bail précaire de \d+ mois", text)
        if m:
            extra.append(m.group(0))
        m = re.search(rf"Délai pour l['’]envoi des candidatures\s*:\s*(\d\d?)(?:er)? ({'|'.join(MONTHS)}) (20\d\d)", text)
        if m:
            extra.append(f"dossier avant le {int(m.group(1)):02d}.{MONTHS.index(m.group(2)) + 1:02d}.{m.group(3)}")
        surface = _square_metres(text)
        if not surface and re.search(r"divisible", text):
            extra.append("plusieurs surfaces au choix")
        charges = re.search(r"Charges par mois\s*:?\s*CHF\s*([\d'’.]+)", text)
        return self.listing(
            url=url, title=" · ".join([title, *extra]),
            kind="Arcade" if re.search(r"arcade", f"{title} {text[:400]}", re.I) else "Local commercial", price=rents.pop() if len(rents) == 1 else None,
            surface=surface, address=address,
            extra=f"charges en plus : {_francs(charges.group(1))} francs" if charges else "")


class GetTheKeyScraper(PlainScraper):
    """Courtier. La page montre les annonces publiées, avec leur vrai lien ; le
    fichier que le site charge lui-même sépare loyer, reprise et frais d'agence."""

    name = "getthekey"
    DATA = "/data/annonces.json"

    def parse_list_page(self, soup, base_url):
        links = [self.absolutize(base_url, a["href"]) for a in soup.select("a.card[href*='/annonces/']")]
        time.sleep(self.delay_seconds)
        items = json.loads(self.fetch_html(self.absolutize(base_url, self.DATA)))["annonces"]
        return [x for x in (self.read_item(item, links) for item in items) if x]

    def read_item(self, item, links):
        fr = lambda key: item[key].get("fr") if isinstance(item.get(key), dict) else item.get(key)
        slug = re.sub(r"[^a-z0-9]+", "-", item["ref"].lower())
        url = next((x for x in links if x.endswith(f"-{slug}.html")), None)
        business = item.get("category") == "fonds"
        what = f"{fr('type')} {fr('title')}"
        # Retirée (published: false) ou « off-market » : l'annonce n'est pas dans la page.
        if (not url or item.get("published") is False or item.get("status") in ("loue", "vendu", "reserve", "off-market")
                or item.get("category") not in ("location", "fonds")
                or not business and (HOUSING.search(what) or not COMMERCIAL.search(what))):
            return None
        place = clean_text(fr("location"))
        npa = re.search(r"\((12\d\d)\)", place)  # « (01210, France) » n'est pas à Genève
        if item.get("region") != "Genève":
            return None
        place = re.sub(r"\s*\([^)]*\)", "", place)
        address = f"{re.sub(r', Genève$', '', place)}, {npa.group(1)} Genève" if npa and "Genève" in place else \
            f"{npa.group(1)} {place}" if npa else place
        # Le titre dit « reprise de bail » : sans fonds de commerce, rien n'est à racheter.
        title = re.sub(r"reprise (?:de|du) bail", "reprise anticipée du bail", clean_text(fr("title")), flags=re.I)
        extra = []
        if business:
            # Le prix affiché est celui du commerce ; le loyer est à part.
            rent = item.get("rent") or self.rent_in_text(fr("features"), fr("description"))
            if item.get("price"):
                extra.append("à remettre, reprise " + f"{item['price']:,}".replace(",", "'") + " francs en plus du loyer")
        else:
            rent = item.get("price") if item.get("pricePeriod") == "month" else None
        if item.get("chargesIncluded") and rent:
            extra.append("charges comprises")
        rooms = re.findall(r"\b(?:WC|douches?|vestiaires?|sanitaires?)\b", " ".join(fr("features") or []), re.I)
        return self.listing(url=url, title=" · ".join([title, *extra]), extra=", ".join(dict.fromkeys(rooms)),
                            kind="Local commercial" if business else fr("type"),
                            price=rent, surface=float(item["surface"]) if item.get("surface") else None, address=address)

    @staticmethod
    def rent_in_text(features, description):
        text = " ".join([*(features or []), description if isinstance(description, str) else " ".join(description or [])])
        rents = {_francs(x) for x in re.findall(r"Loyer\s*:\s*CHF\s*([\d'’]+)\.[–-] par mois", text)}
        return rents.pop() if len(rents) == 1 else None


SCRAPERS = {c.name: c for c in (ProjektInterimScraper, CodhaScraper, GetTheKeyScraper)}
