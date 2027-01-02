"""Regroupe les annonces publiées sur plusieurs sites.

Deux annonces de sites DIFFÉRENTS sont le même local si rien ne se contredit
(loyer, surface, code postal, rue et numéro) et si l'une de ces preuves existe :
- même rue et même numéro, plus le même loyer ou la même surface ;
- même loyer ET même surface, au même code postal (ou code postal absent d'un
  côté, à condition que le type de local soit le même) ;
- même titre d'annonce mot pour mot et même surface (loyer net sur un site,
  charges comprises sur l'autre).
Sans preuve, on ne fusionne pas : mieux vaut un doublon qu'un local caché.
Deux annonces du même site ne sont pas fusionnées (plusieurs dépôts identiques
peuvent exister dans un immeuble), sauf un commerce à remettre republié.
"""
from __future__ import annotations

import re

from utils.nature import is_takeover
from utils.parser import find_npa, normalize

# Pour des annonces toutes nouvelles : le site au texte le plus lisible d'abord.
SITE_PRIORITY = ["gim", "fti", "daudin", "comptoir_immo", "spg", "bory", "gerofinance", "gpf",
                 "projekt_interim", "codha", "getthekey", "regimo", "zimmermann", "regies_realforce", "regies_immomig",
                 "flatfox", "naef", "moservernet", "rosset", "pilet_renaud", "immobilier_ch", "maison_work", "storabble"]

_STREET = re.compile(
    r"\b(rue|avenue|av|boulevard|bd|route|rte|chemin|ch(?=\.)|place|pl|quai|cours|passage|promenade)\b\.?\s+"
    r"([a-z][a-z .'’\-]{2,40}?),?\s+(\d{1,3})\b(?!\s*(?:m2|m 2|chf|pieces?))"
)
_SHORT = {"av": "avenue", "bd": "boulevard", "rte": "route", "ch": "chemin", "pl": "place"}


def street_key(listing: dict) -> str | None:
    """"Bd d'Yvoy 11" et "boulevard-d-yvoy-11" donnent la même clé."""
    # Sans le nom du site : "x.ch/boulevard" donnait "chemin boulevard".
    slug = re.sub(r"[-_/]", " ", re.sub(r"^https?://[^/]+", "", listing.get("url") or ""))
    for text in (listing.get("location_hint"), listing.get("text_blob"), slug):
        m = _STREET.search(normalize(text))
        if m:
            words = re.sub(r"[^a-z]+", " ", m.group(2)).split()
            words = [w for w in words if w not in ("de", "du", "des", "la", "le", "les", "l", "d")]
            if words:
                return " ".join([_SHORT.get(m.group(1), m.group(1)), *words, m.group(3)])
    return None


def _facts(listing: dict) -> dict:
    text = " ".join(filter(None, [listing.get("location_hint"), listing.get("text_blob")]))
    return {"price": listing.get("price_chf"), "surface": listing.get("surface_m2"),
            "npa": find_npa(text, listing.get("url")), "street": street_key(listing),
            "district": listing.get("district"), "type": listing.get("property_type"),
            "site": listing.get("site"), "title": _title_parts(listing),
            "words": _title_words(listing)}


def _elsewhere(a: dict, b: dict) -> bool:
    """Les deux annonces ne sont pas au même endroit. Le quartier ne sert que si
    un code postal manque : « Arcade 65 m² aux Pâquis » et « Arcade 65 m² à
    Carouge » au même loyer restent deux locaux."""
    if any(a[k] and b[k] and a[k] != b[k] for k in ("npa", "street")):
        return True
    return bool(not (a["npa"] and b["npa"]) and a["district"] and b["district"] and a["district"] != b["district"])


def _same_rent_plus_charges(a: dict, b: dict) -> bool:
    """Même rue, même numéro, même surface : 1'728 net et 1'838 charges comprises."""
    return bool(a["street"] and a["street"] == b["street"] and a["surface"] and b["surface"]
                and abs(a["surface"] - b["surface"]) <= 1 and a["type"] == b["type"]
                and max(a["price"], b["price"]) <= 1.25 * min(a["price"], b["price"]))


