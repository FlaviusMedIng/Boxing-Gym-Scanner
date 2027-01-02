# Geneva Gym Scanner

Scanner gratuit hébergé sur GitHub Actions pour repérer des locaux commerciaux à louer à Genève pouvant convenir à une salle de sport.

## Fonctionnalités
- scrape plusieurs sites immobiliers (realadvisor.ch, rosset.ch, pilet-renaud.ch,
  immobilier.ch, naef.ch, moservernet.ch, flatfox.ch, ftige.ch, geneve.ch,
  et depuis le 2027-01-01 daudin.ch, comptoir-immo.ch, spg.ch, bory.ch,
  gerofinance.ch, gerances.ch, storabble.com, dreamo.ch, remicom.com,
  barnes-commercial.com, tournier.ch, regiebrun.ch, regisseurs.ch,
  burger-sa.ch, et depuis le 2027-01-02 projekt-interim.com, codha.ch, getthekey.ch, maison.work, zimmo.ch,
  regimo-geneve.ch, plus neuf petites régies lues par deux lecteurs communs :
  fm-management, argecil, nsr-group, imro, besuchet, nestya, Régie du Mail,
  vpi-sa, regisseursduleman), avec
  une couverture explicite des arcades ET des dépôts (naef, moservernet,
  pilet-renaud ont chacun une catégorie dépôt séparée en plus de leur
  catégorie commerciale/bureaux)
- filtre selon surface, loyer, quartier, vestiaires potentiels
- regroupe les annonces publiées sur plusieurs sites (même adresse, ou même
  loyer et même surface) : une seule carte, avec « Aussi sur : … »
- écarte ce qui n'est pas un local (bureaux Regus, antennes, vitrines) et
  signale les commerces à reprendre, classés plus bas
- vérifie loyer, surface et prix au m² entre eux, calcule celui qui manque et
  signale les prix douteux ; tri possible par prix au m²
- stocke l'historique dans SQLite
- exporte Excel et CSV
- détecte nouvelles annonces / annonces modifiées / annonces supprimées
  (toujours suivies en base et sur le site, même sans notification)
- notifications Telegram et email — déclenchées uniquement par de
  nouvelles annonces (une annonce modifiée seule, sans nouveauté, ne
  notifie plus rien depuis le passage au scan quotidien)
- exécution automatique une fois par jour via GitHub Actions (heure
  modifiable depuis le site, voir "Modifier les critères depuis le site")
- **historique de prix par annonce** : chaque changement de prix réel est
  enregistré (table `price_history`), pas juste le prix courant — permet de
  repérer les annonces dont le loyer a baissé depuis leur découverte
- **suivi de durée de publication** : le site et le dashboard affichent
  depuis combien de temps chaque annonce est en ligne (un bien qui traîne
  longtemps est un vrai levier de négociation)
- **digest hebdomadaire** (en plus des alertes quotidiennes immédiates) :
  chaque lundi, un résumé Telegram/email des annonces actives correspondant
  aux critères, celles en ligne depuis longtemps, et celles dont le prix a
  baissé — voir `scripts/weekly_digest.py`
- dashboard Streamlit local, avec carte interactive (un marqueur par
  annonce, groupés par quartier) et graphique d'évolution de prix
- **site web statique** (`docs/index.html`) listant toutes les annonces et
  celles qui correspondent aux critères, avec lien direct vers chaque
  annonce — généré à chaque run, publié gratuitement via GitHub Pages à
  <https://flaviusmeding.github.io/Boxing-Gym-Scanner/>, et lié depuis les
  notifications Telegram/email
- **modification des critères depuis le site** (`docs/criteria.html`), sans
  compte GitHub — voir "Modifier les critères depuis le site" ci-dessous

## Site de résultats (GitHub Pages, gratuit)
Le dépôt est public et GitHub Pages est activé (Settings → Pages, source
`main` / dossier `/docs`) — c'était une condition nécessaire pour que le
site soit accessible depuis un lien dans les emails/Telegram (avant, il
n'était que joint en pièce jointe à l'email). Le site se met à jour tout
seul à chaque exécution du scanner : le workflow commite `docs/index.html`
avec le reste des données.

URL : <https://flaviusmeding.github.io/Boxing-Gym-Scanner/>

