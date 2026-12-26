/**
 * 1.10, lot 3 — inventaire des actions visibles sur les 4 écrans à alléger (base de démonstration fictive) :
 * fiche document, liste Documents, tâche ouverte, Économie du projet. Pour chaque écran : onglets, boutons visibles
 * (libellé ou nom accessible) et zone (en-tête, barre d'actions, pied de fenêtre, tableau…), boutons « Plus » présents
 * et actions qu'ils contiennent. Sert aux tableaux « visibles / déplacées / justification » et aux mesures avant/après.
 *   node tests/e2e/lot3_inventaire.cjs --version avant|apres
 * Résultat : tests/reports/lot3_inventaire_<version>.json
 */
const { chromium } = require("playwright");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const os = require("os");

const ROOT = path.resolve(__dirname, "../..");
const PY = process.env.ARCHIPEL_PYTHON || path.join(ROOT, ".venv/bin/python");
const PORT = 26000 + Math.floor(Math.random() * 1000);
const BASE = `http://127.0.0.1:${PORT}/`;
const PW = "Demo#Archipel41";
const VERSION = process.argv.includes("--version") ? process.argv[process.argv.indexOf("--version") + 1] : "avant";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function inventory(page, scope) {
  return page.evaluate((scope) => {
    const vis = (el) => !!(el.offsetParent || el.getClientRects().length) && getComputedStyle(el).visibility !== "hidden";
    const root = scope === "dialog" ? [...document.querySelectorAll("[role=dialog]")].filter(vis).pop() : document.querySelector("main");
    if (!root) return null;
    const name = (b) => (b.getAttribute("aria-label") || b.innerText || b.getAttribute("title") || "").replace(/\s+/g, " ").trim().slice(0, 60);
    const zone = (b) => b.closest("table") ? "tableau" : b.closest("[role=tablist]") ? "onglets" : b.closest("footer, .modal-footer, [data-zone=footer]") ? "pied" : "page";
    const buttons = [...root.querySelectorAll("button,a.btn-primary,a.btn-secondary")].filter(vis);
    return {
      onglets: [...root.querySelectorAll("[role=tab]")].filter(vis).length,
      boutons: buttons.length,
      boutons_hors_onglets: buttons.filter((b) => b.getAttribute("role") !== "tab").length,
      actions_principales: [...root.querySelectorAll(".btn-primary")].filter(vis).length,
      menus_plus: [...root.querySelectorAll("[data-menu-plus]")].filter(vis).length,
      liste: buttons.map((b) => ({ nom: name(b), zone: zone(b), role: b.getAttribute("role") || "button" })),
    };
  }, scope);
}

async function plusItems(page, scope) {
  const out = [];
  const root = scope === "dialog" ? page.locator("[role=dialog]").last() : page.locator("main");
  const menus = root.locator("[data-menu-plus]");
  for (let i = 0; i < await menus.count(); i++) {
    await menus.nth(i).click();
    await sleep(200);
    out.push(await page.locator("[role=menu] [role=menuitem]").allInnerTexts());
    await page.keyboard.press("Escape");
    await sleep(150);
  }
  return out;
}

let server;
async function main() {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "a41lot3_"));
  server = spawn(PY, ["-m", "app"], { cwd: path.join(ROOT, "web/backend"), env: { ...process.env, ARCHIPEL_MODE: "server", ARCHIPEL_DATA_DIR: tmp, ARCHIPEL_PORT: String(PORT), ARCHIPEL_DATABASE_URL: "" }, stdio: "ignore" });
  for (let i = 0; i < 100; i++) { try { if ((await fetch(BASE + "api/health")).ok) break; } catch { /* démarrage */ } await sleep(200); }
  const post = async (u, b, h) => (await fetch(BASE + u.replace(/^\//, ""), { method: "POST", headers: { "Content-Type": "application/json", ...(h || {}) }, body: JSON.stringify(b) })).json();
  // base neuve (aucune agence réelle) : l'espace fictif se crée sans compte, comme à la mise en service ; dès qu'une agence
  // réelle existe, le serveur exige son administrateur (S03, voir e2e.cjs) : échec explicite plutôt qu'une erreur plus loin
  const demo = await fetch(BASE + "api/demo", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password: PW }) });
  if (!demo.ok) throw new Error(`Espace de démonstration refusé : HTTP ${demo.status} ${await demo.text()}`);
  const tok = (await post("/api/auth/login", { email: "demo@archipel41.demo", password: PW })).token;
  const H = { Authorization: "Bearer " + tok };
  const projects = await (await fetch(BASE + "api/projects", { headers: H })).json();
  const p = projects.find((x) => x.code === "DEMO-24-07");
  const me = await (await fetch(BASE + "api/auth/me", { headers: H })).json();
  const task = await post("/api/actions", { project_id: p.id, title: "Relire le CCTP lot 02", due_date: "2026-12-20", responsible_id: (me.user || me).id }, H);
  const k = await post("/api/fee-contracts", { project_id: p.id, lines: [{ phase_code: "ESQ", amount_ht: 4000 }] }, H);
  await post(`/api/fee-contracts/${k.id}/sign`, {}, H);
  await post("/api/fee-invoices", { project_id: p.id, contract_id: k.id, lines: [{ phase_code: "ESQ", amount_ht: 1000 }] }, H);

  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: "fr-FR", timezoneId: "Europe/Paris" });
  const page = await ctx.newPage();
  await page.goto(BASE + "#/");
  await page.evaluate(([t, pid]) => { localStorage.setItem("a41.token", t); localStorage.setItem("a41.project", pid); }, [tok, p.id]);
  const out = { version: VERSION, ecrans: {} };
  const settle = async () => { await page.waitForLoadState("networkidle").catch(() => {}); await sleep(900); };

  await page.goto(BASE + "#/documents"); await page.reload(); await settle();
  out.ecrans.documents = { ...(await inventory(page, "main")), plus: await plusItems(page, "main") };
  await page.locator("main >> text=CCTP_Lot02_GrosOeuvre.pdf").first().click(); await settle();
  out.ecrans.fiche_document = { ...(await inventory(page, "dialog")), plus: await plusItems(page, "dialog") };
  await page.keyboard.press("Escape");

  await page.goto(BASE + `#/taches?vue=toutes&tache=${task.id}`); await page.reload(); await settle();
  out.ecrans.tache = { ...(await inventory(page, "dialog")), plus: await plusItems(page, "dialog") };

  await page.goto(BASE + `#/projets/${p.id}`); await page.reload(); await settle();
  await page.locator("button[role=tab]:has-text('Économie')").first().click(); await settle();
  out.ecrans.economie = { ...(await inventory(page, "main")), plus: await plusItems(page, "main") };

  for (const [k2, v] of Object.entries(out.ecrans)) console.log(`${k2} : ${v ? `${v.onglets} onglets, ${v.boutons} boutons (${v.boutons_hors_onglets} hors onglets), ${v.menus_plus} menu(s) « Plus »` : "écran introuvable"}`);
  fs.writeFileSync(path.join(ROOT, `tests/reports/lot3_inventaire_${VERSION}.json`), JSON.stringify(out, null, 1));
  await browser.close();
}
main().catch((e) => { console.error(e); process.exitCode = 1; }).finally(() => server && server.kill());
