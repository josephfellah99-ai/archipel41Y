// Décision pour toute adresse ouverte depuis l'interface (lien, nouvelle fenêtre, navigation) — audit 1.9.
// « app » : reste dans l'application (moteur local, about:blank, blob: issu du moteur local) ;
// « external » : navigateur, messagerie ou téléphonie par défaut (http, https, mailto, tel uniquement) ;
// « deny » : tout autre protocole (file:, smb:, ms-msdt:, search-ms:, javascript:…), qui ferait lancer par Windows un
//            programme associé à ce protocole. Ces adresses ne sont jamais transmises au système.
function decide(url, appUrl) {
  if (typeof url !== "string") return "deny";
  if (url === "about:blank" || url.startsWith(appUrl)) return "app";
  let u;
  try { u = new URL(url); } catch (_) { return "deny"; }
  if (u.protocol === "blob:" && url.startsWith("blob:" + appUrl.replace(/\/$/, "") + "/")) return "app";
  if (u.protocol === "http:" || u.protocol === "https:" || u.protocol === "mailto:" || u.protocol === "tel:") return "external";
  return "deny";
}

module.exports = { decide };
