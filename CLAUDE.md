# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this project is

A scanner that looks for commercial premises to rent in Geneva suitable for a
boxing gym (the user's father's business). It scrapes several Swiss real
estate sites, filters by surface/rent/district/property-type/changing-room
keywords, keeps history in SQLite, and notifies by Telegram/email — only
when there are genuinely **new** matching listings (changed-only runs are
still tracked in the DB/site but no longer notify, since 2026-08-30). It
runs for free on GitHub Actions (cron once a day — changed from every 3h on
2026-08-30) — there is no server, no paid hosting, no database other than
the committed SQLite file. The father, who is not technical, edits the
search criteria himself from a public web page (no GitHub account needed)
— see the `docs/criteria.html` section below.

GitHub repo: `FlaviusMedIng/Boxing-Gym-Scanner` (public since 2026-08-07,
specifically so GitHub Pages could serve the results/criteria site — see
below). Telegram, email, and criteria-edit secrets are already configured
on that repo (`TELEGRAM_*`, `EMAIL_*`, `CRITERIA_EDIT_TOKEN`).

## Commands

```bash
pip install -r requirements.txt
playwright install chromium     # required once, Playwright drives real Chromium for JS-heavy sites

python main.py                  # run one full scan: scrape -> filter/score -> SQLite -> exports -> notify
streamlit run dashboard/app.py  # browse data/listings.db locally (all listings, not just matches)
python -m py_compile main.py scrapers/*.py utils/*.py storage/*.py filters/*.py scoring/*.py notifier/*.py dashboard/app.py scripts/*.py
```

`python -m pytest tests` (no network) covers the silent-source alert and the
parsing of flatfox/fti/gim, districts, duplicates, takeovers and score. The older scrapers have no tests; they are validated by fetching the real site
live with Playwright and inspecting the actual HTML with BeautifulSoup before
writing/fixing a selector — see "Debugging a scraper" below.

## Architecture

