import { X, Loader2, Inbox, ChevronRight, Settings2 } from "lucide-react";
import { Fragment, useEffect, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import { parseNum } from "../lib/format";
import { canModule, useApp } from "../lib/app";
import { MODULE_SETTINGS, locate, visibleSections } from "../lib/nav";
import { _brancherHote, _marquerOuverte, confirmer, type ConfirmRequest } from "../lib/confirm";

/** Pile des fenêtres ouvertes, dans l'ordre d'ouverture : seule la dernière traite la touche Échap,
 *  quel que soit l'ordre d'inscription des écouteurs (fenêtres imbriquées, confirmation par-dessus). */
const pileFenetres: object[] = [];

/** Éléments atteignables à la tabulation dans un conteneur (visibles, non désactivés). */
const FOCALISABLES = 'a[href], button:not([disabled]), input:not([disabled]):not([type=hidden]), select:not([disabled]), textarea:not([disabled]), summary, [tabindex]:not([tabindex="-1"])';
export function focalisables(root: HTMLElement | null): HTMLElement[] {
  if (!root) return [];
  return [...root.querySelectorAll<HTMLElement>(FOCALISABLES)].filter((el) => el.getClientRects().length > 0 && !el.closest("[inert]"));
}
/** Tab / Maj+Tab bouclent dans le conteneur (fenêtre modale, tiroir). */
function boucler(e: KeyboardEvent, root: HTMLElement | null) {
  const els = focalisables(root);
  if (!root || !els.length) { e.preventDefault(); root?.focus(); return; }
  const first = els[0], last = els[els.length - 1], a = document.activeElement as HTMLElement | null;
  if (e.shiftKey && (a === first || a === root || !root.contains(a))) { e.preventDefault(); last.focus(); }
  else if (!e.shiftKey && (a === last || !root.contains(a))) { e.preventDefault(); first.focus(); }
}
/** Rend le focus à l'élément mémorisé s'il existe encore et que le focus est perdu (corps de la page). */
function rendreFocus(el: HTMLElement | null) {
  const a = document.activeElement;
  if (el && el.isConnected && (!a || a === document.body)) el.focus();
}

/** Pile des menus et tiroirs ouverts (useDismiss) : Échap ne ferme que le dernier ouvert. */
const pileCalques: object[] = [];

/**
 * Menus et tiroirs (U03) : Échap ferme le dernier calque ouvert et rend le focus à son déclencheur (l'élément qui avait
 * le focus à l'ouverture). Une fenêtre modale ouverte par-dessus garde la priorité sur Échap.
 * `dialog` (tiroirs) : focus placé dans le calque à l'ouverture (élément [data-autofocus], sinon le premier atteignable),
 * tabulation bouclée, focus rendu au déclencheur à la
 * fermeture, quelle qu'en soit la cause.
 */
export function useDismiss(open: boolean, close: () => void, ref: { current: HTMLElement | null }, { dialog = false }: { dialog?: boolean } = {}) {
  const fermer = useRef(close);
  fermer.current = close;
  const jeton = useRef({}).current;
  useEffect(() => {
    if (!open) return;
    const retour = document.activeElement as HTMLElement | null;
    pileCalques.push(jeton);
    if (dialog && ref.current && !ref.current.contains(document.activeElement))
      (ref.current.querySelector<HTMLElement>("[data-autofocus]") || focalisables(ref.current)[0] || ref.current).focus();
    const key = (e: KeyboardEvent) => {
      if (pileFenetres.length || pileCalques[pileCalques.length - 1] !== jeton) return;
      if (e.key === "Escape") { e.preventDefault(); fermer.current(); if (retour?.isConnected) retour.focus(); }
      else if (dialog && e.key === "Tab") boucler(e, ref.current);
    };
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("keydown", key);
      const i = pileCalques.lastIndexOf(jeton);
      if (i >= 0) pileCalques.splice(i, 1);
      if (dialog) rendreFocus(retour);
    };
  }, [open, dialog, jeton, ref]);
}

