"""Sites ajoutés le 2027-01-01 (2e vague) : dreamo, remicom, barnes, régies.

Mêmes règles que scrapers/regies.py : lecture simple, robots.txt respecté
(Crawl-delay: 10 chez tournier, regiebrun et regisseurs, repris dans la config).
"""
from __future__ import annotations

import json
import re

from bs4 import BeautifulSoup

from scrapers.regies import RegieScraper
from utils.parser import NPA_TO_DISTRICT, clean_text

# Communes hors Genève/Carouge : sert à ne pas prendre pour « Genève » une
# annonce dont seul le titre dit la vraie commune.
OTHER_TOWNS = re.compile(
    r"plan-les-ouates|petit-lancy|grand-lancy|\blancy|vernier|meyrin|onex|th[oô]nex|ch[eê]ne-\w+|ch[aâ]telaine"
    r"|versoix|bernex|satigny|cologny|veyrier|troinex|perly|confignon|saconnex|a[eé]roport|collonge|v[eé]senaz",
    re.I,
)
NOT_A_ROOM = re.compile(
    r"parking|\bbox(es)?\b|garage|places? (de parc|moto|ext|int)|appartement|\bvilla|maison|\d+([.,]\d)? pi[eè]ces|\bcave\b|studio meubl",
    re.I,
)


def _amount(text: str | None) -> int | None:
    m = re.search(r"\d[\d'’\s]*", text or "")
    return int(re.sub(r"\D", "", m.group(0))) if m else None


class AddressScraper(RegieScraper):
    """RegieScraper dont la fiche peut aussi donner une adresse hors de Genève."""

    @staticmethod
    def find_address(html: str) -> str | None:
        soup = BeautifulSoup(html, "html.parser")
        for junk in soup.select("header,footer,nav,script,style,form"):
            junk.decompose()
        text = clean_text(soup.get_text(" ", strip=True))
        m = re.search(
            r"((?:Rue|Avenue|Av\.|Boulevard|Bd|Route|Rte|Chemin|Ch\.|Place|Quai|Cours|Passage)\s[^:|]{2,45}?)"
            r",?\s+(12(?!11)\d\d)\s+([A-ZÀ-Ý][\w\-]+)", text)
        return f"{m.group(1)}, {m.group(2)} {m.group(3).title()}" if m else None


