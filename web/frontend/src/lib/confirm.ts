/** 1.12 — confirmation des actions sensibles, rendue par la fenêtre de l'application (même aspect que `Confirm`)
 *  au lieu de la boîte native du navigateur. Usage : `if (!(await confirmer("Supprimer ce commentaire ?", { action: "Supprimer" }))) return;`
 *  L'hôte (`ConfirmHost`, components/ui.tsx) est monté une seule fois dans main.tsx. */
export type ConfirmOptions = { title?: string; action?: string; danger?: boolean };
export type ConfirmRequest = ConfirmOptions & {
  message: string;
  /** présent : la fenêtre demande une saisie (remplace window.prompt, que l'application de bureau Electron ne prend pas en charge) */
  saisie?: { defaut: string; long?: boolean };
  /** ok = bouton d'action ; valeur = texte saisi */
  resolve: (ok: boolean, valeur?: string) => void;
};

let show: ((r: ConfirmRequest) => void) | null = null;
let ouverte = false;

/** Vrai pendant qu'une confirmation est affichée : les fenêtres placées dessous ignorent alors la touche Échap. */
export const confirmationOuverte = () => ouverte;

export function _brancherHote(fn: ((r: ConfirmRequest) => void) | null) { show = fn; }
export function _marquerOuverte(v: boolean) { ouverte = v; }

export function confirmer(message: string, opts: ConfirmOptions = {}): Promise<boolean> {
  // sans hôte monté (cas qui ne devrait pas arriver), on retombe sur la boîte native : jamais d'action sans confirmation
  if (!show) return Promise.resolve(window.confirm(message));
  return new Promise((resolve) => show!({ danger: true, ...opts, message, resolve: (ok) => resolve(ok) }));
}

/** Saisie d'un texte court dans la fenêtre de l'application. Renvoie le texte, ou null si la personne annule
 *  (même contrat que window.prompt). Usage : `const motif = await saisir("Motif du refus :", { action: "Refuser" });` */
export function saisir(message: string, opts: ConfirmOptions & { defaut?: string; long?: boolean } = {}): Promise<string | null> {
  const { defaut = "", long, ...reste } = opts;
  if (!show) return Promise.resolve(window.prompt(message, defaut));
  return new Promise((resolve) => show!({ danger: false, action: "Valider", ...reste, message, saisie: { defaut, long },
    resolve: (ok, valeur) => resolve(ok ? (valeur ?? "") : null) }));
}
