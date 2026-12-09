/**
 * Audit 1.9 — application Windows : décision pour chaque adresse ouverte depuis l'interface (desktop/electron/links.js).
 *   node tests/desktop/liens.cjs
 * Aucune adresse d'un protocole autre que http, https, mailto, tel ne doit être transmise au système (lancement d'un programme).
 */
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const { decide } = require("../../desktop/electron/links");

const APP = "http://127.0.0.1:8041/";
const cases = [
  [APP + "#/projets", "app"], ["about:blank", "app"], ["blob:http://127.0.0.1:8041/6f1c2c1e-1b2a-4c55-9d1e-000000000000", "app"],
  ["https://www.legifrance.gouv.fr/", "external"], ["http://exemple.fr/plan.pdf", "external"], ["mailto:moa@exemple.fr", "external"],
  ["tel:+33100000000", "external"],
  ["file:///C:/Windows/System32/calc.exe", "deny"], ["file://\\\\serveur\\partage\\outil.exe", "deny"], ["ms-msdt:/id PCWDiagnostic", "deny"],
  ["search-ms:query=x&crumb=location:\\\\pirate\\share", "deny"], ["smb://pirate/share", "deny"], ["javascript:alert(1)", "deny"],
  ["blob:http://127.0.0.1:9999/autre-port", "deny"], ["http://127.0.0.1:8041.pirate.fr/", "deny"], ["http://127.0.0.1.pirate.fr:8041/", "external"], ["pas une adresse", "deny"], [null, "deny"],
];
const results = cases.map(([url, want]) => {
  const got = decide(url, APP);
  const ok = got === want;
  console.log(`${ok ? "✔" : "✘"} ${String(url).slice(0, 60)} → ${got}${ok ? "" : ` (attendu ${want})`}`);
  return { url: String(url), attendu: want, obtenu: got, ok };
});
// le module est bien embarqué dans l'installateur et utilisé par la fenêtre principale
const pkg = require("../../desktop/electron/package.json");
const main = fs.readFileSync(path.join(__dirname, "../../desktop/electron/main.js"), "utf8");
const wiring = [["links.js dans les fichiers de l'installateur", pkg.build.files.includes("links.js")],
  ["fenêtre principale : nouvelles fenêtres filtrées", /setWindowOpenHandler\(\(\{ url \}\) => \{\s*const d = decide\(url, appUrl\)/.test(main)],
  ["fenêtre principale : navigation filtrée", /will-navigate", \(e, url\) => \{\s*const d = decide\(url, appUrl\)/.test(main)]];
for (const [n, ok] of wiring) { console.log(`${ok ? "✔" : "✘"} ${n}`); results.push({ url: n, ok }); }
const ok = results.filter((r) => r.ok).length;
fs.writeFileSync(path.join(__dirname, "../reports/desktop_liens.json"), JSON.stringify({ total: results.length, ok, results }, null, 1));
console.log(`\n${ok}/${results.length} vérifications réussies`);
assert.strictEqual(ok, results.length);
