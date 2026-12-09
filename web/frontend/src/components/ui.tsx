import { X, Loader2, Inbox, ChevronRight, Settings2 } from "lucide-react";
import { Fragment, useEffect, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import { parseNum } from "../lib/format";
import { canModule, useApp } from "../lib/app";
import { MODULE_SETTINGS, locate, visibleSections } from "../lib/nav";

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
            {c.to && i < crumbs.length - 1 ? <Link to={c.to} className="hover:text-ink">{c.label}</Link> : <span className={i === crumbs.length - 1 ? "text-ink" : ""}>{c.label}</span>}</Fragment>)}
        </nav>
      )}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div className="min-w-0">
          <h1 className="text-[28px] leading-tight font-semibold tracking-tight text-ink truncate">{title}</h1>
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
  return (
    <div className="relative" ref={ref}>
      <button className="btn-ghost h-9 w-9 p-0" aria-label="Réglages du module" title="Réglages du module" aria-expanded={open} onClick={() => setOpen(!open)}><Settings2 size={17} /></button>
      {open && <div className="absolute right-0 top-10 z-30 w-56 card p-1.5 shadow-soft" role="menu">
        {items.map((m) => <Link key={m.tab} role="menuitem" to={`/parametres?onglet=${m.tab}`} className="block rounded-md px-3 py-2 text-sm hover:bg-sunken" onClick={() => setOpen(false)}>{m.label}</Link>)}
      </div>}
    </div>
  );
}

export function Card({ title, actions, children, className = "", pad = true }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; pad?: boolean }) {
  return (
    <section className={`card ${className}`}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-2 px-5 pt-4 pb-2">
          <h2 className="text-sm font-semibold text-ink">{title}</h2>
          <div className="flex gap-2">{actions}</div>
        </header>
      )}
      <div className={pad ? "px-5 pb-5 pt-1" : ""}>{children}</div>
    </section>
  );
}

export function Stat({ label, value, hint, icon, tone = "forest" }: { label: string; value: ReactNode; hint?: ReactNode; icon?: ReactNode; tone?: string }) {
  return (
    <div className="card p-4 flex items-start gap-3">
      {icon && <div className={`rounded-lg p-2 bg-${tone}/10 text-${tone}`}>{icon}</div>}
      <div className="min-w-0">
        <div className="text-xs text-muted">{label}</div>
        <div className="text-xl sm:text-2xl font-semibold tracking-tight tabular-nums mt-0.5">{value}</div>
        {hint && <div className="text-xs text-muted mt-0.5">{hint}</div>}
      </div>
    </div>
  );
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
export function AsyncButton({ onClick, children, className = "btn-primary", disabled, busyLabel, ...rest }: {
  onClick: () => Promise<any> | any; children: ReactNode; className?: string; disabled?: boolean; busyLabel?: string; [k: string]: any;
}) {
  const [busy, setBusy] = useState(false);
  const alive = useRef(true);
  useEffect(() => () => { alive.current = false; }, []);
  return (
    <button {...rest} type="button" className={className} disabled={disabled || busy} aria-busy={busy}
      onClick={async () => {
        if (busy) return;
        setBusy(true);
        try { await onClick(); } finally { if (alive.current) setBusy(false); }
      }}>
      {busy && <Loader2 size={15} className="animate-spin" />}{busy && busyLabel ? busyLabel : children}
    </button>
  );
}

export function Badge({ children, tone = "muted" }: { children: ReactNode; tone?: "ok" | "danger" | "warn" | "info" | "muted" | "forest" | "sage" }) {
  return <span className={`chip bg-${tone}/12 text-${tone} ${tone === "muted" ? "bg-sunken" : ""}`} style={{ backgroundColor: undefined }}>{children}</span>;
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
  return <div className="rounded-lg border border-danger/30 bg-danger/10 text-danger text-sm px-4 py-3 my-3">{error}</div>;
}

export function Notice({ children, tone = "info" }: { children: ReactNode; tone?: "info" | "warn" | "danger" | "ok" }) {
  return <div className={`rounded-lg border border-${tone}/30 bg-${tone}/10 text-sm px-4 py-3`}>{children}</div>;
}

export function Modal({ open, onClose, title, children, footer, wide = false, dismissable }: {
  open: boolean; onClose: () => void; title: string; children: ReactNode; footer?: ReactNode; wide?: boolean; dismissable?: boolean;
}) {
  // Une fenêtre de formulaire (avec pied de page) ne se ferme pas sur un clic extérieur :
  // un clic involontaire ne doit jamais faire perdre la saisie.
  const outsideCloses = dismissable ?? !footer;
  useEffect(() => {
    if (!open) return;
    const h = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (outsideCloses || window.confirm("Fermer cette fenêtre ? Les informations non enregistrées seront perdues.")) onClose();
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [open, onClose, outsideCloses]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-[70] flex items-end sm:items-center justify-center bg-black/40 p-0 sm:p-4" onMouseDown={() => outsideCloses && onClose()}>
      <div role="dialog" aria-modal="true" aria-label={title}
        className={`card w-full ${wide ? "sm:max-w-4xl" : "sm:max-w-xl"} max-h-[92vh] flex flex-col rounded-b-none sm:rounded-xl`}
        onMouseDown={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between px-5 py-4 border-b border-line">
          <h2 className="font-semibold">{title}</h2>
          <button className="btn-ghost p-1.5" onClick={onClose} aria-label="Fermer"><X size={18} /></button>
        </div>
        <div className="px-5 py-4 overflow-y-auto scrollbar-thin">{children}</div>
        {footer && <div className="px-5 py-3 border-t border-line flex justify-end gap-2 flex-wrap">{footer}</div>}
      </div>
    </div>
  );
}

export function Tabs({ tabs, value, onChange }: { tabs: { id: string; label: ReactNode }[]; value: string; onChange: (id: string) => void }) {
  // onglets INTERNES à une page : contrôle segmenté, plus discret que les sous-pages de la rubrique (soulignées)
  return (
    <div className="mb-5 overflow-x-auto scrollbar-thin">
      <div className="inline-flex gap-0.5 rounded-lg bg-sunken p-0.5" role="tablist">
        {tabs.map((t) => (
          <button key={t.id} role="tab" aria-selected={value === t.id} onClick={() => onChange(t.id)}
            className={`px-3 py-1.5 text-[13px] rounded-md whitespace-nowrap transition ${value === t.id ? "bg-surface text-ink font-medium shadow-sm" : "text-muted hover:text-ink"}`}>
            {t.label}
          </button>
        ))}
      </div>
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
      aria-label={rest["aria-label"] ?? (rest.id || rest["aria-labelledby"] ? undefined : placeholder)} {...rest}>
      {placeholder !== undefined && <option value="">{placeholder}</option>}
      {options.map((o) => <option key={o.value} value={o.value} disabled={o.disabled}>{o.label}</option>)}
    </select>
  );
}
