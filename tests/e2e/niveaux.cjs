/**
 * Phase 7 — trois niveaux d'analyse et scénarios, dans le navigateur (cas fictif « isolation à 65 / 78 / 85 €/m² ») :
 *  - onglet « Trois niveaux » : sans lot, consigne et choix du lot ; vue 4 par défaut avec la synthèse attendue ;
 *  - une phrase de la synthèse montre ses fondements ; un fondement ouvre son niveau (vue 2) sans perdre le lot ;
 *  - la source d'un élément mène à la ligne exacte de l'offre, mise en évidence dans la fiche du devis ;
 *  - retour arrière : même onglet, même lot, même vue, même élément ;
 *  - vue 2 : prestations implicites et matrice des interfaces ; vue 3 : prix annoncé / coût estimé / coût potentiel, risques ;
 *  - onglet « Scénarios » : trois scénarios livrés d'office ; création d'un scénario (changer d'entreprise, hausse de 5 %),
 *    aperçu sans enregistrement, enregistrement, comparaison de deux scénarios ; aucune erreur JavaScript.
 *   node tests/e2e/niveaux.cjs [--shots dossier]
 */
const { chromium } = require("playwright");
const { spawn, execFileSync } = require("child_process");
const path = require("path");
const fs = require("fs");
const os = require("os");

const ROOT = path.resolve(__dirname, "../..");
const PY = process.env.ARCHIPEL_PYTHON || path.join(ROOT, ".venv/bin/python");
const PORT = 29900 + Math.floor(Math.random() * 300);
const BASE = `http://127.0.0.1:${PORT}/`;
const SHOTS = process.argv.includes("--shots") ? path.resolve(process.argv[process.argv.indexOf("--shots") + 1]) : null;
const EMAIL = "recette@atelier-niveaux.fr";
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
  await page.screenshot({ path: path.join(SHOTS, name + ".png"), fullPage: true });
}
async function healthy() {
  try { return (await fetch(BASE + "api/health")).ok; } catch { return false; }
}

