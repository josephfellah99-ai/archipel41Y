/**
 * Audit 1.8 — inspection de TOUS les écrans sur l'environnement de DÉMONSTRATION (20 opérations, centaines de pièces),
 * à trois largeurs et avec trois profils (administratrice, architecte restreint, intervenant externe) + l'espace invité.
 *   node tests/e2e/demo_crawl.cjs [--shots DIR]
 * Construit une démonstration neuve dans un dossier temporaire (scripts/demo/demo_agence.py), lance le serveur dessus,
 * puis relève pour chaque écran : erreurs JavaScript, réponses serveur en erreur (5xx), débordement horizontal de la page,
 * blocs dont le contenu déborde sans barre de défilement, éléments interactifs qui se chevauchent, texte coupé dans les
 * boutons. Résultat : tests/reports/demo_crawl.json ; captures dans --shots (facultatif).
 */
const { chromium } = require("playwright");
const { spawn, spawnSync } = require("child_process");
const path = require("path");
const fs = require("fs");
const os = require("os");

const ROOT = path.resolve(__dirname, "../..");
const PY = process.env.ARCHIPEL_PYTHON || path.join(ROOT, ".venv/bin/python");
const PORT = 22000 + Math.floor(Math.random() * 2000);
const BASE = `http://127.0.0.1:${PORT}/`;
const SHOTS = process.argv.includes("--shots") ? process.argv[process.argv.indexOf("--shots") + 1] : null;
const DOMAIN = "agence-demo.archipel41.demo";
const results = [];
let server;
const check = (name, cond, detail = "") => { results.push({ name, ok: !!cond, detail }); console.log(`${cond ? "✔" : "✘"} ${name}${detail ? " — " + detail : ""}`); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const ROUTES = ["/", "/projets", "/projets/:big", "/projets/:big?onglet=ensemble", "/projets/:big?onglet=mission", "/projets/:big?onglet=intervenants",
  "/projets/:big?onglet=equipe", "/projets/:big?onglet=lots", "/projets/:big?onglet=honoraires", "/projets/:big?onglet=temps", "/projets/:big?onglet=economie",
  "/projets/:big?onglet=terrain", "/projets/:big?onglet=incidents", "/projets/:big?onglet=coordination", "/projets/:big?onglet=documents",
  "/projets/:big?onglet=echanges", "/projets/:susp", "/projets/:conf", "/documents", "/documents?projet=:big", "/devis", "/finances", "/planning", "/agenda",
  "/annuaire", "/terrain", "/urbanisme", "/chantiers", "/rapports", "/assistant", "/equipe", "/historique", "/parametres", "/parametres?onglet=compte",
  "/parametres?onglet=ia", "/parametres?onglet=sauvegardes", "/parametres?onglet=systeme", "/parametres?onglet=modules", "/recherche?q=chantier",
  "/taches", "/transmissions", "/reserves", "/reunions", "/pilotage", "/honoraires", "/temps", "/charge", "/commercial", "/pilotage-economique", "/page-inexistante"];
const VIEWPORTS = [["smartphone", { width: 390, height: 844 }], ["tablette", { width: 820, height: 1180 }], ["bureau", { width: 1440, height: 900 }]];

/** Mesures dans la page : blocs qui débordent, interactifs qui se chevauchent, libellés de boutons coupés. */
function inspect() {
  const vis = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none" && +s.opacity !== 0; };
  const label = (el) => (el.getAttribute("aria-label") || el.innerText || el.getAttribute("title") || el.tagName).trim().replace(/\s+/g, " ").slice(0, 50);
  const where = (el) => { const id = el.closest("[data-testid]")?.getAttribute("data-testid"); const h = el.closest("section,article,.card,dialog,[role=dialog]")?.querySelector("h1,h2,h3")?.innerText; return (id || h || "").slice(0, 40); };
  const spill = [];
  document.querySelectorAll("main *, [role=dialog] *").forEach((el) => {
    if (spill.length > 12 || !vis(el)) return;
    const s = getComputedStyle(el);
    if (["TABLE", "TBODY", "THEAD", "TR", "svg", "SVG", "PATH", "CANVAS", "IMG", "PRE", "CODE"].includes(el.tagName) || el.closest("svg,.leaflet-container,canvas,pre,.overflow-auto,.overflow-x-auto,.overflow-hidden,.truncate")) return;
    if (s.overflowX !== "visible" || s.textOverflow === "ellipsis") return;
    const over = el.scrollWidth - el.clientWidth;
    if (over > 4 && el.clientWidth > 0 && el.children.length === 0 && (el.innerText || "").trim()) spill.push(`${el.tagName.toLowerCase()} « ${label(el)} » +${over}px ${where(el)}`);
  });
  // éléments interactifs qui se recouvrent (hors imbrication)
  const items = [...document.querySelectorAll("button, a[href], input:not([type=hidden]), select, textarea")].filter(vis).slice(0, 400);
  const rects = items.map((el) => el.getBoundingClientRect());
  const overlap = [];
  for (let i = 0; i < items.length && overlap.length < 8; i++) for (let j = i + 1; j < items.length; j++) {
    if (items[i].contains(items[j]) || items[j].contains(items[i])) continue;
    const a = rects[i], b = rects[j];
    const w = Math.min(a.right, b.right) - Math.max(a.left, b.left), h = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
    if (w > 4 && h > 4 && w * h > 0.3 * Math.min(a.width * a.height, b.width * b.height)) { overlap.push(`« ${label(items[i])} » / « ${label(items[j])} »`); break; }
  }
  // libellés de boutons coupés (texte plus large que le bouton, sans ellipse voulue)
  const cut = [];
  document.querySelectorAll("button, .btn, .chip").forEach((el) => {
    if (cut.length > 8 || !vis(el)) return;
    const s = getComputedStyle(el);
    if (s.textOverflow === "ellipsis" || el.querySelector(".truncate")) return;
    if (el.scrollWidth - el.clientWidth > 3 && (el.innerText || "").trim()) cut.push(`« ${label(el)} » +${el.scrollWidth - el.clientWidth}px`);
  });
  const empty = !document.querySelector("main")?.innerText.trim();
  return { spill, overlap, cut, empty, h1: document.querySelector("h1")?.innerText || "" };
}

async function main() {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "a41crawl_"));
  const demo = path.join(tmp, "demo");
  const b = spawnSync(PY, [path.join(ROOT, "scripts/demo/demo_agence.py"), "creer", "--dossier", demo, "--volume", "150"], { encoding: "utf-8", timeout: 900000 });
  check("Démonstration construite (20 opérations, données fictives)", b.status === 0, (b.stdout || "").split("\n").filter((l) => l.startsWith("{")).join("").slice(0, 200) || (b.stderr || "").slice(-300));
  if (b.status !== 0) return;
  const ident = fs.readFileSync(path.join(demo, "IDENTIFIANTS-DEMO.txt"), "utf-8");
  const PW = ident.match(/Mot de passe commun des comptes fictifs : (\S+)/)[1];
  const CODE = ident.match(/^ {2}([A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4})/m)?.[1];
  const ops = JSON.parse(fs.readFileSync(path.join(demo, "resume-demo.json"), "utf-8")).operations;
  server = spawn(PY, [path.join(ROOT, "scripts/demo/demo_agence.py"), "serveur", "--dossier", demo, "--port", String(PORT)], { stdio: "ignore" });
  for (let i = 0; i < 150; i++) { try { if ((await fetch(BASE + "api/health")).ok) break; } catch { /* démarrage */ } await sleep(200); }
  const login = async (key) => (await (await fetch(BASE + "api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email: `${key}@${DOMAIN}`, password: PW, mode: key === "direction" ? "admin" : "collaborateur" }) })).json()).token;
  const browser = await chromium.launch();
  const report = { date: new Date().toISOString(), profils: {}, ecrans_visites: 0, invite: [], verifications: results };
  const PROFILES = [["direction", "administratrice", ROUTES], ["arch5", "architecte restreint", ROUTES.filter((r) => !r.includes(":conf") && !r.includes("onglet=honoraires"))],
    ["ext1", "intervenant externe", ["/", "/projets", "/projets/:big", "/documents", "/planning", "/agenda", "/recherche?q=chantier", "/parametres?onglet=compte"]]];
  for (const [key, plabel, routes] of PROFILES) {
    const token = await login(key);
    for (const [label, vp] of (key === "direction" ? VIEWPORTS : VIEWPORTS.filter(([l]) => l !== "tablette"))) {
      const ctx = await browser.newContext({ viewport: vp, locale: "fr-FR", timezoneId: "Europe/Paris", isMobile: label === "smartphone", hasTouch: label !== "bureau" });
      const page = await ctx.newPage();
      const errs = [], bad = [];
      page.on("pageerror", (e) => errs.push(e.message));
      page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) errs.push(m.text()); });
      page.on("response", (r) => { if (r.status() >= 500) bad.push(`${r.status()} ${r.url().replace(BASE, "/").slice(0, 90)}`); });
      await page.goto(BASE + "#/");
      await page.evaluate((t) => localStorage.setItem("a41.token", t), token);
      const pb = { erreurs_js: [], serveur_5xx: [], debordement_page: [], blocs_debordants: [], chevauchements: [], boutons_coupes: [], pages_vides: [] };
      let n = 0;
      for (const r0 of routes) {
        const r = r0.replace(":big", ops["DEMO-20"]).replace(":susp", ops["DEMO-08"]).replace(":conf", ops["DEMO-19"]);
        errs.length = 0; bad.length = 0;
        await page.goto("about:blank");
        await page.goto(BASE + "#" + r);
        await page.waitForLoadState("networkidle").catch(() => {});
        await page.waitForTimeout(400);
        n++;
        if (errs.length) pb.erreurs_js.push(`${r0} : ${errs[0].slice(0, 140)}`);
        if (bad.length) pb.serveur_5xx.push(`${r0} : ${bad[0]}`);
        const ov = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        if (ov > 1) pb.debordement_page.push(`${r0} (+${ov}px)`);
        const m = await page.evaluate(inspect);
        if (m.spill.length) pb.blocs_debordants.push(`${r0} : ${m.spill.slice(0, 3).join(" ; ")}`);
        if (m.overlap.length) pb.chevauchements.push(`${r0} : ${m.overlap.slice(0, 2).join(" ; ")}`);
        if (m.cut.length) pb.boutons_coupes.push(`${r0} : ${m.cut.slice(0, 3).join(" ; ")}`);
        if (m.empty) pb.pages_vides.push(r0);
        if (SHOTS) {
          fs.mkdirSync(SHOTS, { recursive: true });
          await page.screenshot({ path: path.join(SHOTS, `${key}_${label}_${r0.replace(/[^a-z0-9]+/gi, "_").replace(/^_|_$/g, "") || "accueil"}.png`), fullPage: false });
        }
      }
      report.profils[`${plabel} – ${label}`] = { ecrans: n, ...pb };
      report.ecrans_visites += n;
      const tag = `${plabel}, ${label} ${vp.width}px, ${n} écrans`;
      check(`${tag} : aucune erreur JavaScript`, !pb.erreurs_js.length, pb.erreurs_js.slice(0, 2).join(" | "));
      check(`${tag} : aucune erreur serveur`, !pb.serveur_5xx.length, pb.serveur_5xx.slice(0, 2).join(" | "));
      check(`${tag} : aucun débordement horizontal`, !pb.debordement_page.length, pb.debordement_page.join(", "));
      check(`${tag} : aucun bloc dont le texte déborde`, !pb.blocs_debordants.length, pb.blocs_debordants.slice(0, 3).join(" | "));
      check(`${tag} : aucun élément interactif superposé`, !pb.chevauchements.length, pb.chevauchements.slice(0, 3).join(" | "));
      check(`${tag} : aucun libellé de bouton coupé`, !pb.boutons_coupes.length, pb.boutons_coupes.slice(0, 3).join(" | "));
      check(`${tag} : aucun écran vide`, !pb.pages_vides.length, pb.pages_vides.join(", "));
      await ctx.close();
    }
  }
  // espace invité (code temporaire)
  if (CODE) {
    for (const [label, vp] of [VIEWPORTS[0], VIEWPORTS[2]]) {
      const ctx = await browser.newContext({ viewport: vp, locale: "fr-FR", timezoneId: "Europe/Paris" });
      const page = await ctx.newPage();
      const errs = [];
      page.on("pageerror", (e) => errs.push(e.message));
      await page.goto(BASE + "#/");
      await page.waitForLoadState("networkidle").catch(() => {});
      await page.getByRole("tab", { name: "Invité" }).click();
      await page.locator("form input").first().fill(CODE);
      await page.keyboard.press("Enter");
      await page.waitForLoadState("networkidle").catch(() => {});
      await page.waitForTimeout(800);
      const txt = await page.evaluate(() => document.body.innerText);
      const ov = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      const m = await page.evaluate(inspect);
      if (SHOTS) await page.screenshot({ path: path.join(SHOTS, `invite_${label}.png`) });
      report.invite.push({ largeur: vp.width, erreurs_js: errs.length, debordement_px: Math.max(0, ov), blocs_debordants: m.spill.length });
      report.ecrans_visites += 1;
      check(`Invité par code (${label}) : accès à l'opération autorisée seulement`, /Platanes/.test(txt) && !/Belvédère|Laboratoire/.test(txt), txt.slice(0, 80).replace(/\s+/g, " "));
      check(`Invité par code (${label}) : sans erreur ni débordement`, !errs.length && ov <= 1 && !m.spill.length, [errs[0], ov > 1 ? `+${ov}px` : "", m.spill[0]].filter(Boolean).join(" | "));
      await ctx.close();
    }
  }
  const dir = path.resolve(__dirname, "../reports");
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, "demo_crawl.json"), JSON.stringify(report, null, 1));
  await browser.close();
  fs.rmSync(tmp, { recursive: true, force: true });
}

main()
  .catch((e) => { console.error(e); results.push({ name: "Exécution de l'inspection", ok: false, detail: String(e).slice(0, 300) }); })
  .finally(() => {
    if (server) server.kill();
    const ok = results.filter((r) => r.ok).length;
    console.log(`\n${ok}/${results.length} vérifications réussies`);
    process.exit(ok === results.length ? 0 : 1);
  });
