"""DOCUMENTATION TECHNIQUE d'Archipel41 (résultats de tests lus dans les rapports d'exécution)."""
import json
import xml.etree.ElementTree as ET
from pathlib import Path

from layout import Doc

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "tests" / "reports"


def junit(name: str):
    p = REPORTS / f"{name}.xml"
    if not p.exists():
        return None
    r = ET.parse(p).getroot()
    s = r if r.tag == "testsuite" else r.find("testsuite")
    t, f, e, sk = (int(s.get(k, 0)) for k in ("tests", "failures", "errors", "skipped"))
    return t, t - f - e - sk, f + e, sk, s.get("timestamp", "")[:16].replace("T", " ")


def build() -> Doc:
    d = Doc("Documentation technique – Archipel41", "Architecture, données, API, synchronisation, sécurité, tests et construction des livrables.", "Documentation technique")

    d.part("Vue d'ensemble")
    d.p("Archipel41 est composé d'un <b>moteur unique</b> (API FastAPI + moteurs documentaires et d'IA en Python) et d'une <b>interface unique</b> "
        "(React + TypeScript + Tailwind), déployés de deux façons qui partagent exactement le même code, les mêmes modèles de données et les mêmes règles métier :")
    d.table(["", "Serveur central (web)", "Application Windows"], [
        ["Moteur", "FastAPI (Python 3.12) dans Docker", "Le même moteur, avec Python 3.12 Windows embarqué, lancé par Electron sur 127.0.0.1 (port libre)"],
        ["Base", "PostgreSQL 16 + PostGIS 3.4 + pgvector", "SQLite (WAL) dans %APPDATA%\\Archipel41\\data"],
        ["Interface", "Servie par le moteur ; PWA (service worker, IndexedDB, file d'attente)", "Même interface dans une fenêtre Electron 33 (contextIsolation, sandbox)"],
        ["OCR", "Tesseract (paquet Debian, fra)", "Tesseract 5.4 Windows embarqué (fra, eng)"],
        ["Rôle", "Base centrale partagée, synchronisation", "Base locale par poste, synchronisation bidirectionnelle avec le serveur"],
    ], [14, 43, 43])
    d.h3("Justification des choix")
    d.ul("<b>Electron + moteur Python embarqué</b> plutôt qu'un simple raccourci web : l'application Windows fonctionne hors connexion avec toutes ses fonctions "
         "(OCR, extraction, comparateur, rapports), et le code métier n'est écrit qu'une fois.",
         "<b>SQLite sur le poste / PostgreSQL au serveur</b> via SQLAlchemy : un type <code>Embedding</code> utilise <code>vector</code> (pgvector) sous PostgreSQL et du JSON sous SQLite ; "
         "les géométries sont en GeoJSON, complétées sous PostgreSQL par une colonne PostGIS alimentée par déclencheur.",
         "<b>Calculs déterministes</b> (Decimal, arrondi demi-supérieur) séparés de l'IA, qui ne produit que du texte et des propositions.",
         "<b>Couche IA indépendante des fournisseurs</b> : Anthropic (SDK officiel), API compatibles OpenAI (Mistral, OpenAI, Azure, Ollama/LM Studio locaux), ou aucun fournisseur.")

    d.part("Arborescence du code")
    d.pre("""ARCHIPEL41/
├── web/backend/app/          API FastAPI : main.py, config.py, db.py, models.py, schemas.py, security.py, crud.py
│   ├── routers/              auth, documents, quotes, agenda, planning, urbanisme, assistant, insights, reports, system, entities
│   └── services/             ai, documents, storage, settings_store, crypto, weather, urbanisme, exports, backup, sync
├── web/frontend/src/         React + TypeScript : lib/ (api.ts local-first, app.tsx), components/, pages/ ; lib/nav.ts = arborescence unique de la navigation (1.7)
├── ai/document_analysis/     extract.py (PDF/OCR/XLSX/XLS/CSV/DOCX/DOC/ZIP), numbers.py, quote_parser.py, calc.py, comparator.py, specs.py
├── ai/rag/engine.py          découpage, embeddings locaux, recherche hybride
├── ai/llm/providers.py       fournisseurs d'IA ;  ai/prompts/  consignes versionnées
├── database/                 alembic.ini, migrations/ (0001 schéma, 0002 PostGIS/plein texte), seeds/ (démo), Dockerfile
├── desktop/electron/         main.js, preload.js, splash.html, afterPack.js, package.json (electron-builder)
├── desktop/installer/        icône, licence, installer.nsh ;  desktop/build/  python-win, tesseract-win, backend, dist/
├── scripts/                  build/, install/, backup/, restore/
├── tests/                    backend/ (pytest), sync/ (intégration serveur ↔ poste), e2e/ (Playwright)
└── docker-compose.yml, .env.example, README.md, CHANGELOG.md""")

    d.part("Modèle de données")
    d.p("Toutes les entités métier héritent d'un socle commun : identifiant UUID (généré côté client ou serveur), <code>agency_id</code> (isolation), "
        "<code>version</code> (concurrence optimiste), <code>deleted</code> (suppression logique propagée), <code>created_at / updated_at / updated_by</code>, "
        "et, en mode bureau, <code>dirty / base_version</code> (état de synchronisation).")
    d.table(["Domaine", "Tables"], [
        ["Agence et comptes", "agencies, users, settings (clés API chiffrées Fernet), audit_logs"],
        ["Projets", "projects (phases JSON ESQ→AOR, équipe, terrain), lots, incidents"],
        ["Planning", "tasks (dépendances, activité, référence), proposals (ajustements à valider)"],
        ["Agenda", "events (participants, rappel, compte rendu, documents)"],
        ["Documents", "documents, document_versions (stockage par empreinte SHA-256), document_chunks (index RAG, non synchronisé)"],
        ["Devis", "quotes, quote_lines, dpgf_items, cctp_requirements, comparisons"],
        ["Finances", "budget_lines, finance_entries"],
        ["Urbanisme, IA, rapports", "parcel_analyses (+ geom PostGIS), conversations, reports"],
        ["Synchronisation", "change_log (journal des modifications / curseur), sync_conflicts"],
    ], [24, 76])

    d.part("API REST")
    d.p("La documentation OpenAPI (<code>/api/docs</code>, <code>/api/redoc</code>, <code>/api/openapi.json</code>) n'est plus publique depuis l'audit 1.6 : elle n'est servie que si <code>ARCHIPEL_API_DOCS=1</code> (serveur de développement). Authentification par jeton JWT (HS256, 12 h) "
        "dans l'en-tête <code>Authorization: Bearer</code>. Principales routes :")
    d.table(["Route", "Rôle"], [
        ["POST /api/setup · POST /api/auth/login · GET /api/auth/me", "Configuration initiale, connexion, profil et permissions"],
        ["/api/projects, /lots, /incidents, /tasks, /clients, /companies, /budget-lines, /finance-entries, /dpgf-items", "CRUD générique (liste filtrée, lecture, création idempotente X-Client-Id, mise à jour avec version, suppression logique, /history)"],
        ["POST /api/quotes/import · PUT /api/quotes/{id}/lines · POST /api/quotes/{id}/validate · /reextract", "Import multi-fichiers, corrections, validation, ré-extraction (règles ou IA)"],
        ["POST /api/dpgf/import · POST /api/cctp/import · POST /api/comparisons · GET /api/comparisons/{id}/export", "Références, comparaison, exports XLSX/PDF/DOCX/CSV"],
        ["/api/documents (upload, versions, download, pages, page/{n}, text, search, export, reindex)", "Bibliothèque documentaire et recherche RAG"],
        ["/api/events (+ /check, /reminders, /summarize)", "Agenda, conflits, rappels, synthèse des comptes rendus"],
        ["/api/projects/{id}/schedule · /weather · /weather/proposals · /api/proposals/{id}/accept|reject", "Planning, météo, propositions à valider"],
        ["/api/urbanisme/analyses (+ /plu) · /api/urbanisme/legifrance", "Analyse de site et du règlement, Légifrance"],
        ["/api/assistant/ask · /api/conversations · /api/search", "Assistant RAG et recherche transversale"],
        ["/api/dashboard (+ /weather, /daily-summary) · /api/projects/{id}/finances · /api/reports", "Tableau de bord, finances, rapports"],
        ["/api/settings/{clé} · /api/backups · /api/restore · /api/audit · /api/system/info", "Administration"],
        ["/api/sync/push · /pull · /files/{id} (serveur) · /api/sync/configure · /run · /status · /conflicts (poste)", "Synchronisation"],
    ], [52, 48])

    d.part("Moteur documentaire et comparateur")
    d.sec("Extraction")
    d.ul("PDF natif : pdfplumber (texte et tableaux) ; page sans texte → rendu 300 ppp et OCR Tesseract (fra, psm 6).",
         "Images : redressement EXIF, agrandissement, OCR. XLSX/XLS : openpyxl/xlrd (en mémoire). CSV : détection d'encodage et de séparateur. DOCX : paragraphes et tableaux (cellules fusionnées). DOC : conversion LibreOffice si présent.",
         "ZIP : dépliage récursif (2 niveaux), protection contre les chemins malveillants et les archives démesurées. CAO/BIM : stockage et versions sans extraction.")
    d.sec("Analyse des devis (règles)")
    d.ul("Tableaux : reconnaissance des colonnes par en-têtes ; lignes sans montant → sections ou mentions (compris, non compris, PM).",
         "Texte : découpage de la fin de ligne en (quantité, unité, PU, montant) avec énumération des regroupements de milliers « 14 295,00 » et choix de la combinaison où qté × PU = montant.",
         "Nettoyage OCR (traits de grille, O/0, L/1, « ou »/u). Statut par mots-clés : <i>exclu</i> uniquement sur mention expresse.",
         "En-tête et pied : entreprise, SIRET, référence, date, validité, délai (converti en jours), totaux HT/TVA/TTC, conditions de paiement, exclusions, réserves, variantes.")
    d.sec("Calculs")
    d.p("<code>ai/document_analysis/calc.py</code> : Decimal, arrondi demi-supérieur au centime, TVA par taux (20 ; 10 ; 5,5 ; 2,1 ; 0), contrôle ligne par ligne (tolérance 0,02 €) "
        "et des totaux déclarés (tolérance 1 €), doublons, montants négatifs, options, variantes et lignes à vérifier exclues du total.")
    d.sec("Comparaison")
    d.p("Référence : DPGF du lot, sinon l'offre la plus détaillée. Appariement par similarité (Jaccard, couverture, SequenceMatcher, abréviations, bonus de code ; "
        "seuils 0,52 et 0,40), puis statuts, écarts à la médiane (30 % inhabituel, 50 % fort), montant à périmètre comparable, classement pondéré et contrôle CCTP "
        "(ouvrage cité, spécifications techniques). Conclusion rédigée par le moteur de règles, et facultativement par l'IA à partir des seuls faits calculés.")
    d.sec("RAG")
    d.p("Passages d'environ 750 caractères, ouverts à chaque intitulé (article, zone, lot) et préfixés par le contexte (« [ZONE UB] »). Embeddings locaux hors ligne "
        "(hachage de termes et bigrammes, 768 dimensions) ou embeddings du fournisseur. Sous PostgreSQL, présélection en base par <code>embedding &lt;=&gt; vecteur</code> (pgvector) "
        "et <code>to_tsvector('french')</code> (index GIN), puis classement hybride. Les rapports générés sont pondérés à 0,6 pour privilégier les pièces sources.")

    d.part("Synchronisation local-first")
    d.ul("Chaque modification incrémente <code>version</code>, est journalisée dans <code>change_log</code> et, sur un poste, marque la ligne <code>dirty</code>.",
         "PUSH : le serveur accepte si sa version = <code>base_version</code> du poste, sinon renvoie un conflit avec sa version des données.",
         "PULL : curseur sur <code>change_log.seq</code> ; les lignes en conflit ouvert ne sont jamais écrasées.",
         "Fichiers : transfert séparé, vérification SHA-256. Index RAG reconstruit localement.",
         "Raccordement : l'agence locale adopte l'identifiant de l'agence serveur ; comptes de même e-mail fusionnés.",
         "Depuis la 1.6 : /api/sync/pull et /push réservés aux administrateurs ; factures et avoirs émis, contrats et avenants signés (et leurs lignes) figés face à la synchronisation — seules les transitions de statut prévues sont acceptées.",
         "Navigateur : cache IndexedDB des lectures, file d'attente des écritures (rejeu idempotent par X-Client-Id), conflits 409 présentés à l'utilisateur.")

    d.part("Sécurité")
    d.table(["Exigence", "Mise en œuvre"], [
        ["Authentification", "Mots de passe PBKDF2-SHA256 (390 000 itérations, sel aléatoire), politique (10 caractères, 3 types), blocage 5 min après 5 échecs, JWT signé lié à l'agence et à une session"],
        ["Sessions", "Table user_sessions (aucun jeton stocké) : révocation à la déconnexion, au changement de mot de passe (autres sessions), à la désactivation, par l'administrateur ; "
         "fermeture après 240 min d'inactivité (ARCHIPEL_SESSION_IDLE_MINUTES) ; postes synchronisés : sessions d'appareil (30 jours, 14 jours d'inactivité)"],
        ["Double authentification", "TOTP RFC 6238 (services/totp.py, sans dépendance), secret chiffré (Fernet), anti-rejeu, jamais exporté (ni API, ni synchronisation) ; serveur central uniquement ; "
         "réinitialisation par un administrateur ou par reset_admin_password.py --desactiver-double-authentification"],
        ["Liens directs", "Le jeton de session n'est jamais accepté dans une adresse ; images et aperçus par jeton « média » de 15 min, lecture seule (GET), lié à la session"],
        ["Rôles et autorisations", "administrateur / gestionnaire / collaborateur / lecteur ; autorisations fines par module (aucun, lecture, modification, gestion) et par projet, vérifiées côté serveur à chaque requête (règles URL → module) ; invités par code (jeton distinct, accepté uniquement par /api/guest/*, codes HMAC-SHA256)"],
        ["Isolation", "Filtrage systématique par agence ; projets confidentiels limités à l'équipe"],
        ["Documents", "Liste blanche d'extensions, contrôle de signature PDF, refus des exécutables, noms d'origine conservés (accents compris) hors caractères interdits par Windows, stockage par empreinte hors racine web, téléchargement avec CSP sandbox ; aperçus Word et DXF construits à partir de texte échappé ; annotations stockées à part (original jamais modifié) ; ouverture dans le logiciel métier : copie temporaire, formats exécutables refusés"],
        ["Communications", "HTTPS par le proxy Caddy (Let's Encrypt) ; poste : boucle locale 127.0.0.1 uniquement"],
        ["Depuis la 1.9", "Fichiers SVG / HTML servis par l'API isolés (CSP sandbox) ; exports CSV / XLSX sans formule (cellules « = + - @ » neutralisées) ; "
         "adresses sortantes saisies (WFS) contrôlées (boucle locale, liaison locale, réservées refusées ; réseau interne : administrateur) ; "
         "taille d'un envoi limitée avant lecture (ARCHIPEL_MAX_REQUEST_MB, 1024 Mo ; restauration exclue) ; conflits de synchronisation filtrés "
         "par droits et sans champ secret ; application Windows : seuls http, https, mailto et tel transmis au système"],
        ["Secrets", "Aucune clé dans le code ; clés API chiffrées au repos (Fernet), jamais renvoyées en clair ; SECRET_KEY générée"],
        ["IA", "Envoi externe désactivable ; contenus confidentiels exclus sauf autorisation explicite ; modèles locaux non considérés comme externes"],
        ["En-têtes", "nosniff, X-Frame-Options, Referrer-Policy, Permissions-Policy, CSP, HSTS en HTTPS, Cache-Control no-store sur l'API"],
        ["Traçabilité", "Journal d'audit chaîné (SHA-256) et protégé par déclencheurs, contrôle d'intégrité, historique champ par champ, connexions avec appareil, erreurs référencées E-XXXXXX ; secrets masqués dans les journaux"],
        ["Sauvegardes", "Archives avec manifeste et SHA-256, sauvegarde de sécurité avant restauration ; sauvegarde automatique de la base avant toute migration "
         "(SQLite : copie cohérente ; PostgreSQL : pg_dump, mot de passe par variable d'environnement) ; journal de la sauvegarde vérifié puis re-scellé à la restauration"],
        ["Documents (cycle de vie)", "Suppression logique (corbeille, restauration) ; suppression définitive : administrateur, motif, confirmation, contenu effacé sauf s'il sert un autre document, "
         "fiche et historique conservés, pièces contractuelles et financières protégées ; téléchargements et exports journalisés"],
    ], [20, 80])

    d.part("Évolutions de la version 1.2")
    d.table(["Lot", "Contenu", "Éléments techniques"], [
        ["1", "Fiabilité des formulaires", "Validateur FrenchNumbers (serveur), NumberInput, useEditable (modifications protégées des rechargements), AsyncButton"],
        ["2", "Connexion, rôles, autorisations, invités", "security.py (PATH_RULES, module_level, accès projet), routers auth et guest, table invitations / guest_sessions"],
        ["3", "Collaboration", "Commentaires, notifications, équipe, affectations (router collab)"],
        ["4", "Historique et diagnostic", "services/journal.py (scellement, vérification), déclencheurs de protection, error_logs, connection_logs (router history)"],
        ["5", "Agendas externes", "services/calendar_sync.py : Microsoft Graph (delta) et Google (syncToken), OAuth 2 + PKCE, jetons chiffrés, règles de conflit, flux ICS"],
        ["6", "Terrain et cartographie", "services/geocrs.py (Lambert-93, CC42-50, Lambert II étendu, UTM), services/geoformats.py (10 formats), router geo, Leaflet"],
        ["7", "Bibliothèque documentaire", "services/referentiel.py + data/arborescence_a41.json (141 dossiers), services/viewers.py (tableur, Word, DXF→SVG, IFC), "
         "table document_annotations, colonne documents.folder, routes /tree, /{id}/view, /{id}/advice, /{id}/annotations, /{id}/similar"],
        ["8", "Aide et guides", "lib/help.ts (aide par écran), routes /api/guides (liste fermée), guides PDF mis à jour"],
    ], [6, 26, 68])
    d.p("Migration <b>0004</b> (non publiée avant la 1.2) : colonnes d'agenda externe, <code>documents.folder</code>, table <code>document_annotations</code>. "
        "Vérifiée : montée, comparaison automatique modèle / base sans écart, descente vers 0003 puis remontée.")

    d.part("Évolutions de la version 1.3 — audit global")
    d.p("Audit complet de l'application (architecture, données, API, sécurité, documents, devis, finances, historique, sauvegardes). "
        "Chaque défaut a été reproduit par un test avant correction ; la correction est vérifiée par ce même test.")
    d.table(["Domaine", "Défaut reproduit", "Correction", "Vérification"], [
        ["Sécurité", "Session encore valide après déconnexion ; ancien jeton valide après changement de mot de passe ; aucune expiration d'inactivité ; aucune révocation",
         "Table user_sessions, contrôle à chaque requête (security._check_session), révocations, inactivité", "test_audit_securite.py (8 tests)"],
        ["Sécurité", "Jeton de session de 12 h placé dans l'adresse des images", "Jetons « média » courts en lecture seule (POST /api/auth/media-token)", "test_audit_securite.py, audit.cjs"],
        ["Sécurité", "Fichier synchronisé d'un projet confidentiel servi hors équipe", "Contrôle d'accès au projet dans /api/sync/files", "test_audit_securite.py"],
        ["Métier", "Une facture importée au comparateur devenait un devis comparable", "ai/document_analysis/doc_kind.py (12 natures, indices restitués, validation humaine si ambigu) ; "
         "import : orientation vers les finances ; comparaison limitée aux offres confirmées", "test_audit_pieces.py, audit.cjs"],
        ["Traçabilité", "Une comparaison ne conservait pas les versions des devis utilisés ; aucune validation", "result.sources (versions devis et documents), statut, validation tracée, analyse périmée signalée",
         "test_audit_pieces.py"],
        ["Finances", "Aucun rattachement facture ↔ marché ; doublons et dépassements non signalés ; ni avoir ni avenant ; TTC saisi recalculé en silence",
         "finance_entries.parent_id, nouvelles natures, services/finance_control.py (contrats, 9 alertes), TTC de la pièce conservé", "test_audit_finances.py (3 tests)"],
        ["Documents", "Pas de corbeille ni de restauration ; téléchargements non tracés", "Routes /trash, /{id}/restore, /{id}/purge ; audit download / export", "test_audit_documents.py (3 tests)"],
        ["Sauvegardes", "Journal restauré sorti du scellement ; double authentification illisible après restauration sur un autre serveur",
         "Vérification de la chaîne de la sauvegarde, re-scellement à l'insertion ; désactivation signalée de la double authentification", "tests/integration/restore_distinct_env.py"],
        ["Interface", "Erreur Leaflet « _leaflet_pos » en quittant la carte juste après son ouverture (poste chargé)", "Recalage différé annulé au démontage (Terrain.tsx)",
         "audit.cjs ×3 en parallèle"],
    ], [12, 34, 34, 20])
    d.p("Ajouts : comparaison (prix annoncé / recalculé, statut « compris dans un autre poste », recommandations argumentées — ai/document_analysis/advice.py), "
        "devis rectificatifs (quotes.supersedes_id), historique filtrable par criticité, recherche transversale étendue (pièces financières, comparaisons, montants), "
        "vue d'ensemble d'une opération (GET /api/projects/{id}/operation-summary), aide contextuelle mise à jour.")
    d.p("Migration <b>0005</b> (ajouts uniquement) : table <code>user_sessions</code> ; colonnes <code>users.totp_*</code>, <code>documents.doc_kind</code>, "
        "<code>doc_kind_status</code>, <code>classification</code>, <code>purged_at</code>, <code>purge_reason</code> ; <code>quotes.doc_kind</code>, <code>classification</code>, "
        "<code>supersedes_id</code> ; <code>comparisons.status</code>, <code>validated_by</code>, <code>validated_at</code> ; <code>finance_entries.parent_id</code>, <code>document_id</code>. "
        "Vérifiée sur une base 1.2.0 contenant des données, sous SQLite et PostgreSQL : sauvegarde automatique préalable, montée, aucun écart modèle / base (hors index PostGIS "
        "et plein texte de la migration 0002, propres à PostgreSQL), données conservées, descente vers 0004 puis remontée.")
    rst = ROOT / "tests" / "reports" / "restauration_environnement_distinct.json"
    if rst.exists():
        rj = json.loads(rst.read_text(encoding="utf-8"))
        d.p(f"Restauration dans un environnement distinct (serveur A SQLite → serveur B PostgreSQL, autre clé secrète) : "
            f"{'données identiques' if rj['identique'] else 'ÉCARTS : ' + ', '.join(rj['ecarts'])} — documents et empreintes des fichiers, corbeille, devis, comparaison validée "
            f"et versions, marchés, alertes, tâches, bordereaux et destinataires, réserves et leur historique, phases, intervenants, honoraires, factures d'honoraires, temps, opportunités ; journal : {rj['restauration']['journal']['entrees_verifiees']} entrée(s) vérifiée(s), intégrité "
            f"{'confirmée' if rj['integrite_journal']['intact'] else 'en défaut'} après restauration.")

    d.part("Évolutions de la version 1.4 — flux documentaires, transmissions, tâches et réserves")
    d.p("Objectif : remplacer des modules isolés par un système relié. Chaque objet de coordination connaît son origine (<code>source_kind</code>, "
        "<code>source_id</code>, <code>source_label</code>) et chaque transition est historisée (journal scellé <code>audit_logs</code>, "
        "<code>record_change</code>, et historique propre <code>observation_events</code> pour les réserves).")
    d.table(["Élément", "Implémentation"], [
        ["Modèle", "Tables actions, transmittals, transmittal_items, transmittal_recipients, share_links, observations, observation_events, observation_photos, "
         "meeting_points (toutes SyncMixin, ajoutées à SYNC_MODELS : synchronisées et sauvegardées) ; colonnes documents.revision, documents.replaced_by_id, "
         "document_versions.revision, change_summary, comments.visibility (interne | externe), notifications.level"],
        ["Règles", "services/coordination.py : statuts (codes stables, libellés configurables par l'agence — clé « coordination » de settings_store), "
         "numérotation BT-AAAA-NNNN et R-/O-NNN, liens de partage, doublons possibles (similarité), rappels regroupés (une notification par jour et par personne)"],
        ["API", "routers/coordination.py : /api/actions (vues, transitions, validation), /api/transmittals (émission, états des destinataires, liens, PDF), "
         "/api/observations (qualification, transitions, photos EXIF, espace entreprise, exports PDF/Excel), /api/meetings, /api/meeting-points (conversion, report, "
         "propositions), /api/documents/{id}/circulation|compare|replace-by, /api/coordination/overview|weekly|labels|settings ; "
         "/api/notifications/preferences (routers/collab.py)"],
        ["Portail externe", "Routeur public /api/share/{jeton} : consultation, téléchargement de la version transmise, accusé de réception, réponse avec pièces "
         "(documents créés « à vérifier »), photos, déclaration de correction. Jeton secrets.token_urlsafe(32), seule l'empreinte SHA-256 est stockée, "
         "expiration 1 à 180 jours, révocation, compteur d'accès ; chaque accès est journalisé (acteur « Externe · … », journal scellé) ; "
         "seuls les commentaires « externe » sont servis ; aucun accès aux routes authentifiées (401)."],
        ["Autorisations", "PATH_RULES : /api/actions → module planning ; /api/transmittals → documents ; /api/observations, /api/meetings, /api/meeting-points → projets. "
         "Décisions (statuts documentaires valide/refusé/diffusé/archivé, levée, refus de levée, clôture, archivage d'une réserve) : niveau « full » du module ou "
         "rôle gestionnaire/administrateur, contrôlé côté serveur. Le responsable d'une tâche ne peut pas valider son propre résultat."],
        ["Interface", "pages/Coordination.tsx (Tâches : liste, tableau, calendrier, chronologie ; Transmissions ; Observations et réserves avec repère sur plan PDF ; "
         "Réunions ; Pilotage ; CoordinationPanel réutilisé par le tableau de bord et la fiche projet), pages/SharePortal.tsx (#/partage/{jeton}, rendu avant "
         "l'authentification, n'envoie aucun jeton de session), onglet Circulation et bouton Transmettre (Documents.tsx), niveaux de notification (Layout.tsx), "
         "Administration › Réglages des modules › Coordination et Mon compte › Mes notifications"],
        ["IA / automatisations", "Propositions uniquement : actions extraites d'un compte rendu (règles), doublons possibles, bilan hebdomadaire proposé. "
         "Aucune validation, levée, attribution contractuelle, notification externe ni modification d'échéance n'est faite sans action d'un utilisateur."],
        ["Limite assumée", "Aucun serveur de messagerie : la « notification » d'un intervenant externe est un lien que l'agence transmet elle-même ; "
         "l'interface le dit explicitement."],
    ], [18, 82])
    d.p("Migration <b>0006</b> (ajouts uniquement, colonnes ajoutées avec valeur par défaut serveur) : vérifiée sur une base 0005 contenant des données, "
        "sous SQLite et PostgreSQL — sauvegarde automatique préalable, montée, aucun écart modèle / base (hors index PostGIS et plein texte propres à PostgreSQL), "
        "document, commentaire (→ visibilité « interne ») et notification (→ niveau « info ») conservés, descente vers 0005 puis remontée.")
    d.p("Tests : tests/backend/test_flux.py (scénarios A à E, tableau de bord, rappels, réglages, préférences de notification) ; tests/e2e/flux.cjs "
        "(les mêmes scénarios joués dans le navigateur, portail externe compris).")

    d.part("Évolutions de la version 1.5 — ERP d'agence")
    d.p("Évolution de l'existant (aucun module reconstruit) : l'opération reste la table <code>projects</code>, l'annuaire reste <code>clients</code> / "
        "<code>companies</code>, la bibliothèque reste <code>documents</code>. Les nouveaux registres s'y rattachent par <code>project_id</code> ; ils héritent "
        "de <code>SyncMixin</code> et figurent dans <code>SYNC_MODELS</code> (synchronisation, sauvegarde, historique).")
    d.table(["Domaine", "Tables", "Services et routes"], [
        ["Socle de l'opération", "mission_phases, project_parties ; users.position, skills, weekly_hours ; companies.category ; clients.status",
         "services/mission.py (catalogue ARCHIPEL 41, reprise de la liste historique, identifiants uuid5 projet+code) ; routers/mission.py : /api/mission/meta|catalog, "
         "/api/projects/{id}/phases (ajout, ordre), /api/mission-phases/{id} (+ /validate), /api/projects/{id}/parties, /api/project-parties/{id}"],
        ["Honoraires et facturation", "fee_contracts, fee_contract_lines, fee_amendments, fee_billing_items, fee_invoices (unique agence+numéro), fee_payments, cost_rates, external_costs",
         "services/fees.py (montants calculés, numérotation, synthèse) ; routers/fees.py : /api/projects/{id}/fees, /api/fee-contracts (+ /sign, /close, /amendments, "
         "/billing-plan, /propose), /api/fee-amendments/{id}/sign|cancel, /api/fee-invoices (+ /issue, /credit, /payments, /pdf), /api/cost-rates, /api/external-costs, /api/fees/settings"],
        ["Temps et charge", "time_entries, absences ; actions.phase_code, tasks.phase_code",
         "routers/timesheets.py : /api/time-entries (+ /week, /submit, /validate), /api/projects/{id}/production, /api/workload, /api/absences"],
        ["Pilotage économique", "— (calculs sur les tables ci-dessus)", "routers/economics.py : /api/projects/{id}/economie (+ /synthese), /api/economie/overview ; 7 règles d'alerte sourcées"],
        ["Commercial", "opportunities, fee_proposals", "routers/commercial.py : /api/opportunities (+ /proposals, /convert), /api/fee-proposals/{id}/send|accept|refuse"],
        ["IA", "—", "ai/document_analysis/fee_extract.py : lecture d'un contrat d'honoraires (phases, montants, total, taux, coût des travaux) avec extraits ; proposition seulement"],
    ], [16, 36, 48])
    d.p("Droits : modules <b>commercial</b>, <b>honoraires</b>, <b>temps</b>, <b>couts</b> (MODULE_ROLE_DEFAULTS : gestionnaire complet sur commercial et "
        "honoraires, collaborateur en modification sur temps, coûts fermés à tous sauf l'administrateur). Signature d'un contrat ou d'un avenant, émission "
        "d'une facture ou d'un avoir : gestion complète du module Honoraires. Tableau économique d'une opération : équipe de l'opération, module couts ou "
        "administrateur ; coûts agrégés, jamais de coût horaire individuel. Émission refusée sur un poste synchronisé (numérotation continue garantie par le serveur).")
    d.p("Migrations <b>0007</b> (phases, intervenants, profil, catégorie ; reprise des phases depuis la liste historique, qui n'est pas modifiée) et <b>0008</b> "
        "(honoraires, facturation, coûts, temps, absences, commercial ; colonnes phase_code et clients.status) : ajouts uniquement, vérifiées sous SQLite et "
        "PostgreSQL sur des bases 1.3 et 1.4 avec données (sauvegarde préalable, aucun écart modèle / base, descente et remontée).")
    d.p("Tests : tests/backend/test_erp_socle.py, test_erp_honoraires.py, test_erp_temps_pilotage.py ; tests/e2e/erp.cjs (parcours complet dans le navigateur).")

    d.part("Évolutions de la version 1.7 — navigation et intranet")
    d.p("Navigation : <code>web/frontend/src/lib/nav.ts</code> est la source unique de l'arborescence (SECTIONS : rubriques, pages, "
        "correspondances d'adresses ; MODULE_SETTINGS : réglages par rubrique ; ACCOUNT_TABS : menu personnel). <code>locate()</code> "
        "retrouve la rubrique et la page d'une adresse ; <code>visibleSections()</code> filtre selon les droits (affichage seulement : "
        "le serveur vérifie toujours). En dérivent la barre latérale (réductible, mémorisée dans <code>a41.nav.mini</code>), "
        "<code>PageHeader</code> (fil d'Ariane, onglets <code>[data-subnav]</code>, menu ⚙), la palette Ctrl K, le menu personnel et "
        "l'aide contextuelle. Aucune adresse n'a changé ; une adresse inconnue affiche <code>NotFound</code>.")
    d.table(["Mécanisme", "Fonctionnement", "Tests"], [
        ["Mot de passe à changer", "Colonne users.must_change_password (migration 0010, réversible). Posée à la création si demandée et à toute "
         "réinitialisation par un administrateur ; levée par /api/auth/change-password. Tant qu'elle est posée, <code>security._user_from_payload</code> "
         "refuse (403 <code>mot_de_passe_a_changer</code>) toute route hors PASSWORD_CHANGE_OPEN (me, change-password, logout, media-token, system/info).",
         "test_intranet17.py INT-04 à INT-06 ; access.cjs"],
        ["Rejeu sans doublon", "Intergiciel <code>Idempotency</code> (main.py) : un POST portant X-Client-Id (36 caractères) et un jeton valide est "
         "indexé par sha256(utilisateur | identifiant | chemin) ; une réponse 2xx JSON est mémorisée 24 h (10 000 au plus) et renvoyée telle quelle "
         "avec l'en-tête X-Idempotent-Replay: 1. Mémoire du processus, aucune écriture en base ; routes d'authentification, d'installation, "
         "d'invité, de synchronisation et de partage exclues.", "INT-08, INT-10 ; intranet_fiabilite.py REL-02"],
        ["Modifications simultanées", "<code>crud.update_obj</code> : UPDATE … SET version = version WHERE id = … AND version = attendue, puis "
         "contrôle du nombre de lignes ; sinon annulation et 409 avec l'état actuel (champ <code>current</code>).", "INT-07, INT-11 ; REL-03"],
        ["Installateur", "desktop/installer/installer.nsh : macros customUnInstallCheck / customUnInstallCheckCurrentUser — un ancien désinstalleur "
         "absent ou en échec n'interrompt plus la mise à jour ; les données de %APPDATA% ne sont pas touchées.", "Compilé dans l'installateur ; non exécuté sous Windows"],
    ], [18, 60, 22])
    d.p("Tests ajoutés : tests/backend/test_intranet17.py ; tests/integration/intranet_fiabilite.py (serveur réel : réseau local, 25 "
        "utilisateurs, modifications simultanées, arrêt brutal, redémarrage) ; tests/e2e/ergonomie.cjs, parcours.cjs (mesure des parcours "
        "avant/après), captures17.cjs (captures vérifiées de la navigation).")

    d.part("Tests et résultats")
    rows = []
    labels = [("pytest_sqlite", "Unitaires + intégration API + sécurité", "SQLite"), ("pytest_postgres", "Unitaires + intégration API + sécurité", "PostgreSQL 16 + PostGIS + pgvector"),
              ("sync_sqlite", "Synchronisation poste ↔ serveur (processus séparés)", "Serveur SQLite"), ("sync_postgres", "Synchronisation poste ↔ serveur (processus séparés)", "Serveur PostgreSQL")]
    for key, label, base in labels:
        r = junit(key)
        rows.append([label, base, f"{r[1]} / {r[0]}" if r else "non exécuté", f"{r[2]}" if r else "—", r[4] if r else "—"])
    e2e = ROOT / "tests" / "e2e" / "e2e-results.json"
    if e2e.exists():
        j = json.loads(e2e.read_text())
    if e2e.exists() and not (REPORTS / "e2e_suites.json").exists():
        ok = sum(1 for x in j["results"] if x["ok"])
        rows.append(["Bout en bout (Playwright/Chromium) : parcours complet, hors connexion, responsive", "Serveur SQLite", f"{ok} / {len(j['results'])}", str(len(j["results"]) - ok), j["date"][:16].replace("T", " ")])
    suites = REPORTS / "e2e_suites.json"
    if suites.exists():
        for x in json.loads(suites.read_text(encoding="utf-8")):
            rows.append([f"Navigateur – {x['label']}", "Serveur SQLite", f"{x['ok']} / {x['total']}", str(x["total"] - x["ok"]), x["date"]])
    d.table(["Campagne", "Base", "Réussis / total", "Échecs", "Exécution (UTC)"], rows, [40, 20, 14, 8, 18])
    d.p("Détail des tests unitaires : nombres français, arrondis, TVA multi-taux, anomalies, extraction des cinq formats de devis de démonstration (dont OCR), "
        "ZIP malveillant, DPGF, CCTP, PLU (dont thème absent signalé), statuts du comparateur (non renseigné ≠ non inclus, non comparable, écart fort), RAG.")
    d.p("Tests de sécurité : authentification exigée sur toutes les routes, jetons falsifiés/expirés/d'une autre agence, compte désactivé, injections SQL, "
        "limitation des tentatives, fichiers exécutables et faux PDF, traversée de chemins, en-têtes, SVG piégé, hachage, droits du rôle lecteur et des invités, autorisations par module et par projet, absence de secrets dans le code, journal d'audit.")
    if e2e.exists():
        d.table(["Vérification de bout en bout", "Résultat"], [[x["name"], '<span class="badge ok">OK</span>' if x["ok"] else f'<span class="badge ko">ÉCHEC</span> {x["detail"]}'] for x in j["results"]], [80, 20])
    d.sec("Ce qui n'a pas pu être testé dans l'environnement de construction")
    d.ul("<b>Exécution réelle sous Windows 10/11</b> : l'installateur a été construit et vérifié structurellement (contenu, icône, métadonnées, script NSIS, Python et Tesseract en binaires Windows x64), "
         "et la même application Electron a été exécutée de bout en bout sous Linux ; mais aucun Windows n'était disponible (et Wine ne fonctionne pas dans ce conteneur). "
         "Le workflow <code>.github/workflows/windows-build-and-test.yml</code> et le script <code>scripts/install/test_windows_install.ps1</code> réalisent ce test sur un vrai Windows.",
         "<b>Services publics en ligne</b> (Open-Meteo, BAN, API Carto IGN, Géorisques, Légifrance) et <b>fournisseurs d'IA</b> : réseau sortant bloqué dans l'environnement de construction ; "
         "connecteurs testés sur réponses simulées conformes aux formats documentés. À valider avec « Tester la connexion » dans les paramètres.",
         "<b>Signature de code</b> de l'installateur : nécessite un certificat de l'agence.")

    d.part("Construction des livrables")
    d.table(["Commande", "Résultat"], [
        ["<code>cd web/frontend && npm ci && npm run build</code>", "Interface compilée (web/frontend/dist) avec service worker PWA"],
        ["<code>./scripts/install/run_local.sh</code>", "Version web locale sur http://127.0.0.1:8041 (SQLite)"],
        ["<code>docker compose up -d --build</code>", "Serveur central : PostgreSQL/PostGIS/pgvector + Archipel41 + HTTPS"],
        ["<code>./scripts/build/build_desktop.sh</code>", "Python Windows + Tesseract Windows + moteur assemblé + installateur NSIS et version portable (desktop/build/dist)"],
        ["<code>cd tests && ../.venv/bin/python -m pytest backend</code>", "Tests unitaires, API et sécurité (ARCHIPEL_TEST_DATABASE_URL pour PostgreSQL)"],
        ["<code>cd tests && ../.venv/bin/python -m pytest sync</code>", "Test d'intégration de la synchronisation"],
        ["<code>node tests/e2e/e2e.cjs --shots docs/screenshots</code>", "Tests de bout en bout et captures des guides"],
        ["<code>.venv/bin/python docs/sources/build_docs.py</code>", "Génération des trois PDF"],
    ], [50, 50])
    d.sec("Construction sans Wine")
    d.p("L'icône et les métadonnées de l'exécutable sont écrites par <code>resedit</code> (afterPack.js) ; le désinstalleur est extrait par l'outil JavaScript "
        "d'electron-builder (<code>UninstallerReader</code>), activé sous Linux par <code>scripts/build/patch_electron_builder.cjs</code> (variable A41_NO_WINE=1).")
    d.sec("Signature de code (recommandée)")
    d.p("Avec un certificat de signature de code (fichier .pfx), définissez <code>CSC_LINK</code> et <code>CSC_KEY_PASSWORD</code> puis construisez sous Windows "
        "(<code>npx electron-builder --win</code>), ou signez a posteriori avec <code>signtool sign /fd sha256 /tr http://timestamp.digicert.com /td sha256</code>.")

    d.part("Limites connues et évolutions")
    d.ul("Dépendances de planning de type fin → début uniquement ; pas de calcul de marges libres et totales.",
         "Synchronisation Outlook / Google : testée sur réponses simulées ; nécessite une application déclarée chez Microsoft ou Google.",
         "Aperçu DXF 2D simplifié (sans blocs, cotes, hachures ; DXF binaire non lu) ; IFC résumé sans vue 3D ; DWG / RVT / PLN stockés, versionnés et ouverts dans le logiciel métier.",
         "Annotations limitées aux PDF et images ; modèle d'arborescence non modifiable depuis l'interface (dossiers propres au projet possibles).",
         "Extraction des devis aux mises en page très atypiques : correction manuelle ou extraction par IA.",
         "Pas de mise à jour automatique de l'application Windows (installation manuelle du nouvel installateur).",
         "Le contrôle CCTP porte sur la mention des exigences, pas sur la conformité technique.")
    return d
