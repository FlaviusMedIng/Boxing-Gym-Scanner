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

# Impossible d'y donner un cours. Regus et Spaces louent des bureaux de 1 à 5
# personnes et publient une surface qui n'est pas celle de la pièce.
_NOT_A_ROOM = re.compile(
    r"\bregus\b|\ba spaces\b|\bantenne sur le toit\b|\bemplacements? publicitaires?\b"
    r"|/mois vitrine\b"  # type « Vitrine » d'immobilier.ch : panneau d'affichage
)


def _text(listing: dict) -> str:
    return re.sub(r"\s+", " ", normalize(f"{listing.get('title') or ''} {listing.get('text_blob') or ''}"))


def is_takeover(listing: dict) -> bool:
    text = _text(listing)
    return bool(_TAKEOVER.search(text) or (_FOR_SALE.search(text) and not _RENT_OR_SALE.search(text)))


def is_not_a_room(listing: dict) -> bool:
    return bool(_NOT_A_ROOM.search(_text(listing)))
