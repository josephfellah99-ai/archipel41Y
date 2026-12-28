/**
 * Phase 5 — annotation visuelle et traçabilité bidirectionnelle, dans le navigateur (INTERACTIONS_ANALYSE_MARCHES §8) :
 *  - sur 20 observations du jeu fictif : observation -> document (version, page, ligne surlignée puis entourée, fil),
 *    puis annotation -> observation (le clic sur l'annotation ramène à la même observation) ;
 *  - une annotation portant plusieurs observations les affiche toutes ;
 *  - la file se traite au clavier (J/K, Entrée, V, R, Ctrl Z restaure) ; Alt+← revient à la liste ;
 *  - l'outil d'annotation sert une fois puis revient à la sélection ; Échap abandonne ;
 *  - une valeur d'origine IA ne peut pas entrer comme « confirmée » ; le fichier original n'est pas modifié ;
 *  - une nouvelle version du document fait passer ses observations « à revoir », avec le bandeau de version.
 *   node tests/e2e/tracabilite.cjs [--shots dossier]
 */
const { autoConfirm } = require("./confirmer.cjs");
const { chromium } = require("playwright");
const { spawn, execFileSync } = require("child_process");
const path = require("path");
const fs = require("fs");
const os = require("os");

const ROOT = path.resolve(__dirname, "../..");
const PY = process.env.ARCHIPEL_PYTHON || path.join(ROOT, ".venv/bin/python");
const PORT = 28000 + Math.floor(Math.random() * 1500);
const BASE = `http://127.0.0.1:${PORT}/`;
const SHOTS = process.argv.includes("--shots") ? path.resolve(process.argv[process.argv.indexOf("--shots") + 1]) : null;
const EMAIL = "recette@atelier-trace.fr";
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
  await page.waitForTimeout(500);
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
const docSrc = (o) => (o.sources || []).find((s) => s.type === "document") || {};
const item = (page, id) => page.locator(`[data-obs-list] button[data-obs-id="${id}"]`);
async function current(page) { return page.locator("[data-obs-list] button[aria-current=true]").getAttribute("data-obs-id"); }
async function setFilter(page, value) { await page.getByLabel("Observations affichées").selectOption(value); await page.waitForTimeout(300); }

