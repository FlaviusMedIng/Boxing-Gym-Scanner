from __future__ import annotations
from utils.nature import is_takeover

# Un commerce à reprendre coûte un prix de reprise en plus du loyer.
TAKEOVER_PENALTY = 30

def compute_score(listing: dict, config: dict) -> int:
    score = 0

    surface = listing.get("surface_m2") or 0
    price   = listing.get("price_chf") or 999999        # ← était price_chf_month
    combined = (
        (listing.get("text_blob") or "") + " " +        # ← était raw_text
        (listing.get("title") or "") + " " +
        (listing.get("location_hint") or "")
    ).lower()

    # Surface
    if surface >= 200:
        score += 35
    elif surface >= 120:
        score += 25
    elif surface >= 70:
        score += 15

    # Prix (compté à moitié si la surface est inconnue : souvent une cave ou un box)
    price_points = 30 if price <= 1200 else 22 if price <= 1600 else 15 if price <= 2000 else 0
    score += price_points if surface else price_points // 2

    # Quartier
    quartiers = ["plainpalais", "eaux-vives", "champel", "rive", "rives", "jonction"]
    if any(q in combined for q in quartiers):
        score += 20

    # Vestiaires / local aménageable
    if listing.get("possible_changing_room"):
        score += 10

    # Rez-de-chaussée / arcade
    if any(x in combined for x in ["rez", "rez-de-chaussee", "arcade", "ground floor", "vitrine"]):
        score += 5

    if is_takeover(listing):
        score -= TAKEOVER_PENALTY

    return max(0, min(score, 100))