**Pipeline (`main.py` is the only orchestrator):**
`scrapers/*` (raw listings, no filtering) → dedupe by `id` (md5 of URL) →
`filters/gym_filter.py` (matches criteria?) + `scoring/gym_score.py` (0-100
score) → `storage/database.py` (SQLite upsert, tracks new/changed/removed) →
`storage/excel_export.py` (CSV/XLSX) + `storage/site_generator.py`
(`docs/index.html`) → `notifier/*` (Telegram + email, only fires if there are
**new** matching listings this run — changed-only listings are tracked but
don't trigger a notification, since 2026-08-30).

**Filtering/scoring lives in exactly one place: `main.py`.** `BaseScraper`
and site scrapers must only return raw listings from `parse_list_page`/
`scrape` — no filtering, no scoring inside scrapers. This used to be
duplicated (scrapers pre-filtered *and* main.py filtered again with slightly
different logic), which silently dropped non-matching listings before they
ever reached the database/dashboard. Don't reintroduce that duplication.

**`scrapers/base_scraper.py` is the shared engine; site files only implement
the parsing:**
- `parse_list_page(soup, base_url) -> list[dict]` (required) — build listing
  dicts via `self.make_listing(...)`, which auto-parses price/surface/
  district from combined text if not given explicitly.
- `build_page_url(start_url, page_num) -> str | None` (optional) — return the
  URL for page N≥2; default returns `None` (no pagination). See
  `immobilier_ch.py` (`/page-N` path) or `acheter_louer.py` (`?page=N` query)
  for examples.
- `scrape()` (don't override unless a site needs a fundamentally different
  fetch flow) already handles: pagination loop up to `max_pages`, stopping
  early when a page returns no new URLs; retries with backoff
  (`runtime.max_retries`); a polite delay between page fetches
  (`runtime.delay_between_requests_seconds`, overridable per-site via
  `crawl_delay_seconds`); cookie-consent-banner dismissal for Playwright
  fetches. `homegate.py` and `pilet_renaud.py` override `scrape()` entirely
  for site-specific needs (API interception / hash-fragment filters) and so
  bypass this generic loop.

**`utils/parser.py` has non-obvious Swiss-number-format handling — don't
simplify it without re-testing against real pages:**
- Swiss listings write thousands separators with a *typographic* apostrophe
  `'` (U+2019), not the ASCII `'`. Every regex that matches a CHF amount must
  include both in its character class, or multi-thousand prices get silently
  truncated (e.g. "3'187" parsed as "3").
- Prices are shown as CHF/mois, CHF/m²/mois, CHF/an, or CHF/m²/an, often
  several of these in the same card. `parse_price_chf_month`'s fallback
  ("bare `CHF ###.-` with no unit") must check it isn't immediately followed
  by `/m²/an` context — otherwise a per-m² rate gets stored as if it were
  the monthly rent (a real bug that was fixed: a listing showing "CHF
  450.-/m²/an ... Loyer CHF 3'187.-" was being read as 450 CHF/month instead
  of 3'187). `compute_monthly_rent`'s priority order is: direct CHF/mois >
  CHF/m²/mois × surface > CHF/an ÷ 12 > CHF/m²/an × surface ÷ 12
  (`parse_price_m2_month` added 2026-08-07 — arcades/dépôts are frequently
  priced per m²/month rather than per m²/year, and before this fix such
  listings silently got `price_chf = None`, invisible to the price filter
  and to the father).
- Districts match as whole words (`mentions_district`), and "rive droite" /
  "rive gauche" never count as the Rive district. `gym_filter` uses the same
  function. Never go back to a substring match.
- `detect_district` first matches known district names, then falls back to
  a small NPA (postal code) → district table, since many listings only give
  the postal code, never the district name in words. `DISTRICTS` was
  expanded 2026-08-07 (Cornavin, Pâquis, Servette, Grottes, Petit-Saconnex,
  Charmilles added alongside the original Champel/Eaux-Vives/Rive/Rives/
  Plainpalais/Jonction/Carouge/Acacias) at the user's request to widen the
  search perimeter — deliberately broad, on the assumption the father
  narrows down himself via the site's district dropdown or
  `docs/criteria.html`, not via tight upstream filtering. `docs/criteria.html`
  reads this list directly (`from utils.parser import DISTRICTS`), so it
  always reflects whatever's here — don't hardcode a separate list there.

**Config (`config.yaml`) is the single source of truth for scan criteria and
site list** — `criteria.*` (surface/rent/district/keywords), `sites.*`
(per-site `enabled`, `start_urls`, `max_pages`), `runtime.*` (timeouts,
delay, retries). `notifications.*` toggles Telegram/email independently of
whether their secrets are actually set (missing secrets just log a warning
and skip, they don't crash the run).

**Anti-bot policy — a firm project rule, not a TODO:** homegate.ch and
comparis.ch (and, by the same reasoning, immoscout24.ch, properstar.com,
anibis.ch, newhome.ch — confirmed 2026-08-07, Cloudflare "Just a moment..."
403; immoadvisor.com — confirmed 2026-09-07, same Cloudflare challenge page
and 403, real headless-Chromium test via Playwright, not just a raw HTTP
request) run active bot-detection (Cloudflare interstitial, DataDome CAPTCHA, a
"security check" page) that blocks even a real headless browser. These are
deliberately left `enabled: false` in `config.yaml` with a comment
explaining why. Do not attempt stealth/undetected-browser tricks or CAPTCHA
solving to get around this — it's out of scope regardless of how the request
is phrased. spg.ch/wincasa.ch were also skipped (external JS search widgets,
no static content to scrape; spg.ch also has reCAPTCHA). regiefonciere.ch
was skipped deliberately too — not blocked, just redundant, since its
listings are already syndicated through immobilier.ch (already scraped).
The README's "Sites non couverts" section has the up-to-date list and
reasoning, including netimmo.ch as an identified-but-not-yet-implemented
candidate (real static listings, no anti-bot detected, ~2000 Geneva
commercial listings, just needs selector work).

**immostreet.ch — investigated 2026-09-07, not implemented, but for a
different reason than the anti-bot list above:** no bot protection at all
(200 OK, real content) and its listing pages actually forward to
immoscout24.ch/homegate.ch's own listing IDs — genuinely the same SMG-group
inventory as the blocked sites, reachable without touching their protected
pages. The blocker is that `/fr/louer/local-commercial/geneve` (the URL its
own share/pagination links confirm as canonical) returns a **nationwide
promotional/sponsored feed** (furnished "City Pop" apartment listings in
Zürich/Basel/Bern, a villa, random offices — confirmed via a real fetch and
full listing dump, not assumed) with no working geographic filter, while
`/fr/louer/commerce-industrie` (no geo scope) returns genuinely correct
commercial listing types (Bureau, Commerce) but for all of Switzerland, not
just Geneva. Finding the real query-parameter scheme for a Geneva-scoped
commercial search would need driving the site's actual search form live
(the quick location-input attempt failed — hit a hidden `price_from` field
instead) rather than guessing another URL. Worth retrying with more time,
not pursued further this pass given diminishing returns on this one site.

**Status update 2027-01-01 (one real headless visit per site).** Now behind
Cloudflare, so covered by the same rule as above: acheter-louer.ch (this, not
`networkidle`, was the cause of its timeouts since 2026-08-28; disabled),
lookmove.ch, tutti.ch, grange.ch. immostreet.ch: the Geneva-scoped URL is
`/fr/louer/commerce-industrie/canton-geneve` (1810 results, loaded once in
headless Chromium), but plain requests and even robots.txt now get the
Cloudflare 403, so it is left out as a precaution (same SMG inventory). netimmo.ch redirects to the realadvisor.ch page we already scrape
(disabled). petitesannonces.ch is readable but its robots.txt refuses
collection bots by name: use its native e-mail alert, don't scrape it.

**`scrapers/flatfox.py`** uses flatfox.ch's open JSON API (schema published at
`https://flatfox.ch/api/v1/schema/`; its GTC say nothing about automated use,
checked 2027-01-01). Flatfox belongs to SMG (homegate/immoscout24) and carries
part of their inventory (`smg_id`), which makes it the legitimate way to that
data. Its HTML pages ARE protected (DataDome, 403): never fetch them. If the
API ever returns 403 or a challenge, disable the source. Structured fields
win over text parsing; the description is deliberately kept out of
`text_blob` because it often names other districts ("close to Rive"). `_monthly_rent` converts the common data-entry error "450
CHF/month for 570 m²" (a CHF/m²/year price) below 2 CHF/m²/month.

**`scrapers/regies.py`** (daudin, comptoir_immo, spg, bory, gerofinance, gpf,
storabble): one small class per agency on top of `RegieScraper`. Lists often
say only "Genève", so listings that pass rent and surface get their detail
page opened (max 25 per site) to read the address. Still no postal code:
`city_only=True`, kept like any other unknown value.

**`utils/dedupe.py`**: two listings on DIFFERENT sites are one place when
nothing contradicts (rent, surface, postal code, street and number) and there
is proof: same street and number plus same rent or surface, or same rent AND
surface at the same postal code. The duplicate is stored with `matches=0` and
linked in the `duplicates` table (rebuilt each run); the page shows "Aussi
sur". No proof, no merge, and never two listings of the same site.

**`utils/nature.py`**: what the listing really offers. `is_not_a_room` (Regus /
Spaces desks with a misleading surface, roof antennas, advertising windows)
is rejected by `gym_filter`. `is_takeover` ("à remettre", "à céder"...) is
kept, labelled "Commerce à reprendre" and loses 30 points: a takeover price
comes on top of the rent. An unknown surface halves the rent points.

**`utils/pricing.py`**: the one rule for money, applied to every source in
`make_listing`: rent x 12 = surface x CHF/m2/year. Two known values give the
third. immobilier.ch and comptoir-immo sometimes publish a per-m2 price as
"CHF/mois" (595 m2 at "25 CHF/mois" is really 14'627): corrected only when the
published per-m2 price or an impossible rent proves it. A contradiction that
cannot be settled is labelled "Prix à vérifier", never guessed. The labels
("Loyer calculé", "Surface calculée", "Prix à vérifier") are
appended to `text_blob`, because a new column would reset the `listings`
table. The page shows and sorts by CHF/m2/year. Rents exclude charges when the
site says so.

**Refused from GitHub, fine from a Swiss home connection (first full run,
2027-01-01):** dreamo.ch (403 "Blacklisted"), geneve.ch (gim, timeout) and
regisseurs.ch (unreachable). Marked `home: true`: `scripts/collect_home.py` reads
them from a PC in Geneva and uploads `data/home_sources.json` through `gh api`;
the GitHub run then reads that file (`scrapers/home.py`, refused after 7 days).
No proxy. A source that returns 0, or under half of its active listings, keeps its listings active for 3 days
(`mark_missing_as_removed`). A full run takes about 20 minutes.

**`scrapers/regies2.py`** (dreamo, remicom, barnes, tournier, regiebrun,
regisseurs, burger; 2027-01-01), plain requests. dreamo.ch is the Immomig
portal (`?page=N` allowed, `/fr/a/` is not). `remicom_reprise` (businesses to
take over) is written but disabled. tournier, regiebrun and regisseurs ask for
a 10 s crawl delay (in config.yaml). Left out because robots.txt refuses
Anthropic bots by name: bordier-schmidhauser.ch, privalia; refuses the search
page: livit.

**`scrapers/regies3.py`** (2027-01-02), plain requests. `maison_work` reads
`script#__NEXT_DATA__` (`/_next/data/` is disallowed, the HTML pages are not);
descriptions are used for figures only, never stored. `regies_realforce` and
`regies_immomig` are shared readers: one more agency on the same software is
one more URL in config.yaml, and an agency that yields no card logs a warning.

**`scrapers/regies4.py`** (2027-01-02), plain requests with the default
`requests` user agent and a single try (never insist after a 429).
`projekt_interim`: the list has 1493 objects for all of Switzerland, but its
building filter (`window.FWP_JSON`, facet `object_property`) gives every address:
we request only the Geneva buildings (`?_object_property=ids`, then `&_paged=2`),
3 pages 30 s apart, no detail page. All or nothing: a missing page raises, or its
premises would look let. Building ids differ between `/fr/louer/` and `/mieten/`.
A lone object has no `role="article"`. `codha`: 2 cards per page, premises mixed
with parkings, so parkings are dropped only after pagination; two possible rents
(Versoix) means no rent. `getthekey`: the page gives the real links, the site's own
`/data/annonces.json` gives the fields (`rent` is the rent, `price` of a "fonds" is
the takeover price). That file also holds withdrawn listings (`published: false`):
only those linked in the page are kept. Lease end, application deadline and
takeover price go in the title, the only free text the page shows.

**Reading rules (audit of 2027-01-02)**: `compute_monthly_rent` divides yearly
amounts by 12. The postcode decides the district; without one, street and number
do (`utils/rues_geneve.json`, 1047 streets, rebuilt by `scripts/build_streets.py`).
Raise `READING_VERSION` in `storage/database.py` when a reading fix changes prices,
so that the next run rewrites history instead of announcing a "price drop".
Real misread texts live in `tests/test_audit_lecture.py`.

**`scrapers/fti.py`, `scrapers/gim.py`**: static HTML fetched with `requests`
(they override `_fetch_playwright`, since `use_playwright_for_dynamic_sites`
turns Playwright on for everyone). FTI paginates with `?pg=N`. GIM parses its
own surface because `parse_surface_m2` ignores anything under 20 m², and an
unknown surface is never filtered out.

**immobilier.ch is read in full for Geneva city + Carouge** since 2027-01-01
(before: 6 of 45 canton pages, in an order that changes between runs, so
listings flapped between active and removed). **realadvisor.ch** has one start
URL per district because a page shows 24 listings and `?page=` is disallowed
by its robots.txt (and has no effect).

**Silent-source alert (`monitoring/source_health.py`)**: a broken scraper
returns 0 listings without failing. `main.py` records each enabled source's
count in the `source_health` table of `data/listings.db` (committed by every
run, hence the state between GitHub Actions runs) and sends one
Telegram/email alert per outage after `runtime.silent_source_runs` (3)
consecutive zeros, only for a source that has produced listings before.

**`scrapers/moservernet.py` gotcha:** the listing page's static HTML
contains real, server-rendered listing cards (`div[data-id]` →
`.property-card__title`) *and*, elsewhere in the same DOM, an unrendered
Mustache/Handlebars template block reusing the exact same `div[data-id]` /
`.property-card__title` structure with literal `{{ property.price }}`-style
placeholders (used client-side for dynamic filtering). `parse_list_page`
filters these out by checking `"{{" not in link.get_text()` — don't remove
that check, it silently lets through fake "listings" whose title is a raw
template string.

**`scrapers/netimmo.py` gotchas:** it's a SvelteKit app — pagination is via
`?p=N` (lowercase, no `page=` — that param is silently ignored and just
re-serves page 1). Its listing-card images are served from
`img.realadvisor.ch`, strongly suggesting it republishes realadvisor.ch's
own data; expect overlapping/duplicate listings between the two sources
rather than netimmo.ch being a genuinely independent inventory. Also: if
you ever test this site with bare `requests.get()` outside the project's
normal Playwright fetch path, `requests` mis-detects the encoding as
ISO-8859-1 (the server doesn't send a charset header) and mojibakes every
accented character — `price_chf`/`surface_m2` then silently parse as
`None` even though the data is there. Not a bug in the actual scraper path
(Playwright decodes correctly), just a trap when spot-checking with `curl`/
`requests` directly.

**`scrapers/pilet_renaud.py` searches multiple property types** (currently
ARCADE and DEPOT) by looping over all of `self.urls` — the site encodes the
"type" filter in a base64 hash-fragment and can't combine multiple types in
one search. `scrape()` is overridden (not just `parse_list_page`) specifically
to do this multi-URL loop within a single browser instance; don't revert it
to only reading `self.urls[0]`.

**Debugging a scraper that returns 0 results:** these are real, independently
operated websites — their markup changes over time (one, rosset.ch, had
already been fully redesigned since this scraper was first written, with the
old URL 404ing). The reliable way to fix it: fetch the live page with
Playwright (`page.goto(...)`, `page.content()`), save the HTML, and inspect
the actual card/link structure with BeautifulSoup before touching the
selector — don't guess selectors from memory or from how similar sites are
usually structured.

**`storage/site_generator.py`** renders `docs/index.html`: a single
self-contained HTML file (data embedded as JSON, vanilla JS filtering, no
build step, no external requests) so it works as a plain static file and via
GitHub Pages. It is committed by the GitHub Actions workflow on every run.
The repo was made public and GitHub Pages enabled (branch `main` / `/docs`)
on 2026-08-07 specifically so this site could be linked from
Telegram/email notifications (`config.yaml` → `output.site_url`) instead of
only being attached to the email — see [[criteria-edit-flow]] in memory for
why. It's still also attached to the email for offline viewing.

**`storage/site_generator.py`** also renders `docs/criteria.html` (via
`generate_criteria_page`), a form letting the father change
`min_surface_m2` / `max_rent_chf_month` / `allowed_districts` /
`allowed_property_types` / `require_possible_changing_rooms` /
`scan_hour_geneva` without a GitHub account or touching this repo. `allowed_property_types` behaves
exactly like `allowed_districts`: only checked types are accepted, and the
Worker/`apply_criteria_update.py` both reject a submission with none
checked — a first version made empty mean "accept all types", which the
user flagged (2026-08-07) as backwards from normal checkbox semantics, so
it was reverted to match districts. `config.yaml` therefore always lists
all `PROPERTY_TYPES` explicitly (not `[]`) to mean "no filtering yet";
`generate_criteria_page` pre-checks every box when the configured list is
empty, purely as a defensive default for a hand-edited config, since the
form itself can no longer produce that state. Both lists are stored
block-style (`- item` per line) and substituted the same way in
`apply_criteria_update.py`. `property_type` itself comes from
`utils.parser.detect_property_type`
(same per-listing detection pattern as `detect_district`), computed once in
`BaseScraper.make_listing` and stored as its own SQLite column — matched by
exact equality in `filters/gym_filter.py`, not substring search like
district, because the vocabulary is closed (`PROPERTY_TYPES`) so there's no
need for that leniency and it avoids an accent-encoding mismatch between a
criteria label and free text.

The whole form is gated by a shared token (`CRITERIA_EDIT_TOKEN` GitHub
secret, passed as `?key=` in the link `main.py` builds) checked
server-side by a Cloudflare Worker (`worker/criteria-worker.js`, live at
`https://boxing-gym-criteria.boxinggym-tracker.workers.dev`), never
embedded in the static HTML. The Worker creates a GitHub issue titled
`[criteria-update] ...`; `.github/workflows/apply-criteria.yml` +
`scripts/apply_criteria_update.py` parse it and edit `config.yaml` by
targeted regex substitution (not a full YAML dump) specifically to
preserve the file's existing comments — don't replace that with
`yaml.safe_dump`. Both the district and property-type lists exist as
manually-synced copies in `worker/criteria-worker.js` (JS can't import
Python) — any change to `utils.parser.DISTRICTS` or `PROPERTY_TYPES` needs
the same edit there **and a `wrangler deploy` from `worker/`**, or the form
silently drops whatever's missing from the copy before it ever reaches the
GitHub issue (this exact bug happened 2026-08-07 with a newly-added
district). `scripts/apply_criteria_update.py` avoids this by importing
`utils.parser.DISTRICTS`/`PROPERTY_TYPES` directly instead of copying —
prefer that pattern for anything Python-side. See [[criteria-edit-flow]]
in memory for the full incident list from shipping this feature.

**`scan_hour_geneva` (added 2026-08-30) is the one criteria-form field that
edits a *workflow* file, not just `config.yaml`:** `apply_criteria_update.py`
also rewrites the `cron:` line in `.github/workflows/scanner.yml` (via
`apply_to_scanner_workflow_text` / `geneva_hour_to_utc`), converting the
requested Geneva local hour to UTC using `zoneinfo("Europe/Zurich")`
evaluated at the moment the request is processed — so it's correct for
whichever of CEST/CET is in effect *then*, but will drift by 1h after the
next DST transition (late March / late October) until someone resubmits
the same hour to re-derive the right UTC offset. This is a deliberate
simplification, not a bug to "fix" with a twice-yearly auto-adjust job —
low stakes for a daily hobby-project scan.

**`GITHUB_TOKEN` can never push a change under `.github/workflows/`, full
stop — this is a hard platform restriction, not something `permissions:`
can grant.** Confirmed the hard way (2026-08-30): adding
`permissions: { workflows: write }` to `apply-criteria.yml` doesn't grant
the capability, it makes GitHub reject the *entire workflow file* as
invalid — 0 jobs run at all, silently, for every future issue including
ones unrelated to the scan hour (a real user request, issue #9, went
unprocessed this way; don't reintroduce that key). The actual fix: the
`Checkout repository` step passes `token: ${{ secrets.WORKFLOW_EDIT_TOKEN
|| secrets.GITHUB_TOKEN }}` — `WORKFLOW_EDIT_TOKEN` is a separate
fine-grained PAT (Contents + Workflows: Read and write, scoped to this
repo, **No expiration** — configured 2026-08-30) that actually can push
under `.github/workflows/`. `scripts/apply_criteria_update.py` checks the
`ALLOW_WORKFLOW_EDIT` env var (set from `secrets.WORKFLOW_EDIT_TOKEN !=
''`) before touching `scanner.yml` — without the PAT it still updates
`config.yaml`'s `runtime.scan_hour_geneva` (informational) but leaves
`scanner.yml` alone, specifically to avoid staging a mixed commit whose
push would fail in its entirety (GitHub rejects the whole push, not just
the workflow-file part, when the token lacks the scope) and take the
ordinary criteria fields down with it. `config.yaml`'s
`runtime.scan_hour_geneva` is otherwise purely informational (prefills the
form) — the cron line in `scanner.yml` is the real source of truth for
when the scan runs.

**Fine-grained PATs expire by default unless "No expiration" is picked
explicitly at creation** — `CRITERIA_EDIT_TOKEN`'s Worker-side GitHub PAT
(the one `worker/criteria-worker.js` uses to create issues) was created
without that, and silently expired; the criteria-edit form was broken for
an unknown number of days before anyone noticed (a live end-to-end test
surfaced it). If the criteria-edit flow ever seems unresponsive, check for
a `GitHub API error: 401` first — see [[criteria-edit-flow]] in memory.

**`.github/workflows/scanner.yml` has a `concurrency` group** (added
2026-08-07) so an overlapping manual `workflow_dispatch` and scheduled cron
run queue instead of racing — both used to try to `git commit`/`git push`
the scan data at the same time, and whichever lost the race failed outright
(its scrape was silently discarded). Don't remove the concurrency block to
"speed things up."

**`data/listings.db` schema drift:** `storage/database.py` will detect if an
existing SQLite file has a different column set than expected (from an
older version of this project) and transparently rebuild the table rather
than crashing on the first `INSERT`/`UPDATE` — the data is a regenerable
scan cache, not hand-authored content, so this is safe. Note this only
rebuilds `listings`, not `price_history` (added 2026-09-07, see below) --
that table's own `CREATE TABLE IF NOT EXISTS` is independent and never
needs to survive a `listings` rebuild losing its own real history.

**`price_history` table (added 2026-09-07):** one row per REAL price change
per listing (the first observation, then only when `price_chf` actually
differs from what's stored — not on every "changed" upsert, which can also
fire from a text/status change alone). `Database.upsert_listing()` writes to
it internally; `price_history_summary()` (one grouped query for all
listings, not N+1) and `price_history_for(listing_id)` read it back. Uses
its own `id AUTOINCREMENT` as the tie-breaker for "first"/"latest" rather
than `recorded_at` alone -- `recorded_at` only has second precision
(`CURRENT_TIMESTAMP`), so two price points written within the same second
(easy to hit in a quick sequence, not just tests) would otherwise have an
undefined order under `ROW_NUMBER() OVER (ORDER BY recorded_at)` — a real
bug caught by a real assertion-based smoke test before this shipped, not
guessed at. `site_generator.py`'s public site shows a "Prix en baisse"
badge and `dashboard/app.py` has a price-history line chart per listing,
both computed from this table. Deliberately does **not** trigger a
Telegram/email notification on its own — that would contradict the
2026-08-30 decision that mere changes (as opposed to genuinely new
listings) stay silent; a price drop instead surfaces via `days_listed`/the
weekly digest below.

**`days_listed` (added 2026-09-07):** computed on the fly from the existing
`first_seen_at` column (no new column needed) in both `site_generator.py`
and `dashboard/app.py` — treated explicitly as UTC (`CURRENT_TIMESTAMP` has
no timezone suffix) rather than compared against an aware `now` naively.
Shown on every listing card/row and used to sort "Plus ancien d'abord" on
the public site, and to build the "levier de négociation" table in the
dashboard and the weekly digest.

**`scripts/weekly_digest.py` (added 2026-09-07):** separate entry point
from `main.py`, own workflow (`.github/workflows/weekly-digest.yml`, Monday
07:00 UTC, same DST caveat as `scanner.yml`). Reads the existing
`data/listings.db` (already committed by the daily scan) and reuses
`notifier/telegram_notifier.py`/`notifier/email_notifier.py` -- does not
scrape, does not need Playwright, does not modify the database. Summarizes:
active matching listings (top 5 by score), those listed 21+ days (the
negotiation-leverage signal `days_listed` exists for), and those with a
confirmed price drop (`price_history_summary()`). This is the intended
place for price-drop/long-listing insight to actually reach the user
proactively, since the daily scan's own notification path stays silent on
anything short of a genuinely new listing (see `price_history` note above).