/**
 * Intitulé principal d'une ligne de tableau ou de liste cliquable (U01) : la ligne devient atteignable au clavier
 * (Tab, puis Entrée ou Espace) sans changer le clic sur la ligne.
 *  - `to` : vrai lien de navigation (le clic sur le lien ne déclenche pas en plus celui de la ligne) ;
 *  - sinon : bouton sans action propre, dont le clic remonte au gestionnaire `onClick` de la ligne.
 * Ne pas y imbriquer d'autre élément interactif.
 */
export function RowLink({ to, children, className = "", label }: { to?: string; children: ReactNode; className?: string; label?: string }) {
  const cls = `py-1 -my-1 text-left rounded-md hover:text-sage focus:outline-none focus-visible:ring-2 focus-visible:ring-sage/50 ${className}`;
  if (to) return <Link to={to} className={cls} aria-label={label} onClick={(e) => e.stopPropagation()}>{children}</Link>;
  return <button type="button" className={cls} aria-label={label}>{children}</button>;
}

/** Conteneur défilant d'un tableau large (U06) : c'est le tableau qui défile, jamais la page ; focalisable au clavier. */
export function TableScroll({ children, label = "Tableau (défilement horizontal)", className = "" }: { children: ReactNode; label?: string; className?: string }) {
  return <div className={`overflow-x-auto scrollbar-thin ${className}`} tabIndex={0} role="region" aria-label={label}>{children}</div>;
}

/** En-tête de page : fil d'Ariane, titre, action(s) principale(s), réglages du module (⚙), puis les sous-pages de la
 *  rubrique en onglets. Fil d'Ariane et onglets sont déduits de l'adresse (lib/nav.ts) : aucune page ne les déclare. */
export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode; icon?: ReactNode }) {
  const { perms } = useApp();
  const loc = useLocation();
  const { section, sub, detail } = locate(loc.pathname, loc.search, perms);
  const subs = section ? visibleSections(perms).find((s) => s.id === section.id)?.subs || [] : [];
  const settings = section ? (MODULE_SETTINGS[section.id] || []).filter((m) => (!m.admin || perms.admin) && (!m.module || canModule(perms, m.module))) : [];
  const crumbs: { label: string; to?: string }[] = [];
  if (section) {
    crumbs.push({ label: section.label, to: subs[0]?.to });
    if (sub && (subs.length > 1 || detail)) crumbs.push({ label: sub.label, to: detail ? sub.to : undefined });
  }
  if (detail || !section) crumbs.push({ label: title });
  return (
    <div className="mb-6" data-zone="en-tete">
      {crumbs.length > 1 && (
        <nav aria-label="Fil d'Ariane" className="text-[13px] text-muted mb-2 flex items-center gap-1 flex-wrap">
          {crumbs.map((c, i) => <Fragment key={i}>{i > 0 && <ChevronRight size={13} aria-hidden="true" />}
            {c.to && i < crumbs.length - 1 ? <Link to={c.to} className="py-1 -my-1 rounded-md hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-sage/50">{c.label}</Link> : <span className={i === crumbs.length - 1 ? "text-ink" : ""}>{c.label}</span>}</Fragment>)}
        </nav>
      )}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div className="min-w-0">
          <h1 className="text-title font-semibold text-ink line-clamp-2 break-words sm:line-clamp-none sm:truncate" title={title}>{title}</h1>
          {subtitle && <div className="text-sm text-muted mt-1 max-w-3xl">{subtitle}</div>}
        </div>
        {(actions || settings.length > 0) && <div className="flex flex-wrap items-center gap-2">
          {settings.length > 0 && <SettingsMenu items={settings} />}
          {actions}
        </div>}
      </div>
      {!detail && subs.length > 1 && (
        <nav aria-label={`Sous-pages : ${section!.label}`} data-subnav className="flex gap-1 border-b border-line mt-5 overflow-x-auto scrollbar-thin">
          {subs.map((x) => (
            <NavLink key={x.to} to={x.to} end aria-current={x === sub ? "page" : undefined}
              className={() => `px-3 py-2.5 text-sm whitespace-nowrap border-b-2 -mb-px transition ${x === sub ? "border-forest text-forest font-medium" : "border-transparent text-muted hover:text-ink"}`}>{x.label}</NavLink>
          ))}
        </nav>
      )}
    </div>
  );
}

