/**
 * Audit 2026-11 — corrections vérifiées dans le navigateur :
 *  - une facture importée au comparateur n'est jamais un devis : orientation vers le suivi financier, écriture pré-remplie ;
 *  - une pièce de nature incertaine attend une décision humaine (exclue des comparaisons) ;
 *  - comparaison : points à éclaircir argumentés, versions des documents analysés, validation tracée ;
 *  - finances : rattachement au marché, contrôle des marchés et alertes ;
 *  - documents : corbeille et restauration ; historique filtré par criticité ; vue d'ensemble de l'opération ;
 *  - sécurité : images servies par jeton court, sessions, double authentification de bout en bout.
 *   node tests/e2e/audit.cjs [--shots dossier]
 */
const { autoConfirm } = require("./confirmer.cjs");
const { chromium } = require("playwright");
const { spawn, execFileSync } = require("child_process");
const path = require("path");
const fs = require("fs");
const os = require("os");
const crypto = require("crypto");

const ROOT = path.resolve(__dirname, "../..");
const PY = process.env.ARCHIPEL_PYTHON || path.join(ROOT, ".venv/bin/python");
const PORT = 29500 + Math.floor(Math.random() * 400);
const BASE = `http://127.0.0.1:${PORT}/`;
const SHOTS = process.argv.includes("--shots") ? path.resolve(process.argv[process.argv.indexOf("--shots") + 1]) : null;
const PASSWORD = "Agence#2026secure";
const EMAIL = "claire@atelier-audit.fr";
const DEMO = path.join(ROOT, "database/seeds/demo_files");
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
async function healthy() {
  try { return (await fetch(BASE + "api/health")).ok; } catch { return false; }
}
/** Code TOTP (RFC 6238) calculé comme le ferait une application d'authentification. */
function totp(secret, offset = 0) {
  const alpha = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  let bits = "";
  for (const c of secret.replace(/\s/g, "").toUpperCase()) bits += alpha.indexOf(c).toString(2).padStart(5, "0");
  const key = Buffer.from(bits.match(/.{8}/g).map((b) => parseInt(b, 2)));
  const counter = Math.floor(Date.now() / 1000 / 30) + offset;
  const msg = Buffer.alloc(8); msg.writeBigUInt64BE(BigInt(counter));
  const h = crypto.createHmac("sha1", key).update(msg).digest();
  const o = h[h.length - 1] & 0xf;
  return String((h.readUInt32BE(o) & 0x7fffffff) % 1e6).padStart(6, "0");
}
const file = (dir, name) => ({ name, mimeType: name.endsWith(".pdf") ? "application/pdf" : "image/png", buffer: fs.readFileSync(path.join(dir, name)) });

