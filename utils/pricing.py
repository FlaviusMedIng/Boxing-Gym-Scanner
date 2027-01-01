"""Loyer, surface et prix au m² : vérifiés entre eux, et calculés s'il en manque un.

Une seule relation : loyer mensuel × 12 = surface × prix au m² par an.
Plusieurs sites publient sous « CHF/mois » un prix au m² : 595 m² à
« 25 CHF/mois » avec 295 CHF/m²/an coûte en réalité 14'627 CHF par mois.
"""
from __future__ import annotations

from utils.parser import parse_price_m2_month, parse_price_m2_year

RENT_COMPUTED = "Loyer calculé"
SURFACE_COMPUTED = "Surface calculée"
TO_CHECK = "Prix à vérifier"
NOTES = (RENT_COMPUTED, SURFACE_COMPUTED, TO_CHECK)

# CHF/m²/mois sous lequel aucun local genevois n'existe, et CHF/m²/an au-delà
# duquel un loyer annuel a sans doute été publié comme mensuel.
MIN_M2_MONTH = 2
MAX_M2_YEAR = 2000


def per_m2_year(rent: float | None, surface: float | None) -> int | None:
    return round(rent * 12 / surface) if rent and surface else None


def published_per_m2_year(text: str | None) -> float | None:
    yearly = parse_price_m2_year(text)
    if yearly:
        return yearly
    monthly = parse_price_m2_month(text)
    return monthly * 12 if monthly else None


def reconcile(rent, surface, per_m2) -> tuple[int | None, float | None, str | None]:
    """Renvoie (loyer mensuel, surface, note). `per_m2` est en CHF/m²/an."""
    if rent and per_m2:
        # Le « loyer » publié est le prix au m², par mois ou par an.
        is_monthly_m2 = abs(rent - per_m2 / 12) <= 1 and (not surface or surface >= 3)
        is_yearly_m2 = abs(rent - per_m2) < 1 and (not surface or not 10 <= surface <= 14)
        if is_monthly_m2 or is_yearly_m2:
            if not surface:
                return None, None, TO_CHECK
            return round(per_m2 * surface / 12), surface, RENT_COMPUTED
        if not surface:
            return rent, float(max(1, round(rent * 12 / per_m2))), SURFACE_COMPUTED
        # Loyer et prix au m² se confirment, même si le montant est très bas.
        if abs(rent * 12 / surface / per_m2 - 1) <= 0.15:
            return rent, surface, None
        return rent, surface, TO_CHECK

    if surface and per_m2:
        return round(per_m2 * surface / 12), surface, RENT_COMPUTED

    if rent and surface:
        if rent / surface < MIN_M2_MONTH:
            if surface >= 30 and 100 <= rent <= 2000:  # 380 CHF pour 1200 m²
                return round(rent * surface / 12), surface, RENT_COMPUTED
            if surface >= 10 and 8 <= rent < 100:  # 17 CHF pour 165 m²
                return round(rent * surface), surface, RENT_COMPUTED
            return rent, surface, TO_CHECK
        if rent * 12 / surface > MAX_M2_YEAR:
            return rent, surface, TO_CHECK
    return rent, surface, None
