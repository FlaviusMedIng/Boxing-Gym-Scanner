from __future__ import annotations
from pathlib import Path
from filters.gym_filter import matches_criteria
from monitoring import source_health
from notifier.email_notifier import send_email
from notifier.telegram_notifier import send_telegram
from scoring.gym_score import compute_score
from scrapers import build_scrapers
from storage.database import Database
from storage.excel_export import export_all
from storage.site_generator import generate_site, generate_criteria_page
from utils.config import load_config
from utils.dedupe import find_duplicates
from utils.logger import get_logger
from utils.nature import is_takeover
from utils.pricing import per_m2_year
import hashlib
import os

def make_id(listing: dict) -> str:
    """Génère un ID stable basé sur l'URL."""
    url = listing.get("url") or ""
    return hashlib.md5(url.encode()).hexdigest()

def format_listing_message(listing: dict) -> str:
    return (
        f"[{listing['site']}] {listing['title']}\n"
        f"Loyer: {listing.get('price_chf') or 'N/A'} CHF/mois\n"
        f"Surface: {listing.get('surface_m2') or 'N/A'} m²\n"
        f"Prix au m²: {per_m2_year(listing.get('price_chf'), listing.get('surface_m2')) or 'N/A'} CHF/m²/an\n"
        f"Score: {listing.get('score', 0)}\n"
        + ("Commerce à reprendre (prix de reprise à demander)\n" if is_takeover(listing) else "") +
        f"Lien: {listing['url']}"
    )

def main() -> int:
    config = load_config("config.yaml")
    logger = get_logger(config["output"]["log_path"])
    Path("data").mkdir(exist_ok=True)

    db = Database(config["output"]["sqlite_path"])
    db.init_db()

    scrapers = build_scrapers(config, logger)
    all_raw: list[dict] = []
    counts: dict[str, int] = {}
    for scraper in scrapers:
        counts[scraper.name] = 0
        try:
            logger.info("Running scraper: %s", scraper.name)
            items = scraper.scrape()
            logger.info("%s returned %s listings", scraper.name, len(items))
            counts[scraper.name] = len(items)
            all_raw.extend(items)
        except Exception as exc:
            logger.exception("Scraper %s failed: %s", scraper.name, exc)

    processed: list[dict] = []
    new_listings: list[dict] = []
    changed_listings: list[dict] = []
    seen_ids: set[str] = set()

    for listing in all_raw:
        # Ignorer les listings sans URL
        if not listing.get("url"):
            logger.warning("Listing sans URL ignoré: %s", listing)
            continue

        # Générer l'ID depuis l'URL si absent
        if not listing.get("id"):
            listing["id"] = make_id(listing)

        if listing["id"] in seen_ids:
            continue
        seen_ids.add(listing["id"])

        listing["score"] = compute_score(listing, config)
        listing["matches"] = matches_criteria(listing, config)

        processed.append(listing)

    # Même local sur plusieurs sites : on n'en garde (et n'en signale) qu'un.
    duplicates = find_duplicates([x for x in processed if x["matches"]], db.matching_ids())
    logger.info("Doublons entre sites écartés : %s", len(duplicates))

    for listing in processed:
        if listing["id"] in duplicates:
            listing["matches"] = False
        change_type = db.upsert_listing(listing)
        if listing["matches"]:
            if change_type == "new":
                new_listings.append(listing)
            elif change_type == "changed":
                changed_listings.append(listing)

    partial = db.incomplete_sites(counts)
    for site in sorted(partial):
        logger.warning("Lecture incomplète : %s (%s annonces)", site, counts[site])
    db.mark_missing_as_removed(seen_ids, partial)
    db.save_duplicates(duplicates)
    logger.info("Annonces retirées effacées de la base : %s", db.purge_removed())

    silent_sources = source_health.record_run(
        db.conn, counts, config["runtime"].get("silent_source_runs", source_health.DEFAULT_THRESHOLD)
    )
    for source in silent_sources:
        logger.warning("Source muette : %s (%s passages à 0)", source["site"], source["zero_streak"])
    export_all(processed, db, config)
    site_path = config["output"].get("site_path", "docs/index.html")
    generate_site(db, config, site_path)

    criteria_page_path = config["output"].get("criteria_page_path", "docs/criteria.html")
    worker_url = config["output"].get("criteria_worker_url", "")
    generate_criteria_page(config, criteria_page_path, worker_url)

    site_url = (config["output"].get("site_url") or "").rstrip("/")
    edit_token = os.getenv("CRITERIA_EDIT_TOKEN", "")
    criteria_url = f"{site_url}/criteria.html?key={edit_token}" if edit_token else f"{site_url}/criteria.html"

    logger.info(
        "Run complete. Total scraped=%s | processed=%s | new=%s | changed=%s",
        len(all_raw), len(processed), len(new_listings), len(changed_listings)
    )

    if silent_sources:
        alert = source_health.format_alert(silent_sources)
        if config["notifications"].get("telegram_enabled", False):
            send_telegram(alert, logger)
        if config["notifications"].get("email_enabled", False):
            send_email(subject="Scanner de locaux - source muette", body=alert, logger=logger)

    # Notification déclenchée uniquement par de VRAIES nouvelles annonces —
    # une annonce modifiée (prix, etc.) sans nouvelle annonce ce jour-là ne
    # déclenche plus rien (demandé par le user le 2026-08-30, pour un scan
    # quotidien plutôt que toutes les 3h : les changements seuls sont encore
    # suivis en base/sur le site, juste plus notifiés par message).
    if new_listings:
        # Les mieux notées d'abord : le message n'en montre que 10.
        new_listings.sort(key=lambda x: x["score"], reverse=True)
        joined_message = (
            f"{len(new_listings)} nouvelle(s) annonce(s), les 10 mieux notées :\n\n" +
            "\n\n".join(format_listing_message(x) for x in new_listings[:10])
        )

        if site_url:
            links_footer = (
                f"\n\n---\n\nVoir toutes les annonces: {site_url}/"
                f"\nModifier les criteres de recherche: {criteria_url}"
            )
        else:
            links_footer = ""

        if config["notifications"].get("telegram_enabled", False):
            # Le message Telegram est limité à 4000 caractères (voir
            # send_telegram) : on tronque la partie annonces pour garder les
            # liens intacts plutôt que de risquer de les couper.
            max_listings_len = 4000 - len(links_footer)
            telegram_message = joined_message[:max_listings_len] + links_footer
            send_telegram(telegram_message, logger)
        if config["notifications"].get("email_enabled", False):
            send_email(
                subject="Geneva Gym Scanner - nouvelles annonces",
                body=(
                    joined_message
                    + "\n\nLe site complet (toutes les annonces, avec filtres) est joint à cet email."
                    + links_footer
                ),
                logger=logger,
                attachment_path=site_path,
            )
    else:
        logger.info("No new matching listings (changed_listings=%s, not notified).", len(changed_listings))

    return 0

if __name__ == "__main__":
    raise SystemExit(main())
