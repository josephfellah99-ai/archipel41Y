/**
 * 1.10 — « Rendre l'application plus facile au quotidien », dans le navigateur (données fictives, base temporaire) :
 *  lot 1 : 20 PDF déposés puis classés en 3 clics au plus ; « À confirmer » jamais coché d'office ; pièce sans dossier
 *          non cochable ; conflit de version nommé dans le compte rendu ; import « dans ce dossier » ;
 *          accessibilité (axe-core WCAG 2.1 AA), débordement et erreurs JavaScript à 3 largeurs.
 *  lot 2 : courriel .eml (fictif, généré par tests/scenarios/courriels_fictifs.py) avec 3 pièces jointes → 4 documents
 *          liés dans les deux sens, chaque pièce proposée dans « À classer » ; image de signature importée à la demande ;
 *          pièce interdite refusée et nommée, les autres importées ; courriel endommagé conservé avec un message clair.
 *   node tests/e2e/lot110.cjs [--shots dossier]
 * Mesures enregistrées dans tests/reports/lot110_e2e.json (reprises par le rapport 1.10).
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
const AXE = fs.readFileSync(path.join(ROOT, "web/frontend/node_modules/axe-core/axe.min.js"), "utf-8");
const PASSWORD = "Agence#2026secure";
const VIEWPORTS = [["smartphone", { width: 390, height: 844 }], ["tablette", { width: 820, height: 1180 }], ["bureau", { width: 1440, height: 900 }]];
const results = [];
const mesures = {};
let server;

function check(name, cond, detail = "") {
  results.push({ name, ok: !!cond, detail });
  console.log(`${cond ? "✔" : "✘"} ${name}${detail ? " — " + detail : ""}`);
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function shot(page, name) {
  if (!SHOTS) return;
  await page.waitForTimeout(600);
  await page.screenshot({ path: path.join(SHOTS, name + ".png") });
}

/** PDF minimal valide d'une page (texte fictif), sans dépendance. */
function pdf(text) {
  const objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>"];
  const stream = `BT /F1 14 Tf 60 760 Td (${text.replace(/[()\\]/g, "")}) Tj ET`;
  objs.push(`<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>");
  let out = "%PDF-1.4\n";
  const offs = [];
  objs.forEach((o, i) => { offs.push(out.length); out += `${i + 1} 0 obj\n${o}\nendobj\n`; });
  const xref = out.length;
  out += `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n` + offs.map((o) => String(o).padStart(10, "0") + " 00000 n \n").join("");
  out += `trailer\n<< /Size ${objs.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  return Buffer.from(out, "latin1");
}

async function axeCheck(browser, token, projectId, hash, label) {
  for (const [vpl, vp] of VIEWPORTS) {
    const ctx = await browser.newContext({ bypassCSP: true /* outil de test : injection d'axe-core */, viewport: vp, locale: "fr-FR", timezoneId: "Europe/Paris",
      isMobile: vpl === "smartphone", hasTouch: vpl !== "bureau" });
    const page = await ctx.newPage();
    const errs = [];
    page.on("pageerror", (e) => errs.push(e.message));
    await page.goto(BASE + "#/");
    await page.evaluate(([t, p]) => { localStorage.setItem("a41.token", t); localStorage.setItem("a41.project", p); }, [token, projectId]);
    await page.goto("about:blank");
    await page.goto(BASE + hash.route);
    await page.waitForLoadState("networkidle").catch(() => {});
    if (hash.open) await hash.open(page);
    await page.waitForTimeout(600);
    const ov = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    await page.addScriptTag({ content: AXE });
    const ax = await page.evaluate(async () => (await window.axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] } }))
      .violations.filter((v) => ["critical", "serious"].includes(v.impact)).map((v) => `${v.id} (${v.nodes[0]?.target?.join(" ")})`));
    check(`${label}, ${vpl} ${vp.width}px : 0 violation axe critique/sérieuse, 0 débordement, 0 erreur JavaScript`, !ax.length && ov <= 1 && !errs.length,
      [...ax, ov > 1 ? `débordement +${ov}px` : "", ...errs].filter(Boolean).join(" | "));
    await ctx.close();
  }
}