/** Réglages du module courant : les mêmes écrans que dans Paramètres, atteints depuis l'endroit où ils servent. */
function SettingsMenu({ items }: { items: { label: string; tab: string }[] }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const close = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);
  useDismiss(open, () => setOpen(false), ref);
  return (
    <div className="relative" ref={ref}>
      <button className="btn-ghost h-9 w-9 p-0" aria-label="Réglages du module" title="Réglages du module" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}><Settings2 size={17} /></button>
      {open && <div className="absolute right-0 top-10 z-30 w-56 card p-1.5 shadow-pop" role="menu">
        {items.map((m) => <Link key={m.tab} role="menuitem" to={`/parametres?onglet=${m.tab}`} className="block rounded-md px-3 py-2 text-sm hover:bg-sunken" onClick={() => setOpen(false)}>{m.label}</Link>)}
      </div>}
    </div>
  );
}

export function Card({ title, actions, children, className = "", pad = true, id }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; pad?: boolean; id?: string }) {
  return (
    <section id={id} className={`card ${className}`}>
      {(title || actions) && (
        <header className="flex flex-wrap items-center justify-between gap-2 px-5 pt-4 pb-2">
          <h2 className="text-sm font-semibold text-ink">{title}</h2>
          <div className="flex flex-wrap gap-2">{actions}</div>
        </header>
      )}
      <div className={pad ? "px-5 pb-5 pt-1" : ""}>{children}</div>
    </section>
  );
}

/** Ton d'alerte : la couleur ne s'applique au chiffre que s'il y a réellement quelque chose à traiter (nombre > 0). */
const STAT_ALERT: Record<string, string> = { danger: "text-danger", warn: "text-warn" };

export function Stat({ label, value, hint, icon, tone = "forest", to, onClick }: {
  label: string; value: ReactNode; hint?: ReactNode; icon?: ReactNode; tone?: string;
  /** destination ou action : le compteur devient cliquable et mène à la liste qu'il résume */
  to?: string; onClick?: () => void;
}) {
  // 1.12 : chiffre d'abord, sans pastille teintée — l'icône (grise, petite) n'est qu'un repère à côté du libellé.
  // Un compteur d'alerte non nul ressort (couleur du chiffre et filet) ; à zéro, il reste neutre comme les autres.
  const actif = typeof value === "number" && value > 0 && !!STAT_ALERT[tone];
  const inner = <>
    <div className="flex items-start gap-1.5 text-xs leading-4 text-muted">{icon && <span className="shrink-0 mt-px [&>svg]:w-3.5 [&>svg]:h-3.5" aria-hidden>{icon}</span>}<span className="min-w-0">{label}</span></div>
    <div className={`text-xl sm:text-2xl font-semibold tracking-tight tabular-nums mt-1.5 [overflow-wrap:anywhere] ${actif ? STAT_ALERT[tone] : ""}`}>{value}</div>
    {hint && <div className="text-xs text-muted mt-0.5">{hint}</div>}
  </>;
  const cls = `card p-4 min-w-0 block text-left ${actif ? (tone === "danger" ? "border-l-2 border-l-danger" : "border-l-2 border-l-warn") : ""}`;
  const lien = "hover:border-sage focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sage/40 transition";
  if (to) return <Link to={to} className={`${cls} ${lien}`} data-tone={tone} data-alerte={actif ? "1" : undefined}>{inner}</Link>;
  if (onClick) return <button type="button" onClick={onClick} className={`${cls} ${lien} w-full`} data-tone={tone} data-alerte={actif ? "1" : undefined}>{inner}</button>;
  return <div className={cls} data-tone={tone} data-alerte={actif ? "1" : undefined}>{inner}</div>;
}

