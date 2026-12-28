/**
 * Adaptations de l'interface aux réponses du serveur corrigées au cycle 2 de la mission d'audit (espace de
 * démonstration FICTIF, base neuve). Chaque écran reste compatible avec l'ancienne réponse (champ absent →
 * comportement d'avant) ; la nouvelle réponse est simulée (page.route) quand le serveur de cette copie ne la produit pas.
 *  - B27 urbanisme : l'analyse du règlement ne propose que les règlements du projet de l'analyse et ceux de l'agence
 *    sans projet (le serveur refuse désormais, en 422, un document d'un autre projet) ;
 *  - B39 pièces lues : la part « sans_lot » de la ventilation (lignes déclarées « sans lot » par une personne) est
 *    affichée comme une ligne « Sans lot (confirmé) », à côté de « Sans lot (à rattacher) » ;
 *  - B29 restauration : le message « notice » (fichiers écartés, double authentification désactivée…) est affiché
 *    après la restauration, sans déconnexion automatique tant qu'il n'a pas été lu ; sans « notice », comportement
 *    d'avant (déconnexion après le message de fin).
 *   node tests/e2e/adaptations_serveur.cjs [--shots dossier]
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
const DEMO = path.join(ROOT, "database/seeds/demo_files");
const SHOTS = process.argv.includes("--shots") ? path.resolve(process.argv[process.argv.indexOf("--shots") + 1]) : null;
const PW = "Demo#Archipel41";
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
async function upload(token, file, name, fields) {
  const fd = new FormData();
  fd.append("files", new Blob([fs.readFileSync(path.join(DEMO, file))]), name);
  for (const [k, v] of Object.entries(fields)) if (v) fd.append(k, v);
  const r = await fetch(BASE + "api/documents/upload", { method: "POST", headers: { Authorization: "Bearer " + token }, body: fd });
  const j = await r.json();
  if (!r.ok) throw new Error(`upload ${name} -> ${r.status} ${JSON.stringify(j).slice(0, 300)}`);
  return (j.documents || j)[0];
}

async function main() {
  if (SHOTS) fs.mkdirSync(SHOTS, { recursive: true });
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "a41adapt_"));
  server = spawn(PY, ["-m", "app"], { cwd: path.join(ROOT, "web/backend"), env: { ...process.env, ARCHIPEL_MODE: "server", ARCHIPEL_DATA_DIR: tmp, ARCHIPEL_PORT: String(PORT), ARCHIPEL_DATABASE_URL: "" }, stdio: "ignore" });
  for (let i = 0; i < 150; i++) { try { if ((await fetch(BASE + "api/health")).ok) break; } catch { /* démarrage */ } await sleep(200); }
  // base neuve, sans agence réelle : l'espace fictif se crée sans compte (exception de mise en service)
  await call(null, "POST", "/api/demo", { password: PW });
  const A = (await call(null, "POST", "/api/auth/login", { email: "demo@archipel41.demo", password: PW })).token;
  const projects = await call(A, "GET", "/api/projects");
  const p = projects.find((x) => x.code === "DEMO-24-07");
  const q = projects.find((x) => x.id !== p.id);

  const browser = await chromium.launch({ env: { ...process.env, LANG: "C.UTF-8", LC_ALL: "C.UTF-8" } });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: SHOTS ? 2 : 1, locale: "fr-FR", timezoneId: "Europe/Paris" });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(BASE + "#/");
  await page.evaluate(([t, pid]) => { localStorage.setItem("a41.token", t); localStorage.setItem("a41.project", pid); }, [A, p.id]);
  const go = async (h) => { await page.goto("about:blank"); await page.goto(BASE + "#" + h); await page.waitForLoadState("networkidle").catch(() => {}); await sleep(900); };
  const shot = async (n) => { if (SHOTS) await page.screenshot({ path: path.join(SHOTS, n + ".png"), fullPage: true }); };

  // ---------------------------------------------------------- B27 : règlements proposés à l'analyse d'urbanisme
  const autre = await upload(A, "Reglement_PLU_FICTIF_Demo.pdf", "Reglement_autre_projet_FICTIF.pdf", { project_id: q.id, category: "urbanisme" });
  const agence = await upload(A, "Reglement_PLU_FICTIF_Demo.pdf", "Reglement_agence_sans_projet_FICTIF.pdf", { category: "urbanisme" });
  const an = await call(A, "POST", "/api/urbanisme/analyses", { query_type: "adresse", query: "12 rue des Ateliers, Démoville", project_id: p.id });
  const docs = await call(A, "GET", "/api/documents?category=urbanisme");
  check("Préparation : règlements dans ce projet, dans un autre projet et sans projet ; analyse rattachée au projet",
    an.project_id === p.id && docs.some((d) => d.project_id === p.id) && docs.some((d) => d.id === autre.id && d.project_id === q.id)
    && docs.some((d) => d.id === agence.id && !d.project_id), `${docs.length} règlement(s)`);
  await go("/urbanisme");
  const sel = page.locator("label:has-text('Règlement') select");
  await sel.waitFor({ timeout: 20000 });
  const opts = await sel.locator("option").allInnerTexts();
  check("B27 : le règlement d'un autre projet n'est pas proposé", !opts.includes("Reglement_autre_projet_FICTIF.pdf"), opts.join(" | "));
  check("B27 : le règlement du projet et celui de l'agence sans projet restent proposés",
    opts.includes("Reglement_PLU_FICTIF_Demo.pdf") && opts.includes("Reglement_agence_sans_projet_FICTIF.pdf"));
  const hint = await page.locator("label:has-text('Règlement')").innerText();
  check("B27 : l'écran explique qu'un document d'un autre projet n'est pas proposé", /autres projets non propos/.test(hint), hint.replace(/\s+/g, " ").slice(0, 200));
  await sel.selectOption({ label: "Reglement_agence_sans_projet_FICTIF.pdf" });
  await page.click("button:has-text('Analyser'):not(:has-text('parcelle'))");
  await page.waitForSelector("text=Règlement analysé.", { timeout: 30000 }).catch(() => {});
  check("B27 : l'analyse d'un règlement de l'agence sans projet aboutit", (await page.locator("text=Règlement analysé.").count()) > 0);
  await shot("b27_urbanisme");

  // ---------------------------------------------------------- B39 : part « sans lot » confirmée d'une pièce lue
  const lots = await call(A, "GET", `/api/lots?project_id=${p.id}`);
  const lot02 = lots.find((l) => l.code === "02") || lots[0];
  const fdoc = await upload(A, "Devis_BatiOuest_Lot02_GrosOeuvre.pdf", "Facture_BatiOuest_Lot02_FICTIF.pdf", { project_id: p.id, category: "facture" });
  const piece = await call(A, "POST", "/api/analysis/pieces/lire", { document_id: fdoc.id, kind: "facture", lot_id: lot02.id });
  const real = await call(A, "GET", `/api/analysis/pieces/${piece.id}`);
  // réponse réelle du serveur (B39) : la clé « sans_lot » est toujours présente, nulle tant qu'aucune ligne n'est
  // déclarée « sans lot » par une personne
  check("Préparation : pièce lue, ventilée par lot (réponse du serveur : « sans_lot » présent et vide)",
    real.ventilation && ("sans_lot" in real.ventilation) && real.ventilation.sans_lot === null && real.ventilation.par_lot.length > 0,
    `${real.lignes?.length ?? "?"} ligne(s)`);
  // ancienne réponse (serveur d'avant B39) simulée : la clé « sans_lot » est retirée, l'écran doit rester comme avant
  const withoutSans = (v) => { if (!v) return v; const { sans_lot, ...rest } = v; return rest; };
  const LIST_OLD = (u) => u.pathname === "/api/analysis/pieces";
  await page.route(LIST_OLD, async (route) => {
    const r = await route.fetch(); const j = await r.json();
    await route.fulfill({ response: r, json: j.map((x) => ({ ...x, ventilation: withoutSans(x.ventilation) })) });
  });
  await go("/finances");
  await page.click("[role=tab]:has-text('Pièces lues')");
  await page.waitForSelector("text=Facture", { timeout: 15000 });
  check("B39 (ancienne réponse) : aucune mention « Sans lot (confirmé) » dans la liste", (await page.locator("main >> text=Sans lot (confirmé)").count()) === 0);
  await page.unroute(LIST_OLD);
  // nouvelle réponse simulée : une ligne déclarée « sans lot » forme la part sans_lot, la pièce reste enregistrable
  const SANS = { lot_id: null, lot: "Sans lot", ht: "1250.00", tva: "250.00", ttc: "1500.00", lignes: [0], taux: { "20": "1250.00" }, sans_montant: [] };
  const withSans = (v) => ({ ...v, sans_lot: SANS, non_ventile: null, complete: true });
  const LIST = (u) => u.pathname === "/api/analysis/pieces";
  await page.route(LIST, async (route) => {
    const r = await route.fetch(); const j = await r.json();
    await route.fulfill({ response: r, json: j.map((x) => (x.id === piece.id ? { ...x, ventilation: withSans(x.ventilation) } : x)) });
  });
  await page.route(`**/api/analysis/pieces/${piece.id}`, async (route) => {
    const r = await route.fetch(); const j = await r.json();
    await route.fulfill({ response: r, json: { ...j, ventilation: withSans(j.ventilation) } });
  });
  await go("/finances");
  await page.click("[role=tab]:has-text('Pièces lues')");
  await page.waitForSelector("text=Facture", { timeout: 15000 });
  await page.locator("main table >> text=Sans lot (confirmé)").first().waitFor({ timeout: 10000 }).catch(() => {});
  const chip = await page.locator("main table >> text=Sans lot (confirmé)").count();
  check("B39 : la liste des pièces signale la part « Sans lot (confirmé) »", chip > 0);
  await page.locator("main table tbody tr").first().click();
  const dlg = page.locator("[role=dialog]");
  await dlg.locator("[data-testid=ventilation-sans-lot]").waitFor({ timeout: 15000 }).catch(() => {});
  const row = (await dlg.locator("[data-testid=ventilation-sans-lot]").count()) ? await dlg.locator("[data-testid=ventilation-sans-lot]").innerText() : "";
  check("B39 : la répartition par lot affiche la ligne « Sans lot (confirmé) » avec ses lignes et montants", /Sans lot \(confirmé\)/.test(row) && /1\b/.test(row) && /1\s?250,00/.test(row) && /1\s?500,00/.test(row),
    row.replace(/\s+/g, " "));
  check("B39 : « Sans lot (confirmé) » est distinct de « Sans lot (à rattacher) » (part non ventilée absente ici)", (await dlg.locator("text=Sans lot (à rattacher)").count()) === 0);
  const rec = dlg.locator("button:has-text('Enregistrer dans le suivi financier')");
  check("B39 : l'enregistrement reste commandé par « complete » (bouton actif)", (await rec.count()) > 0 && !(await rec.isDisabled()));
  await shot("b39_piece_sans_lot");
  await page.unroute(LIST); await page.unroute(`**/api/analysis/pieces/${piece.id}`);

  // ---------------------------------------------------------- B29 : message de la restauration
  const bk = await call(A, "POST", "/api/backups");
  const zip = Buffer.from(await (await fetch(BASE + `api/backups/${bk.name}`, { headers: { Authorization: "Bearer " + A } })).arrayBuffer());
  const zipPath = path.join(tmp, "sauvegarde_fictive.zip"); fs.writeFileSync(zipPath, zip);
  const NOTICE = "2 fichier(s) de l'archive écarté(s) : leur contenu ne correspond pas à leur empreinte SHA-256 (archive modifiée ou endommagée). "
    + "Double authentification désactivée pour 1 compte(s) (sauvegarde issue d'un autre serveur) : à reconfigurer dans menu personnel › Mon compte et sécurité.";
  // la restauration elle-même est simulée (aucune donnée remplacée) : seule la réponse importe ici
  const restoreWith = async (body) => {
    await page.unroute("**/api/restore*").catch(() => {});
    await page.route("**/api/restore*", (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) }));
    await go("/parametres?onglet=sauvegardes");
    await page.locator("input[type=file][accept='.zip']").setInputFiles(zipPath);
    await page.waitForSelector("text=Intégrité vérifiée", { timeout: 15000 });
    await page.fill("label:has-text('RESTAURER') input", "RESTAURER");
    await page.click("button.btn-danger:has-text('Restaurer')");
  };
  await restoreWith({ restored: { projects: 1 }, files: 3, files_rejected: 2, notice: NOTICE, source: {}, journal: {} });
  await page.locator("[data-testid=restauration-notice]").waitFor({ timeout: 10000 }).catch(() => {});
  const nt = (await page.locator("[data-testid=restauration-notice]").count()) ? await page.locator("[data-testid=restauration-notice]").innerText() : "";
  check("B29 : le message de la restauration (fichiers écartés, double authentification) est affiché", /2 fichier\(s\) écarté/.test(nt) && /empreinte SHA-256/.test(nt) && /Double authentification désactivée/.test(nt),
    nt.replace(/\s+/g, " ").slice(0, 160));
  await sleep(2500);
  check("B29 : pas de déconnexion automatique tant que le message est affiché", (await page.locator("[data-testid=restauration-notice]").count()) > 0
    && (await page.evaluate(() => !!localStorage.getItem("a41.token"))));
  await shot("b29_restauration_notice");
  await page.click("[data-testid=restauration-notice] button:has-text('Se reconnecter')");
  await page.waitForSelector("input[type=password]", { timeout: 10000 }).catch(() => {});
  check("B29 : « Se reconnecter » mène à l'écran de connexion", (await page.locator("input[type=password]").count()) > 0);
  // ancienne réponse (sans notice) : comportement d'avant, déconnexion après le message de fin
  // « Se reconnecter » a fermé la session : nouvelle connexion
  const A2 = (await call(null, "POST", "/api/auth/login", { email: "demo@archipel41.demo", password: PW })).token;
  await page.evaluate(([t, pid]) => { localStorage.setItem("a41.token", t); localStorage.setItem("a41.project", pid); }, [A2, p.id]);
  await restoreWith({ restored: { projects: 1 }, files: 3, source: {}, journal: {} });
  await page.waitForSelector("text=Restauration terminée. Reconnectez-vous.", { timeout: 10000 }).catch(() => {});
  await page.waitForSelector("input[type=password]", { timeout: 10000 }).catch(() => {});
  check("B29 (ancienne réponse) : message de fin puis déconnexion, comme avant", (await page.locator("input[type=password]").count()) > 0
    && (await page.locator("[data-testid=restauration-notice]").count()) === 0);

  check("Aucune erreur JavaScript", errors.length === 0, errors.slice(0, 3).join(" | "));
  await browser.close();
}

main().catch((e) => { console.error(e); results.push({ name: "exception", ok: false }); })
  .finally(() => {
    if (server) server.kill();
    const ko = results.filter((r) => !r.ok).length;
    console.log(`\n${results.length - ko}/${results.length} vérifications réussies`);
    process.exit(ko ? 1 : 0);
  });