async function main() {
  if (SHOTS) fs.mkdirSync(SHOTS, { recursive: true });
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "a41_110_"));
  server = spawn(PY, ["-m", "app"], { cwd: path.join(ROOT, "web/backend"), env: { ...process.env, ARCHIPEL_MODE: "server", ARCHIPEL_DATA_DIR: tmp, ARCHIPEL_PORT: String(PORT), ARCHIPEL_DATABASE_URL: "" }, stdio: "ignore" });
  for (let i = 0; i < 150; i++) { try { if ((await fetch(BASE + "api/health")).ok) break; } catch { /* démarrage */ } await sleep(200); }
  const boot = await (await fetch(BASE + "api/setup", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ agency_name: "Atelier Classement (test)", admin_email: "lot110@atelier-test.fr", admin_name: "Lea Lot", admin_password: PASSWORD }) })).json();
  const H = { "Content-Type": "application/json", Authorization: "Bearer " + boot.token };
  const call = async (m, u, b) => { const r = await fetch(BASE + u.replace(/^\//, ""), { method: m, headers: H, body: b ? JSON.stringify(b) : undefined }); return { status: r.status, data: await r.json().catch(() => null) }; };
  const p = (await call("POST", "/api/projects", { code: "L110-1", name: "Groupe scolaire (démo 1.10)" })).data;

  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: SHOTS ? 2 : 1, locale: "fr-FR", timezoneId: "Europe/Paris" });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(BASE + "#/");
  await page.evaluate(([t, pid]) => { localStorage.setItem("a41.token", t); localStorage.setItem("a41.project", pid); }, [boot.token, p.id]);
  await page.goto(BASE + "#/documents"); await page.reload();
  await page.waitForSelector("text=Arborescence du projet");

  // ------------------------------------------------------------------ lot 1 : dépôt de 20 PDF (+ 2 pièces non évidentes)
  const files = [];
  for (let i = 1; i <= 10; i++) files.push({ name: `Avenant n${i} lot ${String(i).padStart(2, "0")}.pdf`, text: `Avenant numero ${i}` });
  for (let i = 1; i <= 10; i++) files.push({ name: `Ordre de service n${i}.pdf`, text: `Ordre de service numero ${i}` });
  const up = files.map((f) => ({ name: f.name, mimeType: "application/pdf", buffer: pdf(f.text) }));
  up.push({ name: "Note 12.txt", mimeType: "text/plain", buffer: Buffer.from("Objet : ordre de service de demarrage des travaux du lot 02, a signer.") });
  up.push({ name: "Divers.txt", mimeType: "text/plain", buffer: Buffer.from("Quelques mots sans rapport particulier.") });
  await page.setInputFiles("input[aria-label='Fichiers à importer']", up);
  await page.waitForSelector("text=document(s) importé(s)", { timeout: 90000 });
  const toastText = (await page.locator("text=document(s) importé(s)").first().textContent()).trim();
  check("Import : 22 pièces, propositions annoncées avec l'onglet « À classer »", /22 document\(s\) importé\(s\)/.test(toastText) && /À classer/.test(toastText), toastText);

  let clics = 0;
  const t0 = Date.now();
  await page.locator("button[role=tab]:has-text('À classer')").click(); clics++;
  await page.waitForSelector("[data-testid=a-classer-ligne]");
  const rows = page.locator("[data-testid=a-classer-ligne]");
  check("Vue « À classer » : les 22 pièces sans dossier sont listées", (await rows.count()) === 22, String(await rows.count()));
  const row = (n) => page.locator(`[data-testid=a-classer-ligne]:has-text("${n}")`);
  const box = (n) => row(n).locator("input[type=checkbox]");
  const nChecked = await page.locator("[data-testid=a-classer-ligne] input[type=checkbox]:checked").count();
  check("Propositions « Probable » cochées d'office (20)", nChecked === 20, String(nChecked));
  check("Proposition « À confirmer » jamais cochée d'office", !(await box("Note 12.txt").isChecked()) && (await row("Note 12.txt").textContent()).includes("À confirmer"));
  check("Pièce sans proposition : case inactive tant qu'aucun dossier n'est choisi", await box("Divers.txt").isDisabled());
  await shot(page, "110_a_classer");
  await page.locator("[data-testid=classer-selection]").click(); clics++;
  await page.waitForSelector("[data-testid=classer-compte-rendu]");
  const cr = (await page.locator("[data-testid=classer-compte-rendu]").textContent()).trim();
  mesures.classement_20 = { clics_apres_depot: clics, duree_ms: Date.now() - t0, pieces: 20 };
  check("20 PDF classés en 3 clics au plus après le dépôt", clics <= 3 && /20 pièce\(s\) classée\(s\)/.test(cr), `${clics} clics — ${cr}`);
  const docs = (await call("GET", `/api/documents?project_id=${p.id}`)).data;
  const byName = Object.fromEntries(docs.map((d) => [d.name, d]));
  check("Les 20 pièces sont dans le dossier proposé ; les 2 autres restent sans dossier",
    files.every((f) => byName[f.name].folder) && byName["Avenant n1 lot 01.pdf"].folder.endsWith("23_Avenants Marchés")
    && byName["Ordre de service n1.pdf"].folder.endsWith("64_OS") && !byName["Note 12.txt"].folder && !byName["Divers.txt"].folder);
  await page.waitForTimeout(500);
  check("Les pièces classées quittent la liste", (await rows.count()) === 2, String(await rows.count()));
  await shot(page, "111_a_classer_compte_rendu");

  // ------------------------------------------------------------------ choix explicite + conflit de version
  await box("Note 12.txt").check();
  await row("Divers.txt").locator("select").selectOption("1-Administration/13_Classement");
  check("Après choix d'un dossier, la pièce peut être cochée", !(await box("Divers.txt").isDisabled()));
  await box("Divers.txt").check();
  const dv = byName["Divers.txt"];   // modification par « une autre personne » entre l'affichage et le classement
  await call("PUT", `/api/documents/${dv.id}`, { description: "Complété par un collègue", version: dv.version });
  await page.locator("[data-testid=classer-selection]").click();
  await page.waitForTimeout(800);
  const cr2 = (await page.locator("[data-testid=classer-compte-rendu]").textContent()).trim();
  check("Conflit : la pièce modifiée entre-temps est nommée dans le compte rendu, l'autre est classée",
    /1 pièce\(s\) classée\(s\)/.test(cr2) && /Divers\.txt/.test(cr2) && /modifiée entre-temps/.test(cr2), cr2);
  const dv2 = (await call("GET", `/api/documents/${dv.id}`)).data;
  check("Conflit : rien n'est écrasé (dossier inchangé, modification du collègue conservée)", !dv2.folder && dv2.description === "Complété par un collègue");
  check("La pièce en échec reste dans la liste", (await rows.count()) === 1 && (await rows.first().textContent()).includes("Divers.txt"));

  // ------------------------------------------------------------------ import « dans ce dossier » (échecs plus jamais ignorés)
  await page.locator("button[role=tab]:has-text('Documents')").click();
  await page.waitForSelector("text=Arborescence du projet");
  await page.locator("ul[aria-label=Dossiers] button:has-text('1-Administration')").first().click();
  await page.setInputFiles("input[aria-label='Fichiers à importer']", [{ name: "Courrier mairie.pdf", mimeType: "application/pdf", buffer: pdf("Courrier mairie") }]);
  await page.waitForSelector("text=1 document(s) importé(s)", { timeout: 60000 });
  await page.waitForTimeout(800);
  const cm = (await call("GET", `/api/documents?project_id=${p.id}&q=Courrier mairie`)).data[0];
  check("Import dans le dossier sélectionné : la pièce y est rangée", cm && cm.folder === "1-Administration", cm && cm.folder);
  check("Aucune erreur JavaScript pendant le parcours", !errors.length, errors.slice(0, 2).join(" | "));

  // ------------------------------------------------------------------ lot 2 : courriels et pièces jointes
  const mails = path.join(tmp, "courriels");
  JSON.parse(execFileSync(PY, ["-I", path.join(ROOT, "tests/scenarios/courriels_fictifs.py"), mails]).toString());
  const mailFile = (n) => ({ name: n, mimeType: "message/rfc822", buffer: fs.readFileSync(path.join(mails, n)) });
  await page.locator("button:has-text('Tous les documents')").first().click();   // dépôt hors dossier : classement proposé
  await page.waitForSelector("button:has-text('Importer'):not(:has-text('dans ce dossier'))");
  await page.setInputFiles("input[aria-label='Fichiers à importer']", [mailFile("Pieces marche lot 02.eml")]);
  await page.waitForSelector("text=4 document(s) importé(s)", { timeout: 60000 });
  check("Courriel à 3 pièces jointes (PDF, DOCX, JPG) : 4 documents créés", true);
  const all2 = (await call("GET", `/api/documents?project_id=${p.id}`)).data;
  const mail = all2.find((d) => d.name === "Pieces marche lot 02.eml");
  const mailFull = (await call("GET", `/api/documents/${mail.id}`)).data;
  const info = mailFull.linked.courriel;
  const pjs = await Promise.all(info.pieces_jointes.map(async (id) => (await call("GET", `/api/documents/${id}`)).data));
  check("Pièces jointes liées au courriel dans les deux sens et datées du courriel",
    pjs.length === 3 && pjs.every((x) => x.related_ids.includes(mail.id) && mailFull.related_ids.includes(x.id) && x.linked.courriel_date.startsWith("2026-12-03")),
    pjs.map((x) => x.name).join(", "));
  check("Courriel : description avec expéditeur, date et objet ; image de signature non importée",
    /De : Bureau MO fictif/.test(mailFull.description) && /Objet : Pieces marche lot 02/.test(mailFull.description) && info.images_signature.length === 1
    && !all2.some((d) => /^piece-jointe/.test(d.name)));
  const ac = (await call("GET", `/api/documents/a-classer?project_id=${p.id}`)).data.items;
  const acn = Object.fromEntries(ac.map((x) => [x.name, x]));
  check("Chaque pièce jointe arrive dans « À classer » avec sa propre proposition ; le courriel est proposé dans Courrier",
    pjs.every((x) => acn[x.name] && acn[x.name].suggestion && acn[x.name].suggestion.folder)
    && acn[mail.name] && /Courrier$/.test(acn[mail.name].suggestion.folder) && !acn[mail.name].preselection,
    pjs.map((x) => `${x.name} → ${acn[x.name]?.suggestion?.folder}`).join(" ; "));
  // la fiche du courriel, puis d'une pièce jointe, puis retour
  await page.locator(`td:has-text("Pieces marche lot 02.eml")`).first().click();
  await page.waitForSelector("[data-testid=courriel-bloc]");
  const bloc = (await page.locator("[data-testid=courriel-bloc]").textContent()) || "";
  check("Fiche du courriel : pièces jointes listées, image de signature proposée à l'import",
    /3 pièce\(s\) jointe\(s\)/.test(bloc) && /CR chantier n4\.pdf/.test(bloc) && /signature/.test(bloc), bloc.slice(0, 160));
  await shot(page, "112_courriel_fiche");
  await page.locator("[data-testid=courriel-pieces] button:has-text('CR chantier n4.pdf')").click();
  await page.waitForSelector("[data-testid=piece-jointe-de]");
  check("Fiche d'une pièce jointe : lien vers le courriel d'origine",
    /Pièce jointe du courriel « Pieces marche lot 02 » du 03\/12\/2026/.test(await page.locator("[data-testid=piece-jointe-de]").textContent()));
  await page.locator("[data-testid=piece-jointe-de] button:has-text('Ouvrir le courriel')").click();
  await page.waitForSelector("[data-testid=courriel-signatures]");
  await page.locator("[data-testid=courriel-signatures] button:has-text('Importer')").click();
  await page.waitForSelector("text=Image importée comme pièce jointe du courriel");
  const sigDoc = (await call("GET", `/api/documents?project_id=${p.id}`)).data.find((d) => /^piece-jointe/.test(d.name));
  check("Image de signature importée à la demande, liée au courriel", sigDoc && sigDoc.linked.courriel_id === mail.id, sigDoc && sigDoc.name);
  await page.locator("[role=dialog] button[aria-label=Fermer]").click();
  await page.locator("[role=dialog]").waitFor({ state: "detached", timeout: 5000 });
  // pièce interdite + courriel endommagé
  await page.setInputFiles("input[aria-label='Fichiers à importer']", [mailFile("Envoi avec outil.eml"), mailFile("Message abime.eml")]);
  await page.waitForSelector("text=3 document(s) importé(s)", { timeout: 60000 });
  await page.waitForSelector("text=installeur.exe", { timeout: 5000 }).catch(() => {});
  const refusToast = await page.locator("text=installeur.exe").count();
  const all3 = (await call("GET", `/api/documents?project_id=${p.id}`)).data;
  const outil = all3.find((d) => d.name === "Envoi avec outil.eml");
  const outilInfo = (await call("GET", `/api/documents/${outil.id}`)).data.linked.courriel;
  check("Pièce interdite refusée et nommée dès le dépôt ; la pièce autorisée est importée",
    refusToast > 0 && outilInfo.refusees.length === 1 && outilInfo.refusees[0].nom === "installeur.exe"
    && all3.some((d) => d.name === "Avenant n3 courriel.pdf") && !all3.some((d) => d.name === "installeur.exe"));
  await page.locator(`td:has-text("Message abime.eml")`).first().click();
  await page.waitForSelector("[data-testid=courriel-erreur]");
  check("Courriel endommagé : conservé, erreur et cause affichées", /lecture a échoué : le fichier n'a pas la structure d'un courriel/.test(
    await page.locator("[data-testid=courriel-erreur]").textContent()));
  await page.locator("[role=dialog] button[aria-label=Fermer]").click();
  check("Aucune erreur JavaScript pendant le parcours des courriels", !errors.length, errors.slice(0, 2).join(" | "));
  await axeCheck(browser, boot.token, p.id, { route: "#/documents", open: async (pg) => {
    await pg.locator(`td:has-text("Pieces marche lot 02.eml")`).first().click(); await pg.waitForSelector("[data-testid=courriel-bloc]"); } }, "Fiche d'un courriel");

  // ------------------------------------------------------------------ accessibilité de la vue « À classer » (3 largeurs)
  await axeCheck(browser, boot.token, p.id, { route: "#/documents", open: async (pg) => {
    await pg.locator("button[role=tab]:has-text('À classer')").click(); await pg.waitForSelector("[data-testid=a-classer-ligne]"); } }, "Vue « À classer »");

  await browser.close();
  const dir = path.join(ROOT, "tests/reports");
  const prev = fs.existsSync(path.join(dir, "lot110_e2e.json")) ? JSON.parse(fs.readFileSync(path.join(dir, "lot110_e2e.json"), "utf-8")) : {};
  fs.writeFileSync(path.join(dir, "lot110_e2e.json"), JSON.stringify({ ...prev, date: new Date().toISOString().slice(0, 16), mesures: { ...(prev.mesures || {}), ...mesures },
    verifications: results }, null, 1));
}

main().catch((e) => { console.error(e); check("Exécution sans exception", false, String(e).slice(0, 300)); })
  .finally(() => {
    if (server) server.kill();
    const ok = results.filter((r) => r.ok).length;
    console.log(`\n${ok}/${results.length} vérifications réussies`);
    process.exit(ok === results.length ? 0 : 1);
  });
