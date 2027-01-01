/**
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
const PORT = 29900 + Math.floor(Math.random() * 90);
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

async function main() {
  if (SHOTS) fs.mkdirSync(SHOTS, { recursive: true });
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "a41flux_"));
  const files = path.join(tmp, "in"); fs.mkdirSync(files);
  execFileSync(PY, ["-c", `
import sys
from pathlib import Path
from reportlab.pdfgen import canvas
from PIL import Image
d = Path(sys.argv[1])
def plan(name, lines):
    c = canvas.Canvas(str(d / name)); c.rect(60, 120, 470, 600); y = 760
    for l in lines:
        c.drawString(70, y, l); y -= 16
    c.save()
plan("PLN-RDC-A.pdf", ["PLAN DU REZ-DE-CHAUSSEE - INDICE A", "Sejour 32 m2", "Cuisine 12 m2", "Mur porteur 20 cm"])
plan("PLN-RDC-B.pdf", ["PLAN DU REZ-DE-CHAUSSEE - INDICE B", "Sejour 34 m2", "Cuisine 12 m2", "Mur porteur 20 cm", "Tremie escalier modifiee"])
plan("Note-calcul-BET.pdf", ["NOTE DE CALCUL PLANCHER", "Reponse au bordereau"])
Image.new("RGB", (320, 200), (160, 90, 80)).save(d / "Fissure-enduit.png")
Image.new("RGB", (320, 200), (90, 150, 100)).save(d / "Enduit-repris.png")
`, files]);

  server = spawn(PY, ["-m", "app"], { cwd: path.join(ROOT, "web/backend"), env: { ...process.env, ARCHIPEL_MODE: "server", ARCHIPEL_DATA_DIR: tmp, ARCHIPEL_PORT: String(PORT), ARCHIPEL_DATABASE_URL: "" }, stdio: "ignore" });
  for (let i = 0; i < 100 && !(await healthy()); i++) await sleep(200);
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: SHOTS ? 2 : 1, locale: "fr-FR", timezoneId: "Europe/Paris", acceptDownloads: true });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => { errors.push(e.message); console.log("PAGEERROR", e.message); });
  page.on("dialog", (d) => d.accept());
  await autoConfirm(page); // 1.12 : confirmation dans l'application

  // ---------------------------------------------------------- agence, collaborateur, opération, entreprise, plan
  await page.goto(BASE);
  await page.waitForSelector("text=Bienvenue dans Archipel41");
  await page.fill("input[placeholder='Atelier …']", "Atelier Flux");
  const inputs = page.locator("form input");
  await inputs.nth(3).fill("Claire Flux");
  await inputs.nth(4).fill("claire@atelier-flux.fr");
  await inputs.nth(5).fill(PASSWORD);
  await inputs.nth(6).fill(PASSWORD);
  await page.click("button:has-text(\"Créer l'agence et me connecter\")");
  await page.waitForSelector("text=/Bon(jour|soir) Claire/");
  const marc = (await api(page, "POST", "/api/users", { email: "marc@atelier-flux.fr", full_name: "Marc Lemaire", password: PASSWORD, role: "member" })).data;
  const p = (await api(page, "POST", "/api/projects", { code: "26-090", name: "Maison Flux (démo)" })).data;
  await api(page, "PUT", `/api/projects/${p.id}`, { team: [{ user_id: marc.id, role: "Architecte" }], version: p.version });
  const lot = (await api(page, "POST", "/api/lots", { project_id: p.id, code: "03", name: "Enduits" })).data;
  const co = (await api(page, "POST", "/api/companies", { name: "Façades Martin (démo)" })).data;
  const up = await upload(page, "/api/documents/upload", { project_id: p.id }, [fileOf(path.join(files, "PLN-RDC-A.pdf"), "application/pdf")]);
  const doc = up.data.documents[0];
  await api(page, "PUT", `/api/documents/${doc.id}`, { revision: "A", version: doc.version });
  await page.evaluate((id) => localStorage.setItem("a41.project", id), p.id);

  // ================================================================== A. TRANSMISSION
  await page.goto(BASE + `#/documents?doc=${doc.id}`); await page.reload();
  await page.waitForSelector("[role=dialog] >> text=PLN-RDC-A.pdf");
  await dlg(page).locator("button:has-text('Transmettre')").click();
  await page.waitForSelector("[role=dialog] >> text=Nouvelle transmission (bordereau)");
  let m = dlg(page);
  await m.locator("label:has-text('Objet') input").fill("Plan RDC pour vérification structure");
  await m.locator("label:has-text('Réponse attendue le') input").fill(new Date(Date.now() + 7 * 864e5).toISOString().slice(0, 10));
  await m.locator("select[aria-label='Motif']").first().selectOption("verification");
  await m.locator("label:has-text('Marc Lemaire') input[type=checkbox]").check();
  await m.locator("button:has-text('Destinataire externe')").click();
  await m.locator("input[placeholder='Nom *']").fill("BET Structure Ouest");
  await m.locator("input[placeholder='Organisation (MOA, BET…)']").fill("BET");
  await shot(page, "100_transmission_creation");
  await m.locator("button:has-text('Émettre')").click();
  await page.waitForSelector("text=Liens de consultation externes");
  const link = await page.locator("input[aria-label='Lien pour BET Structure Ouest']").inputValue();
  check("A. Bordereau émis : lien externe sécurisé affiché une seule fois", /#\/partage\/[A-Za-z0-9_-]{30,}/.test(link));
  check("A. Message honnête : aucun courriel envoyé par l'application", (await page.locator("text=Aucun courriel n'est envoyé").count()) > 0);
  await shot(page, "101_transmission_lien_externe");
  await dlg(page).locator("button:has-text('Terminé')").click();
  const trs = (await api(page, "GET", `/api/transmittals?box=envoyes&project_id=${p.id}`)).data;
  const tr = trs[0];
  check("A. Numéro unique de bordereau (BT-AAAA-NNNN)", tr && /^BT-\d{4}-\d{4}$/.test(tr.number), tr && tr.number);
  const docAfter = (await api(page, "GET", `/api/documents/${doc.id}`)).data;
  check("A. Statut du document mis à jour selon le motif (transmis pour vérification → « à vérifier »)", docAfter.status === "a_verifier", docAfter.status);

  // destinataire interne : notification + tâche de traitement
  const M = await loginContext(browser, "marc@atelier-flux.fr", p.id);
  const marcActs = (await api(M.page, "GET", "/api/actions?view=mes")).data;
  const marcNotifs = (await api(M.page, "GET", "/api/notifications")).data;
  check("A. Destinataire interne : tâche de traitement créée, reliée au bordereau", marcActs.some((a) => a.source_kind === "transmission" && a.source_id === tr.id));
  check("A. Destinataire interne : notification « action requise »", marcNotifs.items.some((n) => n.kind === "transmission" && n.level === "action"));
  await M.page.goto(BASE + `#/transmissions?bordereau=${tr.id}`);
  await M.page.waitForSelector("text=Votre traitement");
  await M.page.locator("button:has-text('Accuser réception')").click();
  await M.page.waitForTimeout(700);
  const rAck = (await api(M.page, "GET", `/api/transmittals/${tr.id}`)).data.recipients.find((r) => r.user_id === marc.id);
  check("A. Accusé de réception distinct de la validation (état « reçu », document non validé)", rAck.state === "recu" && !!rAck.ack_at
    && (await api(M.page, "GET", `/api/documents/${doc.id}`)).data.status !== "valide");

  // destinataire externe : portail sans compte
  const ext = await browser.newContext({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: SHOTS ? 2 : 1, locale: "fr-FR", acceptDownloads: true });
  const E = await ext.newPage();
  await E.goto(link);
  await E.waitForSelector("text=Plan RDC pour vérification structure");
  check("A. Portail externe : bordereau, documents (indice, version) et date de réponse visibles", (await E.locator("text=v1").count()) > 0 && (await E.locator("text=réponse attendue le").count()) > 0);
  check("A. Portail externe : aucune navigation de l'application, aucune donnée de session", (await E.locator("aside nav").count()) === 0 && !(await E.evaluate(() => localStorage.getItem("a41.token"))));
  const dl = E.waitForEvent("download");
  await E.locator("button:has-text('Télécharger')").first().click();
  check("A. Portail externe : téléchargement de la version transmise", !!(await dl).suggestedFilename());
  await E.locator("button:has-text('Accuser réception')").click();
  await E.waitForSelector("text=Accusé de réception enregistré");
  await shot(E, "102_portail_externe_bordereau");
  await E.locator("select").first().selectOption("precision");
  check("A. Demande de précision impossible sans message", await E.locator("button:has-text('Envoyer la réponse')").isDisabled());
  await E.locator("textarea").fill("Merci de préciser l'épaisseur du plancher haut et la position de la trémie.");
  await E.locator("button:has-text('Envoyer la réponse')").click();
  await E.waitForSelector("text=Votre réponse a été transmise");
  const trA = (await api(page, "GET", `/api/transmittals/${tr.id}`)).data;
  const extR = trA.recipients.find((r) => r.name === "BET Structure Ouest");
  check("A. Réponse externe enregistrée et tracée (précision demandée)", extR.state === "precision" && trA.history.some((h) => /Externe/.test(h.user || "") || /BET Structure/.test(h.summary || "")));

  // nouvelle version → envoi signalé comme portant sur une version remplacée
  await page.goto(BASE + `#/documents?doc=${doc.id}`); await page.reload();
  await page.waitForSelector("[role=dialog] >> text=PLN-RDC-A.pdf");
  await dlg(page).locator("input[type=file]").setInputFiles(path.join(files, "PLN-RDC-B.pdf"));
  await page.waitForSelector("text=Nouvelle version ajoutée", { timeout: 30000 });
  await page.waitForTimeout(600);
  await dlg(page).locator("button[role=tab]:has-text('Circulation')").click();
  await page.waitForSelector("text=Remplacée");
  check("A. Circulation : v1 « remplacée », v2 « en vigueur », indice incrémenté", (await dlg(page).locator("text=En vigueur").count()) > 0
    && (await api(page, "GET", `/api/documents/${doc.id}`)).data.revision === "B");
  check("A. Circulation : la transmission précédente est signalée comme portant sur une version remplacée", (await dlg(page).locator("text=version remplacée depuis").count()) > 0);
  await dlg(page).locator("button:has-text('Comparer à v1')").click();
  await page.waitForSelector("text=ligne(s) ajoutée(s)", { timeout: 15000 }).catch(() => {});
  check("A. Comparaison de versions (texte extrait)", (await dlg(page).locator("text=ligne(s) ajoutée(s)").count()) > 0);
  await shot(page, "103_document_circulation");
  const marcN2 = (await api(M.page, "GET", "/api/notifications")).data;
  check("A. Les destinataires précédents sont prévenus de la nouvelle version", marcN2.items.some((n) => n.kind === "nouvelle_version"));
  await page.goto(BASE + `#/transmissions?bordereau=${tr.id}`); await page.reload();
  await page.waitForSelector("text=document(s) remplacé(s) depuis l'envoi");
  check("A. Bordereau : document remplacé signalé", true);
  await shot(page, "104_transmission_detail");
  const pdf = page.waitForEvent("download");
  await dlg(page).locator("button:has-text('Bordereau PDF')").click();
  const pdfFile = await (await pdf).path();
  check("A. Bordereau PDF produit", fs.readFileSync(pdfFile).slice(0, 4).toString() === "%PDF");

  // ================================================================== E. ACCÈS EXTERNE (commentaires, isolement, révocation)
  await dlg(page).locator("button[role=tab]:has-text('Échanges')").click();
  await dlg(page).locator("textarea[aria-label='Nouveau commentaire']").fill("Interne : le BET est en retard sur ses notes, relancer vendredi.");
  await dlg(page).locator("button:has-text('Publier')").click();
  await page.waitForTimeout(600);
  await dlg(page).locator("textarea[aria-label='Nouveau commentaire']").fill("Épaisseur du plancher : 20 cm ; trémie inchangée (voir indice B).");
  await dlg(page).locator("label:has-text('Visible des intervenants externes') input").check();
  await dlg(page).locator("button:has-text('Publier')").click();
  await page.waitForTimeout(800);
  await E.reload();
  await E.waitForSelector("text=Messages de l'agence");
  const extText = await E.locator("main").textContent();
  check("E. Commentaire marqué « externe » visible de l'intervenant", extText.includes("Épaisseur du plancher : 20 cm"));
  check("E. Commentaire interne jamais visible de l'intervenant externe", !extText.includes("relancer vendredi"));
  const noAuth = await E.evaluate(async (id) => (await fetch(`/api/transmittals/${id}`)).status, tr.id);
  const noProj = await E.evaluate(async () => (await fetch(`/api/projects`)).status);
  check("E. Sans compte : aucune donnée de l'application accessible (401)", noAuth === 401 && noProj === 401, `${noAuth}/${noProj}`);
  const bad = await E.evaluate(async () => (await fetch(`/api/share/jeton-invente-0123456789abcdef`)).status);
  check("E. Jeton inventé refusé", bad === 404);
  await dlg(page).locator("button[role=tab]:has-text('Destinataires')").click();
  await dlg(page).locator("tr:has-text('BET Structure Ouest') button:has-text('Révoquer')").click();
  await page.waitForTimeout(800);
  await E.reload();
  await E.waitForSelector("text=révoqué");
  check("E. Lien révoqué : accès immédiatement refusé", true);
  await shot(E, "105_portail_lien_revoque");
  const audit = (await api(page, "GET", "/api/audit?limit=200")).data;
  const auditRows = Array.isArray(audit) ? audit : (audit.items || []);
  check("E. Consultations et réponses externes journalisées", auditRows.some((a) => (a.action || "").includes("externe")));

  // ================================================================== B. TÂCHE
  await page.goto(BASE + "#/taches"); await page.reload();
  await page.waitForSelector("text=Qui fait quoi");
  await page.locator("button:has-text('Nouvelle tâche')").click();
  m = dlg(page);
  await m.locator("label:has-text('Titre (objectif)') input").fill("Mettre à jour le carnet de détails façade");
  await m.locator("label:has-text('Responsable de l') select").selectOption(marc.id);
  await m.locator("label:has-text('Échéance') input").fill(new Date(Date.now() + 5 * 864e5).toISOString().slice(0, 10));
  await m.locator("label:has-text('Priorité') select").selectOption("haute");
  await shot(page, "106_tache_creation");
  await m.locator("button:has-text('Enregistrer')").click();
  await page.waitForSelector("[role=dialog] >> text=Mettre à jour le carnet de détails façade");
  const task = (await api(page, "GET", "/api/actions?view=toutes")).data.find((a) => a.title.startsWith("Mettre à jour le carnet"));
  check("B. Tâche créée : créateur, responsable distincts, validateur par défaut = créateur", task && task.creator_id !== task.responsible_id && task.responsible_id === marc.id);
  const mn = (await api(M.page, "GET", "/api/notifications")).data;
  check("B. Le responsable est notifié de l'attribution", mn.items.some((n) => n.kind === "tache_attribuee"));
  await M.page.goto(BASE + `#/taches?tache=${task.id}`); await M.page.reload();
  await M.page.waitForSelector("[role=dialog] >> text=Mettre à jour le carnet");
  await dlg(M.page).locator("button", { hasText: /^(Démarrer|Prendre en charge)$/ }).click();
  await M.page.waitForTimeout(700);
  await dlg(M.page).locator("button[role=tab]:has-text('Échanges')").click();
  await dlg(M.page).locator("textarea[aria-label='Nouveau commentaire']").fill("C'est fait je pense.");
  await dlg(M.page).locator("button:has-text('Publier')").click();
  await M.page.waitForTimeout(700);
  check("B. Un commentaire ne termine jamais une tâche", (await api(M.page, "GET", `/api/actions/${task.id}`)).data.status === "en_cours");
  await dlg(M.page).locator("button[role=tab]:has-text('Suivi')").click();
  check("B. Le responsable ne voit pas « Valider et clôturer »", (await dlg(M.page).locator("button:has-text('Valider et clôturer')").count()) === 0);
  await dlg(M.page).locator("textarea[aria-label='Motif']").fill("Détails D12 à D15 mis à jour, indice B.");
  await dlg(M.page).locator("button:has-text('Déclarer terminée')").click();
  await M.page.waitForTimeout(700);
  check("B. Déclarée terminée par le responsable → « à valider »", (await api(M.page, "GET", `/api/actions/${task.id}`)).data.status === "a_valider");
  const selfOk = await api(M.page, "POST", `/api/actions/${task.id}/transition`, { to: "accepter" });
  check("B. Le responsable ne peut pas valider son propre résultat (refus serveur)", selfOk.status === 403, String(selfOk.status));
  await page.goto(BASE + "#/taches"); await page.reload();
  await page.locator("button:has-text('À valider par moi')").click();
  await page.waitForSelector("text=Mettre à jour le carnet de détails façade");
  await shot(page, "107_taches_a_valider");
  await api(page, "POST", "/api/actions", { project_id: p.id, title: "Relancer le BET pour la note de calcul", responsible_id: marc.id, priority: "urgente" });
  await api(page, "POST", "/api/actions", { project_id: p.id, title: "Préparer le DCE lot 03" });
  await page.locator("button:has-text('Toutes les ouvertes')").click();
  await page.locator("button[title='Tableau']").click();
  await page.waitForTimeout(800);
  await shot(page, "108_taches_kanban");
  await page.locator("button[title='Liste']").click();
  await page.locator("button:has-text('À valider par moi')").click();
  await page.waitForTimeout(500);
  await page.locator("tr:has-text('Mettre à jour le carnet')").click();
  await page.waitForSelector("[role=dialog] >> text=Valider et clôturer");
  await dlg(page).locator("button:has-text('Valider et clôturer')").click();
  await page.waitForTimeout(800);
  const tDone = (await api(page, "GET", `/api/actions/${task.id}`)).data;
  check("B. Validée par le créateur : terminée, date et auteur de clôture tracés", tDone.status === "terminee" && !!tDone.closed_at && tDone.closed_by);
  check("B. Historique complet de la tâche", tDone.history.length >= 4, `${tDone.history.length} entrées`);

  // ================================================================== C. RÉSERVE
  await page.goto(BASE + "#/reserves"); await page.reload();
  await page.waitForSelector("text=constater, attribuer, vérifier");
  await page.locator("button:has-text('Nouveau constat')").click();
  m = dlg(page);
  await m.locator("label:has-text('Constat (titre)') input").fill("Fissure d'enduit façade nord");
  await m.locator("label:has-text('Description détaillée') textarea").fill("Fissure verticale d'environ 1,2 m sous la fenêtre F3.");
  await m.locator("label:has-text('Niveau') input").fill("R+1");
  await m.locator("label:has-text('Lot') select").selectOption(lot.id);
  await m.locator("label:has-text('Entreprise') select").selectOption(co.id);
  await m.locator("input[aria-label='Photographies']").setInputFiles(path.join(files, "Fissure-enduit.png"));
  await m.locator("select[aria-label='Plan']").selectOption(doc.id);
  await page.waitForSelector("[aria-label='Placer un repère page 1']", { timeout: 30000 });
  await page.locator("[aria-label='Placer un repère page 1']").click({ position: { x: 200, y: 150 } });
  await shot(page, "109_constat_creation_repere");
  await m.locator("button:has-text('Enregistrer')").click();
  await page.waitForSelector("[role=dialog] >> text=Fissure d'enduit façade nord");
  let obs = (await api(page, "GET", `/api/observations?project_id=${p.id}`)).data[0];
  check("C. Constat enregistré comme « observation » par défaut (pas de qualification automatique)", obs.kind === "observation");
  check("C. Repère sur plan avec version du plan", obs.anchor && obs.anchor.document_id === doc.id && obs.anchor.version_number === 2);
  check("C. Photo jointe (original conservé)", obs.photo_count === 1);
  await dlg(page).locator("button:has-text('Requalifier…')").click();
  m = dlg(page);
  await m.locator("label:has-text('Catégorie') select").selectOption("reserve");
  await m.locator("button:has-text('Requalifier')").click();
  await page.waitForTimeout(600);
  check("C. Requalification en réserve impossible sans justification",
    (await api(page, "GET", `/api/observations/${obs.id}`)).data.kind === "observation");
  await dlg(page).locator("label:has-text('Justification') textarea").fill("Défaut d'exécution constaté contradictoirement lors de la visite.");
  await dlg(page).locator("button:has-text('Requalifier')").click();
  await page.waitForTimeout(800);
  obs = (await api(page, "GET", `/api/observations/${obs.id}`)).data;
  check("C. Réserve qualifiée par décision justifiée et tracée", obs.kind === "reserve" && obs.events.some((e) => e.kind === "qualification"));
  await dlg(page).locator("button:has-text('Fermer')").click();
  await page.locator("select[aria-label='Entreprise du lien']").selectOption(co.id);
  await page.locator("button:has-text('Créer le lien')").click();
  await page.waitForSelector("input[aria-label=\"Lien de l'entreprise\"]");
  const coLink = await page.locator("input[aria-label=\"Lien de l'entreprise\"]").inputValue();
  await shot(page, "110_reserves_liste");
  const C2 = await ext.newPage();
  await C2.goto(coLink);
  await C2.waitForSelector("text=Fissure d'enduit façade nord");
  check("C. Espace entreprise : la réserve attribuée est visible, sans bouton de levée", (await C2.locator("button", { hasText: /lever/i }).count()) === 0);
  await C2.locator("button:has-text('Déclarer une correction')").click();
  await C2.locator("textarea[aria-label='Description de la correction']").fill("Enduit repris le 28/11, fissure ouverte et pontée.");
  await C2.locator("input[aria-label='Photos de la correction']").setInputFiles(path.join(files, "Enduit-repris.png"));
  await C2.locator("button:has-text('Déclarer la correction réalisée')").click();
  await C2.waitForSelector("text=elle sera vérifiée par la maîtrise d'œuvre");
  await shot(C2, "111_portail_entreprise_reserves");
  const forged = await C2.evaluate(async ({ id }) => (await fetch(`/api/observations/${id}/transition`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ to: "levee" }) })).status, { id: obs.id });
  check("C. L'entreprise ne peut jamais lever une réserve (refus serveur)", forged === 401, String(forged));
  obs = (await api(page, "GET", `/api/observations/${obs.id}`)).data;
  check("C. Correction déclarée par l'entreprise : « à vérifier », preuves jointes, événement externe tracé",
    obs.status === "correction_declaree" && obs.photo_count === 2 && obs.events.some((e) => e.external));
  check("C. La déclaration ne vaut pas levée", !["levee", "close"].includes(obs.status));
  await page.goto(BASE + `#/reserves?obs=${obs.id}`); await page.reload();
  await page.waitForSelector("[role=dialog] >> text=Vérifié : lever");
  await dlg(page).locator("textarea[aria-label=\"Commentaire de l'étape\"]").fill("Vérifié sur place, reprise conforme.");
  await dlg(page).locator("button:has-text('Vérifié : lever')").click();
  await page.waitForTimeout(800);
  obs = (await api(page, "GET", `/api/observations/${obs.id}`)).data;
  check("C. Levée par la maîtrise d'œuvre : vérificateur, date et résultat enregistrés", obs.status === "levee" && obs.verified_by && obs.verified_at && obs.verification_result === "acceptee");
  await dlg(page).locator("button[role=tab]:has-text('Historique')").click();
  await shot(page, "112_reserve_historique");
  await dlg(page).locator("button:has-text('Fermer')").click();
  const exp = page.waitForEvent("download");
  await page.locator("button:has-text('Rapport de levée')").click();
  const expFile = await (await exp).path();
  check("C. Rapport de levée PDF exporté", fs.readFileSync(expFile).slice(0, 4).toString() === "%PDF");

  // ================================================================== D. COMPTE RENDU
  await page.goto(BASE + "#/reunions"); await page.reload();
  await page.waitForSelector("text=Points de réunion, comptes rendus");
  await page.locator("button:has-text('Nouvelle réunion')").click();
  await dlg(page).locator("label:has-text('Titre') input").fill("Réunion de chantier n°12");
  await dlg(page).locator("button:has-text('Créer')").click();
  await page.waitForSelector("text=Réunion de chantier n°12");
  await page.locator("input[aria-label='Nouveau point']").fill("L'entreprise Façades Martin doit fournir la fiche technique de l'enduit avant le 10/12.");
  await page.locator("select[aria-label='Nature du point']").selectOption("action");
  await page.locator("button:has-text('Ajouter')").last().click();
  await page.waitForTimeout(600);
  await page.locator("input[aria-label='Nouveau point']").fill("Teinte des menuiseries à confirmer par le maître d'ouvrage.");
  await page.locator("select[aria-label='Nature du point']").selectOption("suivi");
  await page.locator("button:has-text('Ajouter')").last().click();
  await page.waitForTimeout(600);
  await page.locator("tr:has-text('fiche technique') button:has-text('Transformer')").click();
  await dlg(page).locator("label:has-text('Responsable') select").selectOption(marc.id);
  await dlg(page).locator("button:has-text('Transformer')").last().click();
  await page.waitForTimeout(800);
  check("D. Point transformé en tâche, lien vers l'origine conservé", (await page.locator("tr:has-text('fiche technique') >> text=Tâche :").count()) > 0);
  const acts = (await api(page, "GET", "/api/actions?view=toutes")).data;
  const fromMeeting = acts.find((a) => a.source_kind === "reunion");
  check("D. La tâche connaît son origine (point de réunion)", !!fromMeeting && /Réunion de chantier n°12/.test(fromMeeting.source_label || ""), fromMeeting && fromMeeting.source_label);
  await shot(page, "113_compte_rendu_points");
  await page.locator("button:has-text('Nouvelle réunion')").click();
  await dlg(page).locator("label:has-text('Titre') input").fill("Réunion de chantier n°13");
  await dlg(page).locator("label:has-text('Date') input").fill(new Date(Date.now() + 7 * 864e5).toISOString().slice(0, 10));
  await dlg(page).locator("button:has-text('Créer')").click();
  await page.waitForTimeout(900);
  await page.locator("button:has-text('Réunion de chantier n°13')").first().click();
  await page.waitForTimeout(500);
  await page.locator("button:has-text('Reporter les points non résolus')").click();
  await page.waitForSelector("text=reporté(s) depuis", { timeout: 10000 }).catch(() => {});
  const meets = (await api(page, "GET", `/api/meetings?project_id=${p.id}`)).data;
  const m13 = meets.find((x) => x.title === "Réunion de chantier n°13");
  const pts1 = (await api(page, "GET", `/api/meetings/${m13.id}/points`)).data.points;
  check("D. Points non résolus reportés avec leur origine", pts1.length === 2 && pts1.every((x) => x.origin_id), `${pts1.length} point(s)`);
  await page.locator("button:has-text('Reporter les points non résolus')").click();
  await page.waitForTimeout(900);
  const pts2 = (await api(page, "GET", `/api/meetings/${m13.id}/points`)).data.points;
  check("D. Report répété : aucun doublon", pts2.length === 2);
  await shot(page, "114_compte_rendu_report");

  // ---------------------------------------------------------- tableaux de bord, notifications, réglages
  await page.goto(BASE + "#/pilotage"); await page.reload();
  await page.waitForSelector("text='Par opération'");  // titre exact (le sous-titre contient « par opération »)
  await page.waitForSelector("td:has-text('26-090')");
  check("Pilotage : vue par opération et par collaborateur", (await page.locator("text=Par collaborateur").count()) > 0 && (await page.locator("td:has-text('26-090')").count()) > 0);
  await shot(page, "115_pilotage_agence");
  await page.goto(BASE + "#/"); await page.reload();
  // 1.10 (accueil synthétique) : la coordination est une vue détaillée, ouverte en un clic depuis l'accueil
  await page.locator("[data-bloc=coordination]").click();
  await page.waitForSelector("text=Coordination : à faire, à valider, en attente");
  check("Tableau de bord : bloc coordination accessible (vue détaillée, un clic)", true);
  await M.page.goto(BASE + "#/"); await M.page.reload();
  await M.page.getByRole("button", { name: /^Notifications/ }).click();
  await M.page.locator("button[role=tab]:has-text('Action requise')").click();
  await M.page.waitForTimeout(700);
  await shot(M.page, "116_notifications_niveaux");
  check("Notifications : filtre par niveau (action requise)", (await M.page.locator("text=Action").count()) > 0);
  await M.page.goto(BASE + "#/parametres?onglet=compte"); await M.page.reload();
  await M.page.waitForSelector("text=Mes notifications");
  await M.page.locator("label:has-text('Ne recevoir que les notifications qui demandent une action') input").click();
  await M.page.waitForTimeout(600);
  const prefs = (await api(M.page, "GET", "/api/notifications/preferences")).data;
  check("Préférences : « actions seulement » enregistré pour l'utilisateur", prefs.only_actions === true);
  await page.goto(BASE + "#/parametres?onglet=coordination"); await page.reload();
  await page.waitForSelector("text=Statuts des tâches");
  await page.locator("label:has-text('a_prendre') input").fill("À prendre en main");
  await page.locator("button:has-text('Enregistrer')").last().click();
  await page.waitForTimeout(700);
  const L = (await api(page, "GET", "/api/coordination/labels")).data;
  check("Réglages : libellés de statut personnalisables (code inchangé)", L.task_statuses.a_prendre === "À prendre en main");
  await shot(page, "117_reglages_coordination");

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
