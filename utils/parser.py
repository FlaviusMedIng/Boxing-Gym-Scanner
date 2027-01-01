from __future__ import annotations
import re
import unicodedata

DISTRICTS = [
    "Champel", "Eaux-Vives", "Rive", "Rives",
    "Plainpalais", "Jonction", "Carouge", "Acacias",
    # Ajoutés le 2026-08-07 pour élargir le périmètre de recherche (gare
    # Cornavin et quartiers centraux voisins) : le père du user filtre
    # ensuite lui-même via le site (dropdown quartier) ou docs/criteria.html.
    "Cornavin", "Pâquis", "Servette", "Grottes", "Petit-Saconnex", "Charmilles",
]

# NPA (codes postaux) de la Ville de Genève vers quartier. Beaucoup d'annonces
# mentionnent uniquement le NPA (ex: "1206 Genève") et jamais le nom du quartier
# en toutes lettres, ce qui les faisait passer à travers le filtre par quartier.
# Un NPA couvre souvent plusieurs quartiers : on prend le quartier connu le plus
# proche. 1202 = Sécheron/Nations/bas de la Servette, rattaché aux Pâquis
# (voisins) ; 1204 = Cité/rues Basses/Rive, rattaché à Rive. Le nom du quartier
# écrit dans l'annonce passe toujours avant le NPA.
NPA_TO_DISTRICT = {
    "1201": "Cornavin",
    "1202": "Pâquis",
    "1203": "Charmilles",
    "1204": "Rive",
    "1205": "Plainpalais",
    "1206": "Champel",
    "1207": "Eaux-Vives",
    "1208": "Eaux-Vives",
    "1209": "Petit-Saconnex",
}

# Autres noms employés par les régies, rattachés au quartier connu le plus proche.
DISTRICT_ALIASES = {
    "Cité-Rues Basses": "Rive", "Rues Basses": "Rive", "Vieille-Ville": "Rive",
    "Florissant": "Champel", "Malagnou": "Eaux-Vives", "Sécheron": "Pâquis",
}

