/**
 * 1.10, lot 3 — écrans allégés et menu « Plus » (base de démonstration fictive, base temporaire) :
 *  - fiche document, liste Documents, tâche ouverte, Économie du projet : au plus 4 actions visibles hors onglets et
 *    hors actions de ligne ;
 *  - chaque action déplacée est atteinte en 2 clics au plus (« Plus » puis l'action) et fonctionne ;
 *  - clavier : Entrée / flèche bas ouvrent, flèches haut/bas, Début/Fin, Échap rend le focus au bouton, focus visible ;
 *  - 3 tailles : aucune erreur JavaScript, aucun débordement, aucune violation axe critique ou sérieuse.
 *   node tests/e2e/lot3.cjs
 * Résultats : tests/reports/lot3_e2e.json
 */
const { autoConfirm } = require("./confirmer.cjs");
const { chromium } = require("playwright");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const os = require("os");

const ROOT = path.resolve(__dirname, "../..");
const PY = process.env.ARCHIPEL_PYTHON || path.join(ROOT, ".venv/bin/python");
const PORT = 27000 + Math.floor(Math.random() * 900);
const BASE = `http://127.0.0.1:${PORT}/`;
const PW = "Demo#Archipel41";
const AXE = fs.readFileSync(path.join(ROOT, "web/frontend/node_modules/axe-core/axe.min.js"), "utf-8");
const results = [];
let server;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
function check(name, cond, detail = "") {
  results.push({ name, ok: !!cond, detail: String(detail || "") });
  console.log(`${cond ? "✔" : "✘"} ${name}${detail ? " — " + detail : ""}`);
}
async function waitFor(fn, ms = 8000) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) { try { if (await fn()) return true; } catch { /* rendu en cours */ } await sleep(200); }
  return false;
}
const settle = async (page) => { await page.waitForLoadState("networkidle").catch(() => {}); await sleep(700); };
const menuItems = (page) => page.locator("[role=menu] [role=menuitem]").allInnerTexts();
/** actions visibles hors onglets, hors lignes de tableau et hors menus « Plus » */
const visibleActions = (page, scope) => page.evaluate((scope) => {
  const vis = (el) => !!(el.offsetParent || el.getClientRects().length);
  const root = scope === "dialog" ? [...document.querySelectorAll("[role=dialog]")].filter(vis).pop() : document.querySelector(scope);
  return [...root.querySelectorAll("button")].filter((b) => vis(b) && b.getAttribute("role") !== "tab" && !b.closest("table") && !b.closest("[role=tablist]")
    && !b.hasAttribute("data-menu-plus") && !b.closest("nav")
    // en-tête de page : actions de l'opération elle-même (Devis, Planning, Supprimer l'opération, Réglages), communes à ses 14 onglets
    && !b.closest("[data-zone=en-tete]") && !/^(Fermer|Close|×)$/.test((b.getAttribute("aria-label") || b.innerText || "").trim())
    && !b.closest(".pdf-toolbar, [data-viewer]"))
    .map((b) => (b.getAttribute("aria-label") || b.innerText || "").replace(/\s+/g, " ").trim()).filter(Boolean);
}, scope);

