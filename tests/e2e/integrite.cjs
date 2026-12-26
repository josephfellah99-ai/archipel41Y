/**
 * Intégrité des saisies entre projets, dans le navigateur (audit frontend F01 à F05, données fictives) :
 *  - F01 : une saisie faite sur la fiche du projet A n'est ni affichée ni enregistrée sur B quand l'adresse passe de
 *    /projets/A à /projets/B (même route) ; idem pour une fiche client de l'annuaire ;
 *  - F02 : une réponse lente de A, arrivée après celle de B, n'écrase pas l'écran de B (fiche projet, liste des devis) ;
 *  - F03 : l'enregistrement de la fiche n'efface ni l'équipe ni une phase désactivée, sans faux conflit ;
 *  - F04 : la sélection de devis ne survit pas au changement de projet ; un double clic ne crée qu'un comparatif ;
 *  - F05 : une notification ouvre son écran sur SON projet ; « ?project= » et « ?doc= » d'un autre projet sont suivis ;
 *  - F06 à F13 : erreurs signalées (planning), pas de faux conflit (agenda, devis en deux requêtes), onglet lu dans
 *    l'adresse, saisies budgétaires conservées, écran Finances remis à neuf au changement de projet, démarrage sans
 *    serveur ≠ écran de connexion ;
 *  - aperçu d'un document Word contenant du HTML : affiché comme texte, aucun script exécuté ;
 *  - son propre mot de passe : changé par « change-password » avec le mot de passe actuel (jamais par PUT /api/users) ;
 *  - V (cycle 2) : verrous optimistes — transition de tâche, de réserve et compte d'un collaborateur envoient la version
 *    lue ; un changement fait entre-temps ailleurs est refusé (409), signalé, et la saisie est conservée ;
 *  - aucune erreur JavaScript.
 *   node tests/e2e/integrite.cjs [--shots dossier]
 */
const { chromium } = require("playwright");
const { spawn, execFileSync } = require("child_process");
const path = require("path");
const fs = require("fs");
const os = require("os");

const ROOT = path.resolve(__dirname, "../..");
const PY = process.env.ARCHIPEL_PYTHON || path.join(ROOT, ".venv/bin/python");
const PORT = 30300 + Math.floor(Math.random() * 300);
const BASE = `http://127.0.0.1:${PORT}/`;
const SHOTS = process.argv.includes("--shots") ? path.resolve(process.argv[process.argv.indexOf("--shots") + 1]) : null;
const EMAIL = "recette@atelier-integrite.fr";
const PASSWORD = "Agence#2026secure";
const EMAIL2 = "paul.fictif@atelier-integrite.fr";
const PASSWORD2 = "Agence#2026secure-b";
const results = [];
let server;

