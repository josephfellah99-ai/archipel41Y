/**
 * Audit 1.6 — ergonomie et accessibilité de TOUTES les routes, à trois largeurs (smartphone, tablette, bureau).
 *   node tests/e2e/ergonomie.cjs
 * Pour chaque route : erreurs JavaScript, débordement horizontal, boutons et champs sans nom accessible, règles axe-core
 * (WCAG 2.1 A/AA, contraste compris) ; au bureau : navigation au clavier (Tab) avec focus visible.
 * Interactions (correctifs U01–U09, U21) : Échap ferme menus et tiroirs et rend le focus au déclencheur ; tiroirs en
 * fenêtre (role="dialog", aria-modal) ; fenêtre modale — focus déplacé, piégé, rendu ; lien d'évitement ; ligne de
 * tableau ouverte au clavier ; aucun débordement horizontal de <main> en 390 px sur les écrans à tableaux ; cibles des
 * cases à cocher d'au moins 24 px (la cible effective est l'étiquette qui contient la case).
 * Le détail des constats est écrit dans tests/reports/ergonomie.json.
 */
const { chromium } = require("playwright");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const os = require("os");

const ROOT = path.resolve(__dirname, "../..");
const PY = process.env.ARCHIPEL_PYTHON || path.join(ROOT, ".venv/bin/python");
const PORT = 20000 + Math.floor(Math.random() * 2000);
const BASE = `http://127.0.0.1:${PORT}/`;
const PASSWORD = "Ergo#Archipel41-test";
const AXE = fs.readFileSync(path.join(ROOT, "web/frontend/node_modules/axe-core/axe.min.js"), "utf-8");
const results = [];
let server;
const check = (name, cond, detail = "") => { results.push({ name, ok: !!cond, detail }); console.log(`${cond ? "✔" : "✘"} ${name}${detail ? " — " + detail : ""}`); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const ROUTES = ["/", "/projets", "/projets/:pid", "/projets/:pid?onglet=honoraires", "/projets/:pid?onglet=economie", "/projets/:pid?onglet=phases",
  "/documents", "/devis", "/finances", "/planning", "/agenda", "/annuaire", "/terrain", "/urbanisme", "/chantiers", "/rapports", "/assistant",
  "/equipe", "/historique", "/parametres", "/recherche?q=test", "/taches", "/transmissions", "/reserves", "/reunions", "/pilotage",
  "/honoraires", "/temps", "/charge", "/commercial", "/pilotage-economique"];
const VIEWPORTS = [["smartphone", { width: 375, height: 812 }], ["tablette", { width: 820, height: 1180 }], ["bureau", { width: 1440, height: 900 }]];

async function api(page, method, url, body) {
  return page.evaluate(async ({ method, url, body }) => {
    const r = await fetch(url, { method, headers: { "Content-Type": "application/json", Authorization: "Bearer " + localStorage.getItem("a41.token") }, body: body ? JSON.stringify(body) : undefined });
    return { status: r.status, data: await r.json().catch(() => null) };
  }, { method, url, body });
}

async function main() {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "a41ergo_"));
  server = spawn(PY, ["-m", "app"], { cwd: path.join(ROOT, "web/backend"), env: { ...process.env, ARCHIPEL_MODE: "server", ARCHIPEL_DATA_DIR: tmp, ARCHIPEL_PORT: String(PORT), ARCHIPEL_DATABASE_URL: "" }, stdio: "ignore" });
  for (let i = 0; i < 100; i++) { try { if ((await fetch(BASE + "api/health")).ok) break; } catch { /* démarrage */ } await sleep(200); }
  const browser = await chromium.launch();
  // agence de test (données fictives) avec une opération renseignée
  const boot = await (await fetch(BASE + "api/setup", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ agency_name: "Atelier Ergonomie (test)", admin_email: "ergo@atelier-test.fr", admin_name: "Eve Ergo", admin_password: PASSWORD }) })).json();
  const H = { "Content-Type": "application/json", Authorization: "Bearer " + boot.token };
  const post = async (u, b, m = "POST") => (await fetch(BASE + u.replace(/^\//, ""), { method: m, headers: H, body: JSON.stringify(b) })).json();
  await post("/api/agency", { siret: "12345678900011", address: "1 rue de l'Essai" }, "PUT");
  const cl = await post("/api/clients", { name: "Maîtrise d'ouvrage test" });
  const p = await post("/api/projects", { code: "ERG-1", name: "Maison test ergonomie", client_id: cl.id, city: "Nantes" });
  const k = await post("/api/fee-contracts", { project_id: p.id, lines: [{ phase_code: "ESQ", amount_ht: 4000 }, { phase_code: "PRO", amount_ht: 9000 }] });
  await post(`/api/fee-contracts/${k.id}/sign`, {});
  await post("/api/actions", { project_id: p.id, title: "Relire le CCTP", due_date: "2026-12-20" });
  await post("/api/time-entries", { project_id: p.id, phase_code: "ESQ", hours: "3,5" });

  const report = {};
  for (const [label, vp] of VIEWPORTS) {
    const ctx = await browser.newContext({ bypassCSP: true /* outil de test : injection d'axe-core */, viewport: vp, locale: "fr-FR", timezoneId: "Europe/Paris", isMobile: label === "smartphone", hasTouch: label !== "bureau" });
    const page = await ctx.newPage();
    const errs = [];
    page.on("pageerror", (e) => errs.push(e.message));
    page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) errs.push(m.text()); });
    await page.goto(BASE + "#/");
    await page.evaluate((t) => localStorage.setItem("a41.token", t), boot.token);
    const problems = { erreurs_js: [], debordement: [], sans_nom: [], axe: {} };
    for (const r0 of ROUTES) {
      const r = r0.replace(":pid", p.id);
      errs.length = 0;
      await page.goto("about:blank");
      await page.goto(BASE + "#" + r);
      await page.waitForLoadState("networkidle").catch(() => {});
      await page.waitForTimeout(500);
      if (errs.length) problems.erreurs_js.push(`${r0} : ${errs[0].slice(0, 160)}`);
      const ov = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      if (ov > 1) problems.debordement.push(`${r0} (+${ov}px)`);
      const unnamed = await page.evaluate(() => {
        const name = (el) => (el.getAttribute("aria-label") || el.getAttribute("title") || el.innerText || el.getAttribute("aria-labelledby") || "").trim();
        const out = [];
        document.querySelectorAll("button, a[href], [role=button]").forEach((el) => { if (el.offsetParent && !name(el) && !el.querySelector("img[alt]:not([alt=''])")) out.push(el.outerHTML.slice(0, 90)); });
        document.querySelectorAll("input:not([type=hidden]), select, textarea").forEach((el) => {
          if (!el.offsetParent) return;
          const lab = el.id && document.querySelector(`label[for="${el.id}"]`);
          if (!lab && !el.closest("label") && !el.getAttribute("aria-label") && !el.getAttribute("aria-labelledby") && !el.getAttribute("title") && !el.getAttribute("placeholder")) out.push(el.outerHTML.slice(0, 90));
        });
        return out;
      });
      if (unnamed.length) problems.sans_nom.push(`${r0} : ${unnamed.length} (${unnamed[0]})`);
      await page.addScriptTag({ content: AXE });
      const ax = await page.evaluate(async () => (await window.axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] } }))
        .violations.map((v) => ({ id: v.id, impact: v.impact, n: v.nodes.length, exemple: v.nodes[0]?.target?.join(" "),
          contrastes: v.id === "color-contrast" ? v.nodes.map((n) => { const d = (n.any[0] || {}).data || {}; return `${d.fgColor}/${d.bgColor} ${d.contrastRatio} ${d.fontSize || ""} ${(n.html || "").slice(0, 70)}`; }) : undefined })));
      for (const v of ax) {
        const e = (problems.axe[v.id] ||= { impact: v.impact, routes: [], noeuds: 0, exemple: v.exemple });
        e.routes.push(r0); e.noeuds += v.n;
        if (v.contrastes) (e.contrastes ||= []).push(...v.contrastes);
      }
    }
    report[label] = problems;
    check(`${label} ${vp.width}px : aucune erreur JavaScript sur ${ROUTES.length} routes`, !problems.erreurs_js.length, problems.erreurs_js.slice(0, 3).join(" | "));
    check(`${label} ${vp.width}px : aucun débordement horizontal`, !problems.debordement.length, problems.debordement.join(", "));
    check(`${label} ${vp.width}px : boutons, liens et champs ont un nom accessible`, !problems.sans_nom.length, problems.sans_nom.slice(0, 3).join(" | "));
    const serious = Object.entries(problems.axe).filter(([, v]) => ["critical", "serious"].includes(v.impact));
    check(`${label} ${vp.width}px : aucune violation axe critique ou sérieuse (WCAG 2.1 AA)`, !serious.length,
      serious.map(([id, v]) => `${id} (${v.impact}, ${v.noeuds} élément(s), ${v.routes.length} route(s), ex. ${v.exemple})`).join(" | "));
    if (label === "bureau") {
      // clavier : 25 tabulations depuis la page d'accueil ; chaque élément atteint doit montrer un focus visible
      await page.goto(BASE + "#/"); await page.waitForLoadState("networkidle").catch(() => {}); await page.waitForTimeout(400);
      const noFocus = [];
      let reached = 0;
      for (let i = 0; i < 25; i++) {
        await page.keyboard.press("Tab");
        const f = await page.evaluate(() => {
          const el = document.activeElement;
          if (!el || el === document.body) return null;
          const s = getComputedStyle(el);
          const visible = (s.outlineStyle !== "none" && parseFloat(s.outlineWidth) > 0) || (s.boxShadow && s.boxShadow !== "none");
          return { visible, tag: el.outerHTML.slice(0, 80) };
        });
        if (f) { reached++; if (!f.visible) noFocus.push(f.tag); }
      }
      report.clavier = { elements_atteints: reached, sans_focus_visible: noFocus };
      check("Clavier : la tabulation parcourt l'interface", reached >= 10, `${reached} élément(s) atteints`);
      check("Clavier : focus visible sur chaque élément atteint", !noFocus.length, noFocus.slice(0, 3).join(" | "));
    }
    await ctx.close();
  }
  report.interactions = await interactions(browser, boot.token, p);
  const dir = path.resolve(__dirname, "../reports");
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, "ergonomie.json"), JSON.stringify(report, null, 1));
  await browser.close();
}

