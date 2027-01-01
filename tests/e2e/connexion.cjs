/**
 * Audit d'accès (16/12/2026) dans le navigateur : un administrateur crée un compte, la personne se connecte.
 * Adresse saisie avec majuscules et espaces, mauvais onglet, premier mot de passe à changer, « Rester connecté »,
 * aide « mot de passe oublié ». Agence et comptes fictifs, base temporaire.
 *   node tests/e2e/connexion.cjs [--shots dossier]
 */
const { chromium } = require("playwright");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const os = require("os");

const ROOT = path.resolve(__dirname, "../..");
const PY = process.env.ARCHIPEL_PYTHON || path.join(ROOT, ".venv/bin/python");
const PORT = 24000 + Math.floor(Math.random() * 2000);
const BASE = `http://127.0.0.1:${PORT}/`;
const SHOTS = process.argv.includes("--shots") ? path.resolve(process.argv[process.argv.indexOf("--shots") + 1]) : null;
const ADMIN_PW = "Agence#2026secure";      // mots de passe fictifs de test
const INITIAL_PW = "Initial#2026abc";
const OWN_PW = "Personnel#2026xyz";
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
async function startServer() {
  const data = fs.mkdtempSync(path.join(os.tmpdir(), "a41cnx_"));
  server = spawn(PY, ["-m", "app"], { cwd: path.join(ROOT, "web/backend"), env: { ...process.env, ARCHIPEL_MODE: "server", ARCHIPEL_DATA_DIR: data, ARCHIPEL_PORT: String(PORT), ARCHIPEL_DATABASE_URL: "" }, stdio: "ignore" });
  for (let i = 0; i < 100; i++) {
    try { const r = await fetch(BASE + "api/health"); if (r.ok) return; } catch { /* démarrage */ }
    await sleep(200);
  }
  throw new Error("serveur non démarré");
}
const field = (scope, label) => scope.locator(`label:has(span.label:text-is("${label}"))`).locator("input, select, textarea").first();
const token = (page) => page.evaluate(() => localStorage.getItem("a41.token"));
const claims = (t) => JSON.parse(Buffer.from(t.split(".")[1], "base64url").toString());

async function logout(page) {
  await page.evaluate(async () => {
    await fetch("/api/auth/logout", { method: "POST", headers: { Authorization: "Bearer " + localStorage.getItem("a41.token") } });
    localStorage.removeItem("a41.token");
  });
  await page.goto("about:blank");
  await page.goto(BASE);
  await page.waitForSelector("text=Connexion");
}
async function fillLogin(page, email, password, remember = false) {
  await page.fill("input[type=email]", email);
  await page.fill("input[type=password]", password);
  const box = page.getByRole("checkbox", { name: /Rester connecté/ });
  if (remember) await box.check(); else await box.uncheck();
  await page.click("form button.btn-primary");
}

