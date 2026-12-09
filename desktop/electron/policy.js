/**
 * Audit 1.11 — règles de sécurité de l'application de bureau, regroupées pour être testées (tests/desktop/durcissement.cjs).
 */

// Formats refusés à l'ouverture dans un logiciel du poste : ils exécutent du code, installent un programme ou montent
// un disque à l'ouverture (compléments Excel .xll, images disque, paquets d'installation, aide compilée, raccourcis…).
const BLOCKED = /\.(exe|msi|msix|msixbundle|appx|appxbundle|appinstaller|msp|mst|bat|cmd|com|scr|ps1|psm1|psd1|ps1xml|psc1|vbs|vbe|js|jse|wsf|wsh|wsc|hta|lnk|reg|jar|cpl|msc|pif|application|appref-ms|url|xll|xla|xlam|ppam|iso|img|vhd|vhdx|chm|hlp|inf|scf|settingcontent-ms|library-ms|search-ms|diagcab|gadget|sys|dll|ocx|py|pyw|pyc)$/i;

// Permissions du navigateur accordées au seul moteur local, et seulement celles dont l'interface se sert.
const ALLOWED_PERMISSIONS = new Set(["notifications", "clipboard-sanitized-write", "fullscreen"]);

function sameOrigin(url, appOrigin) {
  try { return new URL(url).origin === appOrigin; } catch { return false; }
}

// Un appel natif n'est accepté que de la fenêtre principale, de son cadre principal, et d'une page du moteur local.
function trustedSender(e, mainContents, appOrigin) {
  try {
    return Boolean(mainContents && e && e.sender === mainContents && e.senderFrame && e.senderFrame === e.sender.mainFrame
      && sameOrigin(e.senderFrame.url, appOrigin));
  } catch {
    return false;
  }
}

function permissionAllowed(permission, requestingUrl, appOrigin) {
  return ALLOWED_PERMISSIONS.has(permission) && sameOrigin(requestingUrl, appOrigin);
}

module.exports = { BLOCKED, ALLOWED_PERMISSIONS, trustedSender, permissionAllowed, sameOrigin };