async function main() {
  if (SHOTS) fs.mkdirSync(SHOTS, { recursive: true });
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "a41trace_"));
  server = spawn(PY, ["-m", "app"], { cwd: path.join(ROOT, "web/backend"), env: { ...process.env, ARCHIPEL_MODE: "server", ARCHIPEL_DATA_DIR: tmp, ARCHIPEL_PORT: String(PORT), ARCHIPEL_DATABASE_URL: "" }, stdio: "ignore" });
  for (let i = 0; i < 150 && !(await healthy()); i++) await sleep(200);
  // agence, jeu fictif (offres, DPGF, CCTP, factures, situations), comparaison de chaque lot : par l'API
  const load = execFileSync(PY, ["-c", `
import sys, json, httpx
from pathlib import Path
sys.path[:0] = [sys.argv[2] + "/database/seeds"]
from charger_jeu_analyse_marches import charger
from jeu_analyse_marches import generate
base, d = sys.argv[1], Path(sys.argv[3]); generate(d)
with httpx.Client(base_url=base, timeout=900) as c:
    c.post("/api/setup", json={"agency_name": "Atelier Traçabilité", "admin_email": "${EMAIL}", "admin_name": "Claire Recette",
                               "admin_password": "${PASSWORD}"}).raise_for_status()
    h = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"email": "${EMAIL}", "password": "${PASSWORD}"}).json()["token"]}
    rep = charger(c, h, d)
    for o in rep["offres"]:
        if o["kind_attendu"] == "situation":
            c.post(f"/api/quotes/{o['quote_id']}/classify", json={"doc_kind": "situation"}, headers=h).raise_for_status()
    for code, lid in sorted(rep["lots"].items()):
        c.post("/api/comparisons", json={"project_id": rep["project_id"], "lot_id": lid}, headers=h)
    print(json.dumps({"pid": rep["project_id"]}))
`, BASE.replace(/\/$/, ""), ROOT, path.join(tmp, "jeu")], { encoding: "utf-8", timeout: 900000 });
  const { pid } = JSON.parse(load.trim().split("\n").pop());

  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: SHOTS ? 2 : 1, locale: "fr-FR", timezoneId: "Europe/Paris" });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) errors.push(m.text()); });
  const answers = [];
  await autoConfirm(page, null, (texte) => answers.shift() ?? "");
  await page.goto(BASE);
  await page.getByLabel("Adresse e-mail").fill(EMAIL);
  await page.locator("input[type=password]").fill(PASSWORD);
  await page.getByRole("button", { name: "Se connecter" }).click();
  await page.waitForSelector("text=/Bon(jour|soir) Claire/");
  await page.evaluate((id) => localStorage.setItem("a41.project", id), pid);
  await page.goto(BASE + "#/devis"); await page.reload();
  await page.getByRole("tab", { name: /Observations/ }).click();
  await page.waitForSelector("text=Aucune observation");
  check("Onglet Observations : état vide qui explique d'où viennent les observations", await page.getByText("Rien n'est posé définitivement sans votre accord").isVisible());

  // ---------------------------------------------------------- l'analyse propose, rien n'est validé
  await page.getByRole("button", { name: /Proposer depuis l'analyse/ }).first().click();
  await page.waitForSelector("[data-obs-list]");
  const all = (await api(page, "GET", `/api/analysis/observations?project_id=${pid}`)).data;
  check("Observations proposées par l'analyse (contrôles des devis, comparaison des lots, pièces financières)", all.length >= 20
    && new Set(all.map((o) => o.rule_id.split(".")[0])).size === 3, `${all.length} observations`);
  check("Toutes « à valider » : aucune n'est posée définitivement sans une personne", all.every((o) => o.status === "proposee"));
  check("Onglet compté (à traiter)", /Observations \(\d+\)/.test(await page.getByRole("tab", { name: /Observations/ }).innerText()));
  await shot(page, "p5_01_liste");
  const numero = Object.fromEntries(all.map((o, i) => [o.id, i + 1]));
  const posees = all.filter((o) => docSrc(o).bbox);
  const sha0 = (await api(page, "GET", `/api/documents/${docSrc(posees[0]).document_id}`)).data.versions.find((v) => v.number === 1).sha256;

  // ---------------------------------------------------------- 20 observations dans les deux sens
  // à l'instant même où le cadre de la ligne citée est inséré, la page doit être chargée : avant, l'image n'a pas de
  // hauteur (2 px, sa bordure), le cadre et les annotations se dessinent sur un bloc vide et la page « saute »
  await page.evaluate(() => {
    window.__cadres = [];
    new MutationObserver((ms) => { for (const m of ms) for (const n of m.addedNodes) {
      const c = n.nodeType === 1 && (n.matches?.("[data-testid=cible]") ? n : n.querySelector?.("[data-testid=cible]"));
      if (!c) continue;
      const img = document.querySelector("[data-testid=source-panel] img[alt^='Page']");
      window.__cadres.push(!!img && img.complete && img.naturalHeight > 0 && img.getBoundingClientRect().height > 10);
    } }).observe(document.body, { childList: true, subtree: true });
  });
  let aller = 0, retour = 0, position = 0;
  const echecs = [];
  for (const o of posees.slice(0, 20)) {
    const s = docSrc(o);
    await item(page, o.id).click();
    const panel = page.getByTestId("source-panel");
    await panel.waitFor();
    await page.waitForSelector(`[data-testid=source-panel] [data-annot-id]`, { timeout: 20000 }).catch(() => null);
    const cible = page.getByTestId("cible");
    const nav = await panel.getByRole("navigation").innerText().catch(() => "");
    const okNav = nav.includes(`version ${s.version}`) && nav.includes(`p. ${s.page}`);
    const flash = await cible.getAttribute("data-flash").catch(() => null);
    // position : le cadre de la ligne est là où la lecture l'a trouvée (fractions de la page)
    const img = panel.locator("img[alt^='Page']");
    const [bi, bc] = [await img.boundingBox(), await cible.boundingBox()];
    const okPos = bi && bc && Math.abs((bc.x - bi.x) / bi.width - s.bbox.x) < 0.01 && Math.abs((bc.y - bi.y) / bi.height - s.bbox.y) < 0.01;
    if (okPos) position++;
    else echecs.push(`position n° ${numero[o.id]} (image ${bi ? "mesurée" : "absente"}, cadre ${bc ? `x ${((bc.x - bi?.x) / bi?.width).toFixed(3)} / ${s.bbox.x}, y ${((bc.y - bi?.y) / bi?.height).toFixed(3)} / ${s.bbox.y}` : "absent"})`);
    if (okNav && flash === "1" && okPos) aller++; else echecs.push(`aller n° ${numero[o.id]} (${nav} ; flash ${flash})`);
    // sens inverse : depuis le document, un clic sur l'annotation affiche ses observations ; le lien rouvre l'observation
    const ann = panel.locator(`[data-annot-id]`).filter({ hasText: new RegExp(`(^|,)${numero[o.id]}(,|\\D|$)`) }).first();
    const proposee = (await ann.getAttribute("data-status").catch(() => null)) === "proposee";
    await page.waitForFunction(() => document.querySelector("[data-testid=cible]")?.getAttribute("data-flash") === "0", null, { timeout: 5000 }).catch(() => null);
    await ann.click().catch(() => null);
    const box = page.getByTestId("annot-obs");
    await box.waitFor({ timeout: 5000 }).catch(() => null);
    const lien = box.getByRole("button", { name: new RegExp(`^n° ${numero[o.id]} – `) });
    const nLien = await lien.count();
    if (nLien) await lien.first().click();
    await page.waitForTimeout(200);
    const reouvert = (await page.getByTestId("cible").getAttribute("data-flash").catch(() => null)) === "1";
    const focus = await page.evaluate(() => document.activeElement?.getAttribute("data-testid"));
    if (proposee && nLien === 1 && reouvert && focus === "source-panel" && (await current(page)) === o.id) retour++;
    else echecs.push(`retour n° ${numero[o.id]} (proposée ${proposee}, lien ${nLien}, rouverte ${reouvert})`);
  }
  check("20 observations : document ouvert à la version et à la page citées, ligne surlignée puis entourée", aller === 20,
    `${aller}/20` + (echecs.length ? ` — ${echecs.join(" | ")}` : ""));
  check("20 observations : la zone est à la position lue de la ligne (écart < 1 % de la page)", position === 20,
    `${position}/20` + (position < 20 ? ` — ${echecs.filter((e) => e.startsWith("position")).join(" | ")}` : ""));
  const cadres = await page.evaluate(() => window.__cadres);
  check("Cadre et annotations dessinés seulement sur la page chargée (aucun saut de mise en page)",
    cadres.length >= 20 && cadres.every(Boolean), `${cadres.filter(Boolean).length}/${cadres.length} sur une page chargée`);
  check("20 annotations proposées (pointillés) : un clic ramène à leur observation", retour === 20, `${retour}/20` + (echecs.length ? ` — ${echecs.slice(0, 3).join(" | ")}` : ""));
  // image de page illisible puis « Réessayer » : la page s'affiche (revue indépendante : l'adresse de l'image
  // précédente, révoquée, redéclenchait « Aperçu indisponible » et la nouvelle image n'était jamais montrée)
  {
    const PAGE_IMG = /\/api\/documents\/[^/]+\/page\/\d+/;
    let casse = true;  // toutes les images de page sont illisibles jusqu'au clic sur « Réessayer »
    await page.route(PAGE_IMG, (r) => (casse ? r.fulfill({ status: 200, contentType: "image/png", body: "pas une image" }) : r.continue()));
    const autre = posees.find((o) => docSrc(o).document_id !== docSrc(posees[0]).document_id) || posees[1];
    await item(page, autre.id).click();
    const panel = page.getByTestId("source-panel");
    const indispo = await panel.getByText(/Aperçu de la page indisponible/).waitFor({ timeout: 15000 }).then(() => true).catch(() => false);
    casse = false;
    await panel.getByRole("button", { name: "Réessayer" }).click().catch(() => null);
    const affichee = await page.waitForFunction(() => {
      const i = document.querySelector("[data-testid=source-panel] img[alt^='Page']");
      return !!i && i.complete && i.naturalHeight > 0 && !i.className.includes("opacity-0");
    }, null, { timeout: 15000 }).then(() => true).catch(() => false);
    await page.unroute(PAGE_IMG);
    check("Image de page illisible : « Aperçu indisponible », puis « Réessayer » affiche la page", indispo && affichee,
      `indisponible ${indispo}, affichée après Réessayer ${affichee}`);
  }
  // page lente (plus de 2 s) : le surlignage commence quand la ligne devient visible, pas au clic (revue indépendante)
  {
    const PAGE_IMG = /\/api\/documents\/[^/]+\/page\/\d+/;
    let servies = 0;
    await page.route(PAGE_IMG, async (r) => { servies++; await sleep(2500); await r.continue(); });
    const affiche = await current(page);
    const docAffiche = docSrc(posees.find((x) => x.id === affiche) || {}).document_id;
    const lente = posees.find((x) => x.id !== affiche && docSrc(x).document_id !== docAffiche) || posees[2];
    await item(page, lente.id).click();
    await page.waitForSelector("[data-testid=source-panel] [data-testid=cible]", { timeout: 20000 }).catch(() => null);
    const f = await page.getByTestId("cible").getAttribute("data-flash").catch(() => null);
    await page.unroute(PAGE_IMG);
    check("Page lente (> 2 s) : la ligne citée est encore surlignée quand elle apparaît", f === "1" && servies > 0, `data-flash ${f}, images retardées ${servies}`);
  }
  await item(page, posees[0].id).click(); await page.waitForTimeout(400);
  check("Surlignage temporaire (2 s) puis contour", (await page.getByTestId("cible").getAttribute("data-flash")) === "1"
    && (await sleep(2300), (await page.getByTestId("cible").getAttribute("data-flash")) === "0"));
  await shot(page, "p5_02_source");

  // ---------------------------------------------------------- Alt+← revient à la liste, à la même place
  const list = page.locator("[data-obs-list]");
  await list.evaluate((el) => { el.scrollTop = 200; });
  const avant = await list.evaluate((el) => el.scrollTop);
  await page.getByTestId("source-panel").focus();
  await page.keyboard.press("Alt+ArrowLeft");
  const focusId = await page.evaluate(() => document.activeElement?.getAttribute("data-obs-id"));
  check("Alt+← : retour à la liste, sur l'observation ouverte, défilement conservé", focusId === (await current(page))
    && Math.abs((await list.evaluate((el) => el.scrollTop)) - avant) < 120);

  // ---------------------------------------------------------- position non disponible : jamais de surlignage au hasard
  const sansPos = all.find((o) => docSrc(o).page && !docSrc(o).bbox);
  await item(page, sansPos.id).click(); await page.waitForTimeout(800);
  check("Sans position connue : la page s'ouvre avec « position non disponible », sans surlignage",
    (await page.getByTestId("source-panel").getByText(/position non disponible/).count()) > 0 && (await page.getByTestId("cible").count()) === 0);

  // ---------------------------------------------------------- file au clavier : V, R, Ctrl Z
  await setFilter(page, "a_traiter");
  const first = await current(page);
  await page.locator(`[data-obs-list] button[aria-current=true]`).focus();
  await page.keyboard.press("j");
  const second = await current(page);
  await page.keyboard.press("k");
  check("J / K : observation suivante et précédente", second !== first && (await current(page)) === first);
  await page.keyboard.press("v"); await page.waitForTimeout(800);
  const v1 = (await api(page, "GET", `/api/analysis/observations/${first}`)).data;
  check("V : observation validée, bandeau d'annulation", v1.status === "validee" && await page.getByRole("button", { name: "Annuler (Ctrl Z)" }).isVisible());
  await page.keyboard.press("Control+z"); await page.waitForTimeout(800);
  check("Ctrl Z : décision annulée, l'observation est de nouveau à valider", (await api(page, "GET", `/api/analysis/observations/${first}`)).data.status === "proposee");
  await item(page, first).focus();
  answers.push("Doublon déjà signalé à l'entreprise");
  await page.keyboard.press("r"); await page.waitForTimeout(1200);
  const r1 = (await api(page, "GET", `/api/analysis/observations/${first}`)).data;
  check("R : rejet avec motif obligatoire", r1.status === "rejetee" && r1.decision_note === "Doublon déjà signalé à l'entreprise");
  await page.keyboard.press("Control+z"); await page.waitForTimeout(800);
  check("Ctrl Z après un rejet : restauré", (await api(page, "GET", `/api/analysis/observations/${first}`)).data.status === "proposee");

  // ---------------------------------------------------------- outils : usage unique, Échap, flèche, plusieurs observations
  const cible = posees[1];
  await setFilter(page, "toutes");
  await item(page, cible.id).click(); await page.waitForTimeout(600);
  await page.locator(`[data-obs-list] button[aria-current=true]`).focus();
  const zoneBtn = page.getByRole("toolbar", { name: "Outils d'annotation" }).getByRole("button", { name: /Zone/ });
  await page.keyboard.press("z");
  const armed = (await zoneBtn.getAttribute("aria-pressed")) === "true";
  await page.keyboard.press("Escape");
  check("Z arme l'outil Zone ; Échap l'abandonne", armed && (await zoneBtn.getAttribute("aria-pressed")) === "false");
  const layer = page.getByTestId("source-panel").locator("[data-testid^=annot-layer-]");
  const nAvant = await page.getByTestId("source-panel").locator("[data-annot-id]").count();
  await page.keyboard.press("z");
  await layer.scrollIntoViewIfNeeded();
  await page.evaluate(() => window.scrollBy(0, 200));
  const lb = await layer.boundingBox();
  answers.push("Zone posée à la main");
  await page.mouse.move(lb.x + lb.width * 0.1, lb.y + lb.height * 0.32); await page.mouse.down();
  await page.mouse.move(lb.x + lb.width * 0.5, lb.y + lb.height * 0.36, { steps: 5 }); await page.mouse.up();
  await page.waitForTimeout(1500);
  check("Zone tracée : enregistrée et rattachée à l'observation, l'outil revient à la sélection",
    (await page.getByTestId("source-panel").locator("[data-annot-id]").count()) === nAvant + 1 && (await zoneBtn.getAttribute("aria-pressed")) === "false");
  await page.keyboard.press("f");
  answers.push("Flèche vers le montant");
  const lb2 = await layer.boundingBox();
  await page.mouse.move(lb2.x + lb2.width * 0.85, lb2.y + lb2.height * 0.42); await page.mouse.down();
  await page.mouse.move(lb2.x + lb2.width * 0.62, lb2.y + lb2.height * 0.37, { steps: 5 }); await page.mouse.up();
  await page.waitForTimeout(1500);
  check("F : flèche tracée (SVG) et rattachée", (await page.getByTestId("source-panel").locator("svg line").count()) >= 1);
  await shot(page, "p5_03_outils");
  // une annotation qui porte deux observations : les deux sont affichées
  const docAnn = (await api(page, "GET", `/api/analysis/documents/${docSrc(cible).document_id}/annotations`)).data;
  const manuelle = docAnn.find((a) => a.text === "Zone posée à la main");
  const autre = all.find((o) => o.id !== cible.id && docSrc(o).document_id === docSrc(cible).document_id) || posees[2];
  await api(page, "POST", `/api/analysis/annotations/${manuelle.id}/lier`, { observation_id: autre.id });
  await item(page, posees[2].id).click(); await item(page, cible.id).click(); await page.waitForTimeout(1200);
  await page.getByTestId("source-panel").locator(`[data-annot-id="${manuelle.id}"]`).click();
  const liees = await page.getByTestId("annot-obs").getByRole("button").filter({ hasText: /^n° / }).count();
  check("Annotation liée à plusieurs observations : toutes sont affichées", liees === 2, `${liees} liées`);
  await shot(page, "p5_04_plusieurs");

  // ---------------------------------------------------------- garde-fous
  const ia = await api(page, "POST", "/api/analysis/observations", { project_id: pid, level: 1, nature: "hypothese", confidence: 0.5, origin: "ia",
    title: "Proposition IA", observation: "Essai", sources: [{ type: "document", document_id: docSrc(cible).document_id }],
    values: [{ label: "Montant", value: "100", provenance: "confirme" }] });
  check("Une valeur proposée par l'IA ne peut pas entrer comme valeur confirmée", ia.status === 422);
  const sha1 = (await api(page, "GET", `/api/documents/${docSrc(posees[0]).document_id}`)).data.versions.find((v) => v.number === 1).sha256;
  check("Le fichier original n'est pas modifié par les annotations", sha0 && sha0 === sha1);

  // ---------------------------------------------------------- nouvelle version -> « à revoir »
  const docId = docSrc(cible).document_id;
  const up = await page.evaluate(async (id) => {
    const t = { Authorization: "Bearer " + localStorage.getItem("a41.token") };
    const d = await (await fetch(`/api/documents/${id}`, { headers: t })).json();
    const blob = await (await fetch(`/api/documents/${id}/download`, { headers: t })).blob();
    const fd = new FormData(); fd.append("file", new File([blob, "\n"], d.name)); fd.append("comment", "Version corrigée par l'entreprise");
    return (await fetch(`/api/documents/${id}/versions`, { method: "POST", headers: t, body: fd })).status;
  }, docId);
  await page.reload(); await page.getByRole("tab", { name: /Observations/ }).click(); await page.waitForSelector("[data-obs-list]");
  const apres = (await api(page, "GET", `/api/analysis/observations?project_id=${pid}&document_id=${docId}`)).data;
  check("Nouvelle version du document : ses observations passent « à revoir »", up === 201 && apres.length > 0 && apres.every((o) => o.status === "a_revoir" || o.status === "rejetee"));
  await item(page, cible.id).click(); await page.waitForTimeout(1200);
  check("Bandeau « Observation établie sur la version 1 ; une version 2 existe »",
    await page.getByText("Observation établie sur la version 1 ; une version 2 existe.").isVisible());
  await shot(page, "p5_05_a_revoir");
  {
    const panel = page.getByTestId("source-panel");
    await panel.getByRole("button", { name: /Voir la version 2/ }).click().catch(() => null);
    await page.waitForTimeout(800);
    const surV2 = /version 2/.test(await panel.getByRole("navigation").innerText().catch(() => ""));
    await item(page, cible.id).click();
    const revenu = await page.waitForSelector("[data-testid=source-panel] [data-testid=cible]", { timeout: 15000 }).then(() => true).catch(() => false);
    const nav = await panel.getByRole("navigation").innerText().catch(() => "");
    check("Recliquer l'observation après avoir consulté la version 2 ramène à la version et à la ligne citées",
      surV2 && revenu && nav.includes(`version ${docSrc(cible).version}`), `v2 vue ${surV2}, cadre ${revenu}, « ${nav.replace(/\s+/g, " ")} »`);
  }

  // ---------------------------------------------------------- depuis la GED : l'annotation ouvre l'analyse
  await page.goto(BASE + `#/devis?obs=${posees[3].id}`); await page.waitForTimeout(1500);
  check("Lien direct vers une observation (depuis la GED) : onglet ouvert sur l'observation", (await current(page)) === posees[3].id);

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
