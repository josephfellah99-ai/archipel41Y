/**
 * Captures de la navigation 1.7 pour le guide d'utilisation et le rapport (espace de démonstration FICTIF, base temporaire).
 *   node tests/e2e/captures17.cjs
 * Écrit docs/screenshots/14x_*.png. Chaque capture n'est prise qu'après vérification du repère attendu : si un repère
 * manque, le script échoue au lieu de produire une image trompeuse.
 */
const { chromium } = require("playwright");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const os = require("os");

const ROOT = path.resolve(__dirname, "../..");
const PY = process.env.ARCHIPEL_PYTHON || path.join(ROOT, ".venv/bin/python");
const PORT = 26000 + Math.floor(Math.random() * 2000);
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
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "a41capt_"));
  server = spawn(PY, ["-m", "app"], { cwd: path.join(ROOT, "web/backend"), env: { ...process.env, ARCHIPEL_MODE: "server", ARCHIPEL_DATA_DIR: tmp, ARCHIPEL_PORT: String(PORT), ARCHIPEL_DATABASE_URL: "" }, stdio: "ignore" });
  for (let i = 0; i < 150; i++) { try { if ((await fetch(BASE + "api/health")).ok) break; } catch { /* démarrage */ } await sleep(200); }
  const post = async (u, b, h) => (await fetch(BASE + u.replace(/^\//, ""), { method: "POST", headers: { "Content-Type": "application/json", ...(h || {}) }, body: JSON.stringify(b) })).json();
  // base neuve (aucune agence réelle) : l'espace fictif se crée sans compte, comme à la mise en service ; dès qu'une agence
  // réelle existe, le serveur exige son administrateur (S03, voir e2e.cjs) : échec explicite plutôt qu'une erreur plus loin
  const demo = await fetch(BASE + "api/demo", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password: PW }) });
  if (!demo.ok) throw new Error(`Espace de démonstration refusé : HTTP ${demo.status} ${await demo.text()}`);
  const tok = (await post("/api/auth/login", { email: "demo@archipel41.demo", password: PW })).token;
  const H = { Authorization: "Bearer " + tok };
  const p = (await (await fetch(BASE + "api/projects", { headers: H })).json()).find((x) => x.code === "DEMO-24-07");
  // compte fictif créé avec un mot de passe provisoire : changement exigé à la première connexion
  await post("/api/users", { email: "nouvelle.recrue@archipel41.demo", full_name: "Nouvelle Recrue", role: "member", password: "Provisoire#2026-demo", must_change_password: true }, H);

  browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, locale: "fr-FR", timezoneId: "Europe/Paris" });
  const page = await ctx.newPage();
  await page.goto(BASE + "#/");
  await page.evaluate(([t, pid]) => { localStorage.setItem("a41.token", t); localStorage.setItem("a41.project", pid); localStorage.removeItem("a41.nav.mini"); }, [tok, p.id]);
  await page.reload(); await page.waitForLoadState("networkidle").catch(() => {}); await sleep(1200);
  const go = async (h) => { await page.goto(BASE + "#" + h); await page.waitForLoadState("networkidle").catch(() => {}); await sleep(900); };

  await go("/projets");
  await page.reload(); await page.waitForLoadState("networkidle").catch(() => {}); await sleep(800);
  await shot(page, "140_navigation_rubriques", "[data-subnav] >> text=Réserves");
  await go("/parametres?onglet=sauvegardes");
  await shot(page, "141_administration", "[data-subnav] >> text=Journal et intégrité");
  await go("/projets/" + p.id);
  await shot(page, "142_fiche_operation_cinq_onglets", "button[role=tab]:has-text('Économie')");
  await go("/honoraires");
  await page.click("button[aria-label='Réglages du module']");
  await shot(page, "143_reglages_du_module", "[role=menu], [role=menuitem], main >> text=Facturation");
  await page.keyboard.press("Escape");
  await go("/");
  await page.keyboard.press("Control+k");
  await page.keyboard.type("congés");
  await shot(page, "144_palette_ctrl_k", "[role=dialog] >> text=Charge et absences");
  await page.keyboard.press("Escape");
  await go("/");
  await page.click("aside button[aria-haspopup=menu]");
  await shot(page, "145_menu_personnel", "text=Mon compte et sécurité");
  await page.keyboard.press("Escape");
  await go("/");
  await page.click("button[aria-label='Réduire la barre latérale']");
  await shot(page, "146_barre_reduite", "button[aria-label='Déplier la barre latérale']");
  await page.click("button[aria-label='Déplier la barre latérale']");
  await go("/adresse-inexistante");
  await shot(page, "147_page_introuvable", "text=Revenir à l'accueil");

  // première connexion d'un compte au mot de passe provisoire
  const ctx2 = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, locale: "fr-FR", timezoneId: "Europe/Paris" });
  const p2 = await ctx2.newPage();
  const tok2 = (await post("/api/auth/login", { email: "nouvelle.recrue@archipel41.demo", password: "Provisoire#2026-demo" })).token;
  await p2.goto(BASE + "#/");
  await p2.evaluate((t) => localStorage.setItem("a41.token", t), tok2);
  await p2.reload(); await p2.waitForLoadState("networkidle").catch(() => {}); await sleep(900);
  await shot(p2, "148_mot_de_passe_a_changer", "button:has-text('Enregistrer et continuer')");
}

main().catch((e) => { console.error(e); process.exitCode = 1; }).finally(async () => { if (browser) await browser.close().catch(() => {}); if (server) server.kill(); });