export function Field({ label, children, hint, className = "", required = false, error, group = false }: {
  label: string; children: ReactNode; hint?: ReactNode; className?: string; required?: boolean; error?: string | null;
  /** group : plusieurs contrôles (cases à cocher, boutons) — rendu en groupe, pas en <label> */
  group?: boolean;
}) {
  const text = label.replace(/\s*\*$/, "");
  const req = required || /\*$/.test(label);
  const Tag: any = group ? "div" : "label";
  return (
    <Tag className={`block ${className}`} {...(group ? { role: "group", "aria-label": text } : {})}>
      <span className="label">{text}{req && <span className="text-danger ml-0.5" aria-label="obligatoire">*</span>}</span>
      {children}
      {error ? <span className="block text-xs text-danger mt-1" role="alert">{error}</span> : hint && <span className="block text-xs text-muted mt-1">{hint}</span>}
    </Tag>
  );
}

/**
 * Champ numérique fiable : la saisie brute est conservée telle quelle pendant la frappe
 * (virgule, espaces, champ vide autorisés) ; une saisie invalide est signalée sans être effacée.
 * onChange reçoit la chaîne saisie ; la conversion se fait à l'enregistrement (toNum / parseNum).
 */
export function NumberInput({ value, onChange, className = "", min, max, integer = false, suffix, ...rest }: {
  value: string | number | null | undefined; onChange: (raw: string) => void; className?: string; min?: number; max?: number;
  integer?: boolean; suffix?: string; [k: string]: any;
}) {
  const raw = value === null || value === undefined ? "" : typeof value === "number" ? String(value).replace(".", ",") : value;
  const n = parseNum(raw);
  let err: string | null = null;
  if (String(raw).trim() !== "") {
    if (n === null) err = "Nombre invalide";
    else if (integer && !Number.isInteger(n)) err = "Nombre entier attendu";
    else if (min !== undefined && n < min) err = `Minimum ${min}`;
    else if (max !== undefined && n > max) err = `Maximum ${max}`;
  }
  return (
    <span className="relative block">
      <input {...rest} type="text" inputMode={integer ? "numeric" : "decimal"} autoComplete="off" value={raw}
        aria-invalid={!!err} className={`input ${suffix ? "pr-8" : ""} ${err ? "border-danger focus:ring-danger/30" : ""} ${className}`}
        onChange={(e) => onChange(e.target.value)} />
      {suffix && <span className="absolute right-2.5 top-1/2 -translate-y-1/2 text-xs text-muted pointer-events-none">{suffix}</span>}
      {err && <span className="block text-mini text-danger mt-0.5" role="alert">{err}</span>}
    </span>
  );
}

/**
 * Bouton d'action asynchrone : désactivé pendant l'exécution (pas de double envoi),
 * indicateur de chargement, erreurs non interceptées affichées par l'appelant.
 */
