from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from utils.address import find_address
from utils.nature import is_takeover
from utils.parser import DISTRICTS, PROPERTY_TYPES
from utils.pricing import NOTES, per_m2_year


def _days_listed(first_seen_at: str | None, now: datetime) -> int | None:
    if not first_seen_at:
        return None
    try:
        # SQLite CURRENT_TIMESTAMP est "YYYY-MM-DD HH:MM:SS" en UTC, sans info
        # de fuseau -- on la traite explicitement comme UTC plutot que de
        # laisser un datetime naif se comparer a `now` (aware) et lever.
        first_seen = datetime.strptime(first_seen_at, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return max(0, (now - first_seen).days)


def _row_to_dict(row, price_info: dict, now: datetime) -> dict:
    return {
        "site": row["site"],
        "title": row["title"] or "(sans titre)",
        "price_chf": row["price_chf"],
        "surface_m2": row["surface_m2"],
        "district": row["district"],
        "address": find_address(row["location_hint"], row["title"], row["text_blob"]),
        "property_type": row["property_type"],
        "possible_changing_room": bool(row["possible_changing_room"]),
        "score": row["score"],
        "matches": bool(row["matches"]),
        "url": row["url"],
        "days_listed": _days_listed(row["first_seen_at"], now),
        "initial_price_chf": price_info.get("first_price_chf"),
        "price_dropped": bool(price_info.get("price_dropped")),
        "takeover": is_takeover(row),
        "per_m2": per_m2_year(row["price_chf"], row["surface_m2"]),
        "price_note": next((n for n in NOTES if n in (row["text_blob"] or "")), None),
    }


def generate_site(db, config: dict, output_path: str = "docs/index.html") -> None:
    """Génère une page HTML statique et autonome listant les annonces.

    Pensée pour être publiée gratuitement via GitHub Pages (dossier /docs) :
    aucune dépendance externe (CSS/JS inline), un seul fichier, les données
    sont embarquées en JSON et filtrées côté client en JavaScript.
    """
    df = db.dataframe()
    price_summary = db.price_history_summary()
    now = datetime.now(timezone.utc)
    if df.empty:
        rows = []
    else:
        # NaN (colonnes numériques pandas) n'est pas du JSON valide et ferait
        # échouer JSON.parse() côté client : on le remplace par null/None.
        df = df.astype(object).where(df.notna(), None)
        records = df.to_dict("records")
        duplicates = db.load_duplicates()
        also_on: dict[str, list[dict]] = {}
        # Un seul des sites précise parfois que le commerce est à reprendre.
        takeovers = {duplicates[r["id"]] for r in records if r["id"] in duplicates and is_takeover(r)}
        for r in records:
            if r["id"] in duplicates:
                also_on.setdefault(duplicates[r["id"]], []).append({"site": r["site"], "url": r["url"]})
        rows = [
            {**_row_to_dict(r, price_summary.get(r["id"], {}), now), "also_on": also_on.get(r["id"], [])}
            for r in records if r["id"] not in duplicates
        ]
        for r, row in zip((r for r in records if r["id"] not in duplicates), rows):
            row["takeover"] = row["takeover"] or r["id"] in takeovers

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    generated_at = datetime.now(timezone.utc).astimezone(ZoneInfo("Europe/Zurich")).strftime("%d.%m.%Y à %H:%M")
    criteria = config.get("criteria", {})

    html = _TEMPLATE.replace("__DATA_JSON__", json.dumps(rows, ensure_ascii=False).replace("<", "\\u003c"))
    html = html.replace("__GENERATED_AT__", generated_at)
    html = html.replace("__MAX_RENT__", str(criteria.get("max_rent_chf_month", "")))
    html = html.replace("__MIN_SURFACE__", str(criteria.get("min_surface_m2", "")))

    out.write_text(html, encoding="utf-8")


_TEMPLATE = """<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Geneva Gym Scanner — Annonces</title>
<style>
  :root {
    color-scheme: light dark;
    --bg: #f6f7f9;
    --panel: #ffffff;
    --text: #1c2128;
    --muted: #6b7280;
    --border: #e2e5e9;
    --accent: #2563eb;
    --accent-bg: #eaf1ff;
    --good: #16803c;
    --good-bg: #e8f7ee;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --bg: #14161a;
      --panel: #1c1f24;
      --text: #e7e9ec;
      --muted: #9aa1ab;
      --border: #2c3036;
      --accent: #6ea8fe;
      --accent-bg: #1c2b45;
      --good: #4fd88a;
      --good-bg: #123522;
    }
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    background: var(--bg);
    color: var(--text);
  }
  header {
    padding: 24px clamp(16px, 4vw, 40px);
    border-bottom: 1px solid var(--border);
    background: var(--panel);
  }
  header h1 { margin: 0 0 4px; font-size: 1.4rem; }
  header p { margin: 0; color: var(--muted); font-size: 0.9rem; }
  main { padding: 20px clamp(16px, 4vw, 40px) 60px; max-width: 1400px; margin: 0 auto; }

  .stats { display: flex; gap: 12px; flex-wrap: wrap; margin-bottom: 20px; }
  .stat {
    background: var(--panel); border: 1px solid var(--border); border-radius: 10px;
    padding: 10px 16px; min-width: 120px;
  }
  .stat .n { font-size: 1.4rem; font-weight: 600; }
  .stat .l { font-size: 0.78rem; color: var(--muted); }

  .filters {
    display: flex; flex-wrap: wrap; gap: 10px; align-items: end;
    background: var(--panel); border: 1px solid var(--border); border-radius: 10px;
    padding: 14px; margin-bottom: 18px;
  }
  .filters label { display: flex; flex-direction: column; font-size: 0.75rem; color: var(--muted); gap: 4px; }
  .filters input, .filters select {
    font-size: 0.85rem; padding: 6px 8px; border-radius: 6px; border: 1px solid var(--border);
    background: var(--bg); color: var(--text);
  }
  .filters .toggle { flex-direction: row; align-items: center; gap: 6px; }

  .grid {
    display: grid; gap: 12px;
    grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  }
  .card {
    background: var(--panel); border: 1px solid var(--border); border-radius: 12px;
    padding: 14px 16px; display: flex; flex-direction: column; gap: 6px;
  }
  .card.match { border-color: var(--good); box-shadow: 0 0 0 1px var(--good) inset; }
  .card .top { display: flex; justify-content: space-between; align-items: start; gap: 8px; }
  .card .title { font-weight: 600; font-size: 0.95rem; line-height: 1.3; }
  .badge {
    font-size: 0.7rem; padding: 2px 8px; border-radius: 999px; white-space: nowrap;
    background: var(--accent-bg); color: var(--accent); font-weight: 600;
  }
  .badge.good { background: var(--good-bg); color: var(--good); }
  .card .meta { font-size: 0.82rem; color: var(--muted); display: flex; flex-wrap: wrap; gap: 4px 10px; }
  .card .site { font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); }
  .card a.cta {
    margin-top: 6px; align-self: start; font-size: 0.85rem; font-weight: 600;
    color: var(--accent); text-decoration: none;
  }
  .card .meta a { color: var(--accent); }
  .card a.cta:hover { text-decoration: underline; }
  .empty { color: var(--muted); padding: 40px; text-align: center; }
</style>
</head>
<body>
<header>
  <h1>Geneva Gym Scanner</h1>
  <p>Dernière mise à jour : __GENERATED_AT__ — critères : loyer ≤ __MAX_RENT__ CHF/mois, surface ≥ __MIN_SURFACE__ m²</p>
</header>
<main>
  <div class="stats" id="stats"></div>

  <div class="filters">
    <label>Recherche
      <input type="text" id="f-text" placeholder="titre, rue, quartier...">
    </label>
    <label>Site
      <select id="f-site"><option value="">Tous</option></select>
    </label>
    <label>Quartier
      <select id="f-district"><option value="">Tous</option></select>
    </label>
    <label>Type de bien
      <select id="f-type"><option value="">Tous</option></select>
    </label>
    <label>Loyer max (CHF)
      <input type="number" id="f-price" placeholder="ex: 5000">
    </label>
    <label>Surface min (m²)
      <input type="number" id="f-surface" placeholder="ex: 70">
    </label>
    <label class="toggle">
      <input type="checkbox" id="f-known">
      Prix et surface connus
    </label>
    <label class="toggle">
      <input type="checkbox" id="f-no-takeover">
      Sans commerce à reprendre
    </label>
    <label class="toggle">
      <input type="checkbox" id="f-matches-only" checked>
      Correspond aux critères uniquement
    </label>
    <label>Trier par
      <select id="f-sort">
        <option value="score">Score</option>
        <option value="newest">Plus récent d'abord</option>
        <option value="oldest">Plus ancien d'abord</option>
        <option value="price_asc">Prix croissant</option>
        <option value="m2_asc">Prix au m² croissant</option>
      </select>
    </label>
  </div>

  <div class="grid" id="grid"></div>
  <div class="empty" id="empty" style="display:none">Aucune annonce ne correspond à ces filtres.</div>
</main>

<script id="data" type="application/json">__DATA_JSON__</script>
<script>
const DATA = JSON.parse(document.getElementById('data').textContent);

const els = {
  text: document.getElementById('f-text'),
  site: document.getElementById('f-site'),
  district: document.getElementById('f-district'),
  type: document.getElementById('f-type'),
  price: document.getElementById('f-price'),
  surface: document.getElementById('f-surface'),
  matchesOnly: document.getElementById('f-matches-only'),
  known: document.getElementById('f-known'),
  noTakeover: document.getElementById('f-no-takeover'),
  sort: document.getElementById('f-sort'),
  grid: document.getElementById('grid'),
  empty: document.getElementById('empty'),
  stats: document.getElementById('stats'),
};

function uniqueSorted(values) {
  return [...new Set(values.filter(Boolean))].sort((a, b) => a.localeCompare(b, 'fr'));
}

for (const site of uniqueSorted(DATA.map(d => d.site))) {
  const opt = document.createElement('option');
  opt.value = site; opt.textContent = site;
  els.site.appendChild(opt);
}
for (const d of uniqueSorted(DATA.map(d => d.district))) {
  const opt = document.createElement('option');
  opt.value = d; opt.textContent = d;
  els.district.appendChild(opt);
}
for (const t of uniqueSorted(DATA.map(d => d.property_type))) {
  const opt = document.createElement('option');
  opt.value = t; opt.textContent = t;
  els.type.appendChild(opt);
}

function escapeHtml(s) {
  return (s ?? '').toString().replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[c]));
}

// Sans accents ni majuscules : « paquis » trouve « Pâquis ».
const plain = s => (s || '').normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').toLowerCase();

function render() {
  const words = plain(els.text.value).split(/\\s+/).filter(Boolean);
  const site = els.site.value;
  const district = els.district.value;
  const type = els.type.value;
  const maxPrice = parseFloat(els.price.value);
  const minSurface = parseFloat(els.surface.value);
  const matchesOnly = els.matchesOnly.checked;

  const filtered = DATA.filter(d => {
    if (matchesOnly && !d.matches) return false;
    if (site && d.site !== site) return false;
    if (district && d.district !== district) return false;
    if (type && d.property_type !== type) return false;
    if (!isNaN(maxPrice) && d.price_chf != null && d.price_chf > maxPrice) return false;
    if (!isNaN(minSurface) && d.surface_m2 != null && d.surface_m2 < minSurface) return false;
    if (els.known.checked && (d.price_chf == null || d.surface_m2 == null)) return false;
    if (els.noTakeover.checked && d.takeover) return false;
    const haystack = plain([d.title, d.address, d.district, d.property_type, d.site].join(' '));
    if (!words.every(w => haystack.includes(w))) return false;
    return true;
  });

  const sortMode = els.sort.value;
  if (sortMode === 'oldest') {
    filtered.sort((a, b) => (b.days_listed ?? -1) - (a.days_listed ?? -1));
  } else if (sortMode === 'newest') {
    filtered.sort((a, b) => (a.days_listed ?? Infinity) - (b.days_listed ?? Infinity) || (b.score || 0) - (a.score || 0));
  } else if (sortMode === 'price_asc') {
    filtered.sort((a, b) => (a.price_chf ?? Infinity) - (b.price_chf ?? Infinity));
  } else if (sortMode === 'm2_asc') {
    filtered.sort((a, b) => (a.per_m2 ?? Infinity) - (b.per_m2 ?? Infinity));
  } else {
    filtered.sort((a, b) => (b.score || 0) - (a.score || 0));
  }

  els.stats.innerHTML = `
    <div class="stat"><div class="n">${DATA.length}</div><div class="l">annonces en ligne</div></div>
    <div class="stat"><div class="n">${DATA.filter(d => d.matches).length}</div><div class="l">correspondent aux critères</div></div>
    <div class="stat"><div class="n">${filtered.length}</div><div class="l">affichées avec ces filtres</div></div>
  `;

  els.grid.innerHTML = filtered.map(d => `
    <div class="card ${d.matches ? 'match' : ''}">
      <div class="top">
        <div>
          <div class="site">${escapeHtml(d.site)}</div>
          <div class="title">${escapeHtml(d.title)}</div>
        </div>
        ${d.matches ? '<span class="badge good">Correspond</span>' : ''}
      </div>
      <div class="meta">
        <span>${d.price_chf != null ? d.price_chf.toLocaleString('fr-CH') + ' CHF/mois' : 'Prix non publié'}</span>
        <span>${d.surface_m2 != null ? d.surface_m2 + ' m²' : 'Surface inconnue'}</span>
        ${d.per_m2 ? `<span>${d.per_m2.toLocaleString('fr-CH')} CHF/m²/an</span>` : ''}
        ${d.price_note ? `<span class="badge">${escapeHtml(d.price_note)}</span>` : ''}
        ${d.district ? `<span>${escapeHtml(d.district)}</span>` : ''}
        ${d.address ? `<a href="https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(d.address + (/12\\d\\d/.test(d.address) ? '' : ', Genève'))}" target="_blank" rel="noopener">${escapeHtml(d.address)}</a>` : ''}
        ${d.property_type ? `<span>${escapeHtml(d.property_type)}</span>` : ''}
        ${d.possible_changing_room ? '<span class="badge">Vestiaires possibles</span>' : ''}
        ${d.takeover ? '<span class="badge">Commerce à reprendre</span>' : ''}
        ${d.days_listed != null ? `<span>${d.days_listed === 0 ? "Repérée aujourd'hui" : `Repérée il y a ${d.days_listed} jour${d.days_listed === 1 ? '' : 's'}`}</span>` : ''}
        ${d.price_dropped ? `<span class="badge good">Prix en baisse ↓ (initial ${d.initial_price_chf != null ? d.initial_price_chf.toLocaleString('fr-CH') : '?'} CHF)</span>` : ''}
      </div>
      <a class="cta" href="${escapeHtml(d.url)}" target="_blank" rel="noopener">Voir l'annonce →</a>
      ${d.also_on.length ? `<div class="meta">Aussi sur : ${d.also_on.map(a => `<a href="${escapeHtml(a.url)}" target="_blank" rel="noopener">${escapeHtml(a.site)}</a>`).join(', ')}</div>` : ''}
    </div>
  `).join('');

  els.empty.style.display = filtered.length ? 'none' : 'block';
}

for (const el of [els.text, els.site, els.district, els.type, els.price, els.surface, els.matchesOnly, els.known, els.noTakeover, els.sort]) {
  el.addEventListener('input', render);
  el.addEventListener('change', render);
}
render();
</script>
</body>
</html>
"""


def generate_criteria_page(config: dict, output_path: str = "docs/criteria.html", worker_url: str = "") -> None:
    """Génère une page de formulaire permettant de modifier les critères de
    recherche (surface, loyer, quartiers, types, vestiaires, heure du scan
    quotidien) sans compte GitHub ni édition manuelle de config.yaml.

    Le formulaire poste au Cloudflare Worker `worker_url`, qui crée une
    issue GitHub ; une GitHub Action applique ensuite l'issue à config.yaml
    (voir scripts/apply_criteria_update.py). L'accès est protégé par un
    jeton passé en query string (`?key=...`, voir CRITERIA_EDIT_TOKEN dans
    main.py) que le Worker vérifie côté serveur — il n'est jamais lu depuis
    le HTML/JS, seulement transmis tel quel.
    """
    criteria = config.get("criteria", {})
    allowed = set(criteria.get("allowed_districts", []))
    # Comme pour les quartiers : seuls les types cochés sont acceptés. Si
    # config.yaml a une liste vide (ne devrait plus arriver via ce
    # formulaire, mais possible après une édition manuelle), tout précocher
    # plutôt que rien — l'utilisateur doit explicitement décocher pour
    # restreindre, pas cocher pour élargir depuis un état "tout exclu".
    configured_types = set(criteria.get("allowed_property_types", []))
    allowed_types = configured_types if configured_types else set(PROPERTY_TYPES)

    district_checkboxes = "\n".join(
        f'''      <label class="chk">
        <input type="checkbox" name="district" value="{d}" {"checked" if d in allowed else ""}>
        {d}
      </label>'''
        for d in DISTRICTS
    )
    type_checkboxes = "\n".join(
        f'''      <label class="chk">
        <input type="checkbox" name="property_type" value="{t}" {"checked" if t in allowed_types else ""}>
        {t}
      </label>'''
        for t in PROPERTY_TYPES
    )

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    html = _CRITERIA_TEMPLATE.replace("__DISTRICT_CHECKBOXES__", district_checkboxes)
    html = html.replace("__TYPE_CHECKBOXES__", type_checkboxes)
    html = html.replace("__MIN_SURFACE__", str(criteria.get("min_surface_m2", 50)))
    html = html.replace("__MAX_RENT__", str(criteria.get("max_rent_chf_month", 10000)))
    html = html.replace(
        "__CHANGING_ROOM_CHECKED__",
        "checked" if criteria.get("require_possible_changing_rooms", True) else "",
    )
    html = html.replace("__SCAN_HOUR__", str(config.get("runtime", {}).get("scan_hour_geneva", 17)))
    html = html.replace("__WORKER_URL__", json.dumps(worker_url))

    out.write_text(html, encoding="utf-8")


_CRITERIA_TEMPLATE = """<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Geneva Gym Scanner — Modifier les critères</title>
<style>
  :root {
    color-scheme: light dark;
    --bg: #f6f7f9; --panel: #ffffff; --text: #1c2128; --muted: #6b7280;
    --border: #e2e5e9; --accent: #2563eb; --good: #16803c; --bad: #b42318;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --bg: #14161a; --panel: #1c1f24; --text: #e7e9ec; --muted: #9aa1ab;
      --border: #2c3036; --accent: #6ea8fe; --good: #4fd88a; --bad: #ff8177;
    }
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    background: var(--bg); color: var(--text);
  }
  header { padding: 24px clamp(16px, 4vw, 40px); border-bottom: 1px solid var(--border); background: var(--panel); }
  header h1 { margin: 0 0 4px; font-size: 1.4rem; }
  header p { margin: 0; color: var(--muted); font-size: 0.9rem; }
  header a { color: var(--accent); }
  main { padding: 20px clamp(16px, 4vw, 40px) 60px; max-width: 640px; margin: 0 auto; }
  .panel { background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 20px; }
  .field { margin-bottom: 18px; }
  .field label.title { display: block; font-weight: 600; margin-bottom: 6px; font-size: 0.9rem; }
  .field input[type="number"] {
    width: 100%; font-size: 1rem; padding: 8px 10px; border-radius: 8px;
    border: 1px solid var(--border); background: var(--bg); color: var(--text);
  }
  .districts { display: flex; flex-wrap: wrap; gap: 8px 16px; }
  .chk { display: flex; align-items: center; gap: 6px; font-size: 0.9rem; }
  .toggle { display: flex; align-items: center; gap: 8px; font-size: 0.9rem; }
  button {
    width: 100%; padding: 12px; font-size: 1rem; font-weight: 600; border: none;
    border-radius: 8px; background: var(--accent); color: #fff; cursor: pointer; margin-top: 8px;
  }
  button:disabled { opacity: 0.6; cursor: not-allowed; }
  #status { margin-top: 14px; font-size: 0.9rem; }
  #status.ok { color: var(--good); }
  #status.err { color: var(--bad); }
</style>
</head>
<body>
<header>
  <h1>Modifier les critères de recherche</h1>
  <p>Ces changements seront appliqués automatiquement au prochain scan quotidien. <a href="index.html">← Voir les annonces</a></p>
</header>
<main>
  <div class="panel">
    <form id="f">
      <div class="field">
        <label class="title" for="surface">Surface minimum (m²)</label>
        <input type="number" id="surface" min="1" step="1" value="__MIN_SURFACE__" required>
      </div>
      <div class="field">
        <label class="title" for="rent">Loyer maximum (CHF/mois)</label>
        <input type="number" id="rent" min="1" step="50" value="__MAX_RENT__" required>
      </div>
      <div class="field">
        <div class="title">Quartiers acceptés</div>
        <div class="districts">
__DISTRICT_CHECKBOXES__
        </div>
      </div>
      <div class="field">
        <div class="title">Type de bien accepté</div>
        <div class="districts">
__TYPE_CHECKBOXES__
        </div>
      </div>
      <div class="field">
        <label class="toggle">
          <input type="checkbox" id="changing-room" __CHANGING_ROOM_CHECKED__>
          N'accepter que les locaux avec vestiaires/sanitaires possibles
        </label>
      </div>
      <div class="field">
        <label class="title" for="scan-hour">Heure du scan quotidien (heure de Genève)</label>
        <input type="number" id="scan-hour" min="0" max="23" step="1" value="__SCAN_HOUR__" required>
      </div>
      <button type="submit" id="submit-btn">Envoyer les nouveaux critères</button>
      <div id="status"></div>
    </form>
  </div>
</main>
<script>
const WORKER_URL = __WORKER_URL__;
const key = new URLSearchParams(location.search).get('key') || '';
const statusEl = document.getElementById('status');
const btn = document.getElementById('submit-btn');

if (!key) {
  statusEl.textContent = "Lien invalide : il manque la clé d'accès. Ouvre cette page depuis le lien reçu par email.";
  statusEl.className = 'err';
  btn.disabled = true;
}

document.getElementById('f').addEventListener('submit', async (e) => {
  e.preventDefault();
  if (!WORKER_URL) {
    statusEl.textContent = "Le formulaire n'est pas encore configuré côté serveur (Worker manquant).";
    statusEl.className = 'err';
    return;
  }
  btn.disabled = true;
  statusEl.className = '';
  statusEl.textContent = 'Envoi en cours...';

  const districts = [...document.querySelectorAll('input[name="district"]:checked')].map(el => el.value);
  const propertyTypes = [...document.querySelectorAll('input[name="property_type"]:checked')].map(el => el.value);
  const payload = {
    key,
    min_surface_m2: Number(document.getElementById('surface').value),
    max_rent_chf_month: Number(document.getElementById('rent').value),
    allowed_districts: districts,
    allowed_property_types: propertyTypes,
    require_possible_changing_rooms: document.getElementById('changing-room').checked,
    scan_hour_geneva: Number(document.getElementById('scan-hour').value),
  };

  try {
    const res = await fetch(WORKER_URL, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await res.json().catch(() => ({}));
    if (res.ok && data.ok) {
      statusEl.textContent = 'Envoyé ! Les nouveaux critères seront actifs au prochain scan quotidien.';
      statusEl.className = 'ok';
    } else {
      statusEl.textContent = 'Erreur : ' + (data.error || res.statusText);
      statusEl.className = 'err';
      btn.disabled = false;
    }
  } catch (err) {
    statusEl.textContent = 'Erreur réseau, réessaie dans un instant.';
    statusEl.className = 'err';
    btn.disabled = false;
  }
});
</script>
</body>
</html>
"""
