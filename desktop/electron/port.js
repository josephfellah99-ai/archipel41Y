/**
 * Port stable du moteur local (audit d'accès, 16/12/2026).
 *
 * L'interface est servie par http://127.0.0.1:<port>. Le navigateur intégré range la session (jeton de connexion),
 * les préférences et la file des modifications hors connexion PAR ADRESSE, port compris : avec un port tiré au hasard
 * à chaque lancement, la session précédente devenait introuvable et l'identifiant était redemandé à chaque ouverture.
 * Le port est donc conservé d'un lancement à l'autre (fichier port.json du profil), avec un port par défaut fixe ;
 * un port libre n'est tiré au hasard que si les deux sont occupés par un autre programme, et il est conservé à son tour.
 */
const fs = require("fs");
const net = require("net");

const DEFAULT_PORT = 41041;

function portFree(port, host = "127.0.0.1") {
  return new Promise((resolve) => {
    const srv = net.createServer();
    srv.unref();
    srv.once("error", () => resolve(false));
    srv.listen(port, host, () => srv.close(() => resolve(true)));
  });
}

function randomFreePort(host = "127.0.0.1") {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.unref();
    srv.on("error", reject);
    srv.listen(0, host, () => {
      const { port } = srv.address();
      srv.close(() => resolve(port));
    });
  });
}

const valid = (p) => Number.isInteger(p) && p > 1024 && p < 65536;

function readSaved(file) {
  try {
    const p = JSON.parse(fs.readFileSync(file, "utf8")).port;
    return valid(p) ? p : null;
  } catch {
    return null;
  }
}

/** Port à utiliser : celui du lancement précédent, sinon le port par défaut, sinon un port libre ; retourne {port, source}. */
async function stablePort(file, { defaultPort = DEFAULT_PORT, host = "127.0.0.1" } = {}) {
  const saved = readSaved(file);
  let port = null;
  let source = null;
  for (const [p, s] of [[saved, "conservé"], [defaultPort, "par défaut"]]) {
    if (valid(p) && (await portFree(p, host))) { port = p; source = s; break; }
  }
  if (!port) { port = await randomFreePort(host); source = "libre (ports habituels occupés)"; }
  if (port !== saved) {
    try { fs.writeFileSync(file, JSON.stringify({ port }), "utf8"); } catch { /* profil en lecture seule : port non conservé */ }
  }
  return { port, source, changed: saved !== null && port !== saved };
}

module.exports = { DEFAULT_PORT, portFree, randomFreePort, stablePort };