export function AsyncButton({ onClick, children, className = "btn-primary", disabled, busyLabel, disabledReason, ...rest }: {
  onClick: () => Promise<any> | any; children: ReactNode; className?: string; disabled?: boolean; busyLabel?: string;
  /** U10 : ce qui manque pour pouvoir envoyer, affiché à côté du bouton tant qu'il est désactivé (et lié par aria-describedby) */
  disabledReason?: string; [k: string]: any;
}) {
  const [busy, setBusy] = useState(false);
  const alive = useRef(true);
  const idRaison = useRef(`raison-${Math.random().toString(36).slice(2, 9)}`).current;
  const raison = disabled && !busy && disabledReason ? disabledReason : null;
  useEffect(() => () => { alive.current = false; }, []);
  return (<>
    {raison && <span id={idRaison} className="text-xs text-muted self-center">{raison}</span>}
    <button {...rest} type="button" className={className} disabled={disabled || busy} aria-busy={busy} aria-describedby={raison ? idRaison : rest["aria-describedby"]}
      onClick={async () => {
        if (busy) return;
        setBusy(true);
        try { await onClick(); } finally { if (alive.current) setBusy(false); }
      }}>
      {busy && <Loader2 size={15} className="animate-spin" />}{busy && busyLabel ? busyLabel : children}
    </button>
  </>);
}

export function Badge({ children, tone = "muted" }: { children: ReactNode; tone?: "ok" | "danger" | "warn" | "info" | "muted" | "forest" | "sage" }) {
  // 1.12 : même pastille que les « chip » des pages (fond /15, texte de la teinte) ; « muted » sur fond creusé
  return <span className={`chip ${tone === "muted" ? "bg-sunken text-muted" : `bg-${tone}/15 text-${tone}`}`}>{children}</span>;
}

export function Spinner({ label = "Chargement…" }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 text-sm text-muted p-6 justify-center">
      <Loader2 className="animate-spin" size={16} /> {label}
    </div>
  );
}

export function Empty({ title, children, icon }: { title: string; children?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="text-center py-10 px-4">
      <div className="mx-auto w-11 h-11 rounded-full bg-sunken flex items-center justify-center text-muted mb-3">{icon || <Inbox size={20} />}</div>
      <div className="font-medium">{title}</div>
      {children && <div className="text-sm text-muted mt-1 max-w-md mx-auto">{children}</div>}
    </div>
  );
}

export function ErrorBox({ error }: { error: string | null }) {
  if (!error) return null;
  return <div role="alert" className="rounded-lg border border-danger/30 bg-danger/10 text-danger text-sm px-4 py-3 my-3">{error}</div>;
}

export function Notice({ children, tone = "info" }: { children: ReactNode; tone?: "info" | "warn" | "danger" | "ok" }) {
  return <div className={`rounded-lg border border-${tone}/30 bg-${tone}/10 text-sm px-4 py-3`}>{children}</div>;
}

