/**
 * ERP d'agence (1.5) — parcours navigateur : socle de l'opération (phases de mission, intervenants, catalogue, profils).
 * Les lots suivants (honoraires, temps, pilotage, commercial) complètent ce fichier.
 *   node tests/e2e/erp.cjs [--shots dossier]
 *
 * (en-tête commun repris de flux.cjs)
 * Flux documentaires, transmissions, tâches, réserves et comptes rendus — scénarios obligatoires A à E, joués dans le navigateur :
 *  A. transmission d'un document (bordereau, destinataire interne + externe, accusé, précision demandée, nouvelle version → envoi signalé obsolète) ;
 *  B. tâche : création, prise en charge, commentaire sans effet sur le statut, déclaration, validation par une autre personne ;
 *  C. réserve : constat, requalification justifiée, espace entreprise, déclaration de correction, levée par la maîtrise d'œuvre, export ;
 *  D. compte rendu : point transformé en tâche, report des points non résolus sans doublon ;
 *  E. accès externe : commentaires internes jamais visibles, aucun accès à l'application, révocation effective.
 *   node tests/e2e/flux.cjs [--shots dossier]
 */
const { chromium } = require("playwright");
const { spawn, execFileSync } = require("child_process");
const path = require("path");
const fs = require("fs");
const os = require("os");

const ROOT = path.resolve(__dirname, "../..");
const PY = process.env.ARCHIPEL_PYTHON || path.join(ROOT, ".venv/bin/python");
const PORT = 30100 + Math.floor(Math.random() * 90);
const BASE = `http://127.0.0.1:${PORT}/`;
const SHOTS = process.argv.includes("--shots") ? path.resolve(process.argv[process.argv.indexOf("--shots") + 1]) : null;
const PASSWORD = "Agence#2026secure";
const results = [];
let server;

function check(name, cond, detail = "") {
  results.push({ name, ok: !!cond });
  console.log(`${cond ? "✔" : "✘"} ${name}${detail ? " — " + detail : ""}`);
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function shot(page, name) {
  if (!SHOTS) return;
  await page.waitForTimeout(700);
  await page.screenshot({ path: path.join(SHOTS, name + ".png") });
}
async function api(page, method, url, body) {
  return page.evaluate(async ({ method, url, body }) => {
    const r = await fetch(url, { method, headers: { "Content-Type": "application/json", Authorization: "Bearer " + localStorage.getItem("a41.token") }, body: body ? JSON.stringify(body) : undefined });
    return { status: r.status, data: await r.json().catch(() => null) };
  }, { method, url, body });
}
async function upload(page, url, fields, files) {
  return page.evaluate(async ({ url, fields, files }) => {
    const fd = new FormData();
    Object.entries(fields).forEach(([k, v]) => fd.append(k, v));
    for (const f of files) fd.append("files", new File([Uint8Array.from(atob(f.b64), (c) => c.charCodeAt(0))], f.name, { type: f.type }));
    const r = await fetch(url, { method: "POST", headers: { Authorization: "Bearer " + localStorage.getItem("a41.token") }, body: fd });
    return { status: r.status, data: await r.json().catch(() => null) };
  }, { url, fields, files });
}
async function healthy() {
  try { return (await fetch(BASE + "api/health")).ok; } catch { return false; }
}
const fileOf = (p, type) => ({ name: path.basename(p), type, b64: fs.readFileSync(p).toString("base64") });
const dlg = (page) => page.locator("[role=dialog]").last();

async function loginContext(browser, email, projectId) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: SHOTS ? 2 : 1, locale: "fr-FR", timezoneId: "Europe/Paris" });
  const page = await ctx.newPage();
  page.on("dialog", (d) => d.accept());
  await page.goto(BASE + "#/");
  const r = await page.evaluate(async ({ email, pw }) => (await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password: pw, mode: "collaborateur" }) })).json(), { email, pw: PASSWORD });
  await page.evaluate(({ t, p }) => { localStorage.setItem("a41.token", t); localStorage.setItem("a41.project", p); }, { t: r.token, p: projectId });
  await page.reload();
  await page.waitForSelector("text=Bonjour");
  await page.waitForLoadState("networkidle");
  return { ctx, page };
}

