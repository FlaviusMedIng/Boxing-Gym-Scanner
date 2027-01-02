"""Régénère utils/rues_geneve.json (rue -> code postal), à lancer à la main.

Source : données ouvertes de swisstopo. Le répertoire officiel des rues (6 Mo)
donne les codes postaux de chaque rue ; pour les ~80 rues qui en traversent
plusieurs, l'API publique donne le code postal de chaque numéro.
https://data.geo.admin.ch/ch.swisstopo.amtliches-strassenverzeichnis/amtliches-strassenverzeichnis_ch/amtliches-strassenverzeichnis_ch_2056.csv.zip

Usage : python scripts/build_streets.py <chemin du zip>
"""
import csv
import io
import json
import re
import sys
import time
import zipfile
from collections import defaultdict
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from utils.parser import _STREETS_FILE, street_name  # noqa: E402

API = "https://api3.geo.admin.ch/rest/services/api/MapServer/find"
TOWNS = ("Genève", "Carouge (GE)")


def spans(numbers: set[int], others: set[int]) -> str:
    """Suites de numéros du même côté de la rue, sans englober un autre code postal."""
    out = []
    for parity in (0, 1):
        side = sorted(n for n in numbers if n % 2 == parity)
        foreign = sorted(n for n in others if n % 2 == parity)
        start = previous = None
        for n in side:
            if start is None:
                start = n
            elif any(previous < x < n for x in foreign):
                out.append((start, previous))
                start = n
            previous = n
        if start is not None:
            out.append((start, previous))
    return " ".join(f"{a}-{b}" if a != b else str(a) for a, b in sorted(out))


def numbers_by_npa(street_id: str) -> dict[str, set[int]]:
    # Par identifiant de rue : par nom, l'API s'arrête à 201 réponses, et il y a
    # une « Rue de Lausanne » dans tout le pays.
    response = requests.get(API, timeout=60, params={
        "layer": "ch.swisstopo.amtliches-gebaeudeadressverzeichnis", "searchField": "str_esid",
        "searchText": street_id, "contains": "false", "returnGeometry": "false"})
    response.raise_for_status()
    found: dict[str, set[int]] = defaultdict(set)
    for item in response.json()["results"]:
        address = item["attributes"]
        number = re.match(r"\d+", address["adr_number"] or "")
        if number and address["com_name"] in TOWNS:
            found[address["zip_label"][:4]].add(int(number.group(0)))
    return found


def build(rows) -> dict:
    result = {}
    for row in rows:
        if row["COM_CANTON"] != "GE" or row["COM_NAME"] not in TOWNS:
            continue
        name, zips = street_name(row["STN_LABEL"]), sorted({z.strip()[:4] for z in row["ZIP_LABEL"].split(",")})
        if len(zips) == 1:
            result[name] = zips[0]
            continue
        time.sleep(0.5)
        numbers = numbers_by_npa(row["STR_ESID"])
        if len(numbers) == 1:
            result[name] = next(iter(numbers))
        elif numbers:
            result[name] = {z: spans(n, set().union(*(o for k, o in numbers.items() if k != z)) - n)
                            for z, n in sorted(numbers.items())}
    return dict(sorted(result.items()))


if __name__ == "__main__":
    with zipfile.ZipFile(sys.argv[1]) as archive:
        name = next(n for n in archive.namelist() if n.endswith(".csv"))
        with archive.open(name) as raw:
            result = build(csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig"), delimiter=";"))
    _STREETS_FILE.write_text(json.dumps(result, ensure_ascii=False, indent=0), encoding="utf-8")
    print(len(result), "rues")