export function Modal({ open, onClose, title, children, footer, wide = false, dismissable, top = false }: {
  open: boolean; onClose: () => void; title: string; children: ReactNode; footer?: ReactNode; wide?: boolean; dismissable?: boolean;
  /** top : au-dessus de toute autre fenêtre (confirmation) */
  top?: boolean;
}) {
  // Une fenêtre de formulaire (avec pied de page) ne se ferme pas sur un clic extérieur :
  // un clic involontaire ne doit jamais faire perdre la saisie.
  const outsideCloses = dismissable ?? !footer;
  const jeton = useRef({}).current;
  const actuel = useRef({ onClose, outsideCloses });
  actuel.current = { onClose, outsideCloses };
  // « sale » : quelque chose a été saisi dans la fenêtre depuis son ouverture ; sans saisie, Échap ferme sans rien demander
  const sale = useRef(false);
  const cadre = useRef<HTMLDivElement>(null);
  // seule une saisie dans CETTE fenêtre compte (pas dans une fenêtre ouverte par-dessus, imbriquée dans le DOM)
  const marquer = (e: { target: EventTarget }) => { if ((e.target as HTMLElement).closest?.("[role=dialog]") === cadre.current) sale.current = true; };
  useEffect(() => {
    if (!open) return;
    sale.current = false;
    pileFenetres.push(jeton);
    // U02 : le focus entre dans la fenêtre (premier champ du contenu, sinon la fenêtre elle-même), sauf si un autoFocus
    // l'y a déjà placé (confirmations) ; il est rendu à l'élément d'origine à la fermeture.
    const retour = document.activeElement as HTMLElement | null;
    const c = cadre.current;
    if (c && !c.contains(document.activeElement)) {
      const champ = focalisables(c.querySelector<HTMLElement>("[data-modal-corps]")).find((el) => /^(INPUT|SELECT|TEXTAREA)$/.test(el.tagName));
      (champ || c).focus();
    }
    const h = (e: KeyboardEvent) => {
      if (pileFenetres[pileFenetres.length - 1] !== jeton) return; // une fenêtre est ouverte par-dessus
      if (e.key === "Tab") { boucler(e, cadre.current); return; } // la tabulation reste dans la fenêtre
      if (e.key !== "Escape") return;
      const { onClose: fermer, outsideCloses: libre } = actuel.current;
      if (libre || !sale.current) { fermer(); return; }
      confirmer("Les informations non enregistrées seront perdues.", { title: "Fermer cette fenêtre ?", action: "Fermer sans enregistrer" })
        .then((ok) => ok && actuel.current.onClose());
    };
    window.addEventListener("keydown", h);
    return () => {
      window.removeEventListener("keydown", h);
      const i = pileFenetres.lastIndexOf(jeton);
      if (i >= 0) pileFenetres.splice(i, 1);
      rendreFocus(retour);
    };
  }, [open, jeton]);
  if (!open) return null;
  return (
    <div className={`fixed inset-0 ${top ? "z-[90]" : "z-[70]"} flex items-end sm:items-center justify-center bg-black/40 p-0 sm:p-4`} onMouseDown={() => outsideCloses && onClose()}>
      <div ref={cadre} role="dialog" aria-modal="true" aria-label={title} tabIndex={-1}
        className={`card w-full ${wide ? "sm:max-w-4xl" : "sm:max-w-xl"} max-h-[92vh] flex flex-col rounded-b-none sm:rounded-xl focus:outline-none`}
        onMouseDown={(e) => e.stopPropagation()} onInput={marquer} onChange={marquer}>
        <div className="flex items-center justify-between px-5 py-4 border-b border-line">
          <h2 className="font-semibold">{title}</h2>
          <button className="btn-ghost p-1.5" onClick={onClose} aria-label="Fermer"><X size={18} /></button>
        </div>
        <div className="px-5 py-4 overflow-y-auto scrollbar-thin" data-modal-corps>{children}</div>
        {footer && <div className="px-5 py-3 border-t border-line flex justify-end gap-2 flex-wrap">{footer}</div>}
      </div>
    </div>
  );
}

export function Tabs({ tabs, value, onChange, variant = "segment", label }: {
  tabs: { id: string; label: ReactNode }[]; value: string; onChange: (id: string) => void;
  /** « discret » (U19) : 3e niveau sous des onglets internes — pastilles légères, sans fond de groupe */
  variant?: "segment" | "discret"; label?: string;
}) {
  if (variant === "discret") return (
    <div className="overflow-x-auto scrollbar-thin">
      <div className="inline-flex gap-1" role="tablist" aria-label={label}>
        {tabs.map((t) => (
          <button key={t.id} role="tab" aria-selected={value === t.id} onClick={() => onChange(t.id)}
            className={`px-2.5 py-1 text-xs rounded-full border whitespace-nowrap transition ${value === t.id ? "border-sage bg-sage/10 text-ink font-medium" : "border-line text-muted hover:text-ink hover:border-sage/60"}`}>
            {t.label}
          </button>
        ))}
      </div>
    </div>
  );
  // onglets INTERNES à une page : contrôle segmenté, plus discret que les sous-pages de la rubrique (soulignées)
  return (
    <div className="mb-5 overflow-x-auto scrollbar-thin">
      <div className="inline-flex gap-0.5 rounded-lg bg-sunken p-0.5" role="tablist">
        {tabs.map((t) => (
          <button key={t.id} role="tab" aria-selected={value === t.id} onClick={() => onChange(t.id)}
            className={`px-3 py-1.5 text-[13px] rounded-md whitespace-nowrap transition ${value === t.id ? "bg-surface text-ink font-medium ring-1 ring-line" : "text-muted hover:text-ink"}`}>
            {t.label}
          </button>
        ))}
      </div>
    </div>
  );
}

