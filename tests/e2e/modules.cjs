/**
 * Modules fermés dans le navigateur (cycle 2 de la mission d'audit) : une collaboratrice dont les modules « Finances » et
 * « Documents » sont à « Aucun accès » (réglé par l'API d'administration) parcourt l'espace de démonstration FICTIF.
 * L'interface ne lui propose rien que le serveur refuserait et n'affiche aucun bloc vide dû à un module fermé :
 *  - accueil (tous les blocs affichés d'emblée) : pas de bloc « Budgets », pas de lien vers les transmissions, ni dans
 *    les vues détaillées ni dans « Personnaliser » ; la disposition enregistrée garde la place du bloc masqué ;
 *  - rapports : aucun type qui reprend un module fermé (rapport financier) ; sans le module Documents, génération et
 *    téléchargement restent proposés depuis l'écran Rapports (module Rapports et module d'origine), avec l'explication,
 *    et le serveur les accepte ;
 *  - fiche d'une opération : pas d'onglet Documents (un lien « ?onglet=documents » mène à la vue d'ensemble) ;
 *  - recherche, coordination, tâches : pas de bloc ni de lien vers les documents ou les transmissions ;
 *  - aucune réponse d'API en erreur, aucun bandeau d'erreur, aucune erreur JavaScript sur ces écrans.
 *   node tests/e2e/modules.cjs [--shots dossier]
 */
const { chromium } = require("playwright");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const os = require("os");

const ROOT = path.resolve(__dirname, "../..");
const PY = process.env.ARCHIPEL_PYTHON || path.join(ROOT, ".venv/bin/python");
const PORT = 31000 + Math.floor(Math.random() * 400);
const BASE = `http://127.0.0.1:${PORT}/`;
const SHOTS = process.argv.includes("--shots") ? path.resolve(process.argv[process.argv.indexOf("--shots") + 1]) : null;
const PW = "Demo#Archipel41";
const EMAIL = "collab.modules@archipel41.demo";
const PW2 = "Agence#2026modules";
const results = [];
let server;

