/**
 * Phase 6 — rapports de l'analyse des marchés, dans le navigateur :
 *  - la page Rapports propose les cinq rapports (général, lot, technique, synthèse, courriers) ;
 *  - un rapport de lot attend le projet puis le lot (bouton inactif, consigne visible) ;
 *  - le rapport général du jeu fictif est généré et téléchargé : 17 parties, numéros d'observation cités ;
 *  - un numéro du PDF est cliquable : son lien ouvre l'application sur CETTE observation ;
 *  - les courriers : un par entreprise, ou celui d'une seule entreprise choisie dans la liste ;
 *  - les rapports générés sont listés ; aucune erreur JavaScript.
 *   node tests/e2e/rapports.cjs [--shots dossier]
 */
const { chromium } = require("playwright");
const { spawn, execFileSync } = require("child_process");
const path = require("path");
const fs = require("fs");
const os = require("os");

const ROOT = path.resolve(__dirname, "../..");
const PY = process.env.ARCHIPEL_PYTHON || path.join(ROOT, ".venv/bin/python");
const PORT = 29600 + Math.floor(Math.random() * 300);
const BASE = `http://127.0.0.1:${PORT}/`;
const SHOTS = process.argv.includes("--shots") ? path.resolve(process.argv[process.argv.indexOf("--shots") + 1]) : null;
const EMAIL = "recette@atelier-rapports.fr";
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
  await page.waitForTimeout(400);
  await page.screenshot({ path: path.join(SHOTS, name + ".png") });
}
async function healthy() {
  try { return (await fetch(BASE + "api/health")).ok; } catch { return false; }
}
// lecture d'un fichier téléchargé, en Python (pypdf, python-docx) : texte, numéros, liens
function lire(file) {
  const out = execFileSync(PY, ["-c", `
import sys, json, re
f = sys.argv[1]
if f.endswith(".pdf"):
    from pypdf import PdfReader
    r = PdfReader(f)
    t = "\\n".join(p.extract_text() or "" for p in r.pages)
    liens = [ (a.get_object().get("/A") or {}).get("/URI") for p in r.pages for a in (p.get("/Annots") or []) ]
    print(json.dumps({"pages": len(r.pages), "texte": t, "liens": [x for x in liens if x]}))
else:
    from docx import Document
    d = Document(f)
    print(json.dumps({"texte": "\\n".join(p.text for p in d.paragraphs), "liens": []}))
`, file], { encoding: "utf-8", maxBuffer: 64 * 1024 * 1024 });
  return JSON.parse(out);
}

async function generer(page, dir) {
  const [dl] = await Promise.all([page.waitForEvent("download", { timeout: 180000 }), page.getByRole("button", { name: /Générer et télécharger/ }).click()]);
  const f = path.join(dir, await dl.suggestedFilename());
  await dl.saveAs(f);
  return f;
}

