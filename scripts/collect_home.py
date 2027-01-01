"""Lit depuis ce PC les sites qui refusent GitHub (`home: true` dans config.yaml).

    python scripts/collect_home.py            # lit et envoie sur GitHub
    python scripts/collect_home.py --dry-run  # lit seulement, n'envoie rien

L'envoi passe par l'API GitHub (`gh`) : le dossier git local n'est pas touché.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from scrapers import build_home_scrapers  # noqa: E402
from utils.config import load_config  # noqa: E402

API = "repos/FlaviusMedIng/Boxing-Gym-Scanner/contents/data/home_sources.json"


def merge(previous: dict, collected: dict[str, list[dict]], now: str) -> dict:
    """Un site qui n'a rien renvoyé garde sa dernière bonne lecture."""
    return previous | {
        site: {"collected_at": now, "listings": listings} for site, listings in collected.items() if listings
    }


def gh(*args: str, stdin: str | None = None) -> dict:
    out = subprocess.run(["gh", "api", *args], input=stdin, capture_output=True, text=True, encoding="utf-8")
    if out.returncode:
        raise RuntimeError(out.stderr.strip())
    return json.loads(out.stdout)


def read_site(scraper, log) -> list[dict]:
    try:
        return scraper.scrape()
    except Exception as exc:
        log.error("%s : échec (%s)", scraper.name, exc)
        return []


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    log = logging.getLogger("collect_home")
    scrapers = build_home_scrapers(load_config("config.yaml"), log)
    with ThreadPoolExecutor() as pool:  # un fil par site : chacun garde son délai
        results = list(pool.map(lambda s: read_site(s, log), scrapers))
    collected = {s.name: r for s, r in zip(scrapers, results)}
    for site, listings in collected.items():
        log.info("%s : %s annonces", site, len(listings))
    if "--dry-run" in sys.argv:
        return 0
    if not any(collected.values()):
        log.error("Rien lu : rien envoyé")
        return 1
    try:
        remote = gh(API)
        previous = json.loads(base64.b64decode(gh(f"repos/FlaviusMedIng/Boxing-Gym-Scanner/git/blobs/{remote['sha']}")["content"]))
    except RuntimeError as exc:
        if "404" not in str(exc):
            raise
        remote, previous = {}, {}
    data = merge(previous, collected, datetime.now(timezone.utc).isoformat(timespec="seconds"))
    body = {
        "message": "Annonces lues depuis le PC [skip ci]",
        "content": base64.b64encode(json.dumps(data, ensure_ascii=False, indent=0).encode()).decode(),
    }
    if remote:
        body["sha"] = remote["sha"]
    gh("-X", "PUT", API, "--input", "-", stdin=json.dumps(body))
    log.info("Envoyé sur GitHub")
    return 0 if all(collected.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
