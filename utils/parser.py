from __future__ import annotations
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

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
    "Bastions": "Plainpalais", "Quartier des Banques": "Rive", "Saint-Jean": "Charmilles",
    "Balexert": "Petit-Saconnex",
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

# Un montant, et un seul : « 1'500 1205 Genève » s'arrête à 1'500, et
# « CHF 980 65 m² » à 980. Avec [\d\s]+, les deux nombres se collaient.
_NUM = r"(\d{1,3}(?:['’ ]\d{3})+(?!\d|['’]|\s*m\s?[²2])|\d+)"
_CENTS = r"(?:[.,]\d{2}|[.\-–]{1,3})?"  # ".-", ".–" ou ".00"
# Ce qui suit un montant qui n'est PAS un loyer mensuel.
_OTHER_UNIT = r"(?!\d|['’]\d)(?![.,\-–\d]*\s*(?:chf\s*)?(?:/|par|le|au)?\s*(?:m\s*[²2]|an\b|annee|annuel|p\.?\s?a\b))"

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
    cents = _CENTS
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
        rf"chf\s*{_NUM}{cents}\s*/?\s*(?:mois|month|mo\b)",
        rf"{_NUM}{cents}\s*chf\s*/?\s*(?:mois|month)",
        # Le montant doit suivre « loyer » de près : « Loyer sur demande Arcade
        # 1202 Genève » donnait 1202, « Loyer annuel 24'000 » 24'000 par mois.
        rf"loyer\s*(?:mensuel|net|brut)?\s*:?\s*(?:de\s*)?(?:chf|frs?\.?)?\s*{_NUM}{_OTHER_UNIT}",
        # Montant seul : l'unité qui suit ne doit être ni le m² ni l'année.
        # "CHF 600.-/an" (dépôt de la Rue de Carouge) donnait 600 par mois.
        rf"(?<!annuel )(?<!annuel: )(?<!annuel : )chf\s*{_NUM}{_OTHER_UNIT}",
    ]
    for pat in patterns_monthly:
        for m in re.finditer(pat, t):
            val = _extract_number(m.group(1))
            # « Loyer 2027 », « loyer 1205 Genève » : année ou code postal.
            if "chf" not in m.group(0) and (_NPA.match(t, m.start(1)) or re.match(r"20[12]\d\b", m.group(1))):
                continue
            if val and 300 <= val <= 100000:
                return val

    return None

