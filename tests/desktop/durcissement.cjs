/**
 * Audit 1.11 — application Windows : durcissement du processus principal (desktop/electron/policy.js et main.js).
 *   node tests/desktop/durcissement.cjs
 * Vérifie : formats refusés à l'ouverture (dont les contournements par point ou espace final), appels natifs acceptés de
 * la seule fenêtre principale servie par le moteur local, permissions du navigateur limitées, réglages de la fenêtre,
 * aucun appel natif enregistré hors du contrôle d'origine, module embarqué dans l'installateur.
 * Résultat : tests/reports/desktop_durcissement.json
 */
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const { BLOCKED, trustedSender, permissionAllowed } = require("../../desktop/electron/policy");

const ORIGIN = "http://127.0.0.1:8041";
const checks = [];
function check(label, ok) {
  checks.push({ verification: label, ok: Boolean(ok) });
  console.log(`${ok ? "✔" : "✘"} ${label}`);
}

// 1. formats refusés — le nom est préparé comme dans main.js (a41:open-file)
const prepare = (n) => String(n).replace(/[\\/:*?"<>|\x00-\x1f]+/g, "_").slice(0, 180).replace(/[. ]+$/, "") || "document";
for (const n of ["outil.exe", "OUTIL.EXE", "outil.exe.", "outil.exe . .", "outil.exe ", "macro.xll", "disque.iso", "disque.img", "disque.vhdx",
  "aide.chm", "paquet.msix", "paquet.appx", "reglage.settingcontent-ms", "script.ps1", "raccourci.lnk", "lien.url", "lib.dll", "a.hta",
  "complement.xlam", "recherche.search-ms", "diag.diagcab", "script.py"]) {
  check(`refusé à l'ouverture : « ${n} »`, BLOCKED.test(prepare(n)));
}
for (const n of ["Plan RDC.pdf", "Plan.dwg", "Plan.dxf", "Carnet.xlsx", "CCTP.docx", "Maquette.pln", "Photo.jpg", "Note.txt", "Planning.mpp",
  "Courriel.eml", "Archive.zip", "Maquette.ifc", "Rendu.skp"]) {
  check(`autorisé à l'ouverture : « ${n} »`, !BLOCKED.test(prepare(n)));
}

// 2. origine des appels natifs
const mainFrame = { url: ORIGIN + "/#/documents" };
const wc = { mainFrame };
const ev = (sender, frame) => ({ sender, senderFrame: frame });
check("appel natif de la fenêtre principale (page du moteur local) : accepté", trustedSender(ev(wc, mainFrame), wc, ORIGIN));
check("appel natif d'un cadre intégré : refusé", !trustedSender(ev(wc, { url: ORIGIN + "/x" }), wc, ORIGIN));
check("appel natif d'une page externe chargée dans la fenêtre : refusé",
  !trustedSender(ev({ mainFrame: { url: "https://pirate.example/" } }, { url: "https://pirate.example/" }), wc, ORIGIN));
const evil = { mainFrame: { url: "https://pirate.example/" } };
check("appel natif d'une autre fenêtre : refusé", !trustedSender(ev(evil, evil.mainFrame), wc, ORIGIN));
const otherPort = { mainFrame: { url: "http://127.0.0.1:9999/" } };
check("appel natif d'un autre port local : refusé", !trustedSender(ev(otherPort, otherPort.mainFrame), otherPort, ORIGIN));
check("appel natif sans fenêtre principale : refusé", !trustedSender(ev(wc, mainFrame), null, ORIGIN));
check("appel natif sans cadre : refusé", !trustedSender(ev(wc, null), wc, ORIGIN));

// 3. permissions du navigateur
check("notifications pour le moteur local : accordées", permissionAllowed("notifications", ORIGIN + "/", ORIGIN));
for (const p of ["media", "geolocation", "midi", "hid", "serial", "usb", "openExternal", "clipboard-read", "display-capture", "pointerLock"]) {
  check(`permission « ${p} » : refusée`, !permissionAllowed(p, ORIGIN + "/", ORIGIN));
}
check("notifications pour une autre origine : refusées", !permissionAllowed("notifications", "https://pirate.example/", ORIGIN));

// 4. câblage dans main.js et dans l'installateur
const main = fs.readFileSync(path.join(__dirname, "../../desktop/electron/main.js"), "utf8");
const pkg = require("../../desktop/electron/package.json");
const raw = (main.match(/ipcMain\.handle\(/g) || []).length;
check("un seul enregistrement direct ipcMain.handle (celui du contrôle d'origine)", raw === 1 && /function handle\(channel, fn\) \{\s*ipcMain\.handle\(channel, \(e, \.\.\.args\) => \(trusted\(e\)/.test(main));
check("aucun ipcMain.on (canal sans contrôle)", !/ipcMain\.on\(/.test(main));
check("fenêtre principale : isolation du contexte, sans Node, bac à sable",
  /contextIsolation: true,\s*nodeIntegration: false,\s*sandbox: true/.test(main));
check("aucune désactivation de webSecurity", !/webSecurity:\s*false/.test(main) && !/allowRunningInsecureContent:\s*true/.test(main));
check("gestionnaires de permissions installés", /setPermissionRequestHandler/.test(main) && /setPermissionCheckHandler/.test(main));
check("moteur local lié à 127.0.0.1", /ARCHIPEL_HOST: "127.0.0.1"/.test(main));
check("policy.js dans les fichiers de l'installateur", pkg.build.files.includes("policy.js"));
check("aucune mise à jour automatique (pas d'electron-updater)",
  !JSON.stringify(pkg.dependencies || {}).includes("electron-updater") && !JSON.stringify(pkg.devDependencies || {}).includes("electron-updater"));

const ok = checks.every((c) => c.ok);
const out = { date: new Date().toISOString(), electron: pkg.devDependencies.electron, version: pkg.version, total: checks.length,
  reussies: checks.filter((c) => c.ok).length, verifications: checks };
fs.writeFileSync(path.join(__dirname, "../reports/desktop_durcissement.json"), JSON.stringify(out, null, 2));
console.log(`${out.reussies}/${out.total} vérifications réussies`);
assert(ok, "durcissement incomplet");
