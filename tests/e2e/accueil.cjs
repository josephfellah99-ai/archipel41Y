/**
 * 1.10, refonte étape 3 et lot 4 — accueil synthétique et premier démarrage guidé (base temporaire, comptes fictifs) :
 *  - nouvelle agence : les 5 étapes « Premiers pas » sont décochées ; chacune se coche après l'action réelle ;
 *  - chaque étape mène directement à son écran ; la liste masquée le reste après reconnexion ;
 *  - jamais affichée à un collaborateur ; refusée par le serveur à un invité ;
 *  - 6 indicateurs réels, 4 blocs principaux, vues détaillées en un clic, disposition mémorisée par personne ;
 *  - 3 tailles d'écran : aucune erreur JavaScript, aucun débordement, aucune violation axe critique ou sérieuse.
 *   node tests/e2e/accueil.cjs
 * Résultats dans tests/reports/accueil_e2e.json.
 */
const { chromium } = require("playwright");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const os = require("os");

const ROOT = path.resolve(__dirname, "../..");
const PY = process.env.ARCHIPEL_PYTHON || path.join(ROOT, ".venv/bin/python");
const PORT = 29800 + Math.floor(Math.random() * 90);
const BASE = `http://127.0.0.1:${PORT}/`;
const PASSWORD = "Agence#2026secure";
const AXE = fs.readFileSync(path.join(ROOT, "web/frontend/node_modules/axe-core/axe.min.js"), "utf-8");
const results = [];
let server;

function check(name, cond, detail = "") {
  results.push({ name, ok: !!cond, detail: String(detail || "") });
  console.log(`${cond ? "✔" : "✘"} ${name}${detail ? " — " + detail : ""}`);
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function waitFor(fn, ms = 10000) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) { try { if (await fn()) return true; } catch { /* page en cours de chargement */ } await sleep(250); }
  return false;
}

async function login(browser, email, vp = { width: 1280, height: 860 }) {
  const ctx = await browser.newContext({ viewport: vp, locale: "fr-FR", timezoneId: "Europe/Paris", bypassCSP: true });
  const page = await ctx.newPage();
  page.errors = [];
  page.on("pageerror", (e) => page.errors.push(e.message));
  await page.goto(BASE + "#/");
  await page.fill("input[type=email]", email);
  await page.fill("input[type=password]", PASSWORD);
  await page.click("button:has-text('Se connecter')");
  await page.waitForSelector("[aria-haspopup=menu]", { timeout: 15000, state: "attached" });
  return page;
}
// à partir de 3 étapes sur 5, la liste est repliée en une ligne : on la déplie pour lire les étapes
const deplier = async (page) => { if (await page.locator("[data-testid=demarrage][data-replie='1']").count()) await page.locator("[data-testid=demarrage] button:has-text('Voir les étapes')").click(); };
const done = async (page) => (await deplier(page), page).locator("[data-testid=demarrage] [data-step]").evaluateAll((els) => Object.fromEntries(els.map((e) => [e.getAttribute("data-step"), e.getAttribute("data-done") === "1"])));
async function home(page) { await page.goto(BASE + "#/"); await page.reload(); await page.waitForSelector("[data-testid=kpis]"); }

