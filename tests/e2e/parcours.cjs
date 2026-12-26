/**
 * Mesure ergonomique des parcours d'un collaborateur (avant / après refonte de l'interface).
 *   node tests/e2e/parcours.cjs --version avant|apres|1.10
 * Pour chaque parcours : clics réels depuis l'accueil jusqu'à l'écran où l'action se fait (arrivée VÉRIFIÉE par un repère
 * visible), puis, sur chaque écran visité, nombre d'entrées de navigation visibles, d'onglets et de boutons, présence d'un fil
 * d'Ariane. Données : espace de démonstration (fictif) + quelques éléments créés par l'API.
 * Résultat : tests/reports/parcours_<version>.json
 */
const { autoConfirm } = require("./confirmer.cjs");
const { chromium } = require("playwright");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const os = require("os");

const ROOT = path.resolve(__dirname, "../..");
const PY = process.env.ARCHIPEL_PYTHON || path.join(ROOT, ".venv/bin/python");
const PORT = 24000 + Math.floor(Math.random() * 2000);
const BASE = `http://127.0.0.1:${PORT}/`;
const PW = "Demo#Archipel41";
const VERSION = process.argv.includes("--version") ? process.argv[process.argv.indexOf("--version") + 1] : "avant";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// Chemins de clics, par version. Chaque étape : [description, sélecteur Playwright]. « target » : repère de l'arrivée.
const JOURNEYS = {
  avant: [
    { id: "P1", label: "Créer un projet", steps: [["Opérations", "aside >> text=Opérations"], ["Nouveau projet", "button:has-text('Nouveau projet')"]], target: "text=Nom du projet" },
    { id: "P2", label: "Retrouver un document", steps: [["Documents", "aside >> a:has-text('Documents')"], ["Ouvrir le CCTP", "main >> text=CCTP_Lot02_GrosOeuvre.pdf"]], target: "text=Aperçu" },
    { id: "P3", label: "Consulter un devis", steps: [["Comparateur de devis", "aside >> text=Comparateur de devis"], ["Ouvrir un devis", "a[href*='#/devis/']"]], target: "text=Lignes" },
    { id: "P4", label: "Suivre une tâche", steps: [["Production (tâches)", "aside >> text=Production"], ["Ouvrir la tâche", "main >> text=Relire le CCTP lot 02"]], target: "text=Modifier" },
    { id: "P5", label: "Modifier la fiche d'un projet", steps: [["Opérations", "aside >> text=Opérations"], ["Ouvrir le projet", "main >> text=DEMO-24-07"], ["Fiche projet", "button[role=tab]:has-text('Fiche projet')"]], target: "button:has-text('Enregistrer')" },
    { id: "P6", label: "Gérer une facture d'honoraires", steps: [["Opérations", "aside >> text=Opérations"], ["Ouvrir le projet", "main >> text=DEMO-24-07"], ["Honoraires", "button[role=tab]:has-text('Honoraires')"]], target: "text=Factures et avoirs" },
    { id: "P7", label: "Consulter les paramètres (sauvegardes)", steps: [["Paramètres", "aside >> text=Paramètres"], ["Sauvegardes", "button[role=tab]:has-text('Sauvegardes')"]], target: "text=Sauvegarde" },
    { id: "P8", label: "Ouvrir l'analyse d'urbanisme", steps: [["Terrain et cartographie", "aside >> text=Terrain et cartographie"], ["Analyse urbanistique", "button[role=tab]:has-text('Analyse urbanistique')"]], target: "text=urbanis" },
  ],
  apres: [
    { id: "P1", label: "Créer un projet", steps: [["Projets", "aside >> text=Projets"], ["Nouvelle opération", "button:has-text('Nouvelle opération')"]], target: "text=Nom du projet" },
    { id: "P2", label: "Retrouver un document", steps: [["Documents", "aside >> text=Documents"], ["Ouvrir le CCTP", "main >> text=CCTP_Lot02_GrosOeuvre.pdf"]], target: "text=Aperçu" },
    { id: "P3", label: "Consulter un devis", steps: [["Gestion", "aside >> text=Gestion"], ["Devis et marchés", "[data-subnav] >> text=Devis et marchés"], ["Ouvrir un devis", "a[href*='#/devis/']"]], target: "text=Lignes" },
    { id: "P4", label: "Suivre une tâche", steps: [["Pilotage", "aside >> text=Pilotage"], ["Ouvrir la tâche", "main >> text=Relire le CCTP lot 02"]], target: "text=Modifier" },
    { id: "P5", label: "Modifier la fiche d'un projet", steps: [["Projets", "aside >> text=Projets"], ["Ouvrir le projet", "main >> text=DEMO-24-07"], ["Synthèse › Fiche", "button[role=tab]:has-text('Fiche')"]], target: "button:has-text('Enregistrer')" },
    { id: "P6", label: "Gérer une facture d'honoraires", steps: [["Projets", "aside >> text=Projets"], ["Ouvrir le projet", "main >> text=DEMO-24-07"], ["Économie", "button[role=tab]:has-text('Économie')"]], target: "text=Factures et avoirs" },
    { id: "P7", label: "Consulter les paramètres (sauvegardes)", steps: [["Administration", "aside >> text=Administration"], ["Sauvegardes", "[data-subnav] >> text=Sauvegardes"]], target: "text=Sauvegarde" },
    { id: "P8", label: "Ouvrir l'analyse d'urbanisme", steps: [["Projets", "aside >> text=Projets"], ["Terrain et urbanisme", "[data-subnav] >> text=Terrain et urbanisme"], ["Analyse urbanistique", "button[role=tab]:has-text('Analyse urbanistique')"]], target: "text=urbanis" },
  ],
};