async function main() {
  if (SHOTS) fs.mkdirSync(SHOTS, { recursive: true });
  await startServer();
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 860 }, locale: "fr-FR", timezoneId: "Europe/Paris" });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));

  // 1. création de l'agence (premier lancement) : l'adresse de l'administrateur est saisie avec des majuscules
  await page.goto(BASE);
  await page.waitForSelector("text=Bienvenue dans Archipel41");
  await page.fill("input[placeholder='Atelier …']", "[TEST] Atelier Connexion");
  const inputs = page.locator("form input");
  await inputs.nth(3).fill("Camille Test");
  await inputs.nth(4).fill("Camille.Test@Atelier-Connexion.fr");
  await inputs.nth(5).fill(ADMIN_PW);
  await inputs.nth(6).fill(ADMIN_PW);
  await page.click("button:has-text(\"Créer l'agence et me connecter\")");
  await page.waitForSelector("text=/Bon(jour|soir) Camille/");
  check("Agence créée, administrateur connecté", true);

  // 2. l'administrateur crée un collaborateur ; adresse tapée avec majuscules et espace final
  await page.goto(BASE + "#/equipe");
  await page.click("button.btn-primary:has-text('Collaborateur')");
  const dlg = page.locator("[role=dialog]");
  await field(dlg, "Nom complet").fill("Léa Test");
  await field(dlg, "E-mail (identifiant)").fill("Lea.Test@Atelier-Connexion.fr");
  await field(dlg, "Mot de passe initial").fill(INITIAL_PW);
  await dlg.locator("button:has-text('Enregistrer')").click();
  await page.waitForSelector("text=Léa Test");
  const users = await page.evaluate(async () => (await fetch("/api/users", { headers: { Authorization: "Bearer " + localStorage.getItem("a41.token") } })).json());
  check("Compte enregistré sous une adresse unique en minuscules", users.some((u) => u.email === "lea.test@atelier-connexion.fr"));

  // 3. déconnexion ; l'aide « mot de passe oublié » est visible
  await logout(page);
  check("Écran de connexion : aide « mot de passe oublié »", (await page.locator("[data-testid=aide-mot-de-passe]").innerText()).includes("Équipe"));
  check("Écran de connexion : case « Rester connecté sur ce poste (30 jours) », décochée par défaut",
    !(await page.getByRole("checkbox", { name: /Rester connecté sur ce poste \(30 jours\)/ }).isChecked()));
  await shot(page, "connexion_ecran");

  // 4. un seul formulaire (le rôle vient du compte) ; le mot de passe peut être affiché pour vérifier la saisie
  check("Écran de connexion : aucun onglet de rôle à choisir", (await page.locator("[role=tab]").count()) === 0);
  await page.fill("#connexion-mdp", "Essai-Affichage");
  await page.click("button[aria-label='Afficher le mot de passe']");
  const visible = (await page.getAttribute("#connexion-mdp", "type")) === "text";
  await page.click("button[aria-label='Masquer le mot de passe']");
  check("Bouton « Afficher le mot de passe » : affiche puis masque la saisie", visible && (await page.getAttribute("#connexion-mdp", "type")) === "password");
  await page.click("button:has-text(\"J'ai un code d'invitation\")");
  const inviteOk = (await page.locator("input[aria-label=\"Code d'invitation\"]").count()) === 1;
  await page.click("button:has-text(\"Se connecter avec un compte de l'agence\")");
  check("Lien « J'ai un code d'invitation » : ouvre l'accès invité, puis retour au formulaire", inviteOk && (await page.locator("input[type=email]").count()) === 1);

  // 5. adresse saisie autrement (majuscules, espaces) : connexion, puis mot de passe personnel
  await fillLogin(page, "  LEA.TEST@atelier-connexion.FR ", INITIAL_PW);
  await page.waitForSelector("text=Mot de passe reçu");
  check("Connexion avec l'adresse en majuscules et espaces ; changement du mot de passe initial demandé", true);
  await field(page, "Mot de passe reçu").fill(INITIAL_PW);
  await field(page, "Nouveau mot de passe").fill(OWN_PW);
  await field(page, "Confirmation").fill(OWN_PW);
  await page.click("form button.btn-primary");
  // la page « Choisissez votre mot de passe » dit elle-même « Bonjour Léa » : attendre qu'elle ait disparu (mot de passe
  // enregistré par le serveur) avant de chercher l'accueil, sinon la déconnexion qui suit coupait l'enregistrement en cours
  await page.waitForSelector("text=Choisissez votre mot de passe", { state: "detached" });
  await page.waitForSelector("text=/Bon(jour|soir) Léa/");
  check("Mot de passe personnel enregistré, espace de travail ouvert", true);
  const t1 = claims(await token(page));
  check("Session normale : 12 h au plus, sans « Rester connecté »", !t1.rem && t1.exp - t1.iat <= 12 * 3600);

  // 6. « Rester connecté » : session de 30 jours, conservée après fermeture et réouverture de la fenêtre
  await logout(page);
  await fillLogin(page, "lea.test@atelier-connexion.fr", OWN_PW, true);
  await page.waitForSelector("text=/Bon(jour|soir) Léa/");
  const t2 = claims(await token(page));
  check("« Rester connecté » : session de 30 jours", t2.rem === 1 && t2.exp - t2.iat >= 29 * 86400, `${Math.round((t2.exp - t2.iat) / 86400)} jours`);
  const state = await ctx.storageState();
  await ctx.close();
  const ctx2 = await browser.newContext({ viewport: { width: 1280, height: 860 }, locale: "fr-FR", storageState: state });
  const p2 = await ctx2.newPage();
  p2.on("pageerror", (e) => errors.push(e.message));
  await p2.goto(BASE);
  await p2.waitForSelector("text=/Bon(jour|soir) Léa/", { timeout: 15000 });
  check("Fenêtre fermée puis rouverte (même adresse) : toujours connectée, sans ressaisie", true);

  // 7. l'administrateur se connecte par le même formulaire et retrouve l'Administration
  await logout(p2);
  await fillLogin(p2, "camille.test@atelier-connexion.fr", ADMIN_PW);
  await p2.waitForSelector("text=/Bon(jour|soir) Camille/");
  check("Administrateur : même formulaire, accès à l'Administration", (await p2.locator("aside >> text=Administration").count()) > 0);

  check("Aucune erreur JavaScript", errors.length === 0, errors.slice(0, 3).join(" | "));
  await browser.close();
}

main()
  .catch((e) => { console.error(e); results.push({ name: "exécution : " + e.message.split("\n")[0], ok: false }); })
  .finally(() => {
    if (server) server.kill();
    const ok = results.filter((r) => r.ok).length;
    console.log(`\n${ok}/${results.length} vérifications réussies`);
    fs.writeFileSync(path.join(ROOT, "tests/reports/connexion_e2e.json"), JSON.stringify({ at: new Date().toISOString(), results }, null, 1));
    process.exit(ok === results.length ? 0 : 1);
  });
