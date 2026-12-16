/**
 * 1.10, refonte étape 2 — travail réel hors connexion (base temporaire, comptes fictifs) :
 *  M1  tâche créée, statut changé et message écrit sans réseau : gardés sur l'appareil, envoyés au retour du réseau, une fois ;
 *  M5  ce qui attend l'envoi reste visible dans les listes (même après fermeture et réouverture de la page) ;
 *  M6  modification refusée car l'élément a changé : comparaison champ par champ, fusion des champs sans conflit,
 *      choix obligatoire pour un champ modifié des deux côtés ;
 *  M7  indicateur : enregistré sur cet appareil, en attente, échec, conflit, synchronisé (jamais avant confirmation).
 *   node tests/e2e/horsligne_travail.cjs
 * Résultats dans tests/reports/horsligne_travail_e2e.json.
 */
const { autoConfirm } = require("./confirmer.cjs");
const { chromium } = require("playwright");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const os = require("os");

const ROOT = path.resolve(__dirname, "../..");
const PY = process.env.ARCHIPEL_PYTHON || path.join(ROOT, ".venv/bin/python");
const PORT = 29700 + Math.floor(Math.random() * 90);
const BASE = `http://127.0.0.1:${PORT}/`;
const PASSWORD = "Agence#2026secure";
const results = [];
let server;

function check(name, cond, detail = "") {
  results.push({ name, ok: !!cond, detail: String(detail || "") });
  console.log(`${cond ? "✔" : "✘"} ${name}${detail ? " — " + detail : ""}`);
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function idb(page, store) {
  return page.evaluate(async (store) => {
    const db = await new Promise((res, rej) => { const r = indexedDB.open("archipel41"); r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error); });
    try {
      const req = db.transaction(store, "readonly").objectStore(store).getAll();
      return await new Promise((res, rej) => { req.onsuccess = () => res(req.result); req.onerror = () => rej(req.error); });
    } finally { db.close(); }
  }, store);
}
async function waitFor(fn, ms = 10000) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) { try { if (await fn()) return true; } catch { /* page en cours de chargement */ } await sleep(250); }
  return false;
}
const state = (page) => page.locator("[data-testid=sync-state]").getAttribute("data-state");
async function cut(ctx, page) { await ctx.setOffline(true); await page.evaluate(() => window.dispatchEvent(new Event("offline"))); }
async function restore(ctx, page) { await ctx.setOffline(false); await page.evaluate(() => window.dispatchEvent(new Event("online"))); }