def _same_takeover(x: dict, y: dict) -> bool:
    """Un commerce à remettre republié sur le même site (un commerce est unique,
    au contraire de deux dépôts identiques)."""
    price = (x.get("price_chf"), y.get("price_chf"))
    return bool(is_takeover(x) and x.get("surface_m2") and x.get("surface_m2") == y.get("surface_m2")
                and all(price) and max(price) <= 1.1 * min(price)
                and x.get("title") and normalize(x["title"]) == normalize(y.get("title")))


def _title_parts(listing: dict) -> set[str]:
    """Les morceaux longs du titre, sans l'adresse."""
    parts = (p.strip() for p in normalize(listing.get("title")).split(" · "))
    return {p for p in parts if len(p) >= 20 and not re.search(r"\b1[0-3]\d\d\b", p)}


# Mots présents dans la moitié des titres : ils ne prouvent rien.
_COMMON = {"geneve", "louer", "arcade", "arcades", "bureau", "bureaux", "depot", "depots", "local", "locaux",
           "environ", "commercial", "commerciale", "commerciales", "surface", "remettre", "reprendre", "location",
           "dans", "pour", "avec", "prix", "demande", "centre", "quartier", "chemin", "avenue", "boulevard", "route"}


def _title_words(listing: dict) -> set[str]:
    return set(re.findall(r"[a-z]{4,}", normalize(listing.get("title")))) - _COMMON


def _same_words(a: dict, b: dict) -> bool:
    """Titres presque pareils : immobilier.ch perd les accents et les petits mots
    (« surface salle sport louer » pour « surface pour salle de sport à louer »)."""
    shared = a["words"] & b["words"]
    smaller = min(len(a["words"]), len(b["words"]))
    return len(shared) >= 2 and len(shared) >= 0.75 * smaller


def _same_ad(a: dict, b: dict) -> bool:
    """Le même titre d'annonce, mot pour mot, sur deux sites. L'un peut donner le
    loyer net, l'autre charges comprises, ou oublier le type du local."""
    if a["site"] == b["site"] or not (a["title"] & b["title"] or _same_words(a, b)):
        return False
    if not (a["surface"] and b["surface"] and abs(a["surface"] - b["surface"]) <= 1):
        return False
    return not (a["price"] and b["price"]) or max(a["price"], b["price"]) <= 1.25 * min(a["price"], b["price"])


def same_place(a: dict, b: dict) -> bool:
    if _elsewhere(a, b):
        return False
    for field in ("price", "surface"):
        x, y = a[field], b[field]
        if x and y and abs(x - y) > 1:
            if field == "price" and _same_rent_plus_charges(a, b):
                continue
            return False
    same_price = bool(a["price"] and b["price"])
    same_surface = bool(a["surface"] and b["surface"])
    if a["street"] and b["street"]:
        return same_price or same_surface
    if not (same_price and same_surface):
        return False
    return bool(a["npa"] and b["npa"]) or a["type"] == b["type"]


def find_duplicates(listings: list[dict], known_ids: set[str] = frozenset()) -> dict[str, str]:
    """Renvoie {id du doublon: id de l'annonce gardée}.

    `known_ids` : annonces déjà retenues aux passages précédents. Elles restent
    l'annonce gardée, pour qu'un local déjà signalé ne soit pas re-signalé
    quand il apparaît sur un deuxième site.
    """
    def rank(x):
        site = x["site"]
        order = SITE_PRIORITY.index(site) if site in SITE_PRIORITY else len(SITE_PRIORITY)
        return (x["id"] not in known_ids, order, x["id"])

    groups: list[list[tuple[dict, dict]]] = []
    duplicates: dict[str, str] = {}
    for listing in sorted(listings, key=rank):
        facts = _facts(listing)
        # Le même titre est la preuve la plus forte : on le cherche d'abord.
        group = next((g for g in groups if any(_same_ad(facts, f) for _, f in g)
                      and not any(_elsewhere(facts, f) for _, f in g)), None)
        group = group or next((g for g in groups if all(
            same_place(facts, f) if listing["site"] != x["site"] else _same_takeover(listing, x)
            for x, f in g)), None)
        if group:
            duplicates[listing["id"]] = group[0][0]["id"]
            group.append((listing, facts))
        else:
            groups.append([(listing, facts)])
    return duplicates
