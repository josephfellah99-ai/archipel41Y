/**
 * Audit d'accès (16/12/2026) — application Windows : le moteur local garde le même port d'un lancement à l'autre
 * (desktop/electron/port.js). Sans cela, la session, les préférences et la file hors connexion, rangées par adresse
 * (port compris), étaient perdues à chaque ouverture et l'identifiant était redemandé.
 *   node tests/desktop/port.cjs
 * Résultat : tests/reports/desktop_port.json
 */
const assert = require("assert");
const fs = require("fs");
const net = require("net");
const os = require("os");
const path = require("path");
const { stablePort, portFree } = require("../../desktop/electron/port");

const results = [];
const check = (name, ok, detail = "") => { results.push({ name, ok: !!ok, detail }); console.log(`${ok ? "✔" : "✘"} ${name}${detail ? " — " + detail : ""}`); };
const occupy = (port) => new Promise((resolve, reject) => { const s = net.createServer(); s.once("error", reject); s.listen(port, "127.0.0.1", () => resolve(s)); });

(async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "a41-port-"));
  const file = path.join(dir, "port.json");
  // port par défaut de test, libre sur la machine de test
  let def = 47000 + Math.floor(Math.random() * 1000);
  while (!(await portFree(def))) def++;

  const a = await stablePort(file, { defaultPort: def });
  check("premier lancement : port par défaut", a.port === def && a.source === "par défaut", `${a.port}`);
  check("port conservé dans le profil", JSON.parse(fs.readFileSync(file, "utf8")).port === def);
  const b = await stablePort(file, { defaultPort: def });
  check("deuxième lancement : même port (même adresse, session conservée)", b.port === a.port && !b.changed, `${b.port}`);

  // port conservé occupé par un autre programme ET port par défaut occupé : port libre, conservé à son tour
  const s1 = await occupy(def);
  const c = await stablePort(file, { defaultPort: def });
  check("ports habituels occupés : port libre de repli", c.port !== def && c.changed, `${c.port}`);
  const d = await stablePort(file, { defaultPort: def });
  s1.close();
  check("repli conservé au lancement suivant", d.port === c.port && !d.changed, `${d.port}`);

  // fichier abîmé : port par défaut, sans erreur
  fs.writeFileSync(file, "{pas du json");
  const e = await stablePort(file, { defaultPort: def });
  check("fichier port.json illisible : port par défaut", e.port === def);

  // câblage : main.js utilise port.js avec un fichier du profil ; port.js est embarqué dans l'installateur
  const main = fs.readFileSync(path.join(__dirname, "../../desktop/electron/main.js"), "utf8");
  const pkg = require("../../desktop/electron/package.json");
  check("main.js : stablePort(path.join(userData, \"port.json\"))", /stablePort\(path\.join\(userData, "port\.json"\)\)/.test(main));
  check("main.js : plus de port tiré au hasard à chaque lancement", !/listen\(0,/.test(main));
  check("port.js dans les fichiers de l'installateur", pkg.build.files.includes("port.js"));
  const nsh = fs.readFileSync(path.join(__dirname, "../../desktop/installer/installer.nsh"), "utf8");
  check("raccourci « Réinitialiser un mot de passe » créé et retiré", /customInstall[\s\S]*CreateShortCut[\s\S]*reinitialiser_mot_de_passe\.bat/.test(nsh)
    && /customUnInstall[\s\S]*Delete "\$SMPROGRAMS\\Archipel41 - Réinitialiser un mot de passe\.lnk"/.test(nsh));

  fs.rmSync(dir, { recursive: true, force: true });
  const out = path.join(__dirname, "../reports/desktop_port.json");
  fs.writeFileSync(out, JSON.stringify({ at: new Date().toISOString(), results, ok: results.every((r) => r.ok) }, null, 1));
  assert(results.every((r) => r.ok), "contrôles en échec");
})().catch((e) => { console.error(e); process.exit(1); });