function check(name, cond, detail = "") {
  results.push({ name, ok: !!cond });
  console.log(`${cond ? "✔" : "✘"} ${name}${detail ? " — " + detail : ""}`);
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function call(token, method, p, body) {
  const r = await fetch(BASE + p.replace(/^\//, ""), { method, headers: { "Content-Type": "application/json", ...(token ? { Authorization: "Bearer " + token } : {}) },
    body: body ? JSON.stringify(body) : undefined });
  const t = await r.text(); let j; try { j = JSON.parse(t); } catch { j = t; }
  if (!r.ok) throw new Error(`${method} ${p} -> ${r.status} ${t.slice(0, 300)}`);
  return j;
}

async function main() {
  if (SHOTS) fs.mkdirSync(SHOTS, { recursive: true });
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "a41mod_"));
  server = spawn(PY, ["-m", "app"], { cwd: path.join(ROOT, "web/backend"), env: { ...process.env, ARCHIPEL_MODE: "server", ARCHIPEL_DATA_DIR: tmp, ARCHIPEL_PORT: String(PORT), ARCHIPEL_DATABASE_URL: "" }, stdio: "ignore" });
  for (let i = 0; i < 150; i++) { try { if ((await fetch(BASE + "api/health")).ok) break; } catch { /* démarrage */ } await sleep(200); }
  // base neuve, sans agence réelle : l'espace fictif se crée sans compte (exception de mise en service)
  await call(null, "POST", "/api/demo", { password: PW });
  const A = (await call(null, "POST", "/api/auth/login", { email: "demo@archipel41.demo", password: PW })).token;
  const p = (await call(A, "GET", "/api/projects")).find((x) => x.code === "DEMO-24-07");
  // la collaboratrice : Finances et Documents fermés par l'administration
  const u = await call(A, "POST", "/api/users", { email: EMAIL, full_name: "Camille Modules", role: "member", password: PW2 });
  const u1 = await call(A, "PUT", `/api/users/${u.id}`, { permissions: { modules: { finances: "none", documents: "none" } }, version: u.version });
  const T = (await call(null, "POST", "/api/auth/login", { email: EMAIL, password: PW2, mode: "collaborateur" })).token;
  const me = await call(T, "GET", "/api/auth/me");
  check("Réglage : Finances et Documents à « Aucun accès » pour la collaboratrice", me.permissions.modules.finances === "none" && me.permissions.modules.documents === "none"
    && u1.permissions.modules.finances === "none", JSON.stringify(me.permissions.modules));
  // tous les blocs de l'accueil affichés d'emblée (dont « Budgets », qui relève des finances)
  const lay = await call(T, "GET", "/api/me/accueil");
  await call(T, "PUT", "/api/me/accueil", { principal: Object.keys(lay.blocs) });
  const dash = await call(T, "GET", "/api/dashboard");
  check("Serveur : le tableau de bord signale les modules fermés (champ « modules ») et ne renvoie aucun budget", dash.modules && dash.modules.finances === false && dash.budgets.length === 0,
    JSON.stringify(dash.modules));

  const browser = await chromium.launch({ env: { ...process.env, LANG: "C.UTF-8", LC_ALL: "C.UTF-8" } });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: SHOTS ? 2 : 1, locale: "fr-FR", timezoneId: "Europe/Paris" });
  const page = await ctx.newPage();
  const errors = [], bad = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) errors.push(m.text()); });
  page.on("response", (r) => { if (r.status() >= 400 && r.url().includes("/api/")) bad.push(`${r.status()} ${r.url().replace(BASE, "/")}`); });
  await page.goto(BASE + "#/");
  await page.evaluate(([t, pid]) => { localStorage.setItem("a41.token", t); localStorage.setItem("a41.project", pid); }, [T, p.id]);
  const go = async (h) => { bad.length = 0; await page.goto("about:blank"); await page.goto(BASE + "#" + h); await page.waitForLoadState("networkidle").catch(() => {}); await sleep(900); };
  const alerts = () => page.locator("main [role=alert]").allInnerTexts();
  const shot = async (n) => { if (SHOTS) await page.screenshot({ path: path.join(SHOTS, n + ".png"), fullPage: true }); };

  // ---------------------------------------------------------- accueil
  await go("/");
  await page.waitForSelector("[data-testid=blocs-principaux]");
  const titles = await page.locator("[data-testid=blocs-principaux] .card h2, [data-testid=blocs-principaux] .card h3").allInnerTexts();
  check("Accueil : pas de bloc « Budgets » (module Finances fermé)", !titles.some((t) => /Budgets/.test(t)), titles.join(" | "));
  check("Accueil : aucun lien vers les transmissions (module Documents fermé)", (await page.locator("main a[href='#/transmissions']").count()) === 0
    && (await page.locator("main a[href^='#/transmissions?']").count()) === 0 && (await page.locator("main a[href^='#/documents']").count()) === 0);
  check("Accueil : aucune réponse en erreur, aucun bandeau d'erreur", !bad.length && !(await alerts()).length, [...bad, ...(await alerts())].join(" | "));
  await shot("modules_accueil");
  await page.getByRole("button", { name: "Personnaliser" }).click();
  const perso = await page.locator("[data-testid=personnaliser] li").allInnerTexts();
  check("Personnaliser : le bloc « Budgets » n'est pas proposé", perso.length > 0 && !perso.some((t) => /Budgets/.test(t)), perso.join(" | "));
  const put = page.waitForResponse((r) => r.url().includes("/api/me/accueil") && r.request().method() === "PUT");
  await page.getByRole("dialog").getByRole("button", { name: "Enregistrer" }).click();
  const saved = await (await put).json();
  check("Personnaliser : la disposition enregistrée garde la place du bloc masqué (retrouvé si le module est rouvert)", saved.principal.includes("budgets"), saved.principal.join(","));

  // ---------------------------------------------------------- rapports
  await go("/rapports");
  const kinds = await page.locator("main button.card .font-medium").allInnerTexts();
  check("Rapports : le rapport financier (module fermé) n'est pas proposé", kinds.length > 0 && !kinds.includes("Rapport financier"), kinds.join(" ; "));
  check("Rapports : les rapports d'un module ouvert restent proposés", kinds.includes("Rapport de chantier") && kinds.includes("Synthèse de projet"));
  check("Rapports : sans le module Documents, l'explication est donnée", (await page.getByText("Le module « Documents » ne fait pas partie de vos accès").count()) > 0);
  // revue du cycle 2 : le serveur accepte génération et téléchargement sans Documents (download_url, B41) — l'interface
  // les propose donc ; le module d'origine reste exigé (le rapport financier n'est toujours pas proposé, ci-dessus)
  await page.locator("main button.card", { hasText: "Rapport de chantier" }).click();
  const gen = page.getByRole("button", { name: /Générer et télécharger/ });
  const canGen = !(await gen.isDisabled());
  check("Rapports : sans le module Documents, la génération d'un rapport d'un module ouvert est proposée", canGen);
  if (canGen) {
    const isDl = (r) => /\/api\/reports\/[^/]+\/download/.test(r.url());
    const posted = page.waitForResponse((r) => r.url().endsWith("/api/reports") && r.request().method() === "POST", { timeout: 30000 }).catch(() => null);
    const fetched = page.waitForResponse(isDl, { timeout: 30000 }).catch(() => null);
    const file = page.waitForEvent("download", { timeout: 30000 }).catch(() => null);
    await gen.click();
    const [pr, fr, dl] = await Promise.all([posted, fetched, file]);
    check("Rapports : génération puis téléchargement acceptés sans le module Documents (201, 200, fichier remis)", pr?.status() === 201 && fr?.status() === 200 && !!dl,
      `${pr?.status()} ${fr?.status()} ${dl ? dl.suggestedFilename() : "aucun fichier"}`);
    const row = page.locator("main table button[aria-label='Télécharger']").first();
    const listed = await row.waitFor({ timeout: 10000 }).then(() => true, () => false);
    const again = listed ? page.waitForResponse(isDl, { timeout: 30000 }).catch(() => null) : null;
    if (listed) await row.click();
    const ar = again && (await again);
    check("Rapports générés : téléchargement proposé et accepté sans le module Documents", listed && ar?.status() === 200, listed ? String(ar?.status()) : "aucun bouton");
  }
  check("Rapports : aucune réponse en erreur, aucun bandeau d'erreur", !bad.length && !(await alerts()).length, [...bad, ...(await alerts())].join(" | "));
  await shot("modules_rapports");

  // ---------------------------------------------------------- fiche d'opération
  await go(`/projets/${p.id}`);
  const rubriques = await page.locator('main [role=tablist][aria-label="Rubriques de l\'opération"] [role=tab]').allInnerTexts();
  check("Opération : pas de rubrique « Documents » (les échanges restent accessibles)", !rubriques.includes("Documents") && rubriques.includes("Échanges"), rubriques.join(" | "));
  await go(`/projets/${p.id}?onglet=documents`);
  check("Opération : « ?onglet=documents » mène à la vue d'ensemble, sans requête refusée", !bad.length && !(await alerts()).length && (await page.locator("main [role=tab][aria-selected=true]", { hasText: "Synthèse" }).count()) > 0,
    [...bad, ...(await alerts())].join(" | "));
  await go(`/projets/${p.id}?onglet=coordination`);
  check("Opération › Coordination : pas de lien ni de compteur vers les transmissions", (await page.locator("main a[href^='#/transmissions']").count()) === 0
    && (await page.getByText("Réponses attendues").count()) === 0 && !bad.length, bad.join(" | "));

  // ---------------------------------------------------------- recherche, coordination, tâches
  await go("/recherche?q=lot");
  check("Recherche : pas de bloc « Passages de documents » ni de lien vers un document", (await page.getByText(/Passages de documents/).count()) === 0
    && (await page.locator("main a[href^='#/documents']").count()) === 0 && !bad.length, bad.join(" | "));
  await go("/pilotage");
  check("Coordination : pas de lien vers les transmissions, aucune requête refusée", (await page.locator("main a[href^='#/transmissions']").count()) === 0 && !bad.length && !(await alerts()).length, bad.join(" | "));
  await go("/taches");
  check("Tâches : aucune requête refusée, aucun bandeau d'erreur", !bad.length && !(await alerts()).length, [...bad, ...(await alerts())].join(" | "));

  check("Aucune erreur JavaScript", errors.length === 0, errors.slice(0, 3).join(" | "));
  await browser.close();
}

main().catch((e) => { console.error(e); results.push({ name: "exception", ok: false }); })
  .finally(() => {
    server?.kill();
    const ok = results.filter((r) => r.ok).length;
    console.log(`\n${ok}/${results.length} vérifications réussies`);
    process.exit(ok === results.length ? 0 : 1);
  });
