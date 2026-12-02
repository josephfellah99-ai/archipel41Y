# Archipel41 1.7.0 — commencer ici

Ce document dit quoi ouvrir, dans quel ordre, et comment travailler au quotidien. Le détail est dans les guides PDF.

## 1. Ce que contient la livraison

| Élément | À quoi il sert |
|---|---|
| `Archipel41-Setup-1.7.0-x64.exe` | Installe l'application sur un poste Windows 10/11 (recommandé). |
| `Archipel41-Portable-1.7.0-x64.exe` | Même application, sans installation (clé USB, essai). |
| `SHA256SUMS.txt` | Empreintes pour vérifier que le fichier téléchargé est intact. |
| `GUIDE_UTILISATION_ARCHIPEL41.pdf` | Le guide de référence, écran par écran, avec les nouveautés 1.7 en images. |
| `ARCHIPEL41_GUIDE_PRATIQUE.pdf` | Une journée type à l'agence et chaque module en pratique. |
| `GUIDE_INSTALLATION_ARCHIPEL41.pdf` | Installation, premier démarrage, dépannage (dont « désinstalleur introuvable »). |
| `GUIDE_HEBERGEMENT_ET_TEST_ARCHIPEL41.pdf` | Installer le serveur de l'agence et tester pas à pas. |
| `DOCUMENTATION_TECHNIQUE.pdf` | Architecture, base de données, API, sécurité (pour un informaticien). |
| `RAPPORT_ARCHIPEL41_1.7.pdf` | Ce qui a changé en 1.7, ce qui a été testé, ce qui ne l'a pas été. |
| Code source (zip) | Tout le code, les tests et les sources de la documentation. |

## 2. Installer (10 minutes)

1. **Vérifier le fichier** (PowerShell, dans le dossier du fichier) :
   `Get-FileHash .\Archipel41-Setup-1.7.0-x64.exe -Algorithm SHA256` → le résultat doit être identique à la ligne de `SHA256SUMS.txt`.
2. **Lancer l'installateur.** Si Windows affiche « Windows a protégé votre ordinateur » : *Informations complémentaires* › *Exécuter quand même*
   (l'installateur n'est pas signé numériquement).
3. **Premier démarrage** : *Explorer la démonstration* (agence fictive, pour découvrir sans risque) ou *Créer mon agence* (vos vraies données,
   votre compte administrateur). Les deux sont strictement séparées.
4. **Mise à jour depuis une version précédente** : installez par-dessus. Vos données (`%APPDATA%\Archipel41`) sont conservées et la base est
   sauvegardée automatiquement avant d'être mise à niveau.

Travail à plusieurs postes : il faut le serveur central de l'agence (voir le guide d'hébergement), puis raccorder chaque poste
(menu personnel › Synchronisation du poste, avec un compte administrateur du serveur).

## 3. S'orienter

- **À gauche, six rubriques** : Accueil, Projets, Pilotage, Gestion, Équipe, Documents. **Administration** n'apparaît qu'aux administrateurs.
- **Sous le titre de chaque page**, les onglets de la rubrique (par exemple Projets › Opérations, Chantiers, Réserves, Réunions, Planning,
  Terrain et urbanisme). Au-dessus du titre, le fil d'Ariane indique où vous êtes.
- **Ctrl K** (ou la barre « Rechercher ou aller à… ») : tapez le nom d'une fonction — « factures », « congés », « sauvegardes » — pour y aller,
  ou un mot pour chercher dans les projets, contacts, devis, tâches et le contenu des documents.
- **Votre nom, en bas à gauche** : le menu personnel — compte et sécurité, agendas externes, thème clair ou sombre, déconnexion.
- **L'icône ⚙ à droite d'un titre** ouvre les réglages de la rubrique (administrateurs).
- **Le bouton ? en haut** : l'aide de l'écran affiché.

| Je veux… | J'y vais par… |
|---|---|
| Créer une opération | Projets › Opérations › *Nouvelle opération* |
| Ouvrir une opération | Projets › Opérations › cliquer sur l'opération (onglets Synthèse, Mission, Économie, Chantier, Documents) |
| Retrouver un document | Documents › Bibliothèque (ou Ctrl K + le nom) |
| Importer, vérifier, comparer des devis | Gestion › Devis et marchés |
| Suivre mes tâches | Pilotage › Tâches |
| Saisir mon temps | Équipe › Temps › Ma semaine |
| Émettre une facture d'honoraires | Ouvrir l'opération › Économie › Honoraires |
| Voir la rentabilité de l'agence | Gestion › Rentabilité |
| Créer un compte pour un collaborateur | Équipe › Collaborateurs |
| Sauvegarder | Administration › Sauvegardes |

## 4. Bien travailler au quotidien

1. **Choisir le projet actif** en haut de l'écran avant de travailler : devis, documents, planning et assistant s'y rapportent.
2. **Commencer la journée par l'Accueil** : alertes, rendez-vous, tâches en retard, éléments à valider.
3. **Ranger chaque pièce dans son opération** dès réception ; l'application propose un classement et un nom, vous validez.
4. **Une tâche = un responsable et une échéance** ; les réserves et points de réunion deviennent des tâches suivies.
5. **Saisir son temps chaque semaine** ; sans coût horaire renseigné, les marges restent « inconnues » (volontairement, pas zéro).
6. **Sauvegarder** : planifiez les sauvegardes (Administration › Sauvegardes) et gardez-en une copie hors du poste.

## 5. Comptes et sécurité

- Chaque collaborateur a son propre compte (Équipe › Collaborateurs) et un rôle : administrateur, gestionnaire, collaborateur, lecteur ;
  les invités (client, bureau d'études, entreprise) entrent par un code et ne voient que ce qui leur est ouvert.
- Un mot de passe fixé par un administrateur (nouveau compte ou réinitialisation) **doit être remplacé à la première connexion**.
- Administrateurs : activez la double authentification (menu personnel › Mon compte et sécurité).
- Une session se ferme à la déconnexion, après 4 h d'inactivité, ou au changement de mot de passe.
- Les clés des services d'IA se saisissent dans Administration › Intelligence artificielle ; elles ne sont jamais réaffichées.

## 6. En cas de problème

- **« Uninstall Archipel41.exe introuvable »** pendant une mise à jour : la 1.7 continue l'installation ; pour une version plus ancienne,
  voir le guide d'installation, chapitre Dépannage.
- **Mot de passe administrateur perdu** (poste) : Archipel41 fermé, double-cliquer sur `resources\backend\scripts\install\reinitialiser_mot_de_passe.bat` dans le dossier d'installation ; serveur :
  `scripts/install/reset_admin_password.py`.
- **Revenir à la 1.6** : réinstaller la 1.6 ; la base se ramène en arrière par `alembic downgrade 0009` ou par la sauvegarde prise
  automatiquement avant la mise à jour (procédure complète dans le rapport 1.7, dernier chapitre).

## 7. Pour un informaticien

Code : `web/backend` (FastAPI, SQLAlchemy, Alembic), `web/frontend` (React, TypeScript, Vite), `desktop` (Electron, NSIS).
Lancer en local : `./scripts/install/run_local.sh`. Construire l'installateur : `./scripts/build/build_desktop.sh`.
Tests : voir `README.md`. Architecture et sécurité : `docs/DOCUMENTATION_TECHNIQUE.pdf`.
