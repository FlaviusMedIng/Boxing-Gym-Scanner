"""Alerte « source muette ».

Un scraper cassé ne plante pas : il rend 0 annonce, et personne ne le voit
(netimmo.ch muet du 17.11 au 31.12.2026, acheter-louer.ch depuis le
28.08.2026). On compte donc, par source, les passages consécutifs à 0.

L'état est dans la table `source_health` de data/listings.db : ce fichier est
commité à chaque passage par GitHub Actions, c'est donc la seule mémoire
conservée d'un passage à l'autre.
"""
from __future__ import annotations

DEFAULT_THRESHOLD = 3


def init_table(conn) -> None:
    conn.execute('''
        CREATE TABLE IF NOT EXISTS source_health (
            site            TEXT PRIMARY KEY,
            last_count      INTEGER NOT NULL DEFAULT 0,
            zero_streak     INTEGER NOT NULL DEFAULT 0,
            ever_nonzero    INTEGER NOT NULL DEFAULT 0,
            last_nonzero_at TEXT,
            alerted         INTEGER NOT NULL DEFAULT 0
        )
    ''')
    conn.commit()


def record_run(conn, counts: dict[str, int], threshold: int = DEFAULT_THRESHOLD) -> list[dict]:
    """Enregistre le nombre d'annonces de chaque source activée pour ce
    passage et retourne les sources à signaler maintenant.

    Une source n'est signalée que si elle a déjà rendu des annonces, et une
    seule fois par panne : l'alerte se réarme quand elle en rend à nouveau.
    """
    threshold = max(1, int(threshold))
    init_table(conn)
    to_alert: list[dict] = []
    for site, count in counts.items():
        row = conn.execute(
            "SELECT zero_streak, ever_nonzero, last_nonzero_at, alerted "
            "FROM source_health WHERE site = ?", (site,)
        ).fetchone()
        if row is None:
            # Première fois qu'on suit cette source : son passé est dans
            # l'historique des annonces.
            last_seen = conn.execute(
                "SELECT MAX(last_seen_at) FROM listings WHERE site = ?", (site,)
            ).fetchone()[0]
            streak, ever, last_nonzero, alerted = 0, int(bool(last_seen)), last_seen, 0
        else:
            streak, ever, last_nonzero, alerted = tuple(row)

        if count > 0:
            conn.execute('''
                INSERT INTO source_health (site, last_count, zero_streak, ever_nonzero, last_nonzero_at, alerted)
                VALUES (?, ?, 0, 1, CURRENT_TIMESTAMP, 0)
                ON CONFLICT(site) DO UPDATE SET
                    last_count=excluded.last_count, zero_streak=0, ever_nonzero=1,
                    last_nonzero_at=CURRENT_TIMESTAMP, alerted=0
            ''', (site, count))
            continue

        streak += 1
        if ever and not alerted and streak >= threshold:
            alerted = 1
            to_alert.append({"site": site, "zero_streak": streak, "last_nonzero_at": last_nonzero})
        conn.execute('''
            INSERT INTO source_health (site, last_count, zero_streak, ever_nonzero, last_nonzero_at, alerted)
            VALUES (?, 0, ?, ?, ?, ?)
            ON CONFLICT(site) DO UPDATE SET
                last_count=0, zero_streak=excluded.zero_streak, alerted=excluded.alerted
        ''', (site, streak, ever, last_nonzero, alerted))
    conn.commit()
    return to_alert


def format_alert(sources: list[dict]) -> str:
    lines = ["Scanner de locaux : source(s) muette(s)", ""]
    for s in sources:
        since = (s.get("last_nonzero_at") or "date inconnue")[:10]
        lines.append(
            f"- {s['site']} : 0 annonce depuis {s['zero_streak']} passages "
            f"(dernières annonces le {since})"
        )
    lines += ["", "Le site a sans doute changé ou bloque le scanner. "
                  "Les autres sources continuent. Une seule alerte par panne."]
    return "\n".join(lines)