class DreamoScraper(RegieScraper):
    """Portail romand d'Immomig : 651 locaux à Genève, avec code postal."""

    name = "dreamo"
    card_selector = "article.box_object_item"
    max_pages = 40
    max_details = 0
    # Commerces à reprendre (Remicom surtout) : le loyer affiché cache un prix de
    # reprise de dizaines de milliers de francs. Écartés, voir remicom_reprise.
    TAKEOVER = re.compile(r"fonds de commerce|[àa] (?:re(?:prendre|mettre)|vendre|c[ée]der)\b|reprise de|associ[ée]\b|saint-gall", re.I)
    SKIP = re.compile(r"restaurant|caf[eé]|\bbar\b|boulangerie|h[oô]tel|pizz|take|tea-room|parking|garage|cabinet|salon de coiffure", re.I)

    def build_page_url(self, start_url, page_num):
        return f"{start_url}?page={page_num}"

    def scrape(self):
        # Filtre après la pagination : certaines pages n'ont que des restaurants,
        # et une page vide arrêterait la lecture.
        listings = [x for x in super().scrape() if not self.SKIP.search(x["text_blob"].split(" · ")[0]) and not x.pop("takeover")]
        for listing in listings:
            # Le code postal est toujours publié : inconnu = hors des quartiers.
            if re.search(r"\b12\d\d\b", listing["location_hint"] or ""):
                listing["city_only"] = False
        return listings

    def make_listing(self, **fields):
        takeover = fields.pop("takeover")
        listing = super().make_listing(**fields) | {"takeover": takeover}
        # Moins de 70 CHF/m²/an est impossible à Genève : unité mal saisie par
        # l'agence (ex. "280/mois" pour 280/m²/an). Loyer inconnu plutôt que faux.
        price, surface = listing["price_chf"], listing["surface_m2"]
        if price and surface and surface >= 30 and price * 12 / surface < 70:
            listing["price_chf"] = None
        # Code postal d'abord : "Rue de Carouge 57, 1205" est à Plainpalais.
        npa = re.search(r"\b12\d\d\b", listing["location_hint"] or "")
        if npa and npa.group(0) in NPA_TO_DISTRICT:
            listing["district"] = NPA_TO_DISTRICT[npa.group(0)]
        return listing

    def read_card(self, card, url):
        get = lambda css: clean_text(" ".join(x.get_text(" ", strip=True) for x in card.select(css)))
        kind, title, price, address = get(".object_category"), get(".object_title_link"), get(".price"), get(".adress")
        # Erreur de saisie fréquente : "CHF 498.-/m²/mois" est un prix annuel.
        m = re.search(r"CHF ([\d'’]+)\.-/m²/mois", price)
        if m and _amount(m.group(1)) > 60:
            price = price.replace("/mois", "/an")
        address = re.sub(r"^Sur demande,\s*", "", address)
        name, description = get(".title_and_description_wrapper .title"), get(".title_and_description_wrapper .description")
        # La description ne sert qu'à la surface : elle cite les quartiers voisins.
        size = re.search(r"- ([\d'’]+) m²", title) or re.search(r"(\d[\d'’]*(?:[.,]\d+)?)\s*m\s?[²2]", f"{name} {description}")
        return {"title": f"{name or title} · {address}", "text": f"{kind} · {title} · {price} · {address}",
                "location_hint": address, "surface_m2": float(re.sub(r"['’]", "", size.group(1)).replace(",", ".")) if size else None,
                "takeover": bool(self.TAKEOVER.search(f"{name} {description}"))}


class RemicomScraper(RegieScraper):
    """Courtier en remise de commerce : locaux à louer, sans reprise."""

    name = "remicom"
    card_selector = ".page_main_content_asset_list_asset_box_in"
    max_pages = 4
    max_details = 0
    reprise = False

    def build_page_url(self, start_url, page_num):
        return f"{start_url}?page={page_num}"

    def parse_list_page(self, soup, base_url):
        # Pas de lien dans la carte : l'adresse est dans un onclick.
        for card in soup.select(self.card_selector):
            m = re.search(r"'(/fr/objet/[^']+)'", str(card))
            if m:
                card.append(soup.new_tag("a", href=m.group(1)))
        return super().parse_list_page(soup, base_url)

    def read_card(self, card, url):
        part = lambda end: clean_text(" ".join(x.get_text(" ", strip=True) for x in card.select(f"{self.card_selector}_{end}")))
        if not card.select("img[alt=GE]") or re.search(r"/(cafe-restaurant|restaurant|cabinet-medical|hotel)[^/]*/", url):
            return None
        area, price, title, size = part("geo"), part("price"), part("title_in"), part("bottom_in_surface")
        town = OTHER_TOWNS.search(title) or OTHER_TOWNS.search(area)
        if town:
            hint = town.group(0)
        elif re.search(r"campagne", area, re.I):
            hint = area
        else:
            hint = f"{area}, Genève"
        surface = re.search(r"(\d+)\s*m", size)
        kind = url.split("/fr/objet/")[1].split("/")[1].replace("-", " ")
        return {"title": title.capitalize(), "text": f"{kind} · {title} · {size} · {area}", "location_hint": hint,
                "price_chf": _amount(price) if "CHF" in price and not self.reprise else None,
                "surface_m2": float(surface.group(1)) if surface else None}

    def scrape(self):
        listings = super().scrape()
        if not self.reprise:
            self._read_rents(listings)
        return listings

    def _read_rents(self, listings):
        """« Nous consulter » dans la liste, mais « CHF 553.-/m2/an » dans la fiche."""
        import time
        budget = 15
        for listing in listings:
            if budget <= 0:
                break
            if listing["price_chf"] or not listing["surface_m2"] or not (listing["district"] or listing.get("city_only")):
                continue
            budget -= 1
            try:
                time.sleep(self.delay_seconds)
                text = self.detail_text(self.fetch_html(listing["url"]))
            except Exception as exc:
                self.logger.warning("[%s] fiche illisible %s : %s", self.name, listing["url"], exc)
                continue
            m = re.search(r"Loyer[^:]{0,20}:\s*(CHF [\d'’]+\.?-?\s*/\s*m[2²]\s*/\s*an)", text)
            if m:
                city_only = listing.get("city_only")
                listing.update(self.make_listing(
                    url=listing["url"], title=listing["title"], text_blob=f"{listing['text_blob']} · {m.group(1)}",
                    site=self.name, location_hint=listing["location_hint"], surface_m2=listing["surface_m2"]))
                listing["city_only"] = city_only


