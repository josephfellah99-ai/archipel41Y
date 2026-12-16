/**
 * 1.10, refonte étape 1 — sécurité des données locales du navigateur (base temporaire, comptes fictifs) :
 *  C1  cache rattaché à la personne : effacé à sa déconnexion et à la connexion d'une autre personne ; jamais relu par une autre ;
 *  C2  modification en attente rattachée à son auteur : elle ne part jamais sous le nom d'une autre personne ;
 *  M2  session expirée pendant l'envoi : la modification attend la reconnexion, elle n'est pas « refusée » ;
 *      serveur indisponible (503) : nouvel essai plus tard, rien n'est perdu ;
 *  M4  deux onglets : une seule requête par modification ;
 *      modification rejouée déjà appliquée (réponse perdue) : reconnue, pas de faux conflit ; vrai conflit : conservé ;
 *  mise à jour de la base locale v1 → v2 : ancien cache effacé, modifications en attente conservées (auteur inconnu,
 *      jamais envoyées sans décision explicite).
 *   node tests/e2e/horsligne.cjs
 * Résultats dans tests/reports/horsligne_e2e.json.
 */
const { autoConfirm } = require("./confirmer.cjs");
const { chromium } = require("playwright");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const os = require("os");
const crypto = require("crypto");

const ROOT = path.resolve(__dirname, "../..");
const PY = process.env.ARCHIPEL_PYTHON || path.join(ROOT, ".venv/bin/python");
const PORT = 29900 + Math.floor(Math.random() * 90);
const BASE = `http://127.0.0.1:${PORT}/`;
const PASSWORD = "Agence#2026secure";
const results = [];
let server;

function check(name, cond, detail = "") {
  results.push({ name, ok: !!cond, detail: String(detail || "") });
  console.log(`${cond ? "✔" : "✘"} ${name}${detail ? " — " + detail : ""}`);
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const sub = (token) => JSON.parse(Buffer.from(token.split(".")[1], "base64url").toString()).sub;

/** Lecture / écriture directe de la base locale du navigateur (IndexedDB « archipel41 »). */
async function idb(page, op, store, value) {
  return page.evaluate(async ([op, store, value]) => {
    const db = await new Promise((res, rej) => { const r = indexedDB.open("archipel41"); r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error); });
    try {
      const tx = db.transaction(store, op === "put" || op === "clear" ? "readwrite" : "readonly");
      const st = tx.objectStore(store);
      const req = op === "keys" ? st.getAllKeys() : op === "all" ? st.getAll() : op === "clear" ? st.clear() : st.put(value);
      return await new Promise((res, rej) => { req.onsuccess = () => res(req.result ?? null); req.onerror = () => rej(req.error); });
    } finally { db.close(); }
  }, [op, store, value]);
}
const item = (owner, method, url, body, label) => ({ id: crypto.randomUUID(), method, url, body, label, owner,
  createdAt: new Date().toISOString(), clientId: method === "POST" ? crypto.randomUUID() : undefined });
async function waitFor(fn, ms = 8000) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) { if (await fn()) return true; await sleep(250); }
  return false;
}
const online = (page) => page.evaluate(() => window.dispatchEvent(new Event("online")));

async function loginUI(page, email) {
  await page.goto(BASE + "#/");
  await page.waitForSelector("input[type=email]");
  await page.fill("input[type=email]", email);
  await page.fill("input[type=password]", PASSWORD);
  await page.click("button:has-text('Se connecter')");
  await page.waitForSelector("[aria-haspopup=menu]", { timeout: 15000 });
}
async function logoutUI(page, offline = false) {
  await page.locator("[aria-haspopup=menu]").first().click();
  await page.locator("[role=menuitem]:has-text('Se déconnecter')").click();
  if (offline) { await page.waitForSelector("[aria-haspopup=menu]", { state: "detached", timeout: 10000 }); return; } // l'écran de connexion attend le serveur
  await page.waitForSelector("input[type=email]", { timeout: 10000 });
}