async function main() {
  if (SHOTS) fs.mkdirSync(SHOTS, { recursive: true });
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "a41erp_"));
  server = spawn(PY, ["-m", "app"], { cwd: path.join(ROOT, "web/backend"), env: { ...process.env, ARCHIPEL_MODE: "server", ARCHIPEL_DATA_DIR: tmp, ARCHIPEL_PORT: String(PORT), ARCHIPEL_DATABASE_URL: "" }, stdio: "ignore" });
  for (let i = 0; i < 100 && !(await healthy()); i++) await sleep(200);
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: SHOTS ? 2 : 1, locale: "fr-FR", timezoneId: "Europe/Paris", acceptDownloads: true });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => { errors.push(e.message); console.log("PAGEERROR", e.message); });
  page.on("dialog", (d) => d.accept());
  await page.goto(BASE);
  await page.waitForSelector("text=Bienvenue dans Archipel41");
  await page.fill("input[placeholder='Atelier …']", "Atelier ERP");
  const inputs = page.locator("form input");
  await inputs.nth(3).fill("Claire ERP");
  await inputs.nth(4).fill("claire@atelier-erp.fr");
  await inputs.nth(5).fill(PASSWORD);
  await inputs.nth(6).fill(PASSWORD);
  await page.click("button:has-text(\"Créer l'agence et me connecter\")");
  await page.waitForSelector("text=Bonjour Claire");
  const marc = (await api(page, "POST", "/api/users", { email: "marc@atelier-erp.fr", full_name: "Marc Lemaire", password: PASSWORD, role: "member" })).data;
  const moa = (await api(page, "POST", "/api/clients", { name: "Commune de Saint-Exemple (démo)", kind: "collectivite" })).data;
  const bet = (await api(page, "POST", "/api/companies", { name: "BET Structure Ouest (démo)", category: "bet" })).data;
  const p = (await api(page, "POST", "/api/projects", { code: "26-101", name: "Groupe scolaire (démo)", client_id: moa.id })).data;
  await page.evaluate((id) => localStorage.setItem("a41.project", id), p.id);

  // ---------------------------------------------------------- phases de mission
  await page.goto(BASE + `#/projets/${p.id}?onglet=mission`); await page.reload();
  await page.waitForSelector("text=Mission et phases");
  const codes = await page.locator("table tbody tr td:nth-child(2) b").allTextContents();
  check("Phases dans l'ordre de l'arborescence ARCHIPEL 41 (DIAG → AOR)", codes.slice(0, 8).join(",") === "DIAG,ESQ,APS,APD,PC,PRO,DCE,ACT" && codes.includes("AOR"), codes.join(" "));
  await page.locator("button[aria-label='Détail PRO']").click();
  const ed = page.locator("tr:has(button[aria-label='Retirer le livrable']), td[colspan='9']").first();
  await page.locator("td[colspan='9'] label:has-text('Responsable de la phase') select").selectOption({ label: "Claire ERP" });
  await page.locator("td[colspan='9'] label:has-text('Début') input").fill("2026-03-02");
  await page.locator("td[colspan='9'] label:has-text('Fin (échéance)') input").fill("2026-05-29");
  await page.locator("td[colspan='9'] label:has-text(\"Budget d'honoraires de la phase\") input").fill("18 500");
  await page.locator("td[colspan='9'] button:has-text('Collaborateur')").click();
  await page.locator("td[colspan='9'] select[aria-label='Collaborateur']").selectOption(marc.id);
  await page.locator("td[colspan='9'] input[aria-label='Heures prévues']").fill("120");
  await page.locator("td[colspan='9'] button:has-text('Livrable')").click();
  await page.locator("td[colspan='9'] input[aria-label='Livrable']").fill("Plans et CCTP PRO");
  await shot(page, "120_phase_detail");
  await page.locator("td[colspan='9'] button:has-text('Enregistrer la phase')").click();
  await page.waitForSelector("text=Phase PRO enregistrée");
  const ph = (await api(page, "GET", `/api/projects/${p.id}/phases`)).data.phases.find((x) => x.code === "PRO");
  check("Phase PRO : responsable, collaborateur (120 h), budget, livrable enregistrés", ph.responsible_name === "Claire ERP" && ph.members[0].planned_hours === 120
    && Number(ph.budget_ht) === 18500 && ph.deliverables[0].label === "Plans et CCTP PRO");
  const team = (await api(page, "GET", `/api/projects/${p.id}`)).data.team;
  check("Le collaborateur affecté rejoint l'équipe du projet", team.some((m) => m.user_id === marc.id));
  await page.locator("td[colspan='9'] button:has-text('Valider la phase')").click();
  await page.locator("[role=dialog] button:has-text('Valider')").last().click();
  await page.waitForSelector("text=Livrables non remis");
  await page.locator("[role=dialog] button:has-text('Valider malgré tout')").click();
  await page.waitForSelector("text=Phase validée.");
  const ph2 = (await api(page, "GET", `/api/projects/${p.id}/phases`)).data.phases.find((x) => x.code === "PRO");
  check("Validation tracée après confirmation (livrable non remis signalé)", ph2.status === "validee" && ph2.validated_by_name === "Claire ERP");
  await page.locator("button[aria-label='Monter DIAG']").isDisabled();
  await page.locator("button[aria-label='Descendre DIAG']").click();
  await page.waitForTimeout(700);
  const codes2 = (await api(page, "GET", `/api/projects/${p.id}/phases`)).data.phases.map((x) => x.code);
  check("Ordre des phases modifiable pour l'opération", codes2[0] === "ESQ" && codes2[1] === "DIAG");
  await page.locator("input[aria-label='Activer EXE']").click();
  await page.waitForTimeout(600);
  check("Phase optionnelle activée (EXE)", (await api(page, "GET", `/api/projects/${p.id}/phases`)).data.phases.find((x) => x.code === "EXE").enabled);
  await shot(page, "121_mission_phases");

  // ---------------------------------------------------------- intervenants
  await page.locator("button[role=tab]:has-text('Intervenants')").click();
  await page.waitForSelector("text=issu de la fiche projet");
  check("Maître d'ouvrage repris de la fiche projet (sans copie)", (await page.locator("text=Commune de Saint-Exemple (démo)").count()) > 0);
  await page.getByRole("button", { name: "Intervenant", exact: true }).click();
  let m = dlg(page);
  await m.locator("label:has-text('Rôle') select").selectOption("bet_structure");
  await m.locator("label:has-text('Organisation') select").selectOption(bet.id);
  await m.locator("label:has-text('Part des honoraires') input").fill("12,5");
  await m.locator("label:has-text('Mission / prestations') textarea").fill("Structure béton et bois, missions PRO à DET");
  await m.locator("button:has-text('Enregistrer')").click();
  await page.waitForSelector("td:has-text('BET Structure Ouest (démo)')");
  await page.getByRole("button", { name: "Intervenant", exact: true }).click();
  m = dlg(page);
  await m.locator("label:has-text('Rôle') select").selectOption("sps");
  await m.locator("label:has-text('Source') select").selectOption("libre");
  await m.locator("label:has-text('Nom') input").fill("Coordination SPS Atlantique (démo)");
  await m.locator("button:has-text('Enregistrer')").click();
  await page.waitForSelector("td:has-text('Coordination SPS Atlantique (démo)')");
  const parts = (await api(page, "GET", `/api/projects/${p.id}/parties`)).data;
  check("Intervenants : BET (12,5 %), SPS hors annuaire, MOA", parts.parties.length === 3 && parts.share_total === 12.5);
  await shot(page, "122_intervenants");

  // ---------------------------------------------------------- profil, annuaire, catalogue
  await page.goto(BASE + "#/equipe"); await page.reload();
  await page.locator("li:has-text('Marc Lemaire') button[title='Modifier le compte et les autorisations']").click();
  await page.waitForSelector("[role=dialog]");
  await dlg(page).locator("label:has-text('Niveau de responsabilité') select").selectOption("chef_projet");
  await dlg(page).locator("label:has-text('Capacité hebdomadaire') input").fill("35");
  await dlg(page).locator("label:has-text('Compétences') input").fill("BIM, réhabilitation");
  await shot(page, "123_profil_collaborateur");
  await dlg(page).locator("button:has-text('Enregistrer')").click();
  await page.waitForTimeout(800);
  const mu = (await api(page, "GET", "/api/users")).data.find((u) => u.id === marc.id);
  check("Profil : responsabilité, capacité, compétences (sans changer les droits)", mu.position === "chef_projet" && mu.weekly_hours === 35 && mu.skills.length === 2 && mu.role === "member");
  await page.goto(BASE + "#/annuaire"); await page.reload();
  await page.locator("button[role=tab]:has-text('Entreprises')").click();
  await page.locator("select[aria-label='Catégorie']").selectOption("bet");
  await page.waitForTimeout(400);
  check("Annuaire : filtre par catégorie (bureaux d'études)", (await page.locator("text=BET Structure Ouest (démo)").count()) === 1);
  await page.goto(BASE + "#/parametres?onglet=missions"); await page.reload();
  await page.waitForSelector("text=Catalogue des phases de mission");
  check("Paramètres : catalogue des phases modifiable", (await page.locator("input[aria-label='Code']").count()) >= 14);
  await shot(page, "124_catalogue_phases");

  check("Aucune erreur JavaScript", errors.length === 0, errors.slice(0, 3).join(" | "));
  await browser.close();
}

main().catch((e) => { console.error(e); check("Exécution sans exception", false, e.message.split("\n")[0]); })
  .finally(() => {
    if (server) server.kill();
    const ok = results.filter((r) => r.ok).length;
    console.log(`\n${ok}/${results.length} vérifications réussies`);
    process.exit(ok === results.length ? 0 : 1);
  });
