"""Ce que l'annonce propose vraiment : un local, un commerce à reprendre, ou autre chose."""
from __future__ import annotations

import re

from utils.parser import normalize

# Un commerce à reprendre : un prix de reprise s'ajoute en général au loyer.
_TAKEOVER = re.compile(
    r"\ba (?:remettre|reprendre|ceder|transmettre)\b|\bfonds de commerce\b|\breprise (?:du|de) (?:bail|fonds)\b"
)
_FOR_SALE = re.compile(r"\ba vendre\b")
_RENT_OR_SALE = re.compile(r"\blouer (?:ou|et|/) (?:a )?vendre\b|\bvendre (?:ou|et|/) (?:a )?louer\b")

# immobilier.ch ne donne le titre que dans l'adresse de la page, sans les petits
# mots : ".../geneve-tabac-kiosque-remettre-1530089".
_TAKEOVER_SLUG = re.compile(r"\b(?:remettre|reprendre|ceder|transmettre|acquerir|vendre)\b")

# Impossible d'y donner un cours. Regus, Spaces et Signature louent des bureaux
# de 1 à 5 personnes et publient une surface qui n'est pas celle de la pièce.
_NOT_A_ROOM = re.compile(
    r"\bregus\b|\ba spaces\b|\ba signature\b|\bcoworking (?:flexible )?a\b|\bbureaux? prives? pour \d"
    r"|\bpostes? de travail a louer\b|\bantenne sur le toit\b|\bemplacements? publicitaires?\b"
    r"|\benseignes? (?:lumineuses?|(?:sur |en )?toitures?)\b|\b(?:espaces?|emplacements?) (?:pour )?enseignes?\b"
    r"|\bpetites vitrines\b"
    r"|/mois(?: \(\+[\d'’]+\.- charges\))? (?:vitrine|garage)\b"  # types d'immobilier.ch : panneau, place de parc
)
_PARKING_TITLE = re.compile(r"^(?:parkings?|places? de parc|places? de parking|box(?:es)?|garage a louer)\b")

# Entreprises à vendre sans local : Remicom les publie sous « 1204 Genève »,
# son adresse. « SUISSE ROMANDE : SITE INTERNET... », « VALAIS : ENTREPRISE... »
_OTHER_REGION = re.compile(
    r"^(?:(?:local commercial|arcade|bureau|1204 geneve|1207 geneve)\W+)*"
    r"(?:suisse|valais|tessin|alpes|saint[ -]gall(?:en)?|region lemanique|vaud)\b|\ben valais\b|\b(?:louer|en) suisse romande\b|\bdurable valais\b"
)
_ONLINE = re.compile(r"\b(?:sites? internet|portail internet|e[ -]commerce|100 ?%? en ligne|100 ligne|lead digital)\b")


def _slug(listing: dict) -> str:
    last = (listing.get("url") or "").rstrip("/").rsplit("/", 1)[-1]
    return re.sub(r"[-_]+", " ", normalize(last))


def _text(listing: dict) -> str:
    return re.sub(r"\s+", " ", normalize(f"{listing.get('title') or ''} {listing.get('text_blob') or ''}"))


def is_takeover(listing: dict) -> bool:
    text, slug = _text(listing), _slug(listing)
    return bool(
        _TAKEOVER.search(text)
        or (_FOR_SALE.search(text) and not _RENT_OR_SALE.search(text))
        or (_TAKEOVER_SLUG.search(slug) and not re.search(r"\blouer\b", slug))
    )


def is_business_without_premises(listing: dict) -> bool:
    """Une affaire à vendre, sans loyer ni surface : rien à louer à Genève."""
    if listing.get("price_chf") or listing.get("surface_m2"):
        return False
    texts = (normalize(listing.get("title")), _slug(listing))
    if any(_OTHER_REGION.search(t) or _ONLINE.search(t) for t in texts):
        return True
    return bool(re.match(r"(?:local commercial \W+1\d{3} \w+ \W+)?a? ?reprendre\W+entreprise\b", texts[0])
                or texts[1].startswith("reprendre entreprise"))


def is_not_a_room(listing: dict) -> bool:
    return bool(_NOT_A_ROOM.search(f"{_text(listing)} {_slug(listing)}") or _PARKING_TITLE.search(normalize(listing.get("title")))
                or is_business_without_premises(listing))