async function main() {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "a41_hl_"));
  server = spawn(PY, ["-m", "app"], { cwd: path.join(ROOT, "web/backend"), env: { ...process.env, ARCHIPEL_MODE: "server", ARCHIPEL_DATA_DIR: tmp, ARCHIPEL_PORT: String(PORT), ARCHIPEL_DATABASE_URL: "" }, stdio: "ignore" });
  for (let i = 0; i < 150; i++) { try { if ((await fetch(BASE + "api/health")).ok) break; } catch { /* démarrage */ } await sleep(200); }
  const boot = await (await fetch(BASE + "api/setup", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ agency_name: "Atelier Hors ligne (test)", admin_email: "alice@atelier-test.fr", admin_name: "Alice Admin", admin_password: PASSWORD }) })).json();
  const call = async (token, m, u, b) => { const r = await fetch(BASE + u.replace(/^\//, ""), { method: m, headers: { "Content-Type": "application/json", Authorization: "Bearer " + token }, body: b ? JSON.stringify(b) : undefined }); return { status: r.status, data: await r.json().catch(() => null) }; };
  const A = boot.token, aSub = sub(A);
  const bUser = (await call(A, "POST", "/api/users", { email: "bruno@atelier-test.fr", full_name: "Bruno Collaborateur", role: "member", password: PASSWORD })).data;
  const clients = async () => (await call(A, "GET", "/api/clients")).data;
  const secret = (await call(A, "POST", "/api/clients", { name: "Client confidentiel d'Alice" })).data;

  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 860 }, locale: "fr-FR", timezoneId: "Europe/Paris" });
  // contre-épreuve : A41_SANS_VERROU=1 retire le verrou du navigateur (le test des deux onglets doit alors échouer)
  if (process.env.A41_SANS_VERROU) await ctx.addInitScript(() => Object.defineProperty(navigator, "locks", { value: undefined }));
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  let dialogText = "";
  page.on("dialog", (d) => { dialogText = d.message(); d.accept(); });
  await autoConfirm(page, (t) => { dialogText = t; }); // 1.12 : confirmation dans l'application

  // ---------------------------------------------------------------- mise à jour v1 → v2 (avant toute ouverture de l'application)
  await page.goto(BASE + "api/health");
  const legacy = item(undefined, "POST", "/api/clients", { name: "Client saisi avant la mise à jour" }, "Client ancien");
  delete legacy.owner;
  await page.evaluate(async (legacy) => {
    await new Promise((res, rej) => {
      const r = indexedDB.open("archipel41", 1);
      r.onupgradeneeded = () => { const d = r.result; d.createObjectStore("cache"); d.createObjectStore("outbox", { keyPath: "id" }); d.createObjectStore("conflicts", { keyPath: "id" }); };
      r.onsuccess = () => { const d = r.result; const tx = d.transaction(["cache", "outbox"], "readwrite");
        tx.objectStore("cache").put({ data: [{ name: "Ancien cache commun" }], at: "2026-01-01" }, "/api/clients");
        tx.objectStore("outbox").put(legacy); tx.oncomplete = () => { d.close(); res(); }; tx.onerror = () => rej(tx.error); };
      r.onerror = () => rej(r.error);
    });
  }, legacy);
  await loginUI(page, "alice@atelier-test.fr");
  await page.goto(BASE + "#/annuaire");
  await page.waitForSelector("text=Client confidentiel d'Alice");
  const keys0 = await idb(page, "keys", "cache");
  check("Mise à jour v2 : l'ancien cache commun est effacé", !keys0.includes("/api/clients"), keys0.slice(0, 3).join(", "));
  const out0 = await idb(page, "all", "outbox");
  check("Mise à jour v2 : la modification en attente est conservée", out0.some((o) => o.id === legacy.id));
  await online(page); await sleep(1500);
  check("Auteur inconnu : jamais envoyée automatiquement", !(await clients()).some((c) => c.name === "Client saisi avant la mise à jour")
    && (await idb(page, "all", "outbox")).some((o) => o.id === legacy.id));

  // ---------------------------------------------------------------- C1 : cache rattaché à la personne
  check("C1 : le cache d'Alice est rangé sous son identifiant", keys0.length > 0 && keys0.every((k) => String(k).startsWith(aSub + "|")), keys0.length + " entrées");
  // C2 (préparation) : Alice saisit un client hors connexion
  await ctx.setOffline(true);
  await page.evaluate(() => window.dispatchEvent(new Event("offline")));
  await page.click("button:has-text('Nouveau client')");
  await page.locator("[role=dialog] input").first().fill("Client d'Alice hors ligne");
  await page.locator("[role=dialog] button:has-text('Créer')").click();
  await page.waitForTimeout(1200);
  const q = (await idb(page, "all", "outbox")).filter((o) => o.label === "Client d'Alice hors ligne");
  check("C2 : la modification hors ligne porte son auteur", q.length === 1 && q[0].owner === aSub);
  // déconnexion (encore hors connexion) avec une modification en attente : avertissement, rien n'est effacé
  await logoutUI(page, true);
  await ctx.setOffline(false);
  check("Déconnexion : la personne est prévenue que des modifications restent sur l'appareil", /ne sont pas encore envoyées/.test(dialogText), dialogText.slice(0, 80));
  const keys1 = await idb(page, "keys", "cache");
  check("C1 : le cache d'Alice est effacé à sa déconnexion", !keys1.some((k) => String(k).startsWith(aSub + "|")), keys1.length + " entrée(s) restante(s)");
  check("Déconnexion : les modifications en attente sont conservées", (await idb(page, "all", "outbox")).some((o) => o.label === "Client d'Alice hors ligne"));

  // Bruno se connecte sur le même appareil
  await loginUI(page, "bruno@atelier-test.fr");
  await page.waitForTimeout(2000);
  check("C2 : la modification d'Alice ne part pas sous le nom de Bruno", !(await clients()).some((c) => c.name === "Client d'Alice hors ligne")
    && (await idb(page, "all", "outbox")).some((o) => o.label === "Client d'Alice hors ligne"));
  await page.goto(BASE + "#/parametres?onglet=sync");
  const othersTxt = await page.locator("[data-testid=outbox-others]").textContent({ timeout: 8000 }).catch(() => "");
  check("Bruno voit seulement qu'une modification d'un autre compte attend, pas son contenu", /1 modification\(s\) saisie\(s\) sur cet appareil par un autre compte/.test(othersTxt)
    && !(await page.content()).includes("Client d'Alice hors ligne"), othersTxt);
  // Bruno hors connexion : il ne lit pas le cache d'Alice
  await ctx.setOffline(true);
  await page.goto(BASE + "#/annuaire").catch(() => {});
  await page.evaluate(() => window.dispatchEvent(new Event("offline")));
  await page.waitForTimeout(1500);
  check("C1 : hors connexion, Bruno ne voit aucune donnée mise en cache par Alice", !(await page.content()).includes("Client confidentiel d'Alice"));
  await ctx.setOffline(false);
  await logoutUI(page);

  // Alice revient : sa modification part sous son nom
  await loginUI(page, "alice@atelier-test.fr");
  const sent = await waitFor(async () => (await clients()).some((c) => c.name === "Client d'Alice hors ligne"));
  const created = (await clients()).find((c) => c.name === "Client d'Alice hors ligne");
  check("C2 : à la reconnexion d'Alice, sa modification part sous son nom", sent && created && created.updated_by === aSub, created && created.updated_by);

  // ---------------------------------------------------------------- M2 : session expirée pendant l'envoi
  const token0 = await page.evaluate(() => localStorage.getItem("a41.token"));
  const m2 = item(aSub, "POST", "/api/clients", { name: "Client session expirée" }, "Client session expirée");
  await idb(page, "put", "outbox", m2);
  await call(token0, "POST", "/api/auth/logout");        // la session est révoquée côté serveur (expiration)
  await online(page);
  await page.waitForSelector("input[type=email]", { timeout: 10000 });
  const keep = (await idb(page, "all", "outbox")).find((o) => o.id === m2.id);
  const conf2 = await idb(page, "all", "conflicts");
  check("M2 : session expirée → la modification reste en attente (pas « refusée »)", keep && /Session expirée/.test(keep.lastError || "") && !conf2.some((c) => c.id === m2.id), keep && keep.lastError);
  await loginUI(page, "alice@atelier-test.fr");
  await waitFor(async () => (await clients()).some((c) => c.name === "Client session expirée"));
  check("M2 : après reconnexion, envoyée une seule fois", (await clients()).filter((c) => c.name === "Client session expirée").length === 1);

  // ---------------------------------------------------------------- serveur indisponible (503)
  const m5 = item(aSub, "POST", "/api/clients", { name: "Client serveur indisponible" }, "Client 503");
  await idb(page, "put", "outbox", m5);
  await page.route("**/api/clients", (r) => r.request().method() === "POST" ? r.fulfill({ status: 503, contentType: "application/json", body: '{"detail":"Service indisponible"}' }) : r.continue());
  await online(page); await sleep(1500);
  const k5 = (await idb(page, "all", "outbox")).find((o) => o.id === m5.id);
  check("Serveur indisponible : la modification reste en attente avec la cause", k5 && k5.attempts >= 1 && !(await idb(page, "all", "conflicts")).some((c) => c.id === m5.id), k5 && k5.lastError);
  await page.unroute("**/api/clients");
  await online(page);
  await waitFor(async () => (await clients()).some((c) => c.name === "Client serveur indisponible"));
  check("Serveur rétabli : envoyée", (await clients()).filter((c) => c.name === "Client serveur indisponible").length === 1);

  // ---------------------------------------------------------------- réponse perdue / vrai conflit
  const token = await page.evaluate(() => localStorage.getItem("a41.token"));
  const target = (await call(token, "GET", `/api/clients/${secret.id}`)).data;
  await call(token, "PUT", `/api/clients/${secret.id}`, { name: "Client confidentiel d'Alice", notes: "Valeur finale", version: target.version }); // 1re tentative aboutie
  const lost = item(aSub, "PUT", `/api/clients/${secret.id}`, { notes: "Valeur finale", version: target.version }, "Rejeu après réponse perdue");
  const real = item(aSub, "PUT", `/api/clients/${secret.id}`, { notes: "Autre valeur", version: target.version }, "Vrai conflit");
  real.createdAt = new Date(Date.now() + 1000).toISOString();
  await idb(page, "put", "outbox", lost); await idb(page, "put", "outbox", real);
  await online(page); await sleep(2000);
  const conf = await idb(page, "all", "conflicts");
  check("Réponse perdue : la modification déjà appliquée est reconnue, pas de faux conflit", !conf.some((c) => c.id === lost.id) && !(await idb(page, "all", "outbox")).some((o) => o.id === lost.id));
  check("Vrai conflit : conservé pour décision, rien n'est écrasé", conf.some((c) => c.id === real.id && c.status === 409)
    && (await call(token, "GET", `/api/clients/${secret.id}`)).data.notes === "Valeur finale");

  // ---------------------------------------------------------------- M4 : deux onglets
  const page2 = await ctx.newPage();
  page2.on("pageerror", (e) => errors.push(e.message));
  await page2.goto(BASE + "#/annuaire"); await page2.waitForSelector("[aria-haspopup=menu]");
  const cur = (await call(token, "GET", `/api/clients/${secret.id}`)).data;
  const many = [1, 2, 3].map((i) => item(aSub, "POST", "/api/clients", { name: `Client deux onglets ${i}` }, `Deux onglets ${i}`));
  const put = item(aSub, "PUT", `/api/clients/${secret.id}`, { notes: "Modifiée depuis deux onglets", version: cur.version }, "PUT deux onglets");
  put.createdAt = new Date(Date.now() + 5000).toISOString();
  const reqs = [];
  for (const pg of [page, page2]) pg.on("request", (r) => { if (["POST", "PUT"].includes(r.method()) && /\/api\/clients/.test(r.url())) reqs.push(r.method() + " " + r.url()); });
  for (const it of [...many, put]) await idb(page, "put", "outbox", it);
  await Promise.all([online(page), online(page2)]);
  await waitFor(async () => !(await idb(page, "all", "outbox")).filter((o) => o.owner === aSub).length, 10000);
  await sleep(1000);
  const names = (await clients()).map((c) => c.name);
  check("Deux onglets : chaque modification envoyée une seule fois (une requête chacune)", reqs.length === 4 && [1, 2, 3].every((i) => names.filter((n) => n === `Client deux onglets ${i}`).length === 1), reqs.length + " requêtes");
  check("Deux onglets : aucun faux conflit", !(await idb(page, "all", "conflicts")).some((c) => c.id === put.id)
    && (await call(token, "GET", `/api/clients/${secret.id}`)).data.notes === "Modifiée depuis deux onglets");

  // ---------------------------------------------------------------- auteur inconnu : envoi sur décision explicite
  await page.goto(BASE + "#/parametres?onglet=sync");
  await page.waitForSelector("[data-testid=outbox-unknown]");
  await page.locator("[data-testid=outbox-unknown] button:has-text(\"C'est moi\")").click();
  await page.locator("button:has-text('Envoyer')").first().click();
  await waitFor(async () => (await clients()).some((c) => c.name === "Client saisi avant la mise à jour"));
  check("Auteur inconnu : envoyée seulement après « C'est moi », sous le nom de la personne", (await clients()).find((c) => c.name === "Client saisi avant la mise à jour")?.updated_by === aSub);
  check("Aucune erreur JavaScript", !errors.length, errors.slice(0, 2).join(" | "));
  await browser.close();
  const dir = path.join(ROOT, "tests/reports");
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, "horsligne_e2e.json"), JSON.stringify({ date: new Date().toISOString().slice(0, 16), verifications: results }, null, 1));
}

main().catch((e) => { console.error(e); check("Exécution sans exception", false, String(e).slice(0, 300)); })
  .finally(() => {
    if (server) server.kill();
    const ok = results.filter((r) => r.ok).length;
    console.log(`\n${ok}/${results.length} vérifications réussies`);
    process.exit(ok === results.length ? 0 : 1);
  });
