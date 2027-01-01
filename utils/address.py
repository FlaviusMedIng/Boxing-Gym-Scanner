"""Adresse lisible d'une annonce : « Rue du Lac 12, 1207 Genève »."""
from __future__ import annotations

import re

_KINDS = (r"rue|avenue|av\.|boulevard|bd|route|rte|chemin|ch\.|place|pl\.|quai|cours|passage|promenade|"
          r"rampe|ruelle|square|rond-point|voie|all[ée]e|impasse|sentier|esplanade|cit[ée]")
_WORD = r"[\w'’.\-]+"
_STREET = re.compile(
    rf"(?<![\w-])((?:{_KINDS})(?:\s+-?\s*(?!(?:12\d\d|à|est|avec|et|pour)\b){_WORD}){{1,6}}?\s+\d{{1,3}}(?:\s?[a-d]\b|(?:\s?[-/]\s?\d{{1,3}}))?)"
    rf"(?!\d|\s*(?:m\s?[²2]|CHF|pi[èe]ces?|min|['’.]\d))", re.I)
_NPA = re.compile(r"(?<![\d'’])(12\d\d)\s+([A-ZÀ-Ý][\w\-]+(?:-[\w]+)*)")


def find_address(*texts: str | None) -> str | None:
    """Rue et numéro, avec code postal s'il est donné. None sans numéro de rue."""
    text = " · ".join(t for t in texts if t)
    street = _STREET.search(text)
    if not street:
        return None
    npa = _NPA.search(text)
    name = re.sub(r"\s*-\s*(?=\D)", "-", re.sub(r"\s+", " ", street.group(1)))
    return f"{name}, {npa.group(1)} {npa.group(2)}" if npa else name
