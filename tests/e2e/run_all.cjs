/**
 * Lance toutes les suites navigateur et enregistre leurs résultats dans tests/reports/e2e_suites.json
 * (repris par la documentation technique).   node tests/e2e/run_all.cjs [--shots docs/screenshots]
 */
const { spawnSync } = require("child_process");
const fs = require("fs");
const path = require("path");

const SUITES = [
  ["e2e.cjs", "parcours complet, hors connexion, responsive"], ["forms.cjs", "fiabilité des formulaires"],
  ["access.cjs", "connexion, rôles, autorisations, invités"], ["history.cjs", "historique, diagnostic, aperçu PDF"],
  ["terrain.cjs", "terrain et cartographie"], ["documents.cjs", "bibliothèque documentaire, visionneuses, annotations, aide"],
  ["audit.cjs", "audit : nature des pièces, finances, comparaison validée, corbeille, sessions, double authentification"],
  ["flux.cjs", "flux : transmissions, accès externe, tâches, réserves, comptes rendus (scénarios A à E)"],
  ["erp.cjs", "ERP d'agence : phases, intervenants, honoraires et facturation, temps, économie, commercial"],
  ["ergonomie.cjs", "ergonomie et accessibilité : 31 routes × 3 largeurs, axe-core WCAG 2.1 AA, clavier ; Échap, focus des fenêtres, lignes au clavier, débordement en 390 px, cibles des cases"],
  ["lot110.cjs", "1.10 : classement en lot, courriels et pièces jointes, démarrage guidé"],
  ["horsligne.cjs", "1.10 refonte : données locales (cache par personne, auteur des modifications, session expirée, deux onglets)"],
  ["horsligne_travail.cjs", "1.10 refonte : travail hors connexion (tâches, statuts, messages, reprise, conflits et fusion, indicateur)"],
  ["accueil.cjs", "1.10 refonte : accueil synthétique, disposition personnelle et premiers pas (lot 4)"],
  ["lot3.cjs", "1.10 refonte : écrans allégés, menu « Plus » au clavier, actions déplacées en 2 clics (lot 3)"],
  ["connexion.cjs", "accès : compte créé puis connexion (adresse, onglet, premier mot de passe, « Rester connecté »)"],
  ["tracabilite.cjs", "analyse des marchés, phase 5 : observation ⇄ document sur 20 observations, file au clavier, annotations"],
  ["rapports.cjs", "analyse des marchés, phase 6 : rapports général, lot, technique, synthèse, courriers ; numéros cliquables"],
  ["niveaux.cjs", "analyse des marchés, phase 7 : trois niveaux (vues 1 à 4, fondements, ligne citée), scénarios livrés et personnalisés"],
  ["integrite.cjs", "intégrité entre projets : saisie et route à identifiant, réponses périmées, fiche partielle, sélection de devis, liens des notifications, verrous optimistes"],
  ["modules.cjs", "modules fermés : accueil, rapports, fiche d'opération, recherche et coordination sans bloc vide ni action refusée"],
  ["adaptations_serveur.cjs", "réponses du serveur du cycle 2 : règlements d'urbanisme du projet (B27), part « sans lot » confirmée (B39), message de restauration (B29)"],
];
const extra = process.argv.slice(2);
const out = [];
let failed = 0;
for (const [file, label] of SUITES) {
  const t0 = new Date();
  const r = spawnSync(process.execPath, [path.join(__dirname, file), ...extra], { encoding: "utf-8", timeout: 900000 });
  const txt = (r.stdout || "") + (r.stderr || "");
  const m = txt.match(/(\d+)\/(\d+) vérifications réussies/);
  const ok = m ? +m[1] : 0, total = m ? +m[2] : 0;
  if (!m || ok !== total) failed++;
  console.log(`${!m || ok !== total ? "✘" : "✔"} ${file} — ${m ? `${ok}/${total}` : "aucun résultat"}`);
  txt.split("\n").filter((l) => l.startsWith("✘")).forEach((l) => console.log("    " + l));
  out.push({ suite: file, label, ok, total, date: t0.toISOString().slice(0, 16).replace("T", " ") });
}
const dir = path.resolve(__dirname, "../reports");
fs.mkdirSync(dir, { recursive: true });
fs.writeFileSync(path.join(dir, "e2e_suites.json"), JSON.stringify(out, null, 1));
console.log(`\n${out.reduce((a, x) => a + x.ok, 0)}/${out.reduce((a, x) => a + x.total, 0)} vérifications navigateur réussies`);
process.exit(failed ? 1 : 0);
