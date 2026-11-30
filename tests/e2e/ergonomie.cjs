/**
 * Audit 1.6 — ergonomie et accessibilité de TOUTES les routes, à trois largeurs (smartphone, tablette, bureau).
 *   node tests/e2e/ergonomie.cjs
 * Pour chaque route : erreurs JavaScript, débordement horizontal, boutons et champs sans nom accessible, règles axe-core
 * (WCAG 2.1 A/AA, contraste compris) ; au bureau : navigation au clavier (Tab) avec focus visible.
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
  const dir = path.resolve(__dirname, "../reports");
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, "ergonomie.json"), JSON.stringify(report, null, 1));
  await browser.close();
}

main()
  .catch((e) => { console.error(e); results.push({ name: "Exécution de l'audit ergonomique", ok: false, detail: String(e).slice(0, 300) }); })
  .finally(() => {
    if (server) server.kill();
    const ok = results.filter((r) => r.ok).length;
    console.log(`\n${ok}/${results.length} vérifications réussies`);
    process.exit(ok === results.length ? 0 : 1);
  });
