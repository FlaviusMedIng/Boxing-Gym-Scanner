"""Sites qui refusent les serveurs de GitHub, lus depuis un PC à Genève.

scripts/collect_home.py les lit sur le PC et dépose les annonces dans
data/home_sources.json. Le scan de GitHub reprend ensuite ce fichier.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

HOME_FILE = Path("data/home_sources.json")
MAX_AGE = timedelta(days=7)


class HomeSource:
    def __init__(self, name: str, logger, path: Path = HOME_FILE):
        self.name, self.logger, self.path = name, logger, path

    def scrape(self) -> list[dict]:
        entry = json.loads(self.path.read_text(encoding="utf-8"))[self.name]
        age = datetime.now(timezone.utc) - datetime.fromisoformat(entry["collected_at"])
        # Trop vieux : mieux vaut 0 (donc l'alerte « source muette ») que des
        # annonces périmées présentées comme actives.
        if age > MAX_AGE:
            raise RuntimeError(f"{self.name} : dernière lecture depuis le PC il y a {age.days} jours")
        self.logger.info("%s : lu depuis le PC le %s", self.name, entry["collected_at"][:16])
        return entry["listings"]