async function main() {
  if (SHOTS) fs.mkdirSync(SHOTS, { recursive: true });
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "a41rap_"));
  server = spawn(PY, ["-m", "app"], { cwd: path.join(ROOT, "web/backend"), env: { ...process.env, ARCHIPEL_MODE: "server", ARCHIPEL_DATA_DIR: tmp, ARCHIPEL_PORT: String(PORT), ARCHIPEL_DATABASE_URL: "" }, stdio: "ignore" });
  for (let i = 0; i < 150 && !(await healthy()); i++) await sleep(200);
  const load = execFileSync(PY, ["-c", `
import sys, json, httpx
from pathlib import Path
sys.path[:0] = [sys.argv[2] + "/database/seeds"]
from charger_jeu_analyse_marches import charger
from jeu_analyse_marches import generate
base, d = sys.argv[1], Path(sys.argv[3]); generate(d)
with httpx.Client(base_url=base, timeout=900) as c:
    c.post("/api/setup", json={"agency_name": "Atelier Rapports", "admin_email": "${EMAIL}", "admin_name": "Claire Recette",
                               "admin_password": "${PASSWORD}"}).raise_for_status()
    h = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"email": "${EMAIL}", "password": "${PASSWORD}"}).json()["token"]}
    rep = charger(c, h, d)
    for o in rep["offres"]:
        if o["kind_attendu"] == "situation":
            c.post(f"/api/quotes/{o['quote_id']}/classify", json={"doc_kind": "situation"}, headers=h).raise_for_status()
    for code, lid in sorted(rep["lots"].items()):
        c.post("/api/comparisons", json={"project_id": rep["project_id"], "lot_id": lid}, headers=h)
    c.post("/api/analysis/proposer", json={"project_id": rep["project_id"]}, headers=h).raise_for_status()
    p = c.get(f"/api/projects/{rep['project_id']}", headers=h).json()
    print(json.dumps({"pid": rep["project_id"], "projet": f"{p['code']} – {p['name']}"}))
`, BASE.replace(/\/$/, ""), ROOT, path.join(tmp, "jeu")], { encoding: "utf-8", timeout: 900000 });
  const { pid, projet } = JSON.parse(load.trim().split("\n").pop());
  const dl = path.join(tmp, "telechargements"); fs.mkdirSync(dl);

  // locale UTF-8 : sans elle, Chromium renomme « download » un fichier dont le nom porte un accent (Plâtrerie…)
  const browser = await chromium.launch({ env: { ...process.env, LANG: "C.UTF-8", LC_ALL: "C.UTF-8" } });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: SHOTS ? 2 : 1, locale: "fr-FR", timezoneId: "Europe/Paris", acceptDownloads: true });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) errors.push(m.text()); });
  await page.goto(BASE);
  await page.getByLabel("Adresse e-mail").fill(EMAIL);
  await page.locator("input[type=password]").fill(PASSWORD);
  await page.getByRole("button", { name: "Se connecter" }).click();
  await page.waitForSelector("text=/Bon(jour|soir) Claire/");
  await page.goto(BASE + "#/rapports"); await page.waitForSelector("text=Paramètres du rapport");
  const cartes = ["Rapport général d'analyse des offres", "Rapport d'analyse d'un lot", "Rapport technique d'un lot", "Synthèse pour le maître d'ouvrage", "Courriers de questions aux entreprises"];
  check("Page Rapports : les cinq rapports de l'analyse des marchés sont proposés", (await Promise.all(cartes.map((c) => page.getByRole("button", { name: new RegExp(c.replace(/'/g, ".")) }).isVisible()))).every(Boolean));
  // champs du panneau « Paramètres du rapport » (Field : <label><span class="label">Projet</span><select/></label>)
  const champ = (nom) => page.locator("label").filter({ has: page.locator(`span.label:text-is("${nom}")`) }).locator("select");
  const projetSel = champ("Projet");
  const bouton = page.getByRole("button", { name: /Générer et télécharger/ });

  // ---------------------------------------------------------- rapport d'un lot : projet puis lot
  await page.getByRole("button", { name: /Rapport technique d.un lot/ }).click();
  await projetSel.selectOption(""); await page.waitForTimeout(300);
  check("Rapport de lot sans projet : bouton inactif et consigne « Choisissez d'abord le projet »", await bouton.isDisabled() && await page.getByText("Choisissez d'abord le projet.").isVisible());
  await projetSel.selectOption({ label: projet }); await page.waitForTimeout(600);
  const lotSel = champ("Lot");
  const lots = await lotSel.locator("option").allInnerTexts();
  check("Le projet choisi, ses lots sont proposés", lots.some((x) => /Lot 05/.test(x)), `${lots.length - 1} lots`);
  check("Lot non choisi : bouton toujours inactif", await bouton.isDisabled());
  await lotSel.selectOption({ label: lots.find((x) => /Lot 05/.test(x)) });
  await shot(page, "p6_01_technique_lot");
  const ft = await generer(page, dl);
  const t = lire(ft);
  check("Rapport technique du lot 05 téléchargé : 18 parties, CCTP confronté", [...Array(18).keys()].every((i) => new RegExp(`^${i + 1}\\. `, "m").test(t.texte)) && /5\.1/.test(t.texte), path.basename(ft));

  // ---------------------------------------------------------- rapport général : 17 parties, numéros cliquables
  await page.getByRole("button", { name: /Rapport général d.analyse des offres/ }).click();
  await projetSel.selectOption({ label: projet });
  await champ("Format").selectOption("pdf");
  const fg = await generer(page, dl);
  const g = lire(fg);
  const refs = [...new Set(g.texte.match(/A41-OBS-[0-9A-F]{8}/g) || [])];
  check("Rapport général téléchargé : 17 parties dans l'ordre du cahier des charges", [...Array(17).keys()].every((i) => new RegExp(`^${i + 1}\\. `, "m").test(g.texte)), `${g.pages} pages`);
  check("Numéros d'observation cités, chacun avec un lien", refs.length >= 20 && g.liens.filter((u) => u.includes("#/devis?obs=")).length >= refs.length, `${refs.length} numéros`);
  const lien = g.liens.find((u) => u.includes("#/devis?obs="));
  const oid = lien.split("obs=")[1].split("&")[0];
  await page.evaluate(() => localStorage.removeItem("a41.project"));  // aucun projet actif : le lien doit suffire
  await shot(page, "p6_02_general");
  await page.goto(lien); await page.waitForTimeout(1800);
  const courant = await page.locator("[data-obs-list] button[aria-current=true]").getAttribute("data-obs-id").catch(() => null);
  check("Lien d'un numéro du PDF : l'application s'ouvre sur cette observation", courant === oid);
  await shot(page, "p6_03_lien_observation");

  // ---------------------------------------------------------- courriers : tous, ou une entreprise
  await page.goto(BASE + "#/rapports"); await page.waitForSelector("text=Paramètres du rapport");
  await page.getByRole("button", { name: /Courriers de questions/ }).click();
  await projetSel.selectOption({ label: projet }); await page.waitForTimeout(600);
  await champ("Format").selectOption("docx");
  const ents = await champ("Entreprise").locator("option").allInnerTexts();
  check("Courriers : la liste des entreprises consultées est proposée, « toutes » par défaut", ents.length > 5 && /Toutes/.test(ents[0]));
  const fc = await generer(page, dl);
  const c = lire(fc);
  const nb = (c.texte.match(/^Objet : demande de précisions/gm) || []).length;
  check("Courriers Word : un par entreprise interrogée", nb >= 3, `${nb} courriers`);
  await champ("Entreprise").selectOption({ label: "SARL Cloisons Modernes" });
  await shot(page, "p6_04_courrier");
  const f1 = await generer(page, dl);
  const c1 = lire(f1);
  check("Courrier d'une seule entreprise : un courrier, ses lots, les références des observations", (c1.texte.match(/^Objet : demande de précisions/gm) || []).length === 1
    && /Lot 05/.test(c1.texte) && /réf\. A41-OBS-/.test(c1.texte));

  // ---------------------------------------------------------- synthèse et liste
  await page.getByRole("button", { name: /Synthèse pour le maître/ }).click();
  await champ("Format").selectOption("xlsx");
  const fs_ = await generer(page, dl);
  check("Synthèse pour le maître d'ouvrage en Excel téléchargée", fs.statSync(fs_).size > 10000 && fs_.endsWith(".xlsx"));
  await page.waitForTimeout(800);
  const lignes = await page.locator("table.table tbody tr").count();
  check("Rapports générés listés et téléchargeables", lignes >= 5, `${lignes} rapports`);
  await shot(page, "p6_05_liste");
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