class RemicomRepriseScraper(RemicomScraper):
    """Fonds de commerce à reprendre (fitness, bien-être, arcades).

    Le prix de la liste est celui de la REPRISE ; le loyer n'est que dans la
    fiche. Il est lu pour les annonces genevoises assez grandes ; les autres
    sont écartées, sinon leur loyer inconnu les ferait passer le filtre.
    """

    name = "remicom_reprise"
    max_pages = 3
    max_rent_lookups = 40
    reprise = True

    def read_card(self, card, url):
        if not re.search(r"/(fitness|arcade|boutique--magasin|centre-de-bien-etre[^/]*|[^/]*danse[^/]*)/", url):
            return None
        fields = super().read_card(card, url)
        if fields:
            price = _amount(card.select_one(f"{self.card_selector}_price").get_text())
            # « francs » et non « CHF » : sinon le prix serait lu comme un loyer.
            fields["title"] += f" (reprise {price} francs)" if price else " (reprise, prix sur demande)"
        return fields

    def _locate(self, listings):
        import time
        super()._locate(listings)
        candidates, listings[:] = list(listings), []
        minimum = self.config.get("criteria", {}).get("min_surface_m2", 0)
        budget = self.max_rent_lookups
        for listing in candidates:
            if budget <= 0:
                break
            if not (listing["district"] or listing.get("city_only")) or (listing["surface_m2"] or minimum) < minimum:
                continue
            budget -= 1
            try:
                time.sleep(self.delay_seconds)
                text = BeautifulSoup(self.fetch_html(listing["url"]), "html.parser").get_text(" ", strip=True)
            except Exception as exc:
                self.logger.warning("[%s] fiche illisible %s : %s", self.name, listing["url"], exc)
                continue
            m = re.search(r"Loyer\s*(?:mensuel)?\s*:?\s*CHF\s*([\d'’]+)", clean_text(text))
            if m:
                listing["price_chf"] = _amount(m.group(1))
                listings.append(listing)


class BarnesScraper(AddressScraper):
    """Barnes Commercial Realty (groupe Gerofinance) : toute la Romandie."""

    name = "barnes"
    card_selector = "article.bien-article-vignette"
    max_pages = 16

    def build_page_url(self, start_url, page_num):
        return f"{start_url}?p={page_num}"

    def scrape(self):
        # Filtre après la pagination : une page sans Genève l'arrêterait.
        listings = [x for x in super(RegieScraper, self).scrape()
                    if re.match(r"(gen[eè]ve|carouge)", x["location_hint"] or "", re.I)]
        self._locate(listings)
        return listings

    def read_card(self, card, url):
        image = card.select_one("img.article-img-vignette")
        size = re.search(r"(\d[\d\s]*(?:\.\d+)?)\s*m²", clean_text(card.get_text(" ", strip=True)).split(card["data-price"])[-1])
        region, kind = clean_text(card.get("data-region")), card.get("data-categorie") or ""
        name = clean_text(image.get("alt")) if image else kind
        return {"title": f"{name} · {region}", "text": f"{kind} · {name} · {region}", "location_hint": region,
                "price_chf": _amount(card["data-price"]) if "CHF" in card["data-price"] else None,
                "surface_m2": float(size.group(1).replace(" ", "")) if size else None}