def parse_price_m2_month(text: str | None) -> float | None:
    """Extrait CHF/m²/mois depuis le texte (fréquent pour les arcades/dépôts,
    distinct de CHF/m²/an — voir compute_monthly_rent)."""
    if not text:
        return None
    t = normalize(text)
    cents = _CENTS
    patterns = [
        rf"chf\s*{_NUM}{cents}\s*/?\s*m\s*[²2²]\s*/?\s*(?:mois|month|mo\.?)",
        rf"{_NUM}\s*chf\s*/?\s*m\s*[²2²]\s*/?\s*(?:mois|month)",
        rf"{_NUM}\s*/?\s*m\s*[²2²]\s*/?\s*(?:mois|month)",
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
    cents = _CENTS
    patterns = [
        rf"chf\s*{_NUM}{cents}\s*/?\s*m\s*[²2²]\s*/?\s*(?:an|year|yr)",
        rf"{_NUM}\s*chf\s*/?\s*m\s*[²2²]\s*/?\s*(?:an|year)",
        rf"{_NUM}\s*/?\s*m\s*[²2²]\s*/?\s*(?:an|year|yr)",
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
    cents = _CENTS
    unit = r"(?:(?:/|par)?\s*(?:an|annee|annuel|year|yr)\b|p\.?\s?a\b)"
    for pat in (
        rf"(?:chf|\bfrs?\.?)\s*{_NUM}{cents}\s*{unit}",
        rf"(?<![\d'’.]){_NUM}{cents}\s*(?:chf|frs?\.?)\s*{unit}",
        rf"loyer annuel\s*(?:net|brut)?\s*:?\s*(?:chf|frs?\.?)?\s*{_NUM}(?!\d|['’]\d)(?!{cents}\s*/?\s*m\s*[²2])",
    ):
        m = re.search(pat, t)
        val = _extract_number(m.group(1)) if m else None
        if val and 120 <= val <= 2000000:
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
        return round(m2_month * surface_m2)

    # 3. CHF/an → /12
    yearly = parse_price_year(text)
    if yearly:
        return round(yearly / 12)

    # 4. CHF/m²/an * surface / 12
    m2_year = parse_price_m2_year(text)
    if m2_year and surface_m2:
        return round(m2_year * surface_m2 / 12)

    return None

def parse_surface_m2(text: str | None) -> float | None:
    if not text:
        return None
    t = normalize(text).replace(",", ".")
    # Le séparateur de milliers ' / ’ peut apparaître dans les grandes
    # surfaces (ex: "1'280 m2") ; sans le tolérer dans la capture, seule
    # la partie après l'apostrophe était lue (280 au lieu de 1280).
    patterns = [
        # "Prix sur demande CHF 1'485 m² / an" : un prix au m², pas 1485 m².
        r"(?<![\d'’.])(?<!chf )(\d[\d'’]{0,5}(?:\.\d+)?)\s*m\s*[²2](?!\d)(?!\s*/?\s*(?:an|mois|par)\b)",
        r"surface[^\d]{0,20}(\d[\d'’]{1,4}(?:\.\d+)?)",
    ]
    for pat in patterns:
        m = re.search(pat, t)
        if m:
            if _NPA.match(t, m.start(1)) or re.match(r"20[12]\d\b", m.group(1)):
                continue  # « surface à louer 1205 Genève », « surface dès 2027 »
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

# Codes postaux du canton. « 1250 charges » n'en est pas un.
_NPA = re.compile(
    r"(?<![\d'’.])(12(?:0[0-9]|1[2-9]|2[02-9]|3[0-9]|4[1-8]|5[1-8]|8[13-9]|9[0-8]))"
    r"(?=\s+[a-z])(?!\s*(?:m2|m 2|chf|francs?|frs?|charges?|par|net|brut|mois|personnes?|pieces?)\b)"
)

# Quartiers que l'on peut trouver sous chaque code postal. « Proche Carouge,
# 1205 Genève » n'est pas à Carouge ; « Jonction, 1205 Genève » est bien à la
# Jonction. Code postal absent d'ici (1212, 1217...) : hors des quartiers.
NPA_DISTRICTS = {
    "1200": set(DISTRICTS),
    "1201": {"Cornavin", "Pâquis", "Grottes", "Servette"},
    "1202": {"Pâquis", "Servette", "Grottes", "Cornavin", "Petit-Saconnex"},
    "1203": {"Charmilles", "Servette"},
    "1204": {"Rive", "Rives", "Plainpalais", "Jonction", "Eaux-Vives"},
    "1205": {"Plainpalais", "Jonction", "Champel", "Acacias"},
    "1206": {"Champel", "Plainpalais", "Eaux-Vives"},
    "1207": {"Eaux-Vives", "Rive", "Rives"},
    "1208": {"Eaux-Vives", "Champel"},
    "1209": {"Petit-Saconnex", "Servette", "Charmilles"},
    "1227": {"Carouge", "Acacias"},
}
NPA_TO_DISTRICT["1227"] = "Carouge"


# Rues de Genève et Carouge (répertoire officiel des adresses, swisstopo) :
# {"rue lyon": "1203"} ou, si la rue traverse plusieurs codes postaux,
# {"rue lyon": {"1201": "1-31", "1203": "33-120 124"}}. Voir scripts/build_streets.py.
_STREETS_FILE = Path(__file__).with_name("rues_geneve.json")
_STREET_TYPES = {"av": "avenue", "bd": "boulevard", "bld": "boulevard", "rte": "route", "ch": "chemin", "pl": "place",
                 "prom": "promenade", "sq": "square", "crs": "cours"}
_SMALL_WORDS = {"de", "du", "des", "la", "le", "les", "l", "d", "a", "au", "aux", "en"}
_TYPES = (r"rue|avenue|av|boulevard|bd|bld|route|rte|chemin|ch|place|pl|quai|cours|passage|promenade|prom|ruelle|rond point"
          r"|square|sq|parc|esplanade|impasse|sentier|cite|galerie|terrasse|rampe|cour")
# Le texte situe l'annonce ailleurs : « Lancy, Route de Chancy 59 ».
_ELSEWHERE = re.compile(
    r"\b(plan les ouates|lancy|vernier|meyrin|onex|thonex|chene (?:bourg|bougeries)|chatelaine|versoix|bernex|satigny"
    r"|cologny|veyrier|troinex|perly|confignon|grand saconnex|bellevue|vesenaz|puplinge|nyon|lausanne|vevey|gland)\b(?! \d)"
)


def street_name(value: str) -> str:
    """"Avenue d'Aïre", "av. d'Aire" -> "avenue aire"."""
    words = re.sub(r"[^a-z0-9]+", " ", normalize(value)).split()
    if words and words[0] in _STREET_TYPES:
        words[0] = _STREET_TYPES[words[0]]
    return " ".join(w for w in words if w not in _SMALL_WORDS)


@lru_cache(maxsize=1)
def _streets() -> dict:
    return json.loads(_STREETS_FILE.read_text(encoding="utf-8"))


def npa_from_street(text: str | None) -> str | None:
    """Code postal déduit de la rue, pour « Genève, Rue de Lyon 109 ».

    None si la rue est inconnue, si elle traverse plusieurs codes postaux et
    que le numéro manque, ou si le texte nomme une autre commune.
    """
    plain = re.sub(r"[^a-z0-9]+", " ", normalize(text))
    if not re.search(r"\b(geneve|geneva|carouge|acacias)\b", plain):
        return None
    streets = _streets()
    # « 86, rue du Rhône » et « La Voie-Creuse 14 » existent aussi.
    for m in re.finditer(rf"(?:\b(\d{{1,3}}) )?\b((?:{_TYPES}|la) (?:[a-z0-9]+ ?){{1,7}})", plain):
        if _ELSEWHERE.search(plain[:m.start()] + " " + plain[m.end():]) :
            continue
        words = m.group(2).split()
        for end in range(len(words), 1, -1):
            zips = streets.get(street_name(" ".join(words[:end])))
            if not zips:
                continue
            if isinstance(zips, str):
                return zips
            after = words[end] if end < len(words) else ""
            if words[end + 1:end + 2] and re.fullmatch(r"m2?", words[end + 1]):
                after = ""  # « Rue de Lausanne 32 m 2 » : une surface
            number = re.match(r"\d{1,3}", after) or re.match(r"\d{1,3}", m.group(1) or "")
            if number:
                n = int(number.group(0))
                for npa, spans in zips.items():
                    for span in spans.split():
                        low, _, high = span.partition("-")
                        if int(low) <= n <= int(high or low) and (n - int(low)) % 2 == 0:
                            return npa
            return None
    return None


def find_npa(text: str | None, url: str | None = None) -> str | None:
    """Code postal genevois dans le texte ("1204 Genève"), sinon dans l'adresse
    de la page ("/bureaux/1202/rue-...", "/geneve-15-1201/", naef et moservernet),
    sinon d'après la rue ("Genève, Rue de Lyon 109" = 1203)."""
    m = _NPA.search(normalize(text))
    if m:
        return m.group(1)
    m = re.search(r"(?:/|-)(12[0-9]{2})(?=/|-gen|-car|-les-aca)", url or "")
    return m.group(1) if m else npa_from_street(text)

def find_districts(text: str | None, url: str | None = None) -> list[str]:
    """Quartiers de l'annonce, le plus sûr d'abord. Un quartier cité mais
    impossible sous le code postal (agence « X Carouge », « proche de
    Carouge ») est ignoré."""
    npa = find_npa(text, url)
    # Un nom de rue n'est pas un quartier : « Rue de Carouge 57 » est à
    # Plainpalais, « Rue des Pâquis » est bien aux Pâquis.
    text = re.sub(r"\b(rue|route|rte|place|pl\.?) de carouge\b", r"\1", text or "", flags=re.I)
    named = [d for d in DISTRICTS if mentions_district(text, d)]
    if npa:
        possible = NPA_DISTRICTS.get(npa, set())
        by_npa = NPA_TO_DISTRICT.get(npa)
        return [d for d in named if d in possible] or ([by_npa] if by_npa else [])
    return named or [d for alias, d in DISTRICT_ALIASES.items() if mentions_district(text, alias)][:1]

def detect_district(text: str | None, url: str | None = None) -> str | None:
    return next(iter(find_districts(text, url)), None)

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