function check(name, cond, detail = "") {
  results.push({ name, ok: !!cond });
  console.log(`${cond ? "✔" : "✘"} ${name}${detail ? " — " + detail : ""}`);
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function shot(page, name) {
  if (!SHOTS) return;
  await page.waitForTimeout(400);
  await page.screenshot({ path: path.join(SHOTS, name + ".png"), fullPage: true });
}
async function healthy() {
  try { return (await fetch(BASE + "api/health")).ok; } catch { return false; }
}
async function call(token, method, p, body, form) {
  const r = await fetch(BASE + p.replace(/^\//, ""), {
    method, headers: { ...(form ? {} : { "Content-Type": "application/json" }), ...(token ? { Authorization: "Bearer " + token } : {}) },
    body: form || (body ? JSON.stringify(body) : undefined),
  });
  const t = await r.text(); let j; try { j = JSON.parse(t); } catch { j = t; }
  if (!r.ok) throw new Error(`${method} ${p} -> ${r.status} ${t.slice(0, 300)}`);
  return j;
}
// champ par son libellé (le libellé d'un champ obligatoire est suivi d'un astérisque, hors du texte comparé)
// (le filtre « has » se lit depuis le libellé : il est construit à partir de la page, jamais d'une fenêtre)
const field = (scope, label) => scope.locator("label").filter({ has: (typeof scope.page === "function" ? scope.page() : scope).locator("span.label", { hasText: new RegExp(`^${label.replace(/[.*+?^${}()|[\]\\/]/g, "\\$&")}\\*?$`) }) }).locator("input, select, textarea").first();
// Deux sélecteurs existent (en-tête dès sm, rangée dédiée sur smartphone, U04) ; un seul est affiché à une largeur donnée.
const projetActif = (page) => page.locator('select[aria-label="Projet actif"]:visible');
const ouvrirFiche = async (page) => {
  await page.getByRole("tab", { name: "Synthèse" }).click();
  await page.getByRole("tab", { name: "Fiche" }).click();
  await page.waitForSelector("text=Fiche projet");
};

async function main() {
  if (SHOTS) fs.mkdirSync(SHOTS, { recursive: true });
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "a41int_"));
  server = spawn(PY, ["-m", "app"], { cwd: path.join(ROOT, "web/backend"), env: { ...process.env, ARCHIPEL_MODE: "server", ARCHIPEL_DATA_DIR: tmp, ARCHIPEL_PORT: String(PORT), ARCHIPEL_DATABASE_URL: "" }, stdio: "ignore" });
  for (let i = 0; i < 150 && !(await healthy()); i++) await sleep(200);
  await call(null, "POST", "/api/setup", { agency_name: "Atelier Intégrité", admin_email: EMAIL, admin_name: "Claire Recette", admin_password: PASSWORD });
  const T = (await call(null, "POST", "/api/auth/login", { email: EMAIL, password: PASSWORD })).token;
  const api = (m, p, b, f) => call(T, m, p, b, f);
  const me = await api("GET", "/api/auth/me");
  const claireId = me.user.id;
  const paul = await api("POST", "/api/users", { email: EMAIL2, full_name: "Paul Fictif", role: "member", password: PASSWORD2 });
  // un couple de projets (A, B) par scénario : l'échec d'un scénario ne fausse pas les suivants
  const pair = async (n) => {
    const A = await api("POST", "/api/projects", { code: `AAA-0${n}`, name: "Projet Alpha (fictif)", description: "desc A" });
    const B = await api("POST", "/api/projects", { code: `BBB-0${n}`, name: "Projet Bravo (fictif)", description: "desc B", city: "Villebravo" });
    const qa = [];
    for (const [pid, pre] of [[A.id, "A"], [B.id, "B"]]) for (const k of [1, 2]) {
      const q = await api("POST", "/api/quotes", { project_id: pid, company_name_raw: `Entreprise ${pre}${k} (fictive)`, reference: `${pre}-${k}` });
      if (pre === "A") qa.push(q.id);
    }
    return { A, B, qa };
  };
  const c1 = await api("POST", "/api/clients", { name: "Client Un (fictif)", kind: "particulier" });
  const c2 = await api("POST", "/api/clients", { name: "Client Deux (fictif)", kind: "particulier" });

  const browser = await chromium.launch({ env: { ...process.env, LANG: "C.UTF-8", LC_ALL: "C.UTF-8" } });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: SHOTS ? 2 : 1, locale: "fr-FR", timezoneId: "Europe/Paris" });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) errors.push(m.text()); });
  const puts = [];
  page.on("request", (r) => { if (r.method() === "PUT" && /\/api\/projects\//.test(r.url())) puts.push({ url: r.url(), body: r.postData() || "" }); });
  await page.goto(BASE);
  await page.getByLabel("Adresse e-mail").fill(EMAIL);
  await page.locator("input[type=password]").fill(PASSWORD);
  await page.getByRole("button", { name: "Se connecter" }).click();
  await page.waitForSelector("text=/Bon(jour|soir) Claire/");
  // projets créés par l'API après la connexion : la page est rechargée pour que le sélecteur de projet les propose
  const rafraichir = async () => { await page.goto(BASE + "#/"); await page.reload(); await page.waitForSelector("text=/Bon(jour|soir) Claire/"); };
  // ONLY="F03 (annuaire),F04" : ne joue que ces scénarios (mise au point)
  const seuls = process.env.ONLY ? process.env.ONLY.split(",").map((x) => x.trim()) : null;
  const etape = async (nom, fn) => {
    if (seuls && !seuls.includes(nom)) return;
    try { await fn(); } catch (e) { check(`${nom} : scénario interrompu`, false, String(e.message || e).split("\n")[0]); }
  };

  // ---------------------------------------------------------- F03 : fiche + équipe (T1), changement de phase (T6)
  await etape("F03", async () => {
  const { A } = await pair(1);
  await rafraichir();
  await page.goto(BASE + `#/projets/${A.id}`);
  await page.waitForSelector("h1:has-text('Projet Alpha (fictif)')");
  await ouvrirFiche(page);
  await field(page, "Description").fill("desc A modifiée dans la fiche");
  await page.getByRole("tab", { name: "Mission" }).click();
  await page.getByRole("tab", { name: /Équipe/ }).click();
  await page.locator("main select").filter({ hasText: "Ajouter un collaborateur" }).selectOption({ label: "Paul Fictif" });
  await page.locator("main").getByRole("button", { name: "Enregistrer" }).click();
  await page.waitForSelector("text=Projet enregistré.");
  await page.waitForTimeout(600);
  await ouvrirFiche(page);
  check("F03 : la fiche reste sur la saisie en cours après l'enregistrement de l'équipe", (await field(page, "Description").inputValue()) === "desc A modifiée dans la fiche");
  puts.length = 0;
  await page.locator("main").getByRole("button", { name: "Enregistrer" }).click();
  await page.waitForTimeout(1200);
  let a = await api("GET", `/api/projects/${A.id}`);
  check("F03 : enregistrer la fiche ne retire pas le membre ajouté dans l'Équipe", a.team.some((m) => m.user_id === paul.id), JSON.stringify(a.team.map((m) => m.user_id)));
  check("F03 : la description saisie est enregistrée", a.description === "desc A modifiée dans la fiche", a.description);
  const ficheBody = JSON.parse(puts[0]?.body || "{}");
  check("F03 : la fiche n'envoie que les champs modifiés (ni équipe, ni phases, ni terrain)", puts.length === 1 && !("team" in ficheBody) && !("phases" in ficheBody) && !("terrain" in ficheBody) && "description" in ficheBody, puts[0]?.body?.slice(0, 160));

  const ph = await api("GET", `/api/projects/${A.id}/phases`);
  const first = ph.phases[0];
  await page.getByRole("tab", { name: "Mission" }).click();
  await page.getByRole("tab", { name: "Phases" }).click();
  await page.getByLabel(`Activer ${first.code}`).click();
  await page.waitForTimeout(1200);
  await ouvrirFiche(page);
  await field(page, "Description").fill("desc après changement de phase");
  await page.locator("main").getByRole("button", { name: "Enregistrer" }).click();
  await page.waitForTimeout(1500);
  check("F03 : pas de faux conflit après un changement de phase", (await page.locator("text=/Conflit/").count()) === 0);
  a = await api("GET", `/api/projects/${A.id}`);
  const ph2 = await api("GET", `/api/projects/${A.id}/phases`);
  check("F03 : la phase désactivée le reste après l'enregistrement de la fiche", ph2.phases.find((x) => x.id === first.id).enabled === false
    && (a.phases || []).find((x) => x.code === first.code)?.enabled === false && a.description === "desc après changement de phase");

  });

  // ---------------------------------------------------------- F01 : /projets/A → /projets/B (T2)
  await etape("F01", async () => {
  const { A, B } = await pair(2);
  await rafraichir();
  await page.goto(BASE + `#/projets/${A.id}`);
  await page.reload();
  await page.waitForSelector("h1:has-text('Projet Alpha (fictif)')");
  await ouvrirFiche(page);
  await field(page, "Description").fill("saisie faite sur le projet A");
  await page.evaluate((id) => { location.hash = `#/projets/${id}`; }, B.id);
  await page.waitForSelector("h1:has-text('Projet Bravo (fictif)')");
  await page.waitForTimeout(400);
  if (!(await page.locator("text=Fiche projet").count())) await ouvrirFiche(page);
  check("F01 : la fiche de B montre les valeurs de B, pas la saisie de A", (await field(page, "Nom du projet").inputValue()) === "Projet Bravo (fictif)"
    && (await field(page, "Description").inputValue()) === "desc B", `${await field(page, "Nom du projet").inputValue()} / ${await field(page, "Description").inputValue()}`);
  await page.locator("main").getByRole("button", { name: "Enregistrer" }).click();
  await page.waitForTimeout(1200);
  let b = await api("GET", `/api/projects/${B.id}`);
  check("F01 : enregistrer sur B ne recopie rien de A", b.code === B.code && b.name === "Projet Bravo (fictif)" && b.city === "Villebravo" && b.description === "desc B",
    JSON.stringify({ code: b.code, name: b.name, city: b.city, description: b.description }));
  const a = await api("GET", `/api/projects/${A.id}`);
  check("F01 : la saisie non enregistrée de A n'a été envoyée nulle part", a.description === "desc A", a.description);
  });

  // F01 : fiche client de l'annuaire
  await etape("F01 (annuaire)", async () => {
  await page.goto(BASE + `#/annuaire/clients/${c1.id}`);
  await page.waitForSelector("h1:has-text('Client Un (fictif)')");
  await field(page, "Nom / raison sociale").fill("Client Un renommé (fictif)");
  await page.evaluate((id) => { location.hash = `#/annuaire/clients/${id}`; }, c2.id);
  await page.waitForSelector("h1:has-text('Client Deux (fictif)')");
  check("F01 : la fiche client suivante montre son propre nom", (await field(page, "Nom / raison sociale").inputValue()) === "Client Deux (fictif)");
  await page.locator("main").getByRole("button", { name: "Enregistrer" }).click();
  await page.waitForTimeout(1000);
  const cc1 = await api("GET", `/api/clients/${c1.id}`), cc2 = await api("GET", `/api/clients/${c2.id}`);
  check("F01 : aucune fiche client écrasée par l'autre", cc1.name === "Client Un (fictif)" && cc2.name === "Client Deux (fictif)", `${cc1.name} / ${cc2.name}`);

  });

  // ---------------------------------------------------------- F03 (annuaire) : la fiche client n'envoie que ses champs modifiés
  await etape("F03 (annuaire)", async () => {
    const T2 = (await call(null, "POST", "/api/auth/login", { email: EMAIL2, password: PASSWORD2 })).token;
    const c3 = await api("POST", "/api/clients", { name: "Client Trois (fictif)", kind: "particulier", city: "Villetrois" });
    const cput = [];
    const onReq = (r) => { if (r.method() === "PUT" && r.url().includes(`/api/clients/${c3.id}`)) cput.push(r.postData() || ""); };
    page.on("request", onReq);
    try {
      // 1. un collègue change le téléphone pendant que Claire saisit l'e-mail
      await page.goto(BASE + `#/annuaire/clients/${c3.id}`);
      await page.waitForSelector("h1:has-text('Client Trois (fictif)')");
      await field(page, "E-mail").fill("trois@client-fictif.fr");
      await call(T2, "PUT", `/api/clients/${c3.id}`, { phone: "02 00 00 00 03", version: c3.version });
      const enregistrer = page.locator("main").getByRole("button", { name: "Enregistrer" });
      await enregistrer.click();
      await page.waitForTimeout(1500);
      let now = await api("GET", `/api/clients/${c3.id}`);
      // conflit signalé (attendu : la fiche a changé) → nouvel essai, comme le ferait la personne
      if (now.email !== "trois@client-fictif.fr") { await enregistrer.click(); await page.waitForTimeout(1500); now = await api("GET", `/api/clients/${c3.id}`); }
      check("F03 (annuaire) : après un conflit signalé, le nouvel essai enregistre la saisie (pas de conflit en boucle)", now.email === "trois@client-fictif.fr", `${cput.length} PUT, e-mail ${now.email}`);
      check("F03 (annuaire) : le téléphone modifié par le collègue n'est pas écrasé", now.phone === "02 00 00 00 03", String(now.phone));
      check("F03 (annuaire) : la fiche n'envoie que les champs modifiés", cput.length > 0 && cput.every((b) => !/"phone"|"city"|"name"/.test(b)), cput.join(" | ").slice(0, 300));
      // 2. une note ajoutée à l'historique n'enregistre pas en passant la saisie de la fiche
      cput.length = 0;
      await page.goto(BASE + "#/");
      await page.goto(BASE + `#/annuaire/clients/${c3.id}`);
      await page.waitForSelector("h1:has-text('Client Trois (fictif)')");
      await field(page, "Ville").fill("Ville non enregistrée");
      await page.getByRole("tab", { name: "Historique" }).click();
      await page.getByPlaceholder("Ajouter une note (appel, courrier, réunion…)").fill("Appel du client (fictif)");
      await page.getByRole("button", { name: "Ajouter", exact: true }).click();
      await page.waitForTimeout(1500);
      now = await api("GET", `/api/clients/${c3.id}`);
      check("F03 (annuaire) : la note est enregistrée", (now.history || []).some((h) => h.text === "Appel du client (fictif)"), JSON.stringify(now.history || []).slice(0, 200));
      check("F03 (annuaire) : ajouter une note n'enregistre pas la saisie en cours de la fiche", now.city === "Villetrois", `ville ${now.city} — ${cput.join(" | ").slice(0, 200)}`);
      await page.getByRole("tab", { name: "Fiche" }).click();
      const ville = await field(page, "Ville").inputValue();
      const perimee = await page.locator("text=Une version plus récente a été enregistrée entre-temps").count();
      check("F03 (annuaire) : la saisie de la fiche est conservée, sans fausse alerte « version plus récente »", ville === "Ville non enregistrée" && perimee === 0, `ville « ${ville} », alerte ${perimee}`);
    } finally { page.off("request", onReq); }
  });

  // ---------------------------------------------------------- F02 : réponse lente de A après celle de B (T4)
  await etape("F02", async () => {
  const { A, B } = await pair(3);
  await rafraichir();
  await page.goto(BASE + `#/projets/${B.id}`);
  await page.waitForSelector("h1:has-text('Projet Bravo (fictif)')");
  await page.route(`**/api/projects/${A.id}/overview`, async (route) => { await sleep(2000); await route.continue().catch(() => {}); });
  await page.evaluate((id) => { location.hash = `#/projets/${id}`; }, A.id);
  await sleep(150);
  await page.evaluate((id) => { location.hash = `#/projets/${id}`; }, B.id);
  await sleep(3000);
  check("F02 : après la réponse lente de A, l'écran de B reste sur B", (await page.locator("h1").first().innerText()) === "Projet Bravo (fictif)" && (await projetActif(page).inputValue()) === B.id,
    await page.locator("h1").first().innerText());
  await page.unroute(`**/api/projects/${A.id}/overview`);
  await ouvrirFiche(page);
  await page.locator("main").getByRole("button", { name: "Enregistrer" }).click();
  await page.waitForTimeout(1200);
  const b = await api("GET", `/api/projects/${B.id}`);
  check("F02 : « Enregistrer » sans saisie ne recopie pas A sur B", b.code === B.code && b.name === "Projet Bravo (fictif)" && b.city === "Villebravo", JSON.stringify({ code: b.code, name: b.name }));

  await page.goto(BASE + "#/devis");
  await projetActif(page).selectOption(B.id);
  await page.waitForSelector("td:has-text('Entreprise B1 (fictive)')");
  await page.route(`**/api/quotes?project_id=${A.id}*`, async (route) => { await sleep(2000); await route.continue().catch(() => {}); });
  await projetActif(page).selectOption(A.id);
  await sleep(150);
  await projetActif(page).selectOption(B.id);
  await sleep(3000);
  check("F02 : liste des devis — le projet B affiche ses devis, pas ceux de A arrivés en retard",
    (await page.getByText("Entreprise B1 (fictive)").isVisible()) && !(await page.getByText("Entreprise A1 (fictive)").isVisible()));
  await page.unroute(`**/api/quotes?project_id=${A.id}*`);

  await page.unroute(`**/api/projects/${A.id}/overview`).catch(() => {});
  });

  // ---------------------------------------------------------- F04 : sélection et changement de projet (T3), double clic (T5)
  await etape("F04", async () => {
  const { A, B, qa } = await pair(4);
  await rafraichir();
  await page.goto(BASE + "#/devis");
  await projetActif(page).selectOption(A.id);
  await page.waitForSelector("td:has-text('Entreprise A1 (fictive)')");
  let boxes = page.getByLabel("Sélectionner pour comparaison");
  await boxes.nth(0).check(); await boxes.nth(1).check();
  check("F04 : 2 devis cochés sur A → « Comparer 2 offres »", await page.getByRole("button", { name: "Comparer 2 offres" }).isVisible());
  await projetActif(page).selectOption(B.id);
  await page.waitForSelector("td:has-text('Entreprise B1 (fictive)')");
  check("F04 : sur B, aucune case cochée et pas de bouton « Comparer »", !(await page.getByRole("button", { name: /Comparer \d offres/ }).count())
    && (await page.getByLabel("Sélectionner pour comparaison").evaluateAll((els) => els.filter((e) => e.checked).length)) === 0);
  await projetActif(page).selectOption(A.id);
  await page.waitForSelector("td:has-text('Entreprise A1 (fictive)')");
  check("F04 : de retour sur A, la sélection a été vidée", (await page.getByLabel("Sélectionner pour comparaison").evaluateAll((els) => els.filter((e) => e.checked).length)) === 0);
  const before = (await api("GET", `/api/comparisons?project_id=${A.id}`)).length;
  boxes = page.getByLabel("Sélectionner pour comparaison");
  await boxes.nth(0).check(); await boxes.nth(1).check();
  await page.getByRole("button", { name: "Comparer 2 offres" }).dblclick();
  await page.waitForURL(/#\/comparatifs\//, { timeout: 30000 });
  await page.waitForTimeout(1500);
  const cmpsA = await api("GET", `/api/comparisons?project_id=${A.id}`);
  check("F04 : un double clic sur « Comparer » ne crée qu'un comparatif", cmpsA.length - before === 1, `${cmpsA.length - before}`);
  const cmp = await api("GET", `/api/comparisons/${page.url().split("/comparatifs/")[1]}`);
  check("F04 : le comparatif ne porte que sur les devis du projet A", cmp.project_id === A.id && (cmp.quote_ids || []).every((x) => qa.includes(x)), JSON.stringify(cmp.quote_ids));
  await shot(page, "integrite_comparatif");

  });

  // ---------------------------------------------------------- F05 : notification, ?project=, ?doc=
  await etape("F05", async () => {
  const { A, B } = await pair(5);
  await rafraichir();
  await api("PUT", `/api/projects/${B.id}`, { team: [{ user_id: paul.id, role: "" }, { user_id: claireId, role: "" }], version: (await api("GET", `/api/projects/${B.id}`)).version });
  const TP = (await call(null, "POST", "/api/auth/login", { email: EMAIL2, password: PASSWORD2 })).token;
  await call(TP, "POST", "/api/tasks", { project_id: B.id, name: "Tâche Bravo (fictive)", start_date: "2027-01-11", duration_days: 2, responsible_id: claireId });
  const fd = new FormData();
  fd.append("files", new Blob(["Note de chantier fictive du projet Bravo."], { type: "text/plain" }), "note-bravo-fictive.txt");
  fd.append("project_id", B.id);
  const up = await call(T, "POST", "/api/documents/upload", null, fd);
  const docB = up.documents[0];

  await page.goto(BASE + "#/");
  await projetActif(page).selectOption(A.id);
  await page.waitForTimeout(300);
  await page.reload();
  await page.waitForSelector("text=/Bon(jour|soir) Claire/");
  await page.locator('button[aria-label^="Notifications"]').click();
  await page.getByRole("button", { name: /Tâche attribuée : Tâche Bravo \(fictive\)/ }).click();
  await page.waitForURL(/#\/planning/);
  await page.waitForTimeout(1200);
  check("F05 : la notification d'une tâche de B rend B actif", (await projetActif(page).inputValue()) === B.id);
  check("F05 : … et le planning ouvert est celui de B (la tâche y figure)", (await page.getByText("Tâche Bravo (fictive)").count()) > 0);

  await projetActif(page).selectOption(A.id);
  await page.waitForTimeout(500);
  await page.goto(BASE + `#/planning?project=${B.id}`);
  await page.waitForTimeout(1200);
  check("F05 : « /planning?project=B » (résultat de recherche) ouvre le planning de B", (await projetActif(page).inputValue()) === B.id && (await page.getByText("Tâche Bravo (fictive)").count()) > 0);
  await projetActif(page).selectOption(A.id);
  await page.waitForTimeout(800);
  check("F05 : changer ensuite de projet au sélecteur n'est pas annulé par le lien", (await projetActif(page).inputValue()) === A.id);

  await page.goto(BASE + `#/documents?doc=${docB.id}`);
  await page.waitForTimeout(1500);
  check("F05 : « /documents?doc=… » d'un autre projet ouvre bien le document", (await page.locator("[role=dialog]").filter({ hasText: "note-bravo-fictive" }).count()) > 0);
  await shot(page, "integrite_document");
  });

  // ---------------------------------------------------------- F06 : planning, erreurs des actions « Figer » / « Recalage »
  await etape("F06", async () => {
  const { A, B } = await pair(6);
  await api("POST", "/api/tasks", { project_id: B.id, name: "Tâche à figer (fictive)", start_date: "2027-02-01", duration_days: 3 });
  await rafraichir();
  await projetActif(page).selectOption(A.id);
  await page.goto(BASE + "#/planning");
  await page.waitForSelector("h1:has-text('Planning')");
  check("F06 : « Figer la référence » est indisponible sans tâche", await page.getByRole("button", { name: "Figer la référence" }).isDisabled());
  await projetActif(page).selectOption(B.id);
  await page.waitForSelector("text=Tâche à figer (fictive)");
  await page.route(`**/api/projects/${B.id}/baseline`, (route) => route.fulfill({ status: 403, contentType: "application/json", body: JSON.stringify({ detail: "Action refusée (scénario fictif)." }) }));
  await page.getByRole("button", { name: "Figer la référence" }).click();
  await page.waitForTimeout(800);
  check("F06 : un refus du serveur est signalé (et non une promesse rejetée muette)", (await page.locator("[role=status]").innerText()).includes("Action refusée (scénario fictif)."));
  await page.unroute(`**/api/projects/${B.id}/baseline`);
  await page.getByRole("button", { name: "Figer la référence" }).click();
  await page.waitForSelector("text=/Planning de référence enregistré \\(1 tâche/");
  check("F06 : sinon le succès est confirmé avec le nombre de tâches figées", true);
  });

  // ---------------------------------------------------------- F07 : agenda, « Résumer » puis « Enregistrer »
  await etape("F07", async () => {
  const start = new Date(Date.now() + 86400000); start.setHours(10, 0, 0, 0);
  const ev = await api("POST", "/api/events", { title: "Réunion fictive F07", kind: "interne", start: start.toISOString(), end: new Date(start.getTime() + 3600000).toISOString() });
  const evId = ev.event?.id || ev.id;
  await page.goto(BASE + `#/agenda?event=${evId}`);
  const dlg = page.getByRole("dialog");
  await dlg.waitFor();
  await field(dlg, "Compte rendu").fill("Décision : le plan est validé.\nAction : fournir le devis avant le 15.");
  await dlg.getByRole("button", { name: /Résumer le compte rendu/ }).click();
  await page.waitForSelector("text=Synthèse automatique");
  await dlg.getByRole("button", { name: "Enregistrer" }).click();
  await page.waitForTimeout(1200);
  const toasts = await page.locator("[role=status]").innerText();
  check("F07 : « Enregistrer » après « Résumer » réussit sans faux conflit", toasts.includes("Rendez-vous enregistré.") && !/conflit|modifié/i.test(toasts), toasts.replace(/\n/g, " | "));
  });

  // ---------------------------------------------------------- F08 : devis, échec de la seconde requête puis nouvel essai
  await etape("F08", async () => {
  const { qa } = await pair(8);
  await page.goto(BASE + `#/devis/${qa[0]}`);
  await page.waitForSelector("text=Enregistrer les corrections");
  await field(page, "Référence").fill("A-1 corrigée (fictive)");
  let n = 0;
  await page.route(`**/api/quotes/${qa[0]}/lines`, (route) => (n++ === 0 ? route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ detail: "Service indisponible (scénario fictif)." }) }) : route.continue()));
  await page.getByRole("button", { name: /Enregistrer les corrections/ }).click();
  await page.waitForTimeout(1000);
  check("F08 : l'échec de l'enregistrement des lignes est signalé, la saisie est conservée", (await field(page, "Référence").inputValue()) === "A-1 corrigée (fictive)");
  await page.getByRole("button", { name: /Enregistrer les corrections/ }).click();
  await page.waitForTimeout(1500);
  const toasts = await page.locator("[role=status]").innerText();
  const q = await api("GET", `/api/quotes/${qa[0]}`);
  check("F08 : le nouvel essai réussit, sans « Conflit » ni rechargement", toasts.includes("Corrections enregistrées") && !toasts.includes("Conflit") && q.reference === "A-1 corrigée (fictive)", toasts.replace(/\n/g, " | "));
  await page.unroute(`**/api/quotes/${qa[0]}/lines`);
  });

  // ---------------------------------------------------------- B07 : échanges d'une fiche projet et invité du portail
  // Le serveur ne montre plus à l'invité que ses messages et les réponses rendues visibles de l'extérieur : l'équipe
  // doit donc pouvoir choisir, sur la fiche projet, ce qui part vers le portail (sinon l'invité ne reçoit plus rien).
  await etape("B07", async () => {
  const { A } = await pair(7);
  await rafraichir();
  await page.goto(BASE + `#/projets/${A.id}?onglet=echanges`);
  await page.waitForSelector("h1:has-text('Projet Alpha (fictif)')");
  const zone = page.getByLabel("Nouveau commentaire");
  const caseExt = page.getByLabel(/Visible des invités du portail/);
  check("B07 : la fiche projet propose « Visible des invités du portail »", (await caseExt.count()) === 1);
  await zone.fill("Note interne de l'équipe (fictive)");
  await page.getByRole("button", { name: "Publier" }).click();
  await page.waitForSelector("text=Note interne de l'équipe (fictive)");
  // le champ n'est vidé qu'à la fin de l'envoi, parfois après l'affichage du message : attendre qu'il le soit
  await page.waitForFunction(() => document.querySelector('textarea[aria-label="Nouveau commentaire"]')?.value === "");
  await zone.fill("Réponse destinée à l'invité (fictive)");
  await caseExt.check();
  await page.getByRole("button", { name: "Publier" }).click();
  await page.waitForSelector("text=Réponse destinée à l'invité (fictive)");
  const inv = await api("POST", "/api/invitations", { kind: "projet", label: "MOA (fictive)", project_ids: [A.id], modules: ["fiche"], can_comment: true });
  const g = (await call(null, "POST", "/api/guest/redeem", { code: inv.code })).token;
  const vus = (await call(g, "GET", `/api/guest/comments?entity=projects&entity_id=${A.id}`)).map((c) => c.body);
  check("B07 : l'invité reçoit la réponse marquée visible", vus.includes("Réponse destinée à l'invité (fictive)"), JSON.stringify(vus));
  check("B07 : l'invité ne lit pas la note interne", !vus.includes("Note interne de l'équipe (fictive)"), JSON.stringify(vus));
  check("B07 : l'équipe voit la pastille « Visible des invités du portail »", (await page.getByText("Visible des invités du portail", { exact: true }).count()) === 1);
  });

  // ---------------------------------------------------------- F09 : « ?onglet= » sur une fiche déjà ouverte
  await etape("F09", async () => {
  const { A } = await pair(9);
  await rafraichir();
  await page.goto(BASE + `#/projets/${A.id}`);
  await page.waitForSelector("h1:has-text('Projet Alpha (fictif)')");
  await page.evaluate((id) => { location.hash = `#/projets/${id}?onglet=mission`; }, A.id);
  await page.waitForTimeout(800);
  check("F09 : un lien « ?onglet=mission » change l'onglet d'une fiche déjà ouverte", await page.getByText("Mission et phases").isVisible());
  });

  // ---------------------------------------------------------- F10, F11 : budget ligne par ligne, changement de projet
  await etape("F10-F11", async () => {
  const { A, B } = await pair(10);
  const l1 = await api("POST", "/api/budget-lines", { project_id: A.id, label: "Ligne un (fictive)", initial_amount: 1000, current_amount: 1000 });
  await api("POST", "/api/budget-lines", { project_id: A.id, label: "Ligne deux (fictive)", initial_amount: 2000, current_amount: 2000 });
  await rafraichir();
  await projetActif(page).selectOption(A.id);
  await page.goto(BASE + "#/finances");
  await page.getByRole("tab", { name: "Budget" }).click();
  await page.waitForSelector("text=Lignes budgétaires (HT)");
  const labels = await page.getByLabel("Libellé").evaluateAll((els) => els.map((e) => e.value));
  const iUn = labels.indexOf("Ligne un (fictive)"), iDeux = labels.indexOf("Ligne deux (fictive)");
  const actu = page.getByLabel("Montant actualisé");
  await actu.nth(iUn).fill("1500");
  await actu.nth(iDeux).fill("2700");
  await page.locator("tbody tr").nth(iUn).getByRole("button", { name: "Enregistrer" }).click();
  await page.waitForSelector("text=Budget mis à jour.");
  await page.waitForTimeout(800);
  const v2 = (await page.getByLabel("Montant actualisé").nth(iDeux).inputValue()).replace(/\s|\u202f|\u00a0/g, "");
  const s1 = await api("GET", `/api/budget-lines/${l1.id}`);
  check("F10 : enregistrer une ligne ne remplace pas la saisie non enregistrée d'une autre", v2.startsWith("2700") && Number(s1.current_amount) === 1500, `${v2} / ${s1.current_amount}`);
  await projetActif(page).selectOption(B.id);
  await page.waitForTimeout(800);
  check("F11 : au changement de projet, l'écran Finances repart sur la synthèse (onglet du projet précédent non conservé)", !(await page.getByText("Lignes budgétaires (HT)").count()));
  });

  // ---------------------------------------------------------- B : aperçu d'un document Word contenant du HTML
  await etape("B", async () => {
  const docx = path.join(tmp, "piege-html-fictif.docx");
  execFileSync(PY, ["-c", `
import sys, docx
d = docx.Document()
d.add_heading('Note <b>fictive</b>', 1)
d.add_paragraph('<img src=x onerror="window.__xss=1">')
d.add_paragraph('<script>window.__xss=2</script>')
p = d.add_paragraph(); p.add_run('<svg onload="window.__xss=3">').bold = True
d.save(sys.argv[1])
`, docx]);
  const { A } = await pair(11);
  const fd = new FormData();
  fd.append("files", new Blob([fs.readFileSync(docx)]), "piege-html-fictif.docx");
  fd.append("project_id", A.id);
  const up = await api("POST", "/api/documents/upload", null, fd);
  await rafraichir();
  await page.goto(BASE + `#/documents?doc=${up.documents[0].id}`);
  await page.waitForSelector("article.doc-html", { timeout: 30000 });
  await page.waitForTimeout(500);
  const art = page.locator("article.doc-html");
  const txt = await art.innerText();
  check("B : le HTML contenu dans un document est affiché comme du texte", txt.includes('<img src=x onerror="window.__xss=1">') && txt.includes("<script>") && txt.includes("<svg"), txt.slice(0, 120));
  check("B : aucun élément actif créé, aucun script exécuté", (await art.locator("img, script, svg, iframe").count()) === 0 && (await page.evaluate(() => (window).__xss === undefined)));
  });

  // ---------------------------------------------------------- F13 : démarrage avec un serveur qui répond en erreur
  await etape("F13", async () => {
  await page.goto(BASE + "#/");
  await page.route("**/api/auth/me", (route) => route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ detail: "Service indisponible (scénario fictif)." }) }));
  await page.reload();
  await page.waitForSelector("text=Réessayer");
  check("F13 : une erreur serveur au démarrage n'affiche pas l'écran de connexion", !(await page.getByRole("button", { name: "Se connecter" }).count()) && (await page.getByText("Votre session est conservée").isVisible()));
  await page.unroute("**/api/auth/me");
  await page.getByRole("button", { name: "Réessayer" }).click();
  await page.waitForSelector("text=/Bon(jour|soir) Claire/");
  check("F13 : « Réessayer » reprend la session sans nouvelle connexion", true);
  });

  // ---------------------------------------------------------- V (cycle 2) : verrous optimistes, l'interface envoie la version lue
  // Un autre appareil (ici l'API, sous le même compte) modifie l'élément pendant que sa fiche est ouverte : l'action faite
  // ensuite à l'écran est refusée (409) au lieu d'écraser ce changement ; le message est clair, la saisie reste.
  await etape("V", async () => {
  const P = await api("POST", "/api/projects", { code: "VER-01", name: "Projet Verrous (fictif)" });
  const co = await api("POST", "/api/companies", { name: "Entreprise Verrous (fictive)" });
  await rafraichir();
  await page.evaluate((pid) => localStorage.setItem("a41.project", pid), P.id);
  const transitions = [];
  const onResp = (r) => { if (/\/transition$/.test(r.url()) && r.request().method() === "POST") transitions.push({ status: r.status(), body: r.request().postData() || "" }); };
  page.on("response", onResp);
  // tâche : ouverte « À faire », bloquée ailleurs, puis « Démarrer » depuis la fiche restée ouverte
  const t = await api("POST", "/api/actions", { project_id: P.id, title: "Tâche verrou (fictive)", responsible_id: claireId });
  await page.goto(BASE + `#/taches?vue=toutes&tache=${t.id}`);
  await page.reload();
  const dlgT = page.getByRole("dialog");
  await dlgT.getByRole("button", { name: "Démarrer" }).waitFor();
  await api("POST", `/api/actions/${t.id}/transition`, { to: "bloquee", comment: "Bloquée depuis un autre appareil (fictif)" });
  await dlgT.getByLabel("Motif").fill("Pris en charge sur le chantier (fictif)");
  await dlgT.getByRole("button", { name: "Démarrer" }).click();
  await page.waitForTimeout(1200);
  const t1 = await api("GET", `/api/actions/${t.id}`);
  check("V : la transition de tâche envoie la version lue", transitions.length > 0 && JSON.parse(transitions[0].body).version === t.version, transitions[0]?.body);
  check("V : tâche modifiée entre-temps → refus 409, le blocage fait ailleurs n'est pas écrasé", transitions[0]?.status === 409 && t1.status === "bloquee", `${transitions[0]?.status} ${t1.status}`);
  check("V : tâche — message de conflit affiché, motif saisi conservé, fiche rechargée",
    (await page.getByText(/Conflit : cet élément a été modifié entre-temps/).count()) > 0 && (await dlgT.getByLabel("Motif").inputValue()) === "Pris en charge sur le chantier (fictif)"
    && (await dlgT.getByRole("button", { name: "Débloquer" }).count()) > 0);
  // réserve : ouverte « Responsable désigné », déclarée corrigée ailleurs, puis « Intervention programmée » depuis l'écran
  transitions.length = 0;
  const o = await api("POST", "/api/observations", { project_id: P.id, title: "Réserve verrou (fictive)", kind: "reserve", company_id: co.id });
  await page.goto(BASE + `#/reserves?obs=${o.id}`);
  await page.reload();
  const dlgO = page.getByRole("dialog");
  await dlgO.getByRole("button", { name: "Intervention programmée" }).waitFor();
  await api("POST", `/api/observations/${o.id}/transition`, { to: "correction_declaree", comment: "Déclarée depuis un autre appareil (fictif)" });
  await dlgO.getByLabel("Commentaire de l'étape").fill("Passage prévu jeudi (fictif)");
  await dlgO.getByRole("button", { name: "Intervention programmée" }).click();
  await page.waitForTimeout(1200);
  const o1 = await api("GET", `/api/observations/${o.id}`);
  check("V : réserve modifiée entre-temps → refus 409, la correction déclarée ailleurs n'est pas écrasée", transitions[0]?.status === 409 && o1.status === "correction_declaree"
    && JSON.parse(transitions[0]?.body || "{}").version === o.version, `${transitions[0]?.status} ${o1.status}`);
  check("V : réserve — message de conflit affiché, commentaire conservé", (await page.getByText(/Conflit : cet élément a été modifié entre-temps/).count()) > 0
    && (await dlgO.getByLabel("Commentaire de l'étape").inputValue()) === "Passage prévu jeudi (fictif)");
  page.off("response", onResp);
  // compte d'un collaborateur : fonction changée ailleurs, téléphone changé dans la fenêtre restée ouverte
  const userPuts = [];
  const onUser = (r) => { if (r.request().method() === "PUT" && r.url().includes(`/api/users/${paul.id}`)) userPuts.push({ status: r.status(), body: r.request().postData() || "" }); };
  page.on("response", onUser);
  await page.goto(BASE + "#/equipe");
  await page.reload();
  await page.getByRole("button", { name: "Modifier le compte de Paul Fictif" }).click();
  const dlgU = page.getByRole("dialog");
  await field(dlgU, "Téléphone").waitFor();
  await api("PUT", `/api/users/${paul.id}`, { job_title: "Chef de projet (modifié ailleurs)" });
  await field(dlgU, "Téléphone").fill("01 00 00 00 00");
  await dlgU.getByRole("button", { name: "Enregistrer" }).click();
  await page.waitForTimeout(1200);
  const u1 = (await api("GET", "/api/users")).find((x) => x.id === paul.id);
  check("V : compte modifié entre-temps → refus 409, la fonction changée ailleurs n'est pas écrasée", userPuts[0]?.status === 409 && u1.job_title === "Chef de projet (modifié ailleurs)",
    `${userPuts[0]?.status} ${u1.job_title}`);
  check("V : compte — fenêtre restée ouverte avec la saisie, message de conflit", (await dlgU.count()) > 0 && (await field(dlgU, "Téléphone").inputValue()) === "01 00 00 00 00"
    && (await page.getByText(/Conflit : ce compte a été modifié entre-temps/).count()) > 0);
  await dlgU.getByRole("button", { name: "Enregistrer" }).click();
  await page.waitForSelector("text=Compte enregistré.");
  const u2 = (await api("GET", "/api/users")).find((x) => x.id === paul.id);
  check("V : compte — le nouvel essai n'applique que le champ changé, sur la dernière version (les deux modifications sont gardées)",
    userPuts[1]?.status === 200 && u2.phone === "01 00 00 00 00" && u2.job_title === "Chef de projet (modifié ailleurs)", `${userPuts[1]?.status} ${u2.phone} ${u2.job_title} ${userPuts[1]?.body}`);
  page.off("response", onUser);
  });

  // ---------------------------------------------------------- A : son propre mot de passe (en dernier : ferme les autres sessions)
  await etape("A", async () => {
  const reqs = [];
  const onReq = (r) => { if (/\/api\/(users\/|auth\/change-password)/.test(r.url()) && ["PUT", "POST"].includes(r.method())) reqs.push({ m: r.method(), u: r.url(), b: r.postData() || "" }); };
  page.on("request", onReq);
  await page.goto(BASE + "#/equipe");
  await page.getByRole("button", { name: "Modifier le compte de Claire Recette" }).click();
  const dlg = page.getByRole("dialog");
  await field(dlg, "Nouveau mot de passe (facultatif)").fill("Agence#2027nouveau");
  check("A : sur sa propre fiche, le mot de passe actuel est demandé (Enregistrer indisponible sans lui)", await dlg.getByRole("button", { name: "Enregistrer" }).isDisabled());
  await field(dlg, "Mot de passe actuel").fill("pas le bon (fictif)");
  await dlg.getByRole("button", { name: "Enregistrer" }).click();
  await page.waitForSelector("text=Mot de passe actuel incorrect.");
  check("A : un mot de passe actuel erroné est refusé", true);
  await field(dlg, "Mot de passe actuel").fill(PASSWORD);
  await dlg.getByRole("button", { name: "Enregistrer" }).click();
  await page.waitForSelector("text=Compte enregistré.");
  page.off("request", onReq);
  const cp = reqs.filter((r) => r.u.includes("/auth/change-password"));
  const put = reqs.filter((r) => r.m === "PUT" && r.u.includes("/api/users/"));
  check("A : le changement passe par POST /api/auth/change-password, jamais par PUT /api/users/{soi}", cp.length === 2 && put.length >= 1 && put.every((r) => !JSON.parse(r.b).password),
    reqs.map((r) => r.m + " " + r.u.replace(BASE, "/")).join(" | "));
  const ok = await fetch(BASE + "api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email: EMAIL, password: "Agence#2027nouveau" }) });
  check("A : le nouveau mot de passe permet de se connecter", ok.ok);
  });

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