/**
 * Choix exclusif d'un filtre ou d'un mode d'affichage (U11) : même dessin que les onglets internes (Tabs), sans le
 * poids d'un bouton d'action — l'action principale de l'écran reste le seul bouton plein. L'état est exposé par
 * aria-pressed ; la rangée passe à la ligne en petit écran.
 */
export function Segmented({ options, value, onChange, label, className = "" }: {
  options: { id: string; label: ReactNode; icon?: ReactNode; title?: string }[]; value: string; onChange: (id: string) => void; label: string; className?: string;
}) {
  return (
    <div className={`inline-flex flex-wrap max-w-full gap-0.5 rounded-lg bg-sunken p-0.5 ${className}`} role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.id} type="button" aria-pressed={value === o.id} title={o.title} onClick={() => onChange(o.id)}
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-[13px] text-left rounded-md max-w-full break-words transition ${value === o.id ? "bg-surface text-ink font-medium ring-1 ring-line" : "text-muted hover:text-ink"}`}>
          {o.icon}{o.label}
        </button>
      ))}
    </div>
  );
}

export function Progress({ value, tone = "forest", label = "Avancement" }: { value: number; tone?: string; label?: string }) {
  return (
    <div className="h-1.5 w-full min-w-[3rem] flex-1 rounded-full bg-sunken overflow-hidden" role="progressbar" aria-label={label} aria-valuenow={value} aria-valuemin={0} aria-valuemax={100}>
      <div className={`h-full bg-${tone} rounded-full`} style={{ width: `${Math.max(0, Math.min(100, value))}%` }} />
    </div>
  );
}

export function Confirm({ open, title, message, onConfirm, onClose, danger = true, confirmLabel = "Confirmer" }: {
  open: boolean; title: string; message: ReactNode; onConfirm: () => void; onClose: () => void; danger?: boolean; confirmLabel?: string;
}) {
  return (
    <Modal open={open} onClose={onClose} title={title} dismissable
      footer={<><button className="btn-secondary" onClick={onClose}>Annuler</button>
        <button className={danger ? "btn-danger" : "btn-primary"} onClick={() => { onConfirm(); onClose(); }}>{confirmLabel}</button></>}>
      <div className="text-sm">{message}</div>
    </Modal>
  );
}

/** Hôte unique des confirmations demandées par `confirmer()` (lib/confirm.ts) — monté une fois dans main.tsx. */
export function ConfirmHost() {
  const [req, setReq] = useState<ConfirmRequest | null>(null);
  const [valeur, setValeur] = useState("");
  useEffect(() => {
    _brancherHote((r) => { setValeur(r.saisie?.defaut ?? ""); setReq((prev) => { prev?.resolve(false); _marquerOuverte(true); return r; }); });
    // une déconnexion pendant une confirmation l'annule : aucune action ne part sans session
    const sortie = () => setReq((prev) => { prev?.resolve(false); _marquerOuverte(false); return null; });
    window.addEventListener("a41:logout", sortie);
    return () => { _brancherHote(null); window.removeEventListener("a41:logout", sortie); };
  }, []);
  // ne ferme que SA demande : si une nouvelle confirmation l'a remplacée entre-temps, celle-ci reste affichée
  const close = (ok: boolean) => {
    req?.resolve(ok, valeur);
    setReq((prev) => { if (prev !== req) return prev; _marquerOuverte(false); return null; });
  };
  if (!req) return null;
  const danger = req.danger !== false;
  const saisie = req.saisie;
  const champ = { "data-confirm-input": true, autoFocus: true, value: valeur,
    onChange: (e: any) => setValeur(e.target.value), className: "input mt-2 w-full" };
  // action destructive : le focus va sur « Annuler », Entrée ne déclenche donc jamais la suppression par mégarde
  return (
    <Modal open top onClose={() => close(false)} title={req.title || (saisie ? "Saisie" : "Confirmation")} dismissable
      footer={<><button className="btn-secondary" autoFocus={danger && !saisie} onClick={() => close(false)}>Annuler</button>
        <button className={danger ? "btn-danger" : "btn-primary"} autoFocus={!danger && !saisie} data-confirm-ok onClick={() => close(true)}>{req.action || "Confirmer"}</button></>}>
      {saisie
        ? <form onSubmit={(e) => { e.preventDefault(); close(true); }}>
            <label className="block text-sm">{req.message}
              {saisie.long ? <textarea rows={3} {...champ} /> : <input {...champ} />}</label>
          </form>
        : <div className="text-sm">{req.message}</div>}
    </Modal>
  );
}

/** Rendu Markdown minimal et sûr (aucun HTML interprété). */
export function Markdown({ text }: { text: string }) {
  const lines = (text || "").split("\n");
  const out: ReactNode[] = [];
  let list: string[] = [];
  const inline = (s: string, k: number) => {
    const parts = s.split(/(\*\*[^*]+\*\*|\[S\d+\]|_[^_]+_)/g);
    return parts.map((p, i) => {
      if (p.startsWith("**") && p.endsWith("**")) return <strong key={`${k}-${i}`}>{p.slice(2, -2)}</strong>;
      if (/^\[S\d+\]$/.test(p)) return <sup key={`${k}-${i}`} className="text-micro font-semibold text-sage ml-0.5">{p}</sup>;
      if (p.startsWith("_") && p.endsWith("_") && p.length > 2) return <em key={`${k}-${i}`} className="text-muted">{p.slice(1, -1)}</em>;
      return <Fragment key={`${k}-${i}`}>{p}</Fragment>;
    });
  };
  const flush = (k: number) => {
    if (list.length) {
      out.push(<ul key={`ul-${k}`}>{list.map((l, i) => <li key={i}>{inline(l, i)}</li>)}</ul>);
      list = [];
    }
  };
  lines.forEach((raw, i) => {
    const l = raw.trim();
    if (/^[-*•] /.test(l)) { list.push(l.slice(2)); return; }
    flush(i);
    if (!l) return;
    if (l === "---") out.push(<hr key={i} />);
    else if (l.startsWith("### ")) out.push(<h3 key={i}>{inline(l.slice(4), i)}</h3>);
    else if (l.startsWith("## ") || l.startsWith("# ")) out.push(<h2 key={i}>{inline(l.replace(/^#+ /, ""), i)}</h2>);
    else out.push(<p key={i}>{inline(l, i)}</p>);
  });
  flush(lines.length);
  return <div className="prose-a41 text-sm">{out}</div>;
}

export function useDebounced<T>(value: T, ms = 300) {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

export function Select({ value, onChange, options, placeholder, className = "", ...rest }: {
  value: string | null | undefined; onChange: (v: string) => void; options: { value: string; label: string; disabled?: boolean }[]; placeholder?: string; className?: string; [k: string]: any;
}) {
  return (
    <select className={`input ${className}`} value={value ?? ""} onChange={(e) => onChange(e.target.value)}
      title={options.find((o) => o.value === value)?.label /* libellé complet quand la liste est plus étroite (U19) */}
      aria-label={rest["aria-label"] ?? (rest.id || rest["aria-labelledby"] ? undefined : placeholder)} {...rest}>
      {placeholder !== undefined && <option value="">{placeholder}</option>}
      {options.map((o) => <option key={o.value} value={o.value} disabled={o.disabled}>{o.label}</option>)}
    </select>
  );
}
