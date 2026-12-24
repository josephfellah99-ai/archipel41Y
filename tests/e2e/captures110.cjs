/**
 * Captures 1.10 pour le guide d'utilisation et le rapport (espace de démonstration FICTIF, base temporaire) :
 * accueil synthétique, « Personnaliser », premiers pas, menus « Plus » (fiche document, tâche, Économie), vue « À classer »,
 * thème sombre.
 *   node tests/e2e/captures110.cjs
 * Écrit docs/screenshots/15x_*.png. Chaque capture n'est prise qu'après vérification du repère attendu : si un repère
 * manque, le script échoue au lieu de produire une image trompeuse.
 */
const { chromium } = require("playwright");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const os = require("os");

const ROOT = path.resolve(__dirname, "../..");
const PY = process.env.ARCHIPEL_PYTHON || path.join(ROOT, ".venv/bin/python");
const PORT = 28000 + Math.floor(Math.random() * 900);
const BASE = `http://127.0.0.1:${PORT}/`;
const PW = "Demo#Archipel41";
// --out dossier : écrire les captures ailleurs que dans docs/screenshots (contrôle sans toucher aux images du guide)
const OUT = process.argv.includes("--out") ? path.resolve(process.argv[process.argv.indexOf("--out") + 1]) : path.join(ROOT, "docs/screenshots");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let server, browser;

async function shot(page, name, mustSee) {
  try {
    await page.locator(mustSee).first().waitFor({ state: "visible", timeout: 15000 });
  } catch (e) {
    await page.screenshot({ path: path.join(os.tmpdir(), "a41capt_echec_" + name + ".png") });
    throw new Error(`${name} : repère « ${mustSee} » absent (capture d'échec dans ${os.tmpdir()})`);
  }
  await sleep(400);
  await page.screenshot({ path: path.join(OUT, name + ".png") });
  console.log("✔", name);
}

async function main() {
  fs.mkdirSync(OUT, { recursive: true });
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "a41capt110_"));
  server = spawn(PY, ["-m", "app"], { cwd: path.join(ROOT, "web/backend"), env: { ...process.env, ARCHIPEL_MODE: "server", ARCHIPEL_DATA_DIR: tmp, ARCHIPEL_PORT: String(PORT), ARCHIPEL_DATABASE_URL: "" }, stdio: "ignore" });
  for (let i = 0; i < 150; i++) { try { if ((await fetch(BASE + "api/health")).ok) break; } catch { /* démarrage */ } await sleep(200); }
  const post = async (u, b, h) => (await fetch(BASE + u.replace(/^\//, ""), { method: "POST", headers: { "Content-Type": "application/json", ...(h || {}) }, body: JSON.stringify(b) })).json();
  const get = async (u, h) => (await fetch(BASE + u.replace(/^\//, ""), { headers: h })).json();
  // base neuve (aucune agence réelle) : l'espace fictif se crée sans compte, comme à la mise en service ; dès qu'une agence
  // réelle existe, le serveur exige son administrateur (S03, voir e2e.cjs) : échec explicite plutôt qu'une erreur plus loin
  const demo = await fetch(BASE + "api/demo", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password: PW }) });
  if (!demo.ok) throw new Error(`Espace de démonstration refusé : HTTP ${demo.status} ${await demo.text()}`);
  const tok = (await post("/api/auth/login", { email: "demo@archipel41.demo", password: PW })).token;
  const H = { Authorization: "Bearer " + tok };
  const p = (await get("/api/projects", H)).find((x) => x.code === "DEMO-24-07");
  const me = await get("/api/auth/me", H);
  // données fictives propres aux captures : une tâche en cours, un contrat signé et un brouillon de facture
  const task = await post("/api/actions", { project_id: p.id, title: "Relire le CCTP lot 02", due_date: "2026-12-20", responsible_id: (me.user || me).id }, H);
  await post(`/api/actions/${task.id}/transition`, { to: "en_cours" }, H);
  const k = await post("/api/fee-contracts", { project_id: p.id, lines: [{ phase_code: "ESQ", amount_ht: 4000 }] }, H);
  await post(`/api/fee-contracts/${k.id}/sign`, {}, H);
  await post("/api/fee-invoices", { project_id: p.id, contract_id: k.id, lines: [{ phase_code: "ESQ", amount_ht: 1000 }] }, H);

  browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, locale: "fr-FR", timezoneId: "Europe/Paris" });
  const page = await ctx.newPage();
  await page.goto(BASE + "#/");
  await page.evaluate(([t, pid]) => { localStorage.setItem("a41.token", t); localStorage.setItem("a41.project", pid); localStorage.removeItem("a41.nav.mini"); }, [tok, p.id]);
  const go = async (h) => { await page.goto(BASE + "#" + h); await page.reload(); await page.waitForLoadState("networkidle").catch(() => {}); await sleep(1000); };

  // accueil
  await go("/");
  await shot(page, "150_accueil_synthese", "[data-testid=kpis]");
  await page.locator("[data-testid=demarrage]").scrollIntoViewIfNeeded().catch(() => {});
  await shot(page, "151_premiers_pas", "[data-testid=demarrage]");
  await page.locator("main button:has-text('Personnaliser')").first().click();
  await shot(page, "152_personnaliser_accueil", "[data-testid=personnaliser]");
  await page.keyboard.press("Escape"); await sleep(400);

  // fiche document et menu « Plus »
  await go("/documents");
  await page.locator("main button[data-action=ouvrir]:has-text('CCTP_Lot02_GrosOeuvre.pdf')").first().click();
  await page.waitForSelector("[role=dialog] [data-testid=doc-plus]"); await sleep(1500);
  await page.locator("[role=dialog] [data-testid=doc-plus]").click();
  await shot(page, "153_fiche_document_plus", "[role=menu] >> text=Documents similaires");
  await page.keyboard.press("Escape"); await page.keyboard.press("Escape"); await sleep(300);

  // vue « À classer » (lot 1) : pièces sans dossier de l'opération, propositions et certitude
  await go("/documents");
  await page.locator("button[role=tab]:has-text('À classer')").first().click();
  await shot(page, "157_a_classer", "[data-testid=a-classer-ligne]");

  // tâche ouverte
  await go(`/taches?vue=toutes&tache=${task.id}`);
  await page.locator("[role=dialog] [data-testid=task-plus]").click();
  await shot(page, "154_tache_plus", "[role=menu] >> text=Saisir du temps sur cette tâche");
  await page.keyboard.press("Escape"); await page.keyboard.press("Escape"); await sleep(300);

  // Économie du projet
  await go(`/projets/${p.id}`);
  await page.locator("button[role=tab]:has-text('Économie')").first().click(); await sleep(1200);
  await page.locator("[data-testid=contract-plus]").first().click();
  await shot(page, "155_economie_plus", "[role=menu] >> text=Avenant");
  await page.keyboard.press("Escape");

  // thème sombre (palette AA)
  await page.evaluate(() => localStorage.setItem("a41.theme", "dark"));   // réglage de l'application (menu personnel)
  await go("/");
  await shot(page, "156_accueil_sombre", "[data-testid=kpis]");
}

main().catch((e) => { console.error(e); process.exitCode = 1; }).finally(async () => { if (browser) await browser.close().catch(() => {}); if (server) server.kill(); });
