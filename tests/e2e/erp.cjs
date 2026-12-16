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
const { autoConfirm } = require("./confirmer.cjs");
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
  await autoConfirm(page); // 1.12 : confirmation dans l'application
  await page.goto(BASE + "#/");
  const r = await page.evaluate(async ({ email, pw }) => (await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password: pw, mode: "collaborateur" }) })).json(), { email, pw: PASSWORD });
  await page.evaluate(({ t, p }) => { localStorage.setItem("a41.token", t); localStorage.setItem("a41.project", p); }, { t: r.token, p: projectId });
  await page.reload();
  await page.waitForSelector("text=/Bon(jour|soir)/");
  await page.waitForLoadState("networkidle");
  return { ctx, page };
}

async function loginContext(browser, email, projectId) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: SHOTS ? 2 : 1, locale: "fr-FR", timezoneId: "Europe/Paris" });
  const page = await ctx.newPage();
  page.on("dialog", (d) => d.accept());
  await autoConfirm(page); // 1.12 : confirmation dans l'application
  await page.goto(BASE + "#/");
  const r = await page.evaluate(async ({ email, pw }) => (await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password: pw, mode: "collaborateur" }) })).json(), { email, pw: PASSWORD });
  await page.evaluate(({ t, p }) => { localStorage.setItem("a41.token", t); localStorage.setItem("a41.project", p); }, { t: r.token, p: projectId });
  await page.reload();
  await page.waitForSelector("text=/Bon(jour|soir)/");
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
  await autoConfirm(page); // 1.12 : confirmation dans l'application
  await page.goto(BASE);
  await page.waitForSelector("text=Bienvenue dans Archipel41");
  await page.fill("input[placeholder='Atelier …']", "Atelier ERP");
  const inputs = page.locator("form input");
  await inputs.nth(3).fill("Claire ERP");
  await inputs.nth(4).fill("claire@atelier-erp.fr");
  await inputs.nth(5).fill(PASSWORD);
  await inputs.nth(6).fill(PASSWORD);
  await page.click("button:has-text(\"Créer l'agence et me connecter\")");
  await page.waitForSelector("text=/Bon(jour|soir) Claire/");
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

  // ================================================================== LOT 2 — HONORAIRES ET FACTURATION
  await api(page, "PUT", "/api/agency", { siret: "12345678900011", address: "1 rue de l'Exemple, 41000 Blois" });
  await page.goto(BASE + `#/projets/${p.id}?onglet=honoraires`); await page.reload();
  await page.waitForSelector("text=Contrats d'honoraires");
  await page.getByRole("button", { name: "Contrat", exact: true }).click();
  m = dlg(page);
  await m.locator("label:has-text('Référence') input").fill("MOE-2026-12");
  for (const [code, amt, party] of [["ESQ", "6 000", ""], ["PRO", "24 000", ""], ["PRO", "4 000", "BET Structure Ouest (démo)"]]) {
    await m.locator("button:has-text('Ligne')").click();
    const row = m.locator("tbody tr").last();
    await row.locator("select[aria-label='Phase']").selectOption(code);
    if (party) await row.locator("select[aria-label='Intervenant']").selectOption({ label: party });
    await row.locator("input[aria-label='Montant HT']").fill(amt);
  }
  await shot(page, "125_contrat_honoraires");
  await m.locator("button:has-text('Enregistrer le brouillon')").click();
  await page.waitForSelector("button:has-text('Enregistrer la signature')");
  await page.locator("button:has-text('Enregistrer la signature')").click();
  await dlg(page).locator("button:has-text('Enregistrer')").click();
  await page.waitForSelector("text=Contrat signé : montant initial figé.");
  let fees = (await api(page, "GET", `/api/projects/${p.id}/fees`)).data;
  check("Contrat signé : initial 34 000 € HT, part agence 30 000 €, ventilation figée", fees.contracts[0].status === "signe" && fees.contracts[0].initial_ht === 34000 && fees.contracts[0].agence_actuel_ht === 30000);
  await page.locator("[data-testid=contract-plus]").first().click();   // 1.10 lot 3 : « Avenant » est dans le menu « Plus » du contrat
  await page.getByRole("menuitem", { name: "Avenant", exact: true }).click();
  m = dlg(page);
  await m.locator("label:has-text('Intitulé') input").fill("Extension du préau");
  await m.locator("label:has-text('Motif') textarea").fill("Demande du maître d'ouvrage");
  await m.locator("select[aria-label='Phase']").selectOption("PRO");
  await m.locator("input[aria-label='Montant HT']").fill("3 500");
  await m.locator("button:has-text('Enregistrer')").click();
  await page.waitForSelector("text=Avenant enregistré");
  await page.locator("li:has-text('Extension du préau') button:has-text('Signer')").click();
  await page.waitForSelector("text=l'initial du contrat est conservé");
  fees = (await api(page, "GET", `/api/projects/${p.id}/fees`)).data;
  check("Avenant signé : initial conservé (34 000), actuel 37 500 € HT", fees.contracts[0].initial_ht === 34000 && fees.contracts[0].actuel_ht === 37500);
  await page.locator("button:has-text('Proposer depuis les phases')").click();
  await page.waitForSelector("text=Échéances proposées");
  await page.locator("tr:has-text('Phase ESQ') button:has-text('Facturer')").click();
  await dlg(page).locator("button:has-text('Créer le brouillon')").click();
  await page.waitForSelector("text=Brouillon de facture créé");
  await page.locator("button:has-text('Émettre')").click();
  await page.waitForSelector("text=Pièce émise.");
  fees = (await api(page, "GET", `/api/projects/${p.id}/fees`)).data;
  const inv = fees.invoices[0];
  check("Facture émise : numéro continu, échéance, PDF conservé dans les documents", /^FA-\d{4}-0001$/.test(inv.number) && inv.status === "emise" && !!inv.document_id, inv.number);
  const dlp = page.waitForEvent("download");
  await page.locator(`tr:has-text('${inv.number}') button[title='PDF émis']`).click();
  check("PDF de facture téléchargeable", fs.readFileSync(await (await dlp).path()).slice(0, 4).toString() === "%PDF");
  await page.locator(`tr:has-text('${inv.number}') button:has-text('Encaissement')`).click();
  await dlg(page).locator("button:has-text('Enregistrer')").click();
  await page.waitForSelector("text=Encaissement enregistré");
  fees = (await api(page, "GET", `/api/projects/${p.id}/fees`)).data;
  check("Encaissement : facture payée, créance nulle, reste à facturer 31 500 € HT", fees.invoices[0].status === "payee" && fees.summary.creances_ttc === 0 && fees.summary.reste_a_facturer_ht === 31500);
  await shot(page, "126_honoraires_operation");
  // audit 1.9 — échéancier modifié en même temps par deux personnes : la seconde est avertie, sa saisie reste affichée
  await page.locator("[data-testid=contract-plus]").first().click();   // 1.10 lot 3 : menu « Plus » du contrat
  await page.getByRole("menuitem", { name: "Modifier l'échéancier" }).click();
  m = dlg(page);
  await m.locator("input[aria-label='Libellé']").first().fill("Libellé saisi à l'écran");
  const open = (await api(page, "GET", `/api/projects/${p.id}/fees`)).data.contracts[0].billing.filter((b) => !b.invoice_id);
  const other = await api(page, "PUT", `/api/fee-contracts/${fees.contracts[0].id}/billing-plan`, {
    base: open.map((b) => ({ id: b.id, version: b.version })),
    items: open.map((b, i) => ({ phase_code: b.phase_code, label: i === 0 ? "Modifié par un collègue" : b.label, planned_date: b.planned_date, amount_ht: b.amount_ht })) });
  await m.locator("button:has-text('Enregistrer')").click();
  await page.waitForSelector("text=Conflit de modification");
  const still = await dlg(page).locator("input[aria-label='Libellé']").first().inputValue();
  let after = (await api(page, "GET", `/api/projects/${p.id}/fees`)).data.contracts[0].billing;
  check("Échéancier modifié entre-temps : conflit signalé, travail du collègue intact, saisie conservée à l'écran",
        other.status === 200 && after.some((b) => b.label === "Modifié par un collègue") && !after.some((b) => b.label === "Libellé saisi à l'écran")
        && still === "Libellé saisi à l'écran");
  await dlg(page).locator("button:has-text('Annuler')").click();
  await page.locator("[data-testid=contract-plus]").first().click();   // 1.10 lot 3 : menu « Plus » du contrat
  await page.getByRole("menuitem", { name: "Modifier l'échéancier" }).click();
  await dlg(page).locator("input[aria-label='Libellé']").first().fill("Libellé après rechargement");
  await dlg(page).locator("button:has-text('Enregistrer')").click();
  await page.waitForSelector("text=Échéancier enregistré");
  after = (await api(page, "GET", `/api/projects/${p.id}/fees`)).data.contracts[0].billing;
  check("Après rechargement : l'échéancier s'enregistre normalement", after.some((b) => b.label === "Libellé après rechargement"));

  // ================================================================== LOT 3 — TEMPS (collaborateur) et VALIDATION (responsable de phase)
  await api(page, "POST", "/api/cost-rates", { user_id: marc.id, hourly_cost: 48, valid_from: "2020-01-01" });
  const M = await loginContext(browser, "marc@atelier-erp.fr", p.id);
  await M.page.goto(BASE + "#/temps"); await M.page.reload();
  await M.page.waitForSelector("text=Semaine du");
  await M.page.getByRole("button", { name: "Ligne", exact: true }).click();
  const wr = M.page.locator("tbody tr").first();
  await wr.locator("select[aria-label='Opération ou activité']").selectOption(p.id);
  await M.page.waitForTimeout(700);
  await wr.locator("select[aria-label='Phase']").selectOption("PRO");
  await wr.locator("input[aria-label='Heures jour 1']").fill("4");
  await wr.locator("input[aria-label='Heures jour 2']").fill("3,5");
  await shot(M.page, "127_feuille_de_temps");
  await M.page.locator("button:has-text('Soumettre à validation')").click();
  await M.page.waitForSelector("text=soumise(s) à validation");
  const prod = (await api(page, "GET", `/api/projects/${p.id}/production`)).data.phases.find((x) => x.code === "PRO");
  check("4 h + 3,5 h sur PRO : réel de la phase alimenté automatiquement", prod.spent_hours === 7.5 && prod.planned_hours === 120, `${prod.spent_hours} h`);
  await page.goto(BASE + "#/temps?vue=valider"); await page.reload();
  await page.waitForSelector("text=Temps à valider (2)");
  await page.locator("tbody input[aria-label='Sélectionner']").first().check();
  await page.locator("tbody input[aria-label='Sélectionner']").nth(1).check();
  await shot(page, "128_temps_a_valider");
  await page.locator("button:has-text('Valider')").last().click();
  await page.waitForSelector("text=2 temps validé(s)");
  check("Validation par la responsable de la phase", (await api(page, "GET", `/api/projects/${p.id}/production`)).data.phases.find((x) => x.code === "PRO").validated_hours === 7.5);
  await page.goto(BASE + `#/projets/${p.id}?onglet=temps`); await page.reload();
  await page.waitForSelector("text=Temps prévus et passés");
  await shot(page, "129_temps_operation");

  // ================================================================== LOT 4 — ÉCONOMIE ET PILOTAGE
  await page.locator("button[role=tab]:has-text('Coûts et marge')").click();
  await page.waitForSelector("text=Marge prévisionnelle");
  const eco = (await api(page, "GET", `/api/projects/${p.id}/economie`)).data;
  check("Tableau économique : coût interne = 7,5 h × 48 € = 360 €", eco.costs.internal === 360 && eco.fees.agence_ht === 33500);
  await page.locator("button:has-text('Synthèse proposée')").click();
  await page.waitForSelector("text=Synthèse (à relire)");
  await shot(page, "130_economie_operation");
  const ecoM = await api(M.page, "GET", `/api/projects/${p.id}/economie`);
  check("Le collaborateur de l'équipe voit l'économie agrégée de son opération, sans coût horaire", ecoM.status === 200 && !JSON.stringify(ecoM.data).includes("hourly_cost"));
  check("Le collaborateur ne voit pas les coûts horaires individuels", (await api(M.page, "GET", "/api/cost-rates")).status === 403);
  await page.goto(BASE + "#/pilotage-economique"); await page.reload();
  await page.waitForSelector("text=Par opération");
  await shot(page, "131_pilotage_economique");
  await page.goto(BASE + "#/charge"); await page.reload();
  await page.waitForSelector("text=jours ouvrés");
  check("Charge : capacité et prévu par collaborateur", (await page.locator("td:has-text('Marc Lemaire')").count()) > 0);
  await shot(page, "132_charge");

  // ================================================================== LOT 5 — COMMERCIAL
  await page.goto(BASE + "#/commercial"); await page.reload();
  await page.waitForSelector("text=Prospects, propositions");
  await page.getByRole("button", { name: "Opportunité", exact: true }).click();
  m = dlg(page);
  await m.locator("label:has-text('Intitulé') input").fill("Médiathèque intercommunale (démo)");
  await m.locator("label:has-text('nouveau prospect') input").fill("Communauté de communes du Val (démo)");
  await m.locator("label:has-text('Honoraires estimés') input").fill("95 000");
  await m.locator("label:has-text('Probabilité') input").fill("50");
  await m.locator("button:has-text('Enregistrer')").click();
  await page.waitForSelector("td:has-text('Médiathèque intercommunale (démo)')");
  await page.locator("tr:has-text('Médiathèque intercommunale (démo)')").click();
  await dlg(page).locator("button:has-text(\"Proposition d'honoraires\")").click();
  m = dlg(page);
  for (const [code, amt] of [["ESQ", "8 000"], ["APD", "20 000"], ["PRO", "30 000"]]) {
    await m.locator("button:has-text('Ligne')").click();
    const row = m.locator("tbody tr").last();
    await row.locator("select[aria-label='Phase']").selectOption(code);
    await row.locator("input[aria-label='Montant HT']").fill(amt);
  }
  await m.locator("button:has-text('Enregistrer (brouillon)')").click();
  await page.waitForTimeout(800);
  await dlg(page).locator("button:has-text('Transmise')").click();
  await page.waitForSelector("text=Proposition marquée transmise");
  await dlg(page).locator("button:has-text('Acceptée')").click();
  await page.waitForSelector("text=affaire gagnée");
  await shot(page, "133_commercial_proposition");
  await dlg(page).locator("button:has-text(\"Créer l'opération\")").click();
  await dlg(page).locator("label:has-text(\"Code de l'opération\") input").fill("26-150");
  await dlg(page).locator("button:has-text('Créer')").last().click();
  await page.waitForSelector("text=Contrats d'honoraires");
  const opps = (await api(page, "GET", "/api/opportunities")).data.rows;
  const newPid = opps.find((o) => o.title.startsWith("Médiathèque")).project_id;
  const nf = (await api(page, "GET", `/api/projects/${newPid}/fees`)).data;
  const nph = (await api(page, "GET", `/api/projects/${newPid}/phases`)).data.phases.filter((x) => x.enabled).map((x) => x.code);
  check("Affaire gagnée → opération créée une fois : client, phases ESQ/APD/PRO, contrat brouillon 58 000 €", !!newPid && nph.join(",") === "ESQ,APD,PRO" && nf.contracts[0].initial_ht === 58000 && nf.contracts[0].status === "brouillon");
  await shot(page, "134_operation_issue_du_commercial");
  await page.goto(BASE + "#/parametres?onglet=facturation"); await page.reload();
  await page.waitForSelector("text=Facturation des honoraires");
  await shot(page, "135_parametres_facturation");
  await page.goto(BASE + "#/"); await page.reload();
  await page.waitForSelector("aside nav >> text=Gestion");
  const navTexts = await page.locator("aside nav a").allInnerTexts();
  check("Navigation : 6 rubriques (Accueil, Projets, Pilotage, Gestion, Équipe, Documents) + Administration", ["Accueil", "Projets", "Pilotage", "Gestion", "Équipe", "Documents", "Administration"].every((t) => navTexts.some((x) => x.trim() === t)), navTexts.join(" | "));
  await shot(page, "136_tableau_de_bord_erp");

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