async function main() {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "a41_acc_"));
  server = spawn(PY, ["-m", "app"], { cwd: path.join(ROOT, "web/backend"), env: { ...process.env, ARCHIPEL_MODE: "server", ARCHIPEL_DATA_DIR: tmp, ARCHIPEL_PORT: String(PORT), ARCHIPEL_DATABASE_URL: "" }, stdio: "ignore" });
  for (let i = 0; i < 150; i++) { try { if ((await fetch(BASE + "api/health")).ok) break; } catch { /* démarrage */ } await sleep(200); }
  const boot = await (await fetch(BASE + "api/setup", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ agency_name: "Atelier Démarrage (test)", admin_email: "alice@atelier-test.fr", admin_name: "Alice Admin", admin_password: PASSWORD }) })).json();
  const A = boot.token;
  const call = async (token, m, u, b) => { const r = await fetch(BASE + u.replace(/^\//, ""), { method: m, headers: { "Content-Type": "application/json", Authorization: "Bearer " + token }, body: b ? JSON.stringify(b) : undefined }); return { status: r.status, data: await r.json().catch(() => null) }; };

  const browser = await chromium.launch();
  const page = await login(browser, "alice@atelier-test.fr");
  await home(page);
  await page.waitForSelector("[data-testid=demarrage]");
  let d = await done(page);
  check("Nouvelle agence : 5 étapes, toutes décochées", Object.keys(d).length === 5 && !Object.values(d).some(Boolean), JSON.stringify(d));

  // chaque étape mène directement à son écran (un clic)
  const targets = { identite: "onglet=agence", collaborateur: "#/equipe", projet: "#/projets", document: "#/documents", sauvegarde: "onglet=sauvegardes" };
  for (const [id, frag] of Object.entries(targets)) {
    await home(page);
    await deplier(page);
    await page.locator(`[data-step=${id}] a`).click();
    check(`Étape « ${id} » : ouvre son écran en un clic`, await waitFor(async () => page.url().includes(frag)), page.url());
  }

  // 1. identité : saisie dans la fiche agence (nom, adresse, n° de TVA)
  await page.goto(BASE + "#/parametres?onglet=agence"); await page.reload();
  await page.waitForSelector("text=N° de TVA intracommunautaire");
  await page.locator("label:has-text('Adresse') input").fill("3 quai des Essais, 69002 Lyon");
  await page.locator("label:has-text('N° de TVA') input").fill("FR00123456789");
  await page.locator("button:has-text('Enregistrer')").last().click();
  await waitFor(async () => (await call(A, "GET", "/api/fees/settings")).data.vat_number === "FR00123456789");
  await home(page);
  d = await done(page);
  check("Identité complétée → étape cochée (les autres non)", d.identite && !d.collaborateur && !d.projet && !d.document && !d.sauvegarde, JSON.stringify(d));

  // 2 à 5 : actions réelles, l'étape se coche d'après les données
  await call(A, "POST", "/api/users", { email: "bruno@atelier-test.fr", full_name: "Bruno Collaborateur", role: "member", password: PASSWORD });
  await home(page); d = await done(page);
  check("Collaborateur créé → étape cochée", d.collaborateur && !d.projet, JSON.stringify(d));
  const p = (await call(A, "POST", "/api/projects", { code: "PP-1", name: "Groupe scolaire (test)" })).data;
  await home(page); d = await done(page);
  check("Premier projet → étape cochée", d.projet && !d.document, JSON.stringify(d));
  const fd = new FormData();
  fd.append("project_id", p.id);
  fd.append("files", new Blob(["Programme de l'operation (test)."], { type: "text/plain" }), "Programme.txt");
  const up = await fetch(BASE + "api/documents/upload", { method: "POST", headers: { Authorization: "Bearer " + A }, body: fd });
  await home(page); d = await done(page);
  check("Premier document → étape cochée", up.status === 201 && d.document && !d.sauvegarde, JSON.stringify(d));
  await call(A, "POST", "/api/backups");
  await home(page); d = await done(page);
  check("Sauvegarde réalisée → étape cochée, 5 / 5", Object.values(d).every(Boolean) && (await page.locator("text=Premiers pas : 5 / 5").count()) === 1, JSON.stringify(d));
  await home(page);
  check("Agence engagée (≥ 3 / 5) : « Premiers pas » replié en une ligne au-dessus des indicateurs",
    (await page.locator("[data-testid=demarrage][data-replie='1']").count()) === 1 && (await page.locator("[data-testid=demarrage] [data-step]").count()) === 0);

  // indicateurs réels
  const today = new Date();
  const iso = (n) => new Date(today.getTime() + n * 86400000).toISOString().slice(0, 10);
  const users = (await call(A, "GET", "/api/users")).data;
  const bruno = users.find((u) => u.email === "bruno@atelier-test.fr");
  await call(A, "POST", "/api/actions", { project_id: p.id, title: "Relancer le BET (test)", due_date: iso(-2), responsible_id: bruno.id });
  await call(A, "POST", "/api/actions", { project_id: p.id, title: "Préparer la réunion (test)", due_date: iso(3), responsible_id: bruno.id });
  await home(page);
  const syn = (await call(A, "GET", "/api/dashboard/synthese")).data;
  const kpi = async (label) => (await page.locator(`[data-testid=kpis] .card:has-text('${label}')`).innerText()).replace(label, "").trim().split("\n")[0];
  check("6 indicateurs affichés", (await page.locator("[data-testid=kpis] .card").count()) === 6);
  await page.waitForFunction(() => !document.querySelector("[data-testid=kpis]").innerText.includes("…"));
  check("Indicateurs « tâches » = données du serveur", (await kpi("Tâches en retard")) === String(syn.counts.retard) && (await kpi("Échéance sous 7 jours")) === String(syn.counts.semaine) && syn.counts.retard === 1,
    `${await kpi("Tâches en retard")} / ${await kpi("Échéance sous 7 jours")}`);
  check("Tâches par urgence : la tâche en retard est listée", (await page.locator("[data-group=retard] >> text=Relancer le BET (test)").count()) === 1);
  check("Charge par collaborateur : Bruno, 2 tâches ouvertes", (await page.locator("[data-testid=charge] tr:has-text('Bruno Collaborateur') td").nth(2).innerText()).trim() === "2");
  const mainBlocks = await page.locator("[data-testid=blocs-principaux] > .card h2, [data-testid=blocs-principaux] > .card h3").allInnerTexts();
  check("4 blocs principaux par défaut", (await page.locator("[data-testid=blocs-principaux] > *").count()) === 4, mainBlocks.join(" · "));
  await page.locator("[data-bloc=coordination]").click();
  check("Vue détaillée « Coordination » ouverte en un clic", await waitFor(async () => (await page.locator("text=Coordination : à faire, à valider, en attente").count()) === 1));

  // disposition personnelle
  await page.locator("button:has-text('Personnaliser')").click();
  const dlg = page.locator("[role=dialog]");
  await dlg.locator("label:has-text('Activité récente') input").uncheck();
  await dlg.locator("label:has-text('Économie') input").check();
  await dlg.locator("button:has-text('Enregistrer')").click();
  await home(page);
  const lay = (await call(A, "GET", "/api/me/accueil")).data;
  check("Disposition enregistrée pour la personne", lay.principal.join(",") === "projets,urgences,charge,economie" && (await page.locator("[data-bloc=activite]").count()) === 1, lay.principal.join(","));

  // masquage mémorisé après reconnexion
  await page.locator("[data-testid=demarrage] button:text-matches('^Masquer')").click();
  await waitFor(async () => (await page.locator("[data-testid=demarrage]").count()) === 0);
  await page.context().close();
  const page2 = await login(browser, "alice@atelier-test.fr");
  await home(page2);
  await sleep(800);
  check("Liste masquée : toujours masquée après reconnexion", (await page2.locator("[data-testid=demarrage]").count()) === 0);
  await page2.locator("button:has-text('Personnaliser')").click();
  await page2.locator("[role=dialog] label:has-text('Premiers pas') input").click();
  check("Réaffichage possible depuis « Personnaliser »", await waitFor(async () => (await page2.locator("[data-testid=demarrage]").count()) === 1));
  await page2.locator("[role=dialog] button:has-text('Annuler')").click();

  // collaborateur : jamais de liste ; disposition propre (par défaut)
  const pb = await login(browser, "bruno@atelier-test.fr");
  await home(pb);
  await sleep(800);
  check("Collaborateur : aucune liste « Premiers pas »", (await pb.locator("[data-testid=demarrage]").count()) === 0);
  check("Collaborateur : sa propre disposition (4 blocs par défaut)", (await pb.locator("[data-testid=blocs-principaux] > *").count()) === 4 && (await pb.locator("[data-bloc=activite]").count()) === 0);
  const B = (await call("", "POST", "/api/auth/login", { email: "bruno@atelier-test.fr", password: PASSWORD })).data.token;
  check("Collaborateur : le serveur refuse la liste (403)", (await call(B, "GET", "/api/demarrage")).status === 403 && (await call(B, "PUT", "/api/demarrage", { masque: true })).status === 403);

  // invité par code : refusé par le serveur, aucune liste dans son portail
  const inv = (await call(A, "POST", "/api/invitations", { kind: "projet", label: "Invité (test)", project_ids: [p.id], modules: ["fiche"], valid_days: 1 })).data;
  const g = (await call("", "POST", "/api/guest/redeem", { code: inv.code })).data;
  check("Invité : le serveur refuse la liste et l'accueil", [(await call(g.token, "GET", "/api/demarrage")).status, (await call(g.token, "GET", "/api/me/accueil")).status, (await call(g.token, "GET", "/api/dashboard/synthese")).status].every((s) => s === 401 || s === 403));
  const gctx = await browser.newContext({ locale: "fr-FR" });
  const gp = await gctx.newPage();
  await gp.goto(BASE + `?invitation=${encodeURIComponent(inv.code)}#/`);
  await gp.locator("button:has-text(\"Accéder en tant qu'invité\")").click();
  const entered = await waitFor(async () => (await gp.locator("input[aria-label=\"Code d'invitation\"]").count()) === 0, 15000);
  await sleep(1200);
  check("Invité : connecté à son portail", entered);
  check("Invité : aucune liste « Premiers pas » dans l'interface", (await gp.locator("[data-testid=demarrage]").count()) === 0 && (await gp.locator("text=Premiers pas").count()) === 0);
  await gctx.close();

  // 3 tailles : erreurs JS, débordement, axe
  for (const [label, vp] of [["bureau", { width: 1440, height: 900 }], ["tablette", { width: 820, height: 1180 }], ["smartphone", { width: 390, height: 844 }]]) {
    const pv = await login(browser, "alice@atelier-test.fr", vp);
    await home(pv);
    await pv.waitForSelector("[data-testid=demarrage]");
    await sleep(600);
    const ov = await pv.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    await pv.addScriptTag({ content: AXE });
    const ax = await pv.evaluate(async () => (await window.axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] } }))
      .violations.filter((v) => ["critical", "serious"].includes(v.impact)).map((v) => `${v.id} (${v.nodes.length})`));
    check(`${label} ${vp.width}px : aucun débordement horizontal`, ov <= 1, `${ov} px`);
    check(`${label} ${vp.width}px : aucune violation axe critique ou sérieuse`, ax.length === 0, ax.join(", "));
    check(`${label} ${vp.width}px : aucune erreur JavaScript`, pv.errors.length === 0, pv.errors.slice(0, 2).join(" | "));
    if (label === "bureau") await pv.screenshot({ path: path.join(ROOT, "tests/reports/accueil_bureau.png"), fullPage: false });
    await pv.context().close();
  }
  check("Aucune erreur JavaScript (parcours)", page2.errors.length === 0 && pb.errors.length === 0, [...page2.errors, ...pb.errors].slice(0, 3).join(" | "));
  await browser.close();
}

main().catch((e) => { console.error(e); results.push({ name: "exécution", ok: false, detail: String(e.message || e) }); })
  .finally(() => {
    if (server) server.kill();
    const ok = results.filter((r) => r.ok).length;
    fs.mkdirSync(path.join(ROOT, "tests/reports"), { recursive: true });
    fs.writeFileSync(path.join(ROOT, "tests/reports/accueil_e2e.json"), JSON.stringify({ date: new Date().toISOString(), total: results.length, ok, results }, null, 2));
    console.log(`\n${ok}/${results.length} vérifications réussies`);
    process.exit(ok === results.length && results.length > 0 ? 0 : 1);
  });