async function main() {
  if (SHOTS) fs.mkdirSync(SHOTS, { recursive: true });
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "a41audit_"));
  const files = path.join(tmp, "in"); fs.mkdirSync(files);
  execFileSync(PY, ["-c", `
import sys, shutil
from pathlib import Path
from reportlab.pdfgen import canvas
from PIL import Image
d = Path(sys.argv[1]); demo = Path(sys.argv[2])
def pdf(name, lines):
    c = canvas.Canvas(str(d / name)); y = 800
    for l in lines:
        c.drawString(40, y, l); y -= 16
    c.save()
pdf("F-2026-014.pdf", ["SARL BATI TEST", "FACTURE N° F-2026-014", "Date : 12/03/2026", "Echeance : 12/04/2026",
    "Maconnerie 10 m2 100,00 1 000,00", "Total HT 1 000,00", "TVA 20 % 200,00", "Net a payer TTC 1 200,00"])
pdf("Piece-scannee.pdf", ["Compte rendu de reunion de chantier n°12", "Presents : MOA, MOE, entreprises", "Avancement conforme"])
shutil.copy(demo / "Devis_BatiOuest_Lot02_GrosOeuvre.pdf", d / "Devis_BatiOuest.pdf")
shutil.copy(demo / "Devis_Durand_Lot02_GrosOeuvre.pdf", d / "Devis_Durand.pdf")
Image.new("RGB", (320, 200), (90, 120, 100)).save(d / "Photo chantier.png")
`, files, DEMO]);

  server = spawn(PY, ["-m", "app"], { cwd: path.join(ROOT, "web/backend"), env: { ...process.env, ARCHIPEL_MODE: "server", ARCHIPEL_DATA_DIR: tmp, ARCHIPEL_PORT: String(PORT), ARCHIPEL_DATABASE_URL: "" }, stdio: "ignore" });
  for (let i = 0; i < 100 && !(await healthy()); i++) await sleep(200);
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: SHOTS ? 2 : 1, locale: "fr-FR", timezoneId: "Europe/Paris" });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => { errors.push(e.message); if (process.env.A41_STACK) console.log("STACK", e.stack); });
  page.on("dialog", (d) => d.accept());
  await autoConfirm(page); // 1.12 : confirmation dans l'application

  await page.goto(BASE);
  await page.waitForSelector("text=Bienvenue dans Archipel41");
  await page.fill("input[placeholder='Atelier …']", "Atelier Audit");
  const inputs = page.locator("form input");
  await inputs.nth(3).fill("Claire Audit");
  await inputs.nth(4).fill(EMAIL);
  await inputs.nth(5).fill(PASSWORD);
  await inputs.nth(6).fill(PASSWORD);
  await page.click("button:has-text(\"Créer l'agence et me connecter\")");
  await page.waitForSelector("text=/Bon(jour|soir) Claire/");
  const p = (await api(page, "POST", "/api/projects", { code: "26-077", name: "Réhabilitation – audit (démo)" })).data;
  const lot = (await api(page, "POST", "/api/lots", { project_id: p.id, code: "02", name: "Gros œuvre" })).data;
  await page.evaluate((id) => localStorage.setItem("a41.project", id), p.id);

  // ---------------------------------------------------------- import : devis, facture, pièce incertaine
  await page.goto(BASE + "#/devis"); await page.reload();
  await page.waitForSelector("text=Importer des devis");
  await page.locator("label:has-text('Lot concerné') select").selectOption(lot.id).catch(() => {});
  await page.setInputFiles("input[type=file]", [file(files, "Devis_BatiOuest.pdf"), file(files, "Devis_Durand.pdf"), file(files, "F-2026-014.pdf"), file(files, "Piece-scannee.pdf")]);
  await page.waitForSelector("text=orientée(s) vers le suivi financier", { timeout: 120000 });
  const banner = await page.locator("text=il n'entre pas dans la comparaison").first().textContent().catch(() => "");
  check("Facture identifiée à l'import et orientée vers le suivi financier (jamais un devis)", /facture/.test(banner), banner.slice(0, 90));
  const quotes = (await api(page, "GET", `/api/quotes?project_id=${p.id}`)).data;
  check("Seules les offres deviennent des devis (3 pièces : 2 devis + 1 à classer)", quotes.length === 3 && quotes.filter((q) => q.doc_kind === "devis").length === 2 && quotes.some((q) => q.doc_kind === "a_classer"));
  const pending = quotes.find((q) => q.doc_kind === "a_classer");
  check("Pièce incertaine : case de comparaison désactivée", await page.locator("tr:has-text('À classer') input[type=checkbox]").isDisabled());
  await shot(page, "90_import_facture_orientee");

  // ---------------------------------------------------------- écriture financière pré-remplie
  await page.locator("button:has-text(\"Préparer l'écriture financière\")").click();
  await page.waitForSelector("[role=dialog] >> text=Nouvelle écriture");
  const ht = await page.locator("[role=dialog] label:has-text('Montant HT') input").inputValue();
  const ref = await page.locator("[role=dialog] label:has-text('Référence') input").inputValue();
  check("Écriture pré-remplie depuis la facture (montant et référence lus, à valider)", /1\s?000/.test(ht) && ref.includes("F-2026-014"), `${ht} · ${ref}`);
  await page.locator("[role=dialog] label:has-text('Libellé') input").fill("Facture F-2026-014");
  await page.locator("[role=dialog] button:has-text('Enregistrer')").click();
  await page.waitForTimeout(900);
  const entries = (await api(page, "GET", `/api/finance-entries?project_id=${p.id}`)).data;
  check("Écriture enregistrée avec sa pièce justificative", entries.length === 1 && entries[0].kind === "facture" && !!entries[0].document_id);

  // ---------------------------------------------------------- décision humaine sur la nature
  await page.goto(BASE + `#/devis/${pending.id}`);
  await page.waitForSelector("text=Nature de la pièce à confirmer");
  check("Validation du devis impossible tant que la nature n'est pas confirmée", await page.locator("button:has-text('Valider')").first().isDisabled());
  await shot(page, "91_nature_a_confirmer");
  await page.locator("label:has-text('Nature de la pièce') select").selectOption("devis");
  await page.locator("input[placeholder^='Ex. devis manuscrit']").fill("devis manuscrit de l'entreprise");
  await page.locator("button:has-text('Confirmer la nature')").click();
  await page.waitForTimeout(1000);
  const q2 = (await api(page, "GET", `/api/quotes/${pending.id}`)).data;
  check("Nature confirmée et tracée", q2.doc_kind === "devis" && q2.classification.validated_by);

  // ---------------------------------------------------------- comparaison : points à éclaircir, sources, validation
  const two = quotes.filter((q) => q.doc_kind === "devis").map((q) => q.id);
  const cmp = (await api(page, "POST", "/api/comparisons", { project_id: p.id, quote_ids: two })).data;
  await page.goto(BASE + `#/comparatifs/${cmp.id}`);
  await page.waitForSelector("text=Provisoire");
  await page.locator("button[role=tab]:has-text('Points à éclaircir')").click();
  await page.waitForTimeout(500);
  const recRows = await page.locator("table tbody tr").count();
  const recText = await page.locator("table").first().textContent();
  check("Points à éclaircir argumentés (constat, source, incidence, action, confiance)", recRows >= 3 && /Demander|Vérifier|Clarifier/.test(recText), `${recRows} point(s)`);
  await shot(page, "92_comparaison_points_a_eclaircir");
  await page.locator("button[role=tab]:has-text('Documents analysés')").click();
  await page.waitForTimeout(400);
  check("Versions des documents analysés affichées", (await page.locator("td:has-text('v1')").count()) === 2);
  await page.locator("button:has-text(\"Valider l'analyse\")").click();
  await page.waitForSelector("text=Ce n'est pas l'attribution du marché");
  await page.locator("[role=dialog] textarea").fill("Analyse relue en réunion MOE");
  await page.locator("[role=dialog] button:has-text('Valider')").last().click();
  await page.waitForSelector("text=Validée par Claire Audit", { timeout: 10000 }).catch(() => {});
  check("Analyse validée : auteur et date affichés", (await page.locator("text=Validée par Claire Audit").count()) > 0);
  await shot(page, "93_comparaison_validee");

  // ---------------------------------------------------------- finances : marché, rattachement, contrôle
  const m = (await api(page, "POST", "/api/finance-entries", { project_id: p.id, lot_id: lot.id, kind: "marche", label: "Marché lot 02", entry_date: "2026-02-01", amount_ht: 800 })).data;
  await page.goto(BASE + "#/finances"); await page.reload();
  await page.waitForSelector("text=Marchés et contrôles");
  await page.locator("button[role=tab]:has-text('Écritures')").click();
  await page.locator("tr:has-text('Facture F-2026-014')").click();
  await page.waitForSelector("[role=dialog]");
  await page.locator("[role=dialog] label:has-text('Marché ou bon de commande') select").selectOption(m.id);
  await page.locator("[role=dialog] button:has-text('Enregistrer')").click();
  await page.waitForTimeout(900);
  await page.locator("button[role=tab]:has-text('Marchés et contrôles')").click();
  await page.waitForSelector("text=Alertes du circuit financier");
  const ctl = await page.locator("main").textContent();
  check("Contrôle des marchés : dépassement signalé sans blocage", ctl.includes("Marché lot 02") && /supérieur\s+au montant contractuel/.test(ctl));
  await shot(page, "94_finances_marches_controles");

  // ---------------------------------------------------------- documents : corbeille, restauration ; photo servie par jeton court
  await page.goto(BASE + "#/documents"); await page.reload();
  await page.waitForSelector("text=Arborescence du projet");
  await page.setInputFiles("input[aria-label='Fichiers à importer']", [file(files, "Photo chantier.png")]);
  await page.waitForSelector("text=document(s) importé(s)", { timeout: 60000 });
  await page.waitForTimeout(800);
  await page.locator("tr:has-text('Photo chantier.png') button[data-action=ouvrir]").first().click();
  await page.waitForSelector("[role=dialog]");
  await page.locator("[data-testid=doc-plus]").click();   // 1.10 lot 3 : suppression dans « Plus »
  await page.getByRole("menuitem", { name: "Supprimer (mettre à la corbeille)" }).click();
  await page.waitForTimeout(800);
  await page.locator("button[role=tab]:has-text('Corbeille')").click();
  await page.waitForSelector("text=Photo chantier.png");
  await shot(page, "95_documents_corbeille");
  await page.locator("tr:has-text('Photo chantier.png') button:has-text('Restaurer')").click();
  await page.waitForTimeout(900);
  check("Document restauré depuis la corbeille", (await page.locator("text=La corbeille est vide").count()) === 1);
  await page.goto(BASE + "#/terrain"); await page.reload();
  await page.locator("button[role=tab]:has-text('Fiche terrain')").click();
  await page.waitForSelector("text=Photographies du site");
  await page.locator("text=Photographies du site").scrollIntoViewIfNeeded();
  await page.waitForTimeout(2500);
  const img = await page.evaluate(() => { const i = [...document.images].find((x) => x.src.includes("/download?inline=true")); return i ? { w: i.naturalWidth, src: i.src } : null; });
  const tok = (await page.evaluate(() => localStorage.getItem("a41.token"))) || "";
  check("Photo affichée via un jeton court, jamais le jeton de session dans l'adresse", !!img && img.w > 0 && !img.src.includes(tok) && img.src.includes("token="), img ? `${img.w}px` : "aucune image");

  // ---------------------------------------------------------- historique, vue d'ensemble
  await page.goto(BASE + "#/historique"); await page.reload();
  await page.waitForSelector("text=Journal d'activité");
  await page.locator("select[aria-label='Criticité']").selectOption("sensible");
  await page.waitForTimeout(1000);
  const hist = await page.locator("main").textContent();
  check("Historique filtré par criticité (validation, nature, restauration)", /Validation/.test(hist) && /Nature de pièce|Restauration/.test(hist));
  await page.goto(BASE + `#/projets/${p.id}`);
  await page.waitForSelector("text=Actions en attente");
  const ov = await page.locator("main").textContent();
  check("Vue d'ensemble de l'opération : lots, marché, alertes", ov.includes("Lot 02") && ov.includes("Alertes financières"));
  await shot(page, "96_vue_ensemble_operation");

  // ---------------------------------------------------------- sessions et double authentification
  await page.goto(BASE + "#/parametres?onglet=compte"); await page.reload();
  await page.locator("button[role=tab]:has-text('Mon compte')").click().catch(() => {});
  await page.waitForSelector("text=Mes sessions");
  await page.waitForSelector("text=Session en cours", { timeout: 15000 }).catch(() => {}); // la liste se charge après le titre
  const nCur = await page.locator("text=Session en cours").count();
  check("Sessions listées (session en cours identifiée)", nCur === 1, `${nCur} mention(s)`);
  await page.locator("button:has-text('Configurer')").click();
  await page.waitForSelector("text=ajoutez un compte avec cette clé");
  const secret = (await page.locator(".font-mono.select-all").textContent()).replace(/\s/g, "");
  await page.locator("input[aria-label='Code de confirmation']").fill(totp(secret));
  await page.locator("button:has-text('Activer')").click();
  await page.waitForSelector("text=Un code à 6 chiffres vous est demandé");
  await shot(page, "97_double_authentification");
  await page.evaluate(() => { localStorage.removeItem("a41.token"); });
  await page.goto(BASE); await page.reload();
  await page.waitForSelector("text=Connexion");
  await page.locator("button[role=tab]:has-text('Administrateur')").click();
  await page.fill("input[type=email]", EMAIL);
  await page.fill("input[type=password]", PASSWORD);
  await page.locator("form button.btn-primary").click();
  await page.waitForSelector("input[aria-label='Code de double authentification']");
  check("Connexion : code de double authentification demandé", true);
  await page.locator("input[aria-label='Code de double authentification']").fill(totp(secret, 1));
  await page.locator("form button.btn-primary").click();
  await page.waitForSelector("text=/Bon(jour|soir) Claire/", { timeout: 15000 }).catch(() => {});
  check("Connexion réussie avec le code", (await page.locator("text=/Bon(jour|soir) Claire/").count()) > 0);

  check("Moteur toujours disponible", await healthy());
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