async function main() {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "a41_hlt_"));
  server = spawn(PY, ["-m", "app"], { cwd: path.join(ROOT, "web/backend"), env: { ...process.env, ARCHIPEL_MODE: "server", ARCHIPEL_DATA_DIR: tmp, ARCHIPEL_PORT: String(PORT), ARCHIPEL_DATABASE_URL: "" }, stdio: "ignore" });
  for (let i = 0; i < 150; i++) { try { if ((await fetch(BASE + "api/health")).ok) break; } catch { /* démarrage */ } await sleep(200); }
  const boot = await (await fetch(BASE + "api/setup", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ agency_name: "Atelier Hors ligne 2 (test)", admin_email: "alice@atelier-test.fr", admin_name: "Alice Admin", admin_password: PASSWORD }) })).json();
  const call = async (token, m, u, b) => { const r = await fetch(BASE + u.replace(/^\//, ""), { method: m, headers: { "Content-Type": "application/json", Authorization: "Bearer " + token }, body: b ? JSON.stringify(b) : undefined }); return { status: r.status, data: await r.json().catch(() => null) }; };
  const A = boot.token;
  await call(A, "POST", "/api/users", { email: "bruno@atelier-test.fr", full_name: "Bruno Collaborateur", role: "manager", password: PASSWORD });
  const B = (await call("", "POST", "/api/auth/login", { email: "bruno@atelier-test.fr", password: PASSWORD })).data.token;
  const me = (await call(A, "GET", "/api/auth/me")).data;
  const aliceId = me.user?.id || me.id;
  const p = (await call(A, "POST", "/api/projects", { code: "HLT", name: "Médiathèque (test)" })).data;
  const t1 = (await call(A, "POST", "/api/actions", { project_id: p.id, title: "Vérifier les réservations", responsible_id: aliceId })).data;
  const t2 = (await call(A, "POST", "/api/actions", { project_id: p.id, title: "Plan de façade", description: "v1" })).data;
  const t3 = (await call(A, "POST", "/api/actions", { project_id: p.id, title: "Notice acoustique", description: "v1" })).data;
  const tasks = async () => (await call(A, "GET", `/api/actions?project_id=${p.id}`)).data;
  const comments = async (id) => (await call(A, "GET", `/api/comments?entity=actions&entity_id=${id}`)).data;

  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 860 }, locale: "fr-FR", timezoneId: "Europe/Paris" });
  const page = await ctx.newPage();
  const errors = [];
  const watch = (pg) => pg.on("pageerror", (e) => errors.push(e.message));
  watch(page);
  page.on("dialog", (d) => d.accept());
  await autoConfirm(page); // 1.12 : confirmation dans l'application

  await page.goto(BASE + "#/");
  await page.fill("input[type=email]", "alice@atelier-test.fr");
  await page.fill("input[type=password]", PASSWORD);
  await page.click("button:has-text('Se connecter')");
  await page.waitForSelector("[aria-haspopup=menu]", { timeout: 15000 });
  // consultation en ligne : la liste, la tâche 1 et ses échanges, la tâche 2 et la tâche 3 sont gardées pour la lecture hors connexion
  await page.goto(BASE + "#/taches?vue=toutes");
  await page.waitForSelector("text=Vérifier les réservations");
  for (const t of [t1, t2, t3]) {
    await page.goto(BASE + `#/taches?vue=toutes&tache=${t.id}`);
    await page.waitForSelector(`[role=dialog] >> text=${t.title}`);
    if (t === t1) { await page.locator("[role=dialog] [role=tab]:has-text('Échanges')").click(); await page.waitForSelector("text=Aucun échange"); }
  }
  await page.goto(BASE + "#/taches?vue=toutes");
  await page.waitForSelector("text=Vérifier les réservations");
  check("M7 : avant toute modification, l'indicateur ne prétend pas « Synchronisé »", (await page.locator("[data-testid=sync-state]").innerText()).trim() !== "Synchronisé");

  // ------------------------------------------------------------------------------------------- M1 + M5 : création hors connexion
  await cut(ctx, page);
  await page.click("button:has-text('Nouvelle tâche')");
  await page.locator("[role=dialog] input").first().fill("Tâche saisie sur le chantier");
  await page.locator("[role=dialog] button:has-text('Enregistrer')").click();
  await page.waitForSelector("text=Tâche enregistrée sur cet appareil");
  const outA = await idb(page, "outbox");
  const created = outA.find((o) => o.method === "POST" && o.url === "/api/actions");
  check("M1 : tâche créée hors connexion gardée sur l'appareil, avec son auteur", !!created && created.owner === aliceId, created?.label);
  const row = page.locator("tr", { hasText: "Tâche saisie sur le chantier" });
  check("M5 : la tâche apparaît aussitôt dans la liste, marquée « en attente d'envoi »", await row.locator("[data-testid=pending-chip]").count() === 1);
  check("M7 : indicateur « Enregistré sur cet appareil »", (await state(page)) === "local");

  // statut et message sur une tâche existante, toujours hors connexion
  await page.goto(BASE + `#/taches?vue=toutes&tache=${t1.id}`);
  try { await page.waitForSelector("[role=dialog] >> text=Vérifier les réservations", { timeout: 8000 }); }
  catch (e) { await page.screenshot({ path: path.join(os.tmpdir(), "hlt_debug.png") }); console.log((await page.locator("body").innerText()).slice(0, 1500)); throw e; }
  await page.locator("[role=dialog] button:has-text('Démarrer')").click();
  await page.waitForSelector("text=Changement de statut enregistré sur cet appareil");
  const dlg = page.locator("[role=dialog]").first();
  check("M5 : le statut demandé s'affiche, marqué « en attente d'envoi »", (await dlg.locator("[data-testid=pending-chip]").count()) >= 1 && (await dlg.innerText()).includes("En cours"));
  await dlg.locator("[role=tab]:has-text('Échanges')").click();
  await dlg.locator("textarea[aria-label='Nouveau commentaire']").fill("Écrit sans réseau, depuis le chantier");
  await dlg.locator("button:has-text('Publier')").click();
  await page.waitForSelector("text=Message enregistré sur cet appareil");
  check("M5 : le message apparaît dans les échanges, en attente d'envoi", await dlg.locator("li", { hasText: "Écrit sans réseau" }).locator("[data-testid=pending-chip]").count() === 1);
  check("M1 : rien n'est parti tant que le réseau est coupé", !(await tasks()).some((t) => t.title === "Tâche saisie sur le chantier")
    && (await tasks()).find((t) => t.id === t1.id).status === "a_faire" && (await comments(t1.id)).length === 0);

  // ------------------------------------------------------------------- fermeture du navigateur puis réouverture, serveur injoignable
  await page.close();
  await restore(ctx, await ctx.newPage().then(async (pg) => { await pg.close(); return { evaluate: async () => {} }; }));
  const page2 = await ctx.newPage();
  watch(page2);
  page2.on("dialog", (d) => d.accept());
  await autoConfirm(page2); // 1.12 : confirmation dans l'application
  await page2.route("**/api/**", (r) => r.abort("internetdisconnected"));
  await page2.goto(BASE + "#/taches?vue=toutes");
  const seen = await waitFor(async () => (await page2.locator("tr", { hasText: "Tâche saisie sur le chantier" }).count()) === 1);
  check("Réouverture : la tâche saisie hors connexion est toujours là, en attente d'envoi", seen
    && await page2.locator("tr", { hasText: "Tâche saisie sur le chantier" }).locator("[data-testid=pending-chip]").count() === 1);
  check("Réouverture : rien n'a été perdu dans la file", (await idb(page2, "outbox")).length === 3, (await idb(page2, "outbox")).map((o) => o.label).join(" | "));

  // ------------------------------------------------------------------------------- retour du réseau : envoi dans l'ordre, une fois
  await page2.unroute("**/api/**");
  await page2.evaluate(() => window.dispatchEvent(new Event("online")));
  const flushed = await waitFor(async () => (await idb(page2, "outbox")).length === 0, 15000);
  const after = await tasks();
  const nt = (await call(A, "GET", "/api/actions")).data.filter((t) => t.title === "Tâche saisie sur le chantier");
  check("Retour du réseau : toute la file est envoyée", flushed);
  check("M1 : la tâche est créée une seule fois, avec l'identifiant attribué sur l'appareil", nt.length === 1 && nt[0].id === created.clientId);
  check("M1 : le statut saisi hors connexion est appliqué", after.find((t) => t.id === t1.id).status === "en_cours");
  const cm = await comments(t1.id);
  check("M1 : le message est publié une fois, sous le nom de son auteur", cm.length === 1 && cm[0].author_name === "Alice Admin");
  await page2.waitForTimeout(800);
  check("M5 : une fois reçue par le serveur, la tâche n'est plus marquée « en attente »",
    await page2.locator("tr", { hasText: "Tâche saisie sur le chantier" }).locator("[data-testid=pending-chip]").count() === 0);
  check("M7 : « Synchronisé » après confirmation du serveur", await waitFor(async () => (await state(page2)) === "synchronise")
    && (await page2.locator("[data-testid=sync-state]").innerText()).includes("Synchronisé"));

  // ---------------------------------------------------------------- modifications hors connexion, puis serveur indisponible (503)
  await page2.goto(BASE + `#/taches?vue=toutes&tache=${t2.id}`);
  await page2.waitForSelector("[role=dialog] >> text=Plan de façade");
  await cut(ctx, page2);
  await page2.locator("[role=dialog] button:has-text('Modifier')").click();
  const form = page2.locator("[role=dialog]").last();
  await form.locator("textarea").first().fill("Description d'Alice");
  await form.locator("button:has-text('Enregistrer')").click();
  await page2.waitForSelector("text=Modification enregistrée sur cet appareil");
  await page2.keyboard.press("Escape");
  // Bruno modifie la même tâche pendant ce temps : le titre seulement
  const b2 = (await call(B, "PUT", `/api/actions/${t2.id}`, { title: "Plan de façade (Bruno)", version: t2.version })).status;
  // Bruno et Alice modifient tous deux la description de la tâche 3
  await page2.goto(BASE + `#/taches?vue=toutes&tache=${t3.id}`);
  await page2.waitForSelector("[role=dialog] >> text=Notice acoustique");
  await page2.locator("[role=dialog] button:has-text('Modifier')").click();
  await page2.locator("[role=dialog]").last().locator("textarea").first().fill("Version d'Alice");
  await page2.locator("[role=dialog]").last().locator("button:has-text('Enregistrer')").click();
  await page2.waitForSelector("text=Modification enregistrée sur cet appareil");
  const b3 = (await call(B, "PUT", `/api/actions/${t3.id}`, { description: "Version de Bruno", version: t3.version })).status;
  check("Préparation : Bruno modifie les deux tâches pendant la coupure", b2 === 200 && b3 === 200);
  // au retour du réseau, le serveur répond d'abord « indisponible » aux modifications
  await page2.route("**/api/actions/**", (r) => r.request().method() === "PUT" ? r.fulfill({ status: 503, contentType: "application/json", body: '{"detail":"Service indisponible"}' }) : r.continue());
  await restore(ctx, page2);
  const failed = await waitFor(async () => (await state(page2)) === "echec", 10000);
  check("M7 : serveur indisponible → « Échec de l'envoi », la modification reste en attente", failed && (await idb(page2, "outbox")).length === 2);
  check("M2 : un 503 ne classe rien en refus", (await idb(page2, "conflicts")).length === 0);

  // -------------------------------------------------------------------------------------------------------------- M6 : conflit
  await page2.unroute("**/api/actions/**");
  await page2.evaluate(() => window.dispatchEvent(new Event("online")));
  const conflicted = await waitFor(async () => (await idb(page2, "conflicts")).length === 2, 12000);
  check("M6 : les deux modifications devenues concurrentes sont conservées pour décision", conflicted);
  check("M7 : indicateur « Conflit à résoudre »", await waitFor(async () => (await state(page2)) === "conflit"));
  const t2now = (await tasks()).find((t) => t.id === t2.id);
  check("M6 : rien n'a été écrasé sur le serveur", t2now.title === "Plan de façade (Bruno)" && t2now.description === "v1");
  await page2.goto(BASE + "#/taches?vue=toutes");
  await page2.locator("[data-testid=sync-state]").click(); // l'indicateur mène à la comparaison des versions
  await page2.waitForSelector("[data-testid=conflict]");
  const c2 = page2.locator("[data-testid=conflict]", { hasText: "Plan de façade" });
  const c3 = page2.locator("[data-testid=conflict]", { hasText: "Notice acoustique" });
  check("M6 : comparaison champ par champ — le titre changé par Bruno seul est repris du serveur",
    await c2.locator("tr[data-field=title][data-kind=serveur]").count() === 1, await c2.innerText().then((t) => t.slice(0, 160).replace(/\n/g, " ")));
  check("M6 : la description changée par Alice seule est reprise de sa version", await c2.locator("tr[data-field=description][data-kind=moi]").count() === 1);
  check("M6 : champ changé des deux côtés → choix obligatoire avant tout envoi",
    await c3.locator("tr[data-field=description][data-kind=conflit]").count() === 1 && await c3.locator("button:has-text('Envoyer la version fusionnée')").isDisabled());
  await c2.locator("button:has-text('Envoyer la version fusionnée')").click();
  await page2.waitForSelector("text=Version fusionnée enregistrée par le serveur");
  const m2 = (await tasks()).find((t) => t.id === t2.id);
  check("M6 : fusion sans conflit — titre de Bruno et description d'Alice", m2.title === "Plan de façade (Bruno)" && m2.description === "Description d'Alice");
  await c3.locator("label:has-text('Ma version') input").click();
  await c3.locator("button:has-text('Envoyer la version fusionnée')").click();
  await waitFor(async () => (await idb(page2, "conflicts")).length === 0);
  const m3 = (await tasks()).find((t) => t.id === t3.id);
  check("M6 : champ en conflit — la valeur choisie est enregistrée, sur la version actuelle", m3.description === "Version d'Alice");
  check("M7 : plus rien en attente ni en conflit → « Synchronisé »", await waitFor(async () => (await state(page2)) === "synchronise"));

  // ------------------------------------------- décision 3 : 10 statuts conservés, regroupés en 6 colonnes dans le tableau
  await page2.goto(BASE + "#/taches?vue=toutes");
  await page2.locator("button[title='Tableau']").click();
  await page2.waitForSelector("[data-column]");
  const cols = await page2.locator("[data-column]").evaluateAll((els) => els.map((e) => e.getAttribute("aria-label")));
  check("Tableau : 6 colonnes de lecture", cols.length === 6, cols.join(" · "));
  await page2.dragAndDrop(`[data-column] .card:has-text('Plan de façade (Bruno)')`, "[data-column=attente]");
  await page2.waitForSelector("[role=dialog] >> text=Nouveau statut");
  const dl = page2.locator("[role=dialog]").last();
  check("Colonne à plusieurs statuts : le statut exact est demandé, avec son motif", await dl.locator("select option").count() === 2
    && await dl.locator("button:has-text('Enregistrer')").isDisabled());
  await dl.locator("select").selectOption("attente_tiers");
  await dl.locator("textarea").fill("Attente du BET façade");
  await dl.locator("button:has-text('Enregistrer')").click();
  check("Le statut métier exact est enregistré (« en attente d'un tiers »)", await waitFor(async () => (await tasks()).find((t) => t.id === t2.id).status === "attente_tiers"));

  check("Aucune erreur JavaScript", errors.length === 0, errors.slice(0, 3).join(" | "));
  await browser.close();
}

main().catch((e) => { console.error(e); results.push({ name: "exécution", ok: false, detail: String(e.message || e) }); })
  .finally(() => {
    if (server) server.kill();
    const ok = results.filter((r) => r.ok).length;
    fs.mkdirSync(path.join(ROOT, "tests/reports"), { recursive: true });
    fs.writeFileSync(path.join(ROOT, "tests/reports/horsligne_travail_e2e.json"), JSON.stringify({ date: new Date().toISOString(), total: results.length, ok, results }, null, 2));
    console.log(`\n${ok}/${results.length} vérifications réussies`);
    process.exit(ok === results.length && results.length > 0 ? 0 : 1);
  });