def clean_text(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", value).strip()

def normalize(value: str | None) -> str:
    value = clean_text(value).lower()
    value = unicodedata.normalize("NFKD", value)
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return value

def _extract_number(text: str) -> int | None:
    """
    Extrait un nombre depuis un texte suisse.
    Gère: "8'646", "8 646", "8.646", "8646", "1'246.50"
    Retourne None si rien trouvé ou valeur hors plage raisonnable.
    """
    # Supprimer les séparateurs de milliers suisses ' et espaces entre chiffres
    # Ex: "8'646" → "8646", "1'246.50" → garde seulement la partie entière
    t = text.strip()
    # Chercher un pattern: chiffres avec séparateurs optionnels
    m = re.search(r"(\d[\d'’\s]*(?:[.,]\d{3})*(?:[.,]\d{1,2})?)", t)
    if not m:
        return None
    raw = m.group(1)
    # Supprimer séparateurs de milliers (', ', espace entre 3 chiffres)
    raw = re.sub(r"['’\s](?=\d{3}(?!\d))", "", raw)
    # Supprimer virgule/point décimal finale
    raw = re.sub(r"[.,]\d{1,2}$", "", raw)
    raw = re.sub(r"[^\d]", "", raw)
    return int(raw) if raw else None

def parse_price_chf_month(text: str | None) -> int | None:
    """
    Retourne toujours un prix en CHF/mois, quelle que soit l'unité source.
    Gère: CHF/mois, CHF/m²/an, CHF/an
    """
    if not text:
        return None
    t = normalize(text)

    # --- CHF/m²/an → besoin de la surface pour convertir ---
    # On ne peut pas convertir sans surface, on retourne None
    # (géré dans compute_monthly_rent)

    # --- CHF/mois explicite ---
    # Le pattern générique "CHF ###.-" sans unité explicite est délibérément
    # exclu de cette liste : sans vérifier qu'il n'est pas suivi de "/m²/an",
    # il confond systématiquement un prix au m² avec le loyer mensuel (ex:
    # "CHF 450.-/m2/an" lu comme 450 CHF/mois au lieu du vrai loyer mensuel
    # donné ailleurs dans le texte). Ce cas est géré plus bas, avec garde-fou.
    # "CHF 200.-" : le ".-" (parfois ".–") marque l'absence de centimes et
    # s'intercale entre le nombre et l'unité (ex: "CHF 6'562.-/mois") ; il
    # doit être toléré sans quoi le prix suivi de "/mois" n'est pas détecté.
    cents = r"(?:[.,]\d{2}|[.\-–]{1,3})?"  # ".-", ".–" ou ".00"
    # "CHF 100.- CHF 152.-/ m2 / an" (naef, realadvisor) : le premier montant
    # est le loyer mensuel. Les petits loyers sont acceptés quand l'unité est
    # certaine, sinon un dépôt de 8 m² à 100 CHF passait pour "prix inconnu".
    certain = [
        rf"chf\s*([\d'’]+){cents}\s*chf\s*[\d'’]+{cents}\s*/?\s*m\s*[²2]\s*/?\s*an",
        rf"chf\s*([\d'’]+){cents}\s*/?\s*mois",
    ]
    for pat in certain:
        m = re.search(pat, t)
        if m:
            val = _extract_number(m.group(1))
            if val and 10 <= val <= 300000:
                return val

    patterns_monthly = [
        rf"chf\s*([\d'’\s]+){cents}\s*/?\s*(?:mois|month|mo\.?)",
        rf"([\d'’\s]+)\s*chf\s*/?\s*(?:mois|month)",
        rf"loyer\s*(?:mensuel)?\s*chf\s*([\d'’\s]+)",
        # "Loyer sur demande Arcade 1202 Genève" : 1202 est le code postal.
        r"loyer(?:(?!demande)[^\d]){0,20}(?!\s*12\d\d\s+[a-zà-ÿ])([\d'’\s]{3,})",
    ]
    for pat in patterns_monthly:
        m = re.search(pat, t, re.I)
        if m:
            val = _extract_number(m.group(1))
            if val and 300 <= val <= 100000:
                return val

    # --- Montant seul avec CHF (pas de /m²) ---
    # Éviter les prix/m²/an qui ont "m2" ou "m²" dans les 30 chars suivants
    m = re.search(r"chf\s*([\d'’\s]{3,})", t)
    if m:
        # Vérifier que ce n'est pas un prix/m² : l'unité doit SUIVRE le montant.
        # Chercher "m2" n'importe où dans les 30 caractères suivants écartait
        # "CHF 1'095.- Dépôt de 138 m²" et laissait le prix inconnu.
        context_after = t[m.end():m.end()+30]
        if not re.match(r"[.\-–\d\s]*(?:/|par|le|au|chf)?\s*m\s*[²2]", context_after):
            val = _extract_number(m.group(1))
            if val and 300 <= val <= 100000:
                return val

    return None

def parse_price_m2_month(text: str | None) -> float | None:
    """Extrait CHF/m²/mois depuis le texte (fréquent pour les arcades/dépôts,
    distinct de CHF/m²/an — voir compute_monthly_rent)."""
    if not text:
        return None
    t = normalize(text)
    cents = r"(?:[.,]\d{2}|[.\-–]{1,3})?"  # ".-", ".–" ou ".00"
    patterns = [
        rf"chf\s*([\d'’\s]+){cents}\s*/?\s*m\s*[²2²]\s*/?\s*(?:mois|month|mo\.?)",
        rf"([\d'’\s]+)\s*chf\s*/?\s*m\s*[²2²]\s*/?\s*(?:mois|month)",
        rf"([\d'’\s]+)\s*/?\s*m\s*[²2²]\s*/?\s*(?:mois|month)",
    ]
    for pat in patterns:
        m = re.search(pat, t)
        if m:
            val = _extract_number(m.group(1))
            if val and 5 <= val <= 500:
                return float(val)
    return None

def parse_price_m2_year(text: str | None) -> float | None:
    """Extrait CHF/m²/an depuis le texte."""
    if not text:
        return None
    t = normalize(text)
    cents = r"(?:[.,]\d{2}|[.\-–]{1,3})?"  # ".-", ".–" ou ".00"
    patterns = [
        rf"chf\s*([\d'’\s]+){cents}\s*/?\s*m\s*[²2²]\s*/?\s*(?:an|year|yr)",
        rf"([\d'’\s]+)\s*chf\s*/?\s*m\s*[²2²]\s*/?\s*(?:an|year)",
        rf"([\d'’\s]+)\s*/?\s*m\s*[²2²]\s*/?\s*(?:an|year|yr)",
    ]
    for pat in patterns:
        m = re.search(pat, t)
        if m:
            val = _extract_number(m.group(1))
            if val and 50 <= val <= 5000:
                return float(val)
    return None

def parse_price_year(text: str | None) -> int | None:
    """Extrait CHF/an (sans /m²)."""
    if not text:
        return None
    t = normalize(text)
    cents = r"(?:[.,]\d{2}|[.\-–]{1,3})?"  # ".-", ".–" ou ".00"
    m = re.search(rf"chf\s*([\d'’\s]+){cents}\s*/?\s*(?:an|year|yr)(?!\s*/?\s*m)", t)
    if m:
        val = _extract_number(m.group(1))
        if val and 1000 <= val <= 2000000:
            return val
    return None

def compute_monthly_rent(text: str | None, surface_m2: float | None = None) -> int | None:
    """
    Retourne le loyer mensuel en CHF, en normalisant depuis n'importe quelle unité.
    Priorité: CHF/mois > CHF/m²/mois * surface > CHF/an /12 > CHF/m²/an * surface /12
    """
    if not text:
        return None

    # 1. CHF/mois direct
    monthly = parse_price_chf_month(text)
    if monthly:
        return monthly

    # 2. CHF/m²/mois * surface (courant pour arcades/dépôts)
    m2_month = parse_price_m2_month(text)
    if m2_month and surface_m2:
        return int(m2_month * surface_m2)

    # 3. CHF/an → /12
    yearly = parse_price_year(text)
    if yearly:
        return yearly // 12

    # 4. CHF/m²/an * surface / 12
    m2_year = parse_price_m2_year(text)
    if m2_year and surface_m2:
        return int((m2_year * surface_m2) / 12)

    return None

def parse_surface_m2(text: str | None) -> float | None:
    if not text:
        return None
    t = normalize(text).replace(",", ".")
    # Le séparateur de milliers ' / ’ peut apparaître dans les grandes
    # surfaces (ex: "1'280 m2") ; sans le tolérer dans la capture, seule
    # la partie après l'apostrophe était lue (280 au lieu de 1280).
    patterns = [
        r"(\d[\d'’]{0,5}(?:\.\d+)?)\s*m\s*[²2²]",
        r"surface[^\d]{0,20}(\d[\d'’]{1,4}(?:\.\d+)?)",
        r"(\d[\d'’]{1,4}(?:\.\d+)?)\s*m2",
    ]
    for pat in patterns:
        m = re.search(pat, t)
        if m:
            raw = m.group(1).replace("'", "").replace("’", "")
            try:
                val = float(raw)
                if 1 <= val <= 10000:
                    return val
            except ValueError:
                continue
    return None

def mentions_district(text: str | None, district: str) -> bool:
    """Vrai si le quartier est cité en mot entier.

    Une simple recherche de sous-chaîne trouvait "rive" dans "arrivée". Et
    "rive droite"/"rive gauche" désignent une moitié de la ville, pas le
    quartier de Rive.
    """
    pattern = re.escape(normalize(district)).replace(r"\-", r"[\s\-]")
    suffix = r"(?![\s\-]*(?:droite|gauche))" if normalize(district) in ("rive", "rives") else ""
    return re.search(rf"(?<!\w){pattern}(?!\w){suffix}", normalize(text)) is not None

def find_npa(text: str | None, url: str | None = None) -> str | None:
    """Code postal genevois dans le texte ("1204 Genève"), sinon dans l'adresse
    de la page ("/bureaux/1202/rue-...", "/geneve-15-1201/", naef et moservernet)."""
    m = re.search(r"(?<![\d'’.])(12[0-9]{2})(?=\s+[a-z])(?!\s*(?:m2|m 2|chf))", normalize(text))
    if m:
        return m.group(1)
    m = re.search(r"(?:/|-)(12[0-9]{2})(?=/|-gen|-car|-les-aca)", url or "")
    return m.group(1) if m else None

def detect_district(text: str | None, url: str | None = None) -> str | None:
    # « Rue de Carouge 57, 1205 » est à Plainpalais, pas à Carouge.
    text = re.sub(r"\b(rue|route|rte|place) de carouge\b", r"\1", text or "", flags=re.I)
    for district in DISTRICTS:
        if mentions_district(text, district):
            return district
    npa = find_npa(text, url)
    if npa:
        return NPA_TO_DISTRICT.get(npa)
    for alias, district in DISTRICT_ALIASES.items():
        if mentions_district(text, alias):
            return district
    return None

def extract_possible_changing_room(text: str | None, keywords: list[str]) -> bool:
    t = normalize(text)
    return any(normalize(word) in t for word in keywords)

# Types de biens couramment distingués sur les sites sources (titres du
# type "Arcade 12 m2", "Dépôt 13m2 Servette", "Bureaux 58 m2"...). Ordre du
# plus spécifique au plus générique : un titre contenant "dépôt" ne doit pas
# être classé "Local commercial" juste parce que ce dernier mot apparaît
# aussi ailleurs dans le texte.
PROPERTY_TYPES = ["Dépôt", "Arcade", "Atelier", "Industriel", "Bureau", "Local commercial"]

_PROPERTY_TYPE_KEYWORDS = {
    "Dépôt": ["depot", "dépôt", "entrepot", "entrepôt"],
    "Arcade": ["arcade"],
    "Atelier": ["atelier"],
    "Industriel": ["industriel"],
    "Bureau": ["bureau"],
    "Local commercial": ["local commercial", "commerce", "commercial"],
}


def detect_property_type(text: str | None) -> str | None:
    t = normalize(text)
    for label in PROPERTY_TYPES:
        if any(normalize(kw) in t for kw in _PROPERTY_TYPE_KEYWORDS[label]):
            return label
    return None