async function main() {
  if (SHOTS) fs.mkdirSync(SHOTS, { recursive: true });
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "a41niv_"));
  server = spawn(PY, ["-m", "app"], { cwd: path.join(ROOT, "web/backend"), env: { ...process.env, ARCHIPEL_MODE: "server", ARCHIPEL_DATA_DIR: tmp, ARCHIPEL_PORT: String(PORT), ARCHIPEL_DATABASE_URL: "" }, stdio: "ignore" });
  for (let i = 0; i < 150 && !(await healthy()); i++) await sleep(200);
  const load = execFileSync(PY, ["-c", `
import sys, json, httpx
from pathlib import Path
sys.path[:0] = [sys.argv[2] + "/database/seeds"]
from cas_isolation_65_78_85 import generate
base, d = sys.argv[1], Path(sys.argv[3]); m = generate(d)
with httpx.Client(base_url=base, timeout=900) as c:
    c.post("/api/setup", json={"agency_name": "Atelier Niveaux", "admin_email": "${EMAIL}", "admin_name": "Claire Recette",
                               "admin_password": "${PASSWORD}"}).raise_for_status()
    h = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"email": "${EMAIL}", "password": "${PASSWORD}"}).json()["token"]}
    pid = c.post("/api/projects", json={"code": "ISO", "name": "Cas isolation 65-78-85 (fictif)"}, headers=h).json()["id"]
    lots = {}
    for lt in m["lots"]:
        lots[lt["code"]] = c.post("/api/lots", json={"project_id": pid, "code": lt["code"], "name": lt["name"], "budget": lt["budget"]}, headers=h).json()["id"]
        with open(d / lt["cctp"], "rb") as f:
            c.post("/api/cctp/import", files={"file": (lt["cctp"], f.read())}, data={"project_id": pid, "lot_id": lots[lt["code"]]}, headers=h).raise_for_status()
    for p in m["pieces"]:
        c.post("/api/companies", json={"name": p["entreprise"], "siret": p["siret"]}, headers=h).raise_for_status()
        with open(d / p["fichier"], "rb") as f:
            c.post("/api/quotes/import", files={"files": (p["fichier"], f.read())}, data={"project_id": pid, "lot_id": lots[p["lot"]]}, headers=h).raise_for_status()
    for lid in lots.values():
        c.post("/api/comparisons", json={"project_id": pid, "lot_id": lid}, headers=h).raise_for_status()
    print(json.dumps({"pid": pid, "lot05": lots["05"]}))
`, BASE.replace(/\/$/, ""), ROOT, path.join(tmp, "cas")], { encoding: "utf-8", timeout: 900000 });
  const { pid } = JSON.parse(load.trim().split("\n").pop());

  const browser = await chromium.launch({ env: { ...process.env, LANG: "C.UTF-8", LC_ALL: "C.UTF-8" } });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: SHOTS ? 2 : 1, locale: "fr-FR", timezoneId: "Europe/Paris" });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) errors.push(m.text()); });
  await page.goto(BASE);
  await page.getByLabel("Adresse e-mail").fill(EMAIL);
  await page.locator("input[type=password]").fill(PASSWORD);
  await page.getByRole("button", { name: "Se connecter" }).click();
  await page.waitForSelector("text=/Bon(jour|soir) Claire/");

  // ---------------------------------------------------------- trois niveaux : choix du lot, vue 4
  await page.goto(BASE + `#/devis?projet=${pid}`);
  await page.getByRole("tab", { name: "Trois niveaux" }).click();
  check("Sans lot : consigne « Choisissez un lot »", await page.getByText("Choisissez un lot").isVisible());
  await page.locator("main select").last().selectOption({ label: "Lot 05 – Plâtrerie, isolation et doublages" });
  await page.waitForSelector("text=Synthèse croisée");
  const synth = await page.locator("section", { hasText: "Synthèse croisée" }).first().innerText();
  check("Vue 4 par défaut : Alpha présente le prix initial le plus faible", /Isolation Alpha SARL présente le prix initial le plus faible/.test(synth));
  check("La synthèse dit que les offres ne sont pas techniquement équivalentes en l'état", synth.includes("ne peuvent donc pas être considérées comme techniquement équivalentes en l'état"));
  check("Recommandation : fiche technique et confirmation écrite du périmètre de fourniture et de pose", synth.includes("une fiche technique détaillée et une confirmation écrite du périmètre de fourniture et de pose"));
  check("Rappel : aide à la décision à valider par une personne", await page.getByText("doit être validée par une personne habilitée").first().isVisible());
  await shot(page, "p7_01_synthese");

  // ---------------------------------------------------------- une phrase → ses fondements → le niveau 2
  await page.getByRole("button", { name: /^Fait vérifié dans une pièceToutefois|Toutefois, son offre/ }).first().click();
  const fond = page.locator("section", { hasText: "Fondements de la phrase" });
  await fond.waitFor();
  const nfond = await fond.locator("li").count();
  check("Une phrase de la synthèse montre ses fondements", nfond >= 2, `${nfond} fondements`);
  await shot(page, "p7_02_fondements");
  await fond.getByRole("button", { name: /Ouvrir dans l.analyse technique/ }).first().click();
  await page.waitForTimeout(300);
  check("Le fondement ouvre la vue 2, sans perdre le lot", (await page.getByRole("tab", { name: "2 · Analyse technique" }).getAttribute("aria-selected")) === "true"
    && /lot=/.test(page.url()) && /vue=2/.test(page.url()));
  const detail = page.locator("section", { hasText: /^Élément/ }).last();
  const lienLigne = detail.getByRole("link", { name: /^Offre / }).first();
  check("L'élément cite sa source : la ligne de l'offre", await lienLigne.isVisible(), await lienLigne.innerText());
  check("Vue 2 : prestations implicites et matrice des interfaces", await page.getByText("Prestations implicites").first().isVisible()
    && await page.getByText("Matrice des interfaces et des responsabilités").isVisible() && await page.getByText("Chiffré des deux côtés").first().isVisible());
  check("Une absence porte la pastille « Absent de la pièce », pas celle d'un fait trouvé", await page.getByText("Absent de la pièce").first().isVisible());
  const mat = page.locator("section", { hasText: "Critères techniques par entreprise" }).first();
  const entetes = await mat.locator("thead th").allInnerTexts();
  check("Vue 2 en tableau : un critère par ligne, une colonne par entreprise", ["Isolation Alpha SARL", "Bêta Plâtrerie Ouest", "Gamma Écomatériaux"].every((n) => entetes.some((t) => t.toLowerCase().includes(n.toLowerCase())))
    && await mat.getByRole("rowheader", { name: "Performances thermiques" }).first().isVisible(), entetes.join(" | "));
  await shot(page, "p7_03_vue2");
  const urlAvant = page.url();

  // ---------------------------------------------------------- la ligne exacte, puis retour sans perte de contexte
  await lienLigne.click();
  await page.waitForSelector("tr[aria-current=true]");
  const ligne = page.locator("tr[aria-current=true]");
  await page.waitForTimeout(900);
  const bb = await ligne.boundingBox();
  check("La fiche du devis met en évidence la ligne citée et l'amène à l'écran", await ligne.isVisible() && /ligne=/.test(page.url())
    && bb && bb.y >= 0 && bb.y + bb.height <= 1000, bb ? `y = ${Math.round(bb.y)}` : "");
  const bandeau = page.getByText("Ligne citée par l'analyse Trois niveaux");
  check("Bandeau : ligne citée, fiche ouverte en lecture, montant lisible", await bandeau.isVisible() && /en lecture/.test(await bandeau.innerText())
    && /€ HT/.test(await page.locator("main").getByText(/^Ligne .*= .*€ HT/).first().innerText()));
  check("Fiche en lecture : la ligne citée ne se modifie pas par mégarde", await ligne.locator("textarea").first().isDisabled()
    && !(await page.getByRole("button", { name: "Enregistrer les corrections" }).count()));
  const cible = page.locator("[data-testid=cible]");
  await cible.first().waitFor({ timeout: 8000 }).catch(() => {});
  check("La zone de la ligne est entourée sur la page du document", await cible.count() > 0);
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, "p7_04_ligne.png") });
  await page.getByRole("button", { name: "Modifier le devis" }).click();
  check("« Modifier le devis » rend la fiche modifiable", await ligne.locator("textarea").first().isEnabled());
  await page.getByRole("button", { name: "← Revenir à l'analyse" }).click();
  await page.waitForSelector("text=Matrice des interfaces et des responsabilités");
  check("Retour : même onglet, même lot, même vue, même élément", page.url() === urlAvant
    && (await page.getByRole("tab", { name: "2 · Analyse technique" }).getAttribute("aria-selected")) === "true");

  // ---------------------------------------------------------- vue 3
  await page.getByRole("tab", { name: "3 · Analyse stratégique" }).click();
  await page.waitForSelector("text=Prix annoncé, coût estimé, coût potentiel");
  const mt = await page.locator("section", { hasText: "Prix annoncé, coût estimé, coût potentiel" }).innerText();
  check("Vue 3 : prix annoncé, coût estimé et coût potentiel par entreprise", /16\s?250,00/.test(mt) && /19\s?500,00/.test(mt) && /21\s?250,00/.test(mt));
  check("Vue 3 : registre des risques avec probabilité, gravité et prévention", await page.getByText("Registre des risques").isVisible() && await page.getByText("Performance de l'isolant non démontrée").first().isVisible());
  await shot(page, "p7_05_vue3");

  // ---------------------------------------------------------- scénarios
  await page.getByRole("tab", { name: "Scénarios" }).click();
  await page.waitForSelector("text=Scénario qualitatif et technique");
  const tuiles = await page.locator("button[aria-pressed]").allInnerTexts();
  check("Trois scénarios livrés d'office : économique, équilibré, qualitatif", ["Scénario économique", "Scénario équilibré", "Scénario qualitatif et technique"].every((t) => tuiles.some((x) => x.includes(t))));
  const eco = tuiles.find((x) => x.includes("Scénario économique")) || "";
  check("Carte économique : potentiel minimum (≥) et prestations non chiffrées signalées", /potentiel\s*≥/i.test(eco) && /non chiffrée/.test(eco));
  await page.locator("button[aria-pressed]", { hasText: "Scénario économique" }).click();
  const inc = await page.locator("section", { hasText: "Incidence par lot" }).innerText();
  check("Scénario économique : Alpha au lot 05, incidence et écart au budget par lot", inc.includes("Isolation Alpha SARL") && /écart au budget/i.test(inc));
  await shot(page, "p7_06_scenarios");
  await page.getByRole("button", { name: "Nouveau scénario" }).click();
  const dlg = page.getByRole("dialog");
  await dlg.locator("label", { hasText: "Nom du scénario" }).locator("input").fill("Alpha et hausse de 5 %");
  await dlg.locator("label", { hasText: "Ajouter une opération" }).locator("select").selectOption("choisir");
  await dlg.locator("label", { hasText: /^Lot/ }).locator("select").selectOption({ label: "Lot 05 – Plâtrerie, isolation et doublages" });
  await dlg.locator("label", { hasText: /^Offre/ }).locator("select").selectOption({ index: 1 });
  await dlg.getByRole("button", { name: "Ajouter l'opération" }).click();
  await dlg.locator("label", { hasText: "Ajouter une opération" }).locator("select").selectOption("hausse");
  await dlg.locator("label", { hasText: "Variation des prix" }).locator("input").fill("5");
  await dlg.getByRole("button", { name: "Ajouter l'opération" }).click();
  const corb = await dlg.getByRole("button", { name: "Retirer l'opération" }).first().boundingBox();
  check("Corbeille d'une opération : cible de 32 px au moins, comme les boutons-icônes", corb && corb.width >= 32 && corb.height >= 32,
    corb ? `${Math.round(corb.width)} × ${Math.round(corb.height)} px` : "absente");
  check("Les opérations sont écrites en clair", (await dlg.locator("ol li").count()) === 2 && /Hausse des prix de 5 %/.test(await dlg.locator("ol").innerText()));
  await dlg.getByRole("button", { name: "Calculer" }).click();
  await dlg.getByText("Aperçu, rien n'est enregistré").waitFor();
  check("Aperçu calculé sans enregistrement", await dlg.getByText("Aperçu, rien n'est enregistré").isVisible());
  await shot(page, "p7_07_editeur");
  await dlg.getByRole("button", { name: "Enregistrer" }).click();
  await page.waitForSelector("text=Alpha et hausse de 5 %");
  await page.locator("button[aria-pressed]", { hasText: "Alpha et hausse de 5 %" }).click();
  const perso = await page.locator("section", { hasText: "Hypothèses du scénario" }).innerText();
  check("Scénario enregistré : ses hypothèses sont rappelées", perso.includes("Lot 05 : simuler avec") && perso.includes("Hausse des prix de 5 %"));
  const cmp = page.locator("section", { hasText: "Comparer deux scénarios" });
  await cmp.locator("label", { hasText: "Scénario B" }).locator("select").selectOption({ label: "Alpha et hausse de 5 %" });
  await page.waitForTimeout(800);
  check("Comparaison de deux scénarios, lot par lot, avec l'écart", /écart b − a/i.test(await cmp.innerText()) && (await cmp.locator("tbody tr").count()) >= 3);
  await shot(page, "p7_08_comparaison");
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