// ── Interactions clavier et petit écran ─────────────────────────────────────────────────────────────────────────
const MAIN_390 = ["/projets/:pid?onglet=equipe", "/projets/:pid?onglet=terrain", "/projets/:pid?onglet=mission", "/projets/:pid?onglet=honoraires",
  "/taches", "/honoraires", "/charge", "/temps", "/devis", "/agenda", "/equipe", "/parametres?onglet=missions", "/historique", "/page-introuvable"];
const CASES = ["/projets/:pid?onglet=mission", "/parametres?onglet=missions", "/parametres?onglet=notifications", "/taches"];

async function interactions(browser, token, p) {
  const out = {};
  const open = async (page, route) => {
    await page.goto("about:blank"); await page.goto(BASE + "#" + route.replace(":pid", p.id));
    await page.waitForLoadState("networkidle").catch(() => {}); await page.waitForTimeout(500);
  };
  const newPage = async (vp) => {
    const ctx = await browser.newContext({ viewport: vp, locale: "fr-FR", timezoneId: "Europe/Paris" });
    const page = await ctx.newPage();
    await page.goto(BASE + "#/");
    await page.evaluate(([t, pid]) => { localStorage.setItem("a41.token", t); localStorage.setItem("a41.project", pid); localStorage.removeItem("a41.nav.mini"); }, [token, p.id]);
    return { ctx, page };
  };
  // le déclencheur est marqué, ouvert au clavier (focus + Entrée) ; on lit l'état puis on appuie sur Échap
  const trigger = async (page, sel) => {
    const t = page.locator(sel).first();
    if (!(await t.count())) return false;
    await page.evaluate(() => document.querySelectorAll("[data-erg]").forEach((e) => e.removeAttribute("data-erg")));
    await t.evaluate((el) => { el.setAttribute("data-erg", "declencheur"); el.focus(); });
    await page.keyboard.press("Enter"); await page.waitForTimeout(350);
    return true;
  };
  const focusBack = (page) => page.evaluate(() => document.activeElement?.getAttribute("data-erg") === "declencheur");
  const focusIn = (page, sel) => page.evaluate((s) => { const d = document.querySelector(s); return !!d && d.contains(document.activeElement); }, sel);

  // 1. bureau : menus déroulants et tiroir de l'assistant
  {
    const { ctx, page } = await newPage({ width: 1440, height: 900 });
    await open(page, "/projets");
    const menus = [["Notifications", "header button[aria-label^='Notifications']"], ["Réglages du module", "main button[aria-label='Réglages du module']"],
      ["Menu personnel", "aside button[aria-haspopup=menu]"]];
    for (const [nom, sel] of menus) {
      const ok = await trigger(page, sel);
      const ouvert = ok && (await page.locator("[data-erg=declencheur]").getAttribute("aria-expanded")) === "true";
      await page.keyboard.press("Escape"); await page.waitForTimeout(250);
      const ferme = ok && (await page.locator("[data-erg=declencheur]").getAttribute("aria-expanded")) === "false";
      const retour = ok && (await focusBack(page));
      out[`echap_${nom}`] = { trouve: ok, ouvert, ferme, retour };
      check(`Échap : « ${nom} » s'ouvre au clavier, se ferme à Échap et rend le focus au bouton`, ok && ouvert && ferme && retour, JSON.stringify(out[`echap_${nom}`]));
    }
    const DLG = "[role=dialog][aria-label='Assistant Archipel41']";
    const ok = await trigger(page, "header button[aria-label=Assistant]");
    const dlg = ok && (await page.locator(DLG).count()) > 0 && (await page.getAttribute(DLG, "aria-modal")) === "true";
    const dedans = ok && (await focusIn(page, DLG));
    await page.keyboard.press("Escape"); await page.waitForTimeout(300);
    const ferme = ok && !(await page.locator(DLG).count());
    const retour = ok && (await focusBack(page));
    out.assistant = { trouve: ok, dialog: dlg, focus_dedans: dedans, ferme, retour };
    check("Échap : le tiroir de l'assistant est une fenêtre (role=dialog, aria-modal), focus dedans, fermé par Échap, focus rendu", ok && dlg && dedans && ferme && retour, JSON.stringify(out.assistant));

    // 2. fenêtre modale « Nouvelle opération » : focus déplacé, piégé, rendu
    const MOD = "[role=dialog][aria-modal=true][aria-label='Nouvelle opération']";
    const okm = await trigger(page, "main button:has-text('Nouvelle opération')");
    const dedansM = okm && (await focusIn(page, MOD));
    let sorti = -1;
    for (let i = 0; okm && i < 30; i++) { await page.keyboard.press(i % 7 === 6 ? "Shift+Tab" : "Tab"); if (!(await focusIn(page, MOD))) { sorti = i + 1; break; } }
    await page.keyboard.press("Escape"); await page.waitForTimeout(300);
    const fermeM = okm && !(await page.locator(MOD).count());
    const retourM = okm && (await focusBack(page));
    out.modale = { trouvee: okm, focus_a_l_ouverture: dedansM, sortie_apres_tab: sorti, fermee: fermeM, retour: retourM };
    check("Fenêtre modale : focus à l'ouverture, piégé sur 30 tabulations, Échap ferme, focus rendu au bouton", okm && dedansM && sorti === -1 && fermeM && retourM, JSON.stringify(out.modale));

    // 3. lien d'évitement puis ligne du tableau des opérations ouverte au clavier
    await open(page, "/projets");
    await page.keyboard.press("Tab");
    const premier = await page.evaluate(() => (document.activeElement?.textContent || "").trim());
    await page.keyboard.press("Enter"); await page.waitForTimeout(150);
    const surMain = await page.evaluate(() => document.activeElement?.id === "contenu");
    let ligne = null;
    for (let i = 0; i < 40 && !ligne; i++) {
      await page.keyboard.press("Tab");
      ligne = await page.evaluate(() => { const a = document.activeElement; return a && a.closest("tbody") && a.matches("a[href], button") ? a.textContent.trim() : null; });
    }
    if (ligne) { await page.keyboard.press("Enter"); await page.waitForTimeout(600); }
    const url = page.url();
    out.clavier_ligne = { premier_arret: premier, lien_vers_main: surMain, ligne, url_apres_entree: url.split("#")[1] };
    check("Clavier : le premier arrêt est « Aller au contenu » et mène à <main>", /Aller au contenu/.test(premier) && surMain, JSON.stringify({ premier, surMain }));
    check("Clavier : une ligne du tableau des opérations s'atteint par Tab et s'ouvre par Entrée", !!ligne && url.includes(`/projets/${p.id}`), JSON.stringify(out.clavier_ligne));

    // 5. cases à cocher : cible effective (étiquette englobante) d'au moins 24 × 24 px
    const petites = []; let n = 0;
    for (const r of CASES) {
      await open(page, r);
      const res = await page.evaluate(() => Array.from(document.querySelectorAll("main input[type=checkbox], main input[type=radio]")).filter((c) => c.offsetParent).map((c) => {
        const lab = c.closest("label"); const rc = (lab || c).getBoundingClientRect();
        return { w: Math.round(rc.width), h: Math.round(rc.height), nom: c.getAttribute("aria-label") || (lab?.textContent || "").trim().slice(0, 40) };
      }));
      n += res.length;
      for (const x of res) if (x.w < 24 || x.h < 24) petites.push(`${r} : ${x.nom} ${x.w}×${x.h}`);
    }
    out.cases = { mesurees: n, sous_24px: petites };
    check(`Cibles : ${n} case(s) à cocher mesurée(s), toutes d'au moins 24 × 24 px`, n > 0 && !petites.length, petites.slice(0, 4).join(" | "));
    await ctx.close();
  }

  // smartphone 390 px : tiroir de navigation, débordement de <main>
  {
    const { ctx, page } = await newPage({ width: 390, height: 844 });
    await open(page, "/");
    const DRW = "[role=dialog][aria-modal=true][aria-label='Menu de navigation']";
    const ok = await trigger(page, "header button[aria-label=Menu]");
    const dlg = ok && (await page.locator(DRW).count()) > 0;
    const dedans = ok && (await focusIn(page, DRW));
    let sorti = -1;
    for (let i = 0; ok && i < 20; i++) { await page.keyboard.press("Tab"); if (!(await focusIn(page, DRW))) { sorti = i + 1; break; } }
    await page.keyboard.press("Escape"); await page.waitForTimeout(300);
    const ferme = ok && !(await page.locator(DRW).count());
    const retour = ok && (await focusBack(page));
    out.tiroir_mobile = { trouve: ok, dialog: dlg, focus_dedans: dedans, sortie_apres_tab: sorti, ferme, retour };
    check("390 px : le menu de navigation est une fenêtre, garde le focus, se ferme à Échap et rend le focus au bouton « Menu »", ok && dlg && dedans && sorti === -1 && ferme && retour, JSON.stringify(out.tiroir_mobile));
    const select = await page.locator("select[aria-label='Projet actif']:visible").count();
    check("390 px : le projet actif est visible et modifiable", select > 0, `${select} sélecteur(s) visible(s)`);
    const deb = [];
    for (const r of MAIN_390) {
      await open(page, r);
      const ov = await page.evaluate(() => { const m = document.querySelector("main"); return m ? m.scrollWidth - m.clientWidth : -1; });
      if (ov > 1) deb.push(`${r} (+${ov}px)`);
    }
    out.debordement_main_390 = deb;
    check(`390 px : aucun débordement horizontal de <main> sur ${MAIN_390.length} écrans à tableaux`, !deb.length, deb.join(", "));
    await ctx.close();
  }
  return out;
}

main()
  .catch((e) => { console.error(e); results.push({ name: "Exécution de l'audit ergonomique", ok: false, detail: String(e).slice(0, 300) }); })
  .finally(() => {
    if (server) server.kill();
    const ok = results.filter((r) => r.ok).length;
    console.log(`\n${ok}/${results.length} vérifications réussies`);
    process.exit(ok === results.length ? 0 : 1);
  });
