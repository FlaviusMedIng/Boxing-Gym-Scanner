"""Regroupe les annonces publiées sur plusieurs sites.

Deux annonces de sites DIFFÉRENTS sont le même local si rien ne se contredit
(loyer, surface, code postal, rue et numéro) et si l'une de ces preuves existe :
- même rue et même numéro, plus le même loyer ou la même surface ;
- même loyer ET même surface, au même code postal (ou code postal absent d'un
  côté, à condition que le type de local soit le même).
Sans preuve, on ne fusionne pas : mieux vaut un doublon qu'un local caché.
Deux annonces du même site ne sont jamais fusionnées (plusieurs dépôts
identiques peuvent exister dans un immeuble).
"""
from __future__ import annotations

import re

from utils.parser import find_npa, normalize

# Pour des annonces toutes nouvelles : le site au texte le plus lisible d'abord.
SITE_PRIORITY = ["gim", "fti", "daudin", "comptoir_immo", "spg", "bory", "gerofinance", "gpf",
                 "flatfox", "naef", "moservernet", "rosset", "pilet_renaud", "immobilier_ch", "storabble"]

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
            "type": listing.get("property_type")}


def same_place(a: dict, b: dict) -> bool:
    for field, tolerance in (("price", 1), ("surface", 1), ("npa", None), ("street", None)):
        x, y = a[field], b[field]
        if x and y and (abs(x - y) > tolerance if tolerance else x != y):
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
        for group in groups:
            if all(listing["site"] != x["site"] and same_place(facts, f) for x, f in group):
                duplicates[listing["id"]] = group[0][0]["id"]
                group.append((listing, facts))
                break
        else:
            groups.append([(listing, facts)])
    return duplicates