class TournierScraper(AddressScraper):
    name = "tournier"
    card_selector = ".item > a"

    def read_card(self, card, url):
        title = clean_text(card.h3.get_text(" ", strip=True)) if card.h3 else ""
        text = clean_text(card.get_text(" ", strip=True))
        # Les parkings n'ont pas toujours le mot dans le titre, mais jamais de surface.
        if not title or NOT_A_ROOM.search(text) or "Surface" not in text:
            return None
        town = OTHER_TOWNS.search(title)
        price, size = re.search(r"([\d\s]+) CHF", text.replace(title, "")), re.search(r"Surface (\d+)", text)
        return {"title": title, "text": text, "price_chf": _amount(price.group(1)) if price else None,
                "surface_m2": float(size.group(1)) if size else None,
                "location_hint": town.group(0) if town else "Carouge" if "Carouge" in title else "Genève"}


class RegieBrunScraper(AddressScraper):
    """La liste vient d'une réponse JSON, demandée par la page elle-même."""

    name = "regiebrun"
    card_selector = ".property-card"
    max_pages = 4

    def build_page_url(self, start_url, page_num):
        return start_url.replace("current_page=1", f"current_page={page_num}")

    def _fetch_requests(self, url):
        text = super()._fetch_requests(url)
        return json.loads(text)["content"] if "admin-ajax" in url else text

    def read_card(self, card, url):
        text = clean_text(card.get_text(" ", strip=True))
        town = [clean_text(x.get_text()) for x in card.select(".property-title span")][1:]
        hint = re.sub(r"^GE ", "Genève ", town[0]) if town else "Genève"
        label = url.rstrip("/").rsplit("/", 1)[-1].replace("-", " ").capitalize()
        price, size = re.search(r"Loyer mensuel CHF ([\d'’]+)", text), re.search(r"Surface ([\d.]+) m", text)
        return {"title": f"{label} · {hint}", "text": f"{label} · {text}", "location_hint": hint,
                "price_chf": _amount(price.group(1)) if price else None,
                "surface_m2": float(size.group(1)) if size else None}


class RegisseursScraper(AddressScraper):
    name = "regisseurs"
    card_selector = "#grid a.item"

    def read_card(self, card, url):
        if "/location-commerce-" not in url:
            return None
        details = card.select_one(".details")
        town, text = clean_text(details.select_one(".city").get_text()), clean_text(details.get_text(" ", strip=True))
        quarter = (card.get("title") or "").split(" à ")[-1]
        price, size = re.search(r"([\d'’]+) CHF/mois", text), re.search(r"(\d+)\s*m\s*2(?! ?/)", text.replace("/m2/an", ""))
        return {"title": f"Commerce/Industrie · {quarter}, {town}", "text": text, "location_hint": f"{quarter}, {town}",
                "price_chf": _amount(price.group(1)) if price else None,
                "surface_m2": float(size.group(1)) if size else None}


class BurgerScraper(AddressScraper):
    name = "burger"
    card_selector = ".bien-item"

    def read_card(self, card, url):
        text = clean_text(card.get_text(" ", strip=True)).replace("—", "-").replace("Voir le bien", "")
        if NOT_A_ROOM.search(text) or "Place ouverte" in text:
            return None
        town, street = (clean_text(card.select_one(x).get_text()) for x in ("h2", "h3"))
        return {"title": f"{url.rsplit('/', 1)[-1].replace('-', ' ').capitalize()} · {street}", "text": text,
                "location_hint": f"{street}, {town}"}


SCRAPERS = {c.name: c for c in (DreamoScraper, RemicomScraper, RemicomRepriseScraper, BarnesScraper, TournierScraper,
                                RegieBrunScraper, RegisseursScraper, BurgerScraper)}
