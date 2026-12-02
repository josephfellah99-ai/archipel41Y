# ARCHIPEL41 — version 1.7.0

Assistant numérique des agences d'architecture : opérations et chantiers, devis et marchés, honoraires et facturation,
temps et charge, coordination (tâches, transmissions, réserves, réunions), terrain et urbanisme, documents, agenda,
assistant IA. Un seul moteur (FastAPI) et une seule interface (React/TypeScript), livrés sur un poste Windows ou sur
un serveur d'agence.

**Pour commencer : lire [COMMENCER_ICI.md](COMMENCER_ICI.md).**

## Livrables

| Livrable | Emplacement |
|---|---|
| Installateur et version portable Windows 10/11 x64 | construits par `scripts/build/build_desktop.sh` → `desktop/build/dist/` (trop volumineux pour le dépôt) |
| Guide d'utilisation (avec les nouveautés 1.7 en images) | `docs/GUIDE_UTILISATION_ARCHIPEL41.pdf` |
| Guide pratique (une journée type, chaque module) | `docs/ARCHIPEL41_GUIDE_PRATIQUE.pdf` |
| Guide d'installation et de démarrage | `docs/GUIDE_INSTALLATION_ARCHIPEL41.pdf` |
| Hébergement et test pas à pas | `docs/GUIDE_HEBERGEMENT_ET_TEST_ARCHIPEL41.pdf` |
| Documentation technique | `docs/DOCUMENTATION_TECHNIQUE.pdf` |
| Rapport 1.7 (ergonomie, intranet, tests, risques) | `docs/RAPPORT_ARCHIPEL41_1.7.pdf` |
| Rapports précédents (figés) | `docs/RAPPORT_AUDIT_ARCHIPEL41_1.6.pdf`, `…_1.3.pdf`, `docs/RAPPORT_ERP_ARCHIPEL41_1.5.pdf` |
| Historique des versions | `CHANGELOG.md` |

## Démarrage rapide

**Poste Windows** : lancer `Archipel41-Setup-1.7.0-x64.exe`, puis l'icône *Archipel41* du Bureau.

**Version web locale** (Linux/macOS) :
```bash
./scripts/install/run_local.sh        # http://127.0.0.1:8041
```
Windows (PowerShell) : `scripts\install\run_local.ps1`.

**Serveur central de l'agence** (PostgreSQL 16 + PostGIS + pgvector, HTTPS) :
```bash
./scripts/install/install_server.sh   # ou : cp .env.example .env && docker compose up -d --build
```
Documentation de l'API : désactivée par défaut ; `ARCHIPEL_API_DOCS=1` l'ouvre sur `/api/docs`.

## Clés API

Aucune clé n'est stockée dans le code ni dans `.env`. Les clés se saisissent dans l'application
(**Administration › Intelligence artificielle** : Anthropic, Mistral, OpenAI, ou Ollama local sans clé ;
**Administration › Réglages des modules › Urbanisme** : identifiants Légifrance/PISTE). Elles sont chiffrées en base et
jamais réaffichées. Météo, cadastre, Géoportail de l'Urbanisme et Géorisques ne demandent pas de clé.

## Sauvegarde et restauration

- Application : **Administration › Sauvegardes** (archive ZIP avec manifeste et SHA-256 ; restauration avec confirmation
  et sauvegarde de sécurité préalable). Toute mise à jour de la base est précédée d'une sauvegarde automatique.
- Serveur : `scripts/backup/backup_server.sh` (pg_dump + fichiers) et `scripts/restore/restore_server.sh`.
- Mot de passe administrateur perdu : `scripts/install/reset_admin_password.py` (ou `reinitialiser_mot_de_passe.bat` sur le poste).

## Construction et tests

```bash
./scripts/build/build_desktop.sh                                    # installateur + portable
ARCHIPEL_TEST_DATABASE_URL=postgresql+psycopg://… bash tests/non_regression.sh   # serveur SQLite + PostgreSQL, synchronisation
node tests/e2e/run_all.cjs --shots docs/screenshots                 # 10 suites navigateur (243 vérifications)
.venv/bin/python tests/integration/intranet_fiabilite.py            # réseau local, 25 utilisateurs, arrêt brutal, redémarrage
.venv/bin/python docs/sources/build_docs.py                         # régénère les PDF
```
Résultats de la version 1.7.0 : 234/234 tests serveur (SQLite et PostgreSQL), 243/243 vérifications navigateur,
5/5 tests de fiabilité. Ce qui n'a pas été testé est listé dans le rapport 1.7.

## Arborescence

```
web/frontend  web/backend  desktop/{electron,installer}  database/{migrations,seeds}
ai/{document_analysis,rag,llm,prompts}  docs/  scripts/{install,backup,restore,build}  tests/
```

Démonstration : écran de bienvenue › *Explorer la démonstration* (agence fictive séparée, comptes `*@archipel41.demo`).