async function main() {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "a41l3_"));
  server = spawn(PY, ["-m", "app"], { cwd: path.join(ROOT, "web/backend"), env: { ...process.env, ARCHIPEL_MODE: "server", ARCHIPEL_DATA_DIR: tmp, ARCHIPEL_PORT: String(PORT), ARCHIPEL_DATABASE_URL: "" }, stdio: "ignore" });
  for (let i = 0; i < 100; i++) { try { if ((await fetch(BASE + "api/health")).ok) break; } catch { /* démarrage */ } await sleep(200); }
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
  const task = await post("/api/actions", { project_id: p.id, title: "Relire le CCTP lot 02", due_date: "2026-12-20", responsible_id: (me.user || me).id }, H);
  await post(`/api/actions/${task.id}/transition`, { to: "en_cours" }, H);
  const k = await post("/api/fee-contracts", { project_id: p.id, lines: [{ phase_code: "ESQ", amount_ht: 4000 }] }, H);
  await post(`/api/fee-contracts/${k.id}/sign`, {}, H);
  await post("/api/fee-invoices", { project_id: p.id, contract_id: k.id, lines: [{ phase_code: "ESQ", amount_ht: 1000 }] }, H);

  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: "fr-FR", timezoneId: "Europe/Paris" });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("dialog", (d) => d.accept());
  await autoConfirm(page); // 1.12 : confirmation dans l'application
  await page.goto(BASE + "#/");
  await page.evaluate(([t, pid]) => { localStorage.setItem("a41.token", t); localStorage.setItem("a41.project", pid); }, [tok, p.id]);

  // ------------------------------------------------------------------ liste Documents
  await page.goto(BASE + "#/documents"); await page.reload(); await settle(page);
  check("Liste Documents : le nom du document ouvre la fiche (bouton clavier)", (await page.locator("main button[data-action=ouvrir]").count()) > 0);
  await page.locator("main button[data-action=ouvrir]:has-text('CCTP_Lot02_GrosOeuvre.pdf')").first().focus();
  await page.keyboard.press("Enter");
  check("Liste Documents : ouverture de la fiche au clavier (Entrée)", await waitFor(async () => (await page.locator("[role=dialog]").count()) > 0));
  await settle(page);

  // ------------------------------------------------------------------ fiche document
  const docActions = await visibleActions(page, "dialog");
  check("Fiche document : au plus 4 actions visibles hors onglets", docActions.length <= 4, docActions.join(" · "));
  const plus = page.locator("[role=dialog] [data-testid=doc-plus]");
  await plus.focus();
  await page.keyboard.press("Enter");
  await page.waitForSelector("[role=menu]");
  const items = await menuItems(page);
  check("Fiche document : « Plus » contient les actions déplacées", ["Créer une tâche", "Historique des modifications", "Documents similaires", "Supprimer (mettre à la corbeille)"].every((x) => items.some((y) => y.includes(x))), items.join(" · "));
  const focused = async () => page.evaluate(() => document.activeElement?.textContent?.trim());
  const first = await focused();
  await page.keyboard.press("ArrowDown");
  const second = await focused();
  await page.keyboard.press("End");
  const last = await focused();
  await page.keyboard.press("Home");
  const home = await focused();
  await page.keyboard.press("ArrowUp");
  const wrap = await focused();
  check("Clavier : flèches, Début, Fin (en boucle)", first === items[0].trim() && second === items[1].trim() && last === items[items.length - 1].trim() && home === first && wrap === last,
    [first, second, last, home, wrap].join(" | "));
  const ring = await page.evaluate(() => { const s = getComputedStyle(document.activeElement); return s.boxShadow !== "none" || (s.outlineStyle !== "none" && s.outlineWidth !== "0px"); });
  check("Clavier : focus visible sur l'élément actif du menu", ring);
  await page.keyboard.press("Escape");
  check("Échap ferme le menu, rend le focus au bouton « Plus » et laisse la fiche ouverte",
    (await page.locator("[role=menu]").count()) === 0 && (await page.evaluate(() => document.activeElement?.hasAttribute("data-menu-plus"))) && (await page.locator("[role=dialog]").count()) > 0);
  // ≤ 2 clics : Historique puis Similaires
  await plus.click(); await page.locator("[role=menuitem]:has-text('Historique des modifications')").click();
  check("Historique du document : 2 clics", await waitFor(async () => (await page.locator("[role=dialog] [role=tab][aria-selected=true]:has-text('Historique')").count()) === 1));
  await plus.click(); await page.locator("[role=menuitem]:has-text('Documents similaires')").click();
  check("Documents similaires : 2 clics", await waitFor(async () => (await page.locator("[role=dialog] [role=tab][aria-selected=true]:has-text('Similaires')").count()) === 1));
  await plus.click(); await page.locator("[role=menuitem]:has-text('Créer une tâche')").click();
  check("Créer une tâche depuis le document : 2 clics", await waitFor(async () => (await page.locator("[role=dialog] >> text=Traiter « CCTP_Lot02_GrosOeuvre.pdf »").count()) + (await page.locator("[role=dialog] input[value*='Traiter']").count()) > 0));
  await page.keyboard.press("Escape"); await sleep(300);
  await page.keyboard.press("Escape"); await sleep(300);

  // ------------------------------------------------------------------ tâche ouverte
  await page.goto(BASE + `#/taches?vue=toutes&tache=${task.id}`); await page.reload(); await settle(page);
  await page.waitForSelector("[role=dialog] [data-testid=task-plus]");
  const taskActions = await visibleActions(page, "dialog");
  check("Tâche ouverte : au plus 4 actions visibles hors onglets", taskActions.length <= 4, taskActions.join(" · "));
  await page.locator("[role=dialog] [data-testid=task-plus]").click();
  const titems = await menuItems(page);
  check("Tâche : « Plus » contient attente, blocage, temps, annulation", ["En attente d'information", "En attente d'un tiers", "Signaler un blocage", "Saisir du temps", "Annuler la tâche"].every((x) => titems.some((y) => y.includes(x))), titems.join(" · "));
  await page.keyboard.press("Escape");
  await page.locator("[role=dialog] textarea[aria-label=Motif]").fill("Attente du plan du BET structure");
  await page.locator("[role=dialog] [data-testid=task-plus]").click();
  await page.locator("[role=menuitem]:has-text('Signaler un blocage')").click();
  check("Signaler un blocage : 2 clics, statut enregistré avec son motif", await waitFor(async () => { const t = await get(`/api/actions/${task.id}`, H); return t.status === "bloquee" && /BET structure/.test(t.blocked_reason || ""); }));

  // ------------------------------------------------------------------ Économie du projet
  await page.goto(BASE + `#/projets/${p.id}`); await page.reload(); await settle(page);
  await page.locator("button[role=tab]:has-text('Économie')").first().click(); await settle(page);
  const ecoActions = await visibleActions(page, "main");
  const ecoTop = ecoActions.filter((x) => !/^(Encaissement|Émettre)/.test(x));
  check("Économie : au plus 4 actions visibles hors onglets, hors lignes et hors en-tête de l'opération", ecoTop.length <= 4, ecoTop.join(" · "));
  await page.locator("[data-testid=contract-plus]").first().click();
  const citems = await menuItems(page);
  check("Contrat : « Plus » contient avenant et échéancier", ["Avenant", "Proposer l'échéancier", "Modifier l'échéancier"].every((x) => citems.some((y) => y.includes(x))), citems.join(" · "));
  await page.locator("[role=menuitem]:has-text('Avenant')").click();
  check("Avenant : 2 clics", await waitFor(async () => (await page.locator("[role=dialog] >> text=Avenant au contrat").count()) > 0));
  await page.locator("[role=dialog] button:has-text('Annuler')").click();
  await page.locator("[data-testid=fees-plus]").click();
  await page.locator("[role=menuitem]:has-text('Lire un contrat')").click();
  check("Lire un contrat : 2 clics", await waitFor(async () => (await page.locator("[role=dialog]").count()) > 0));
  await page.keyboard.press("Escape"); await sleep(300);
  const rowPlus = page.locator("main table tr:has-text('brouillon') [data-menu-plus]").first();
  await rowPlus.click();
  const ritems = await menuItems(page);
  check("Facture brouillon : « Supprimer le brouillon » en 2 clics (dans « Plus »)", ritems.some((y) => y.includes("Supprimer le brouillon")), ritems.join(" · "));
  await page.keyboard.press("Escape");

  // ------------------------------------------------------------------ 3 tailles
  for (const [label, vp] of [["bureau", { width: 1440, height: 900 }], ["tablette", { width: 820, height: 1180 }], ["smartphone", { width: 390, height: 844 }]]) {
    const c2 = await browser.newContext({ viewport: vp, locale: "fr-FR", timezoneId: "Europe/Paris", bypassCSP: true, isMobile: label === "smartphone", hasTouch: label !== "bureau" });
    const pg = await c2.newPage();
    const errs = [];
    pg.on("pageerror", (e) => errs.push(e.message));
    pg.on("dialog", (d) => d.accept());
    await autoConfirm(pg); // 1.12 : confirmation dans l'application
    await pg.goto(BASE + "#/");
    await pg.evaluate(([t, pid]) => { localStorage.setItem("a41.token", t); localStorage.setItem("a41.project", pid); }, [tok, p.id]);
    const screens = [
      ["liste Documents", async () => { await pg.goto(BASE + "#/documents"); await pg.reload(); await settle(pg); }],
      ["fiche document", async () => { await pg.locator("main button[data-action=ouvrir]:has-text('CCTP_Lot02_GrosOeuvre.pdf')").first().click(); await settle(pg); }],
      ["menu Plus ouvert", async () => { await pg.locator("[role=dialog] [data-testid=doc-plus]").click(); await sleep(300); }],
      ["tâche ouverte", async () => { await pg.goto(BASE + `#/taches?vue=toutes&tache=${task.id}`); await pg.reload(); await settle(pg); }],
      ["Économie", async () => { await pg.goto(BASE + `#/projets/${p.id}`); await pg.reload(); await settle(pg); await pg.locator("button[role=tab]:has-text('Économie')").first().click(); await settle(pg); }],
    ];
    const pb = { ov: [], ax: [] };
    for (const [name, go] of screens) {
      await go();
      const ov = await pg.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      if (ov > 1) pb.ov.push(`${name} (${ov} px)`);
      if (!(await pg.evaluate(() => !!window.axe))) await pg.addScriptTag({ content: AXE });
      const ax = await pg.evaluate(async () => (await window.axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] } }))
        .violations.filter((v) => ["critical", "serious"].includes(v.impact)).map((v) => `${v.id} (${v.nodes.length} : ${v.nodes.map((n) => n.target.join(" ")).join(", ").slice(0, 160)})`));
      if (ax.length) pb.ax.push(`${name} : ${ax.join(", ")}`);
    }
    check(`${label} ${vp.width}px : aucun débordement sur les 4 écrans`, !pb.ov.length, pb.ov.join(" | "));
    check(`${label} ${vp.width}px : aucune violation axe critique ou sérieuse`, !pb.ax.length, pb.ax.join(" | "));
    check(`${label} ${vp.width}px : aucune erreur JavaScript`, !errs.length, errs.slice(0, 2).join(" | "));
    await c2.close();
  }
  check("Aucune erreur JavaScript (parcours clavier et souris)", !errors.length, errors.slice(0, 3).join(" | "));
  await browser.close();
}

main().catch((e) => { console.error(e); results.push({ name: "exécution", ok: false, detail: String(e.message || e) }); })
  .finally(() => {
    if (server) server.kill();
    const ok = results.filter((r) => r.ok).length;
    fs.writeFileSync(path.join(ROOT, "tests/reports/lot3_e2e.json"), JSON.stringify({ date: new Date().toISOString(), total: results.length, ok, results }, null, 2));
    console.log(`\n${ok}/${results.length} vérifications réussies`);
    process.exit(ok === results.length && results.length > 0 ? 0 : 1);
  });