async function screenStats(page) {
  return page.evaluate(() => {
    const vis = (el) => !!(el.offsetParent || el.getClientRects().length);
    const aside = [...document.querySelectorAll("aside")].find(vis);
    const navLinks = aside ? [...aside.querySelectorAll("a,button")].filter(vis).length : 0;
    const main = document.querySelector("main") || document.body;
    return {
      nav_visibles: navLinks,
      onglets: [...main.querySelectorAll("[role=tab]")].filter(vis).length,
      boutons: [...main.querySelectorAll("button,a.btn-primary,a.btn-secondary")].filter(vis).length,
      actions_principales: [...main.querySelectorAll(".btn-primary")].filter(vis).length,
      fil_ariane: !!document.querySelector("nav[aria-label='Fil d\\'Ariane']"),
    };
  });
}

let server;
async function main() {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "a41parc_"));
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
  await post("/api/actions", { project_id: p.id, title: "Relire le CCTP lot 02", due_date: "2026-12-20", responsible_id: (me.user || me).id }, H);
  const k = await post("/api/fee-contracts", { project_id: p.id, lines: [{ phase_code: "ESQ", amount_ht: 4000 }] }, H);
  await post(`/api/fee-contracts/${k.id}/sign`, {}, H);
  await post("/api/fee-invoices", { project_id: p.id, contract_id: k.id, lines: [{ phase_code: "ESQ", amount_ht: 1000 }] }, H);

  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: "fr-FR", timezoneId: "Europe/Paris" });
  const page = await ctx.newPage();
  page.on("dialog", (d) => d.accept());
  await autoConfirm(page); // 1.12 : confirmation dans l'application
  await page.goto(BASE + "#/");
  await page.evaluate(([t, pid]) => { localStorage.setItem("a41.token", t); localStorage.setItem("a41.project", pid); }, [tok, p.id]);
  const out = { version: VERSION, parcours: [], accueil: null };
  await page.reload(); await page.waitForLoadState("networkidle").catch(() => {}); await sleep(1200);
  out.accueil = await screenStats(page);
  // 1.10 : navigation 1.7 conservée, mêmes chemins de clics que « apres » (seul le contenu des écrans change)
  for (const j of JOURNEYS[VERSION] || JOURNEYS.apres) {
    await page.goto("about:blank"); await page.goto(BASE + "#/"); await page.waitForLoadState("networkidle").catch(() => {}); await sleep(600);
    let clicks = 0, failed = null;
    const screens = [];
    for (const [label, sel] of j.steps) {
      try {
        await page.locator(sel).first().click({ timeout: 8000 });
        clicks++;
        await page.waitForLoadState("networkidle").catch(() => {}); await sleep(500);
        screens.push({ ecran: label, ...(await screenStats(page)) });
      } catch (e) {
        failed = `étape « ${label} » introuvable`;
        if (process.env.PARCOURS_DEBUG) await page.screenshot({ path: path.join(process.env.PARCOURS_DEBUG, `${VERSION}_${j.id}.png`) });
        break;
      }
    }
    const reached = !failed && (await page.locator(j.target).first().isVisible({ timeout: 4000 }).catch(() => false));
    out.parcours.push({ id: j.id, label: j.label, clics: clicks, atteint: reached, echec: failed || (reached ? null : "repère d'arrivée non visible"), ecrans: screens });
    console.log(`${reached ? "✔" : "✘"} ${j.id} ${j.label} — ${clicks} clic(s)${reached ? "" : " — " + (failed || "arrivée non vérifiée")}`);
  }
  fs.mkdirSync(path.join(ROOT, "tests/reports"), { recursive: true });
  fs.writeFileSync(path.join(ROOT, `tests/reports/parcours_${VERSION}.json`), JSON.stringify(out, null, 1));
  console.log(`accueil : ${out.accueil.nav_visibles} entrées de navigation visibles`);
  await browser.close();
}
main().catch((e) => { console.error(e); process.exitCode = 1; }).finally(() => server && server.kill());
