/**
 * 1.12 — les confirmations sont désormais des fenêtres de l'application (confirmer(), components/ui.tsx), plus la boîte
 * native du navigateur. En test, on les accepte comme on acceptait la boîte native : un observateur clique le bouton
 * marqué data-confirm-ok dès qu'il paraît, et transmet le texte de la fenêtre au test (onMessage).
 * Les saisies (saisir(), ex-window.prompt) passent par la même fenêtre : le texte est demandé à `repondre(message)`
 * puis inscrit dans le champ marqué data-confirm-input avant le clic.
 */
const vus = new WeakSet();
exports.autoConfirm = async (page, onMessage, repondre) => {
  if (vus.has(page)) return;
  vus.add(page);
  await page.exposeFunction("__a41ConfirmVue", (texte) => { if (onMessage) onMessage(texte); });
  await page.exposeFunction("__a41Reponse", (texte) => (repondre ? repondre(texte) : ""));
  await page.addInitScript(() => {
    const cliques = new WeakSet();
    const regarder = () => {
      const b = document.querySelector("[data-confirm-ok]");
      if (!b || cliques.has(b)) return;
      cliques.add(b);
      const fen = b.closest("[role=dialog]");
      const texte = fen ? fen.innerText : "";
      try { window.__a41ConfirmVue(texte); } catch (e) { /* page en cours de fermeture */ }
      const champ = fen && fen.querySelector("[data-confirm-input]");
      if (!champ) { setTimeout(() => b.click(), 30); return; }
      Promise.resolve(window.__a41Reponse(texte)).then((v) => {
        // champ contrôlé par React : passer par le setter natif puis signaler la saisie
        const proto = champ.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
        Object.getOwnPropertyDescriptor(proto, "value").set.call(champ, v == null ? "" : String(v));
        champ.dispatchEvent(new Event("input", { bubbles: true }));
        setTimeout(() => b.click(), 30);
      });
    };
    new MutationObserver(regarder).observe(document, { childList: true, subtree: true });
  });
};