## Modifier les critères depuis le site
`docs/criteria.html` permet de changer la surface minimum, le loyer
maximum, les quartiers acceptés, le(s) type(s) de bien (Dépôt, Arcade,
Atelier, Industriel, Bureau, Local commercial), l'exigence de vestiaires,
et l'heure du scan quotidien, sans compte GitHub ni édition manuelle de
`config.yaml`/`scanner.yml`. Comme pour les quartiers, seuls les types
cochés sont acceptés (il faut en cocher au moins un). Le lien (avec la clé
d'accès) est ajouté automatiquement à la fin de chaque notification
Telegram/email.

Flux complet :
1. La page envoie le formulaire à un **Cloudflare Worker** (`worker/`).
2. Le Worker vérifie la clé d'accès, puis crée une **issue GitHub** avec les
   valeurs demandées (le Worker est le seul endroit qui détient un token
   GitHub capable d'écrire sur le repo — jamais exposé côté client).
3. La GitHub Action `.github/workflows/apply-criteria.yml` lit l'issue,
   met à jour `config.yaml` et, si l'heure du scan a changé, le cron dans
   `.github/workflows/scanner.yml` (`scripts/apply_criteria_update.py`),
   commite, puis ferme l'issue avec un message de confirmation.
4. Le prochain scan (le lendemain à l'heure configurée, au plus tard) utilise
   les nouveaux critères.

**État actuel : déployé et fonctionnel** (Worker live à
`https://boxing-gym-criteria.boxinggym-tracker.workers.dev`, `config.yaml`
→ `output.criteria_worker_url` déjà renseigné, testé de bout en bout avec
de vraies soumissions). Les étapes ci-dessous ne sont utiles que pour
redéployer ailleurs ou en cas de recréation du Worker :
1. Créer un compte Cloudflare gratuit (workers.dev) si besoin.
2. Créer un **PAT GitHub fine-grained** (Settings → Developer settings →
   Fine-grained tokens) limité à ce repo, permission **Issues: Read and
   write** uniquement — pas plus.
3. Depuis `worker/` : `npx wrangler login`, puis
   `npx wrangler secret put GITHUB_TOKEN` (coller le PAT) et
   `npx wrangler secret put EXPECTED_KEY` (coller la valeur du secret
   GitHub `CRITERIA_EDIT_TOKEN`, voir section secrets ci-dessous).
4. `npx wrangler deploy` → note l'URL `https://boxing-gym-criteria.<ton-compte>.workers.dev`.
   Sous Windows/PowerShell, si `npx` est bloqué par la politique
   d'exécution de scripts (`... est désactivée sur ce système`), utiliser
   `npx.cmd` à la place — ce n'est pas concerné par cette restriction.
5. Mettre cette URL dans `config.yaml` → `output.criteria_worker_url`,
   commit/push. Elle sera embarquée dans `docs/criteria.html` au prochain
   run.

## Sites non couverts
- **homegate.ch, comparis.ch, newhome.ch** (et par extension
  immoscout24.ch, properstar.com, anibis.ch) : protection anti-bot active
  (Cloudflare "Just a moment...", CAPTCHA DataDome, page de sécurité), y
  compris avec un vrai navigateur headless. Contourner ce type de
  protection n'est pas fait ici. Créez plutôt une alerte email native
  depuis leur recherche (icône cloche / "créer une alerte") avec les mêmes
  critères : vous recevrez les nouvelles annonces aussi vite, sans
  contournement.
- **acheter-louer.ch, lookmove.ch, tutti.ch** : même protection Cloudflare
  (403 « Un instant… »), constatée le 2027-01-01 en une visite chacun.
  acheter-louer.ch a été scrapé jusqu'au 2026-08-28. Les alertes e-mail de
  ces sites restent la bonne voie ; flatfox.ch (API ouverte) reprend une
  partie des annonces du groupe homegate/immoscout24.
- **immostreet.ch** : l'adresse filtrée existe bien
  (`/fr/louer/commerce-industrie/canton-geneve`, 1810 annonces le 2027-01-01,
  page lue une fois), mais Cloudflare bloque désormais les requêtes simples et
  même robots.txt (403). Non scrapé par prudence ; mêmes annonces que
  homegate/immoscout24.
- **petitesannonces.ch** : ses règles (robots.txt) refusent nommément les
  robots de collecte et la reproduction est interdite. Utiliser son bouton
  « Créer une alerte email » sur Immobilier > Commerces (utile : annonces de
  particuliers et de petits propriétaires, absentes ailleurs).
- **wincasa.ch, Barnes** : publient leurs locaux sur immobilier.ch, lu en
  entier pour Genève et Carouge.
- **Vus le 2027-01-01 et non retenus** : bernard-nicod.ch et cbre.ch (403) ;
  sbb-immobilien.ch (aucun local à Genève) ; icasa.ch (surtout des bureaux de
  quelques m²) ; cogerim.ch, regieducentre.ch et verbel.ch (presque que des
  logements) ; brolliet.ch et domicim.ch redirigent vers vimova.ch (reCAPTCHA).
- **Vus le 2027-01-02, robots.txt refuse les robots d'Anthropic** :
  grange.ch, realys.ch, integrali-gs.com, milleniumproperties.ch, foound.ch,
  gopopup.com, joomil.ch, trovit.ch, patrimonium.ch, ecoparc.ch et les sites
  des communes d'Onex, Chêne-Bourg, Versoix et Bernex.
- **Vus le 2027-01-02, lisibles mais sans intérêt** : melcarne.ch (66 locaux,
  hors budget), bdd.ch, progrimm.com, bersiersa.ch, psp.info, mobimo, hiag,
  intershop ; spgpartner.ch et naef-commercial.ch (déjà lus ailleurs).
- **rez-actifs.ch** (arcades associatives, APRÈS-GE) : peu d'annonces,
  s'inscrire à leur newsletter plutôt que de scraper.
- **riviera-address.com** : agences de Monaco et de la Côte d'Azur, aucun
  rapport avec Genève. **swissgroupinvest.com** : le domaine n'existe plus.
- **wincasa.ch** : même situation, widget de recherche externe.
- **urbanhome.ch** : quasiment aucune offre commerciale (portail surtout
  résidentiel), pas assez de volume pour justifier un scraper dédié.
- **regiefonciere.ch** (Régie Foncière SA) : pas de scraper dédié — ses
  annonces sont déjà republiées sur immobilier.ch, qui est déjà couvert.
- **immoadvisor.com** : testé réellement le 2026-09-07 (Playwright headless,
  pas juste une requête brute) — bloqué par Cloudflare ("Just a moment...",
  403), même catégorie que homegate.ch/comparis.ch ci-dessus. La supposition
  précédente ("candidat, contenu détecté") n'a pas résisté au vrai test.

**netimmo.ch** : désactivé le 2027-01-01, l'adresse redirige maintenant vers
la page realadvisor.ch déjà scrapée.

## Alerte « source muette »
Si une source activée qui rendait des annonces en rend 0 pendant 3 passages
de suite (`runtime.silent_source_runs`), un message Telegram et un e-mail le
signalent, une seule fois par panne. L'état est dans la table `source_health`
de `data/listings.db`.

## Tests
`pip install pytest` puis `python -m pytest tests` (sans réseau).

## Lancement local
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
python main.py
```

## Dashboard local
```bash
streamlit run dashboard/app.py
```

## Secrets GitHub à créer
- TELEGRAM_TOKEN
- TELEGRAM_CHAT_ID
- EMAIL_HOST
- EMAIL_PORT
- EMAIL_USERNAME
- EMAIL_PASSWORD
- EMAIL_TO
- CRITERIA_EDIT_TOKEN — clé d'accès à `docs/criteria.html`, embarquée dans le
  lien des notifications ; doit avoir la même valeur que le secret
  `EXPECTED_KEY` du Cloudflare Worker (voir "Modifier les critères depuis
  le site")
- WORKFLOW_EDIT_TOKEN — PAT fine-grained (permissions **Contents: Read and
  write** + **Workflows: Read and write**, limité à ce repo, **No
  expiration**), configuré (2026-08-30). Nécessaire uniquement parce que
  `GITHUB_TOKEN` ne peut jamais pousser de changement sous
  `.github/workflows/` (restriction GitHub non contournable via
  `permissions:` — confirmé en cassant tout le workflow en essayant) ; sans
  lui, le champ "Heure du scan" de `docs/criteria.html` mettrait à jour
  `config.yaml` mais pas le cron réel dans `scanner.yml`. Les PAT
  fine-grained expirent par défaut sur une courte durée si "No expiration"
  n'est pas explicitement choisi à la création — **CRITERIA_EDIT_TOKEN a
  déjà expiré une fois** (le formulaire de critères a été cassé silencieusement
  pendant plusieurs jours avant d'être détecté) ; vérifier régulièrement
  que `wrangler secret list` / ce secret sont toujours valides, ou
  régénérer en cas de doute plutôt que d'attendre un échec.
