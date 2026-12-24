import {
  Search, Moon, Sun, LogOut, Menu, X, WifiOff, RefreshCw, Bell, AlertTriangle, ChevronDown, CheckCheck, HelpCircle, BookOpen,
  Sparkles, PanelLeftClose, PanelLeftOpen, UserCircle, CalendarDays, RefreshCcw, ArrowRight, CornerDownLeft, Clock, CheckCircle2,
  Loader2, HardDrive,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { api, blobUrl, flushOutbox, onSyncChange, SYNC_LABELS, syncMessage, syncStatus, type SyncStatus } from "../lib/api";
import { helpFor } from "../lib/help";
import { canModule, useApp } from "../lib/app";
import { MODULE_SETTINGS, SECTIONS, locate, visibleSections } from "../lib/nav";
import { dateTimeFr } from "../lib/format";
import logo from "../logo.svg";
import { AssistantDrawer } from "../pages/Assistant";
import { useDismiss } from "./ui";

/** Étape 2 (M7) : six états d'enregistrement, sans jamais confondre « gardé sur l'appareil » et « confirmé par le serveur ». */
const SYNC_LOOK: Record<SyncStatus["state"], { cls: string; Icon: any }> = {
  local: { cls: "border-warn/40 bg-warn/10 text-warn", Icon: HardDrive },
  attente: { cls: "border-warn/40 bg-warn/10 text-warn", Icon: Clock },
  envoi: { cls: "border-info/40 bg-info/10 text-info", Icon: Loader2 },
  synchronise: { cls: "border-line bg-surface text-ok", Icon: CheckCircle2 },
  echec: { cls: "border-danger/40 bg-danger/10 text-danger", Icon: AlertTriangle },
  conflit: { cls: "border-danger/40 bg-danger/10 text-danger", Icon: AlertTriangle },
  hors_ligne: { cls: "border-warn/40 bg-warn/10 text-warn", Icon: WifiOff },
};

function ConnectionBadge() {
  const { mode, toast } = useApp();
  const nav = useNavigate();
  const [st, setSt] = useState<SyncStatus>({ state: "synchronise", pending: 0, conflicts: 0, confirmedAt: null });
  const [sync, setSync] = useState<any>(null);
  useEffect(() => {
    let alive = true;
    const refresh = async () => { const v = await syncStatus().catch(() => null); if (alive && v) setSt(v); };
    refresh();
    const un = onSyncChange(refresh);
    const t = setInterval(refresh, 5000);
    window.addEventListener("online", refresh);
    window.addEventListener("offline", refresh);
    return () => { alive = false; un(); clearInterval(t); window.removeEventListener("online", refresh); window.removeEventListener("offline", refresh); };
  }, []);
  useEffect(() => {
    if (mode !== "desktop") return;
    const load = () => api.get("/api/sync/status").then(setSync).catch(() => {});
    load();
    const t = setInterval(load, 30000);
    return () => clearInterval(t);
  }, [mode]);
  const runSync = async () => {
    if (st.state === "conflit") { nav("/parametres?onglet=sync"); return; }
    if (mode === "desktop" && sync?.configured) {
      try {
        const r = await api.call("POST", "/api/sync/run");
        toast(`Synchronisation : ${r.push.accepted} envoyée(s), ${r.pull.applied || 0} reçue(s)${r.push.conflicts + (r.pull.conflicts || 0) ? `, ${r.push.conflicts + (r.pull.conflicts || 0)} conflit(s)` : ""}.`);
        setSync(await api.get("/api/sync/status"));
      } catch (e: any) {
        toast(e.message, "error");
      }
    } else {
      const r = await flushOutbox();
      toast(syncMessage(r), r.conflicts || r.stopped === "session" || r.stopped === "serveur" ? "error" : "info");
    }
  };
  // poste de bureau raccordé : ses propres modifications en attente et conflits s'ajoutent à ceux du navigateur
  const pending = st.pending + (sync?.pending_changes || 0);
  const conflicts = st.conflicts + (sync?.open_conflicts || 0);
  const state: SyncStatus["state"] = st.state === "synchronise" && conflicts ? "conflit" : st.state === "synchronise" && pending ? "attente" : st.state;
  const look = SYNC_LOOK[state];
  // « Synchronisé » seulement après une confirmation effective du serveur ; avant toute modification : « En ligne »
  const label = state === "synchronise" && mode === "desktop" && !sync?.configured ? "Local"
    : state === "synchronise" && !st.confirmedAt ? "En ligne" : SYNC_LABELS[state];
  const title = [label, st.reason, st.confirmedAt ? `Dernière confirmation du serveur : ${dateTimeFr(st.confirmedAt)}` : null,
    state === "conflit" ? "Cliquer pour comparer les versions" : "Cliquer pour envoyer maintenant"].filter(Boolean).join(" — ");
  return (
    <button onClick={runSync} title={title} aria-label={title} data-testid="sync-state" data-state={state}
      className={`chip h-8 px-2.5 border ${look.cls}`}>
      <look.Icon size={14} className={state === "envoi" ? "animate-spin motion-reduce:animate-none" : ""} aria-hidden />
      <span className="hidden md:inline">{label}</span>
      {pending > 0 && <span className="rounded-full bg-warn text-white px-1.5 text-micro">{pending}</span>}
      {state !== "envoi" && <RefreshCw size={13} aria-hidden />}
    </button>
  );
}

function ProjectPicker({ className = "relative hidden sm:block", wide = false }: { className?: string; wide?: boolean }) {
  const { projects, projectId, setProjectId } = useApp();
  return (
    <div className={className}>
      <select aria-label="Projet actif" className={`input h-8 py-0 pr-8 pl-3 appearance-none truncate ${wide ? "w-full" : "w-48 lg:w-72"}`} value={projectId || ""}
        onChange={(e) => setProjectId(e.target.value || null)}>
        <option value="">Tous les projets</option>
        {projects.map((p) => <option key={p.id} value={p.id}>{p.code} – {p.name}</option>)}
      </select>
      <ChevronDown size={14} className="absolute right-2.5 top-2 text-muted pointer-events-none" />
    </div>
  );
}

const LEVEL_BADGE: Record<string, { label: string; cls: string }> = {
  urgent: { label: "Urgent", cls: "bg-danger/15 text-danger" }, action: { label: "Action", cls: "bg-warn/15 text-warn" }, systeme: { label: "Système", cls: "bg-sunken text-muted" },
};
/** Centre de notifications : informations, actions requises, urgences, messages système ; rappels de rendez-vous. */
function Notifications() {
  const { user, projects, setProjectId } = useApp();
  const [data, setData] = useState<{ unread: number; items: any[] }>({ unread: 0, items: [] });
  const [reminders, setReminders] = useState<any[]>([]);
  const [open, setOpen] = useState(false);
  const [level, setLevel] = useState("");
  const ref = useRef<HTMLDivElement>(null);
  const nav = useNavigate();
  const load = useCallback(async () => {
    try { setData(await api.get(`/api/notifications?limit=30${level ? `&level=${level}` : ""}`)); } catch { /* hors ligne */ }
  }, [level]);
  useEffect(() => {
    if (!user) return;
    const seen = new Set<string>(JSON.parse(sessionStorage.getItem("a41.reminded") || "[]"));
    const check = async () => {
      load();
      try {
        const r: any[] = await api.get("/api/events/reminders");
        setReminders(r);
        for (const ev of r) {
          if (seen.has(ev.reminder_key)) continue;
          seen.add(ev.reminder_key);
          sessionStorage.setItem("a41.reminded", JSON.stringify([...seen]));
          const body = `${new Date(ev.start).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })}${ev.location ? " – " + ev.location : ""}`;
          const desktop = (window as any).archipelDesktop;
          if (desktop?.notify) desktop.notify(ev.title, body);
          else if ("Notification" in window && Notification.permission === "granted") new Notification(ev.title, { body, icon: "./icon-192.png" });
        }
      } catch { /* hors ligne ou agenda non autorisé */ }
    };
    if ("Notification" in window && Notification.permission === "default") Notification.requestPermission().catch(() => {});
    check();
    const t = setInterval(check, 60000);
    return () => clearInterval(t);
  }, [user, load]);
  useEffect(() => {
    if (!open) return;
    const h = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, [open]);
  useDismiss(open, () => setOpen(false), ref);
  const markAll = async () => { try { await api.call("POST", "/api/notifications/read", {}); load(); } catch { /* */ } };
  const go = async (n: any) => {
    setOpen(false);
    if (!n.read_at) { try { await api.call("POST", "/api/notifications/read", { ids: [n.id] }); load(); } catch { /* */ } }
    if (n.link && /^\/(?![\/\\])/.test(n.link)) {
      // le lien s'ouvre sur le projet de la notification (planning, agenda, documents… suivent le projet actif)
      if (n.project_id && projects.some((p) => p.id === n.project_id)) setProjectId(n.project_id);
      nav(n.link); // chemin interne uniquement (jamais « // » ni « /\\ » : redirection ouverte)
    }
  };
  const count = data.unread + reminders.length;
  return (
    <div className="relative" ref={ref}>
      {/* le nombre dit au lecteur d'écran est celui de la pastille, hors parenthèses : axe retire les parenthèses du nom
          accessible avant de vérifier qu'il contient le texte visible (règle label-content-name-mismatch) */}
      <button className="btn-ghost h-8 w-8 p-0 relative" aria-label={count > 0 ? `Notifications, ${count > 99 ? "plus de 99" : count} non lue${count > 1 ? "s" : ""}` : "Notifications"} title="Notifications" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Bell size={16} />
        {count > 0 && <span className="absolute -top-0.5 -right-0.5 min-w-[16px] h-4 px-1 rounded-full bg-danger text-white text-micro leading-4 text-center tabular-nums">{count > 99 ? "99+" : count}</span>}
      </button>
      {open && (
        <div className="absolute right-0 top-10 z-[60] w-[min(92vw,380px)] card shadow-pop">
          <div className="flex items-center justify-between px-4 py-2.5 border-b border-line">
            <span className="text-sm font-semibold">Notifications</span>
            {data.unread > 0 && <button className="text-xs text-sage flex items-center gap-1" onClick={markAll}><CheckCheck size={13} /> Tout marquer comme lu</button>}
          </div>
          <div className="flex gap-1 px-3 py-1.5 border-b border-line text-mini" role="tablist" aria-label="Type de notification">
            {[["", "Toutes"], ["urgent", "Urgentes"], ["action", "Action requise"], ["info", "Informations"], ["systeme", "Système"]].map(([v, l]) =>
              <button key={v} role="tab" aria-selected={level === v} className={`px-2 py-0.5 rounded-lg ${level === v ? "bg-sage/15 text-sage font-medium" : "text-muted hover:bg-sunken"}`} onClick={() => setLevel(v)}>{l}</button>)}
          </div>
          <div className="max-h-[60vh] overflow-y-auto scrollbar-thin">
            {reminders.map((r) => (
              <button key={r.reminder_key} onClick={() => { setOpen(false); nav("/agenda"); }} className="w-full text-left px-4 py-2.5 border-b border-line hover:bg-sunken/60 flex gap-2">
                <CalendarDays size={14} className="text-info mt-0.5 shrink-0" />
                <span className="text-sm"><b className="font-medium">Rappel</b> · {r.title}<span className="block text-xs text-muted">{dateTimeFr(r.start)}{r.location ? ` · ${r.location}` : ""}</span></span>
              </button>))}
            {!data.items.length && !reminders.length && <div className="px-4 py-8 text-sm text-muted text-center">Aucune notification.</div>}
            {data.items.map((n) => (
              <button key={n.id} onClick={() => go(n)} className={`w-full text-left px-4 py-2.5 border-b border-line hover:bg-sunken/60 flex gap-2 ${n.read_at ? "opacity-70" : ""}`}>
                <span className={`mt-1.5 h-2 w-2 rounded-full shrink-0 ${n.read_at ? "bg-transparent" : "bg-sage"}`} />
                <span className="min-w-0"><span className="block text-sm font-medium truncate">{LEVEL_BADGE[n.level] && <span className={`chip mr-1 text-micro ${LEVEL_BADGE[n.level].cls}`}>{LEVEL_BADGE[n.level].label}</span>}{n.title}</span>
                  {n.body && <span className="block text-xs text-muted line-clamp-2">{n.body}</span>}
                  <span className="block text-mini text-muted mt-0.5">{dateTimeFr(n.created_at)}</span></span>
              </button>))}
          </div>
        </div>)}
    </div>
  );
}

/** Aide contextuelle de l'écran affiché, avec accès au guide pratique embarqué. */
function HelpPanel() {
  const { toastError, perms } = useApp();
  const loc = useLocation();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const h = helpFor(loc.pathname);
  // rubrique de la navigation 1.7 (remplace l'ancien numéro de module « 01 » à « 11 »)
  const rubrique = locate(loc.pathname, loc.search, perms).section?.label;
  useEffect(() => { setOpen(false); }, [loc.pathname]);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close); document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);
  const guide = async () => {
    try {
      const u = await blobUrl("/api/guides/guide-pratique");
      const desktop = (window as any).archipelDesktop;
      // l'URL d'objet est libérée une fois le guide ouvert (sinon chaque ouverture garde le PDF en mémoire)
      if (desktop?.openFile) {
        try { const b = new Uint8Array(await (await fetch(u)).arrayBuffer()); await desktop.openFile("ARCHIPEL41_GUIDE_PRATIQUE.pdf", b); } finally { URL.revokeObjectURL(u); }
      } else { window.open(u, "_blank", "noopener"); setTimeout(() => URL.revokeObjectURL(u), 60000); }
    } catch (e) { toastError(e); }
  };
  return (
    <div className="relative" ref={ref}>
      <button className="btn-ghost h-8 w-8 p-0" aria-label="Aide sur cet écran" title="Aide sur cet écran" aria-expanded={open} onClick={() => setOpen(!open)}><HelpCircle size={16} /></button>
      {open && (
        <div role="dialog" aria-label={`Aide — ${h.title}`} className="absolute right-0 top-10 z-[60] w-[min(92vw,400px)] card shadow-pop">
          <div className="px-4 pt-3 pb-2 border-b border-line">
            <div className="text-micro uppercase tracking-[0.14em] text-muted">Aide{rubrique ? ` · ${rubrique}` : ""}</div>
            <div className="text-base font-semibold">{h.title}</div>
            <div className="text-sm text-muted mt-0.5">{h.but}</div>
          </div>
          <div className="px-4 py-3 space-y-3 max-h-[60vh] overflow-y-auto scrollbar-thin text-sm">
            <div><div className="text-mini uppercase tracking-wider text-muted mb-1">Comment faire</div>
              <ol className="list-decimal pl-5 space-y-1">{h.etapes.map((x, i) => <li key={i}>{x}</li>)}</ol></div>
            {h.savoir && h.savoir.length > 0 && <div><div className="text-mini uppercase tracking-wider text-muted mb-1">Bon à savoir</div>
              <ul className="space-y-1">{h.savoir.map((x, i) => <li key={i} className="pl-3 relative before:absolute before:left-0 before:top-2 before:h-1 before:w-1.5 before:bg-danger">{x}</li>)}</ul></div>}
          </div>
          <div className="px-4 py-2.5 border-t border-line"><button className="text-sm text-sage flex items-center gap-1.5" onClick={guide}><BookOpen size={14} /> Ouvrir le guide pratique complet</button></div>
        </div>)}
    </div>
  );
}

/** Entrées de la palette Ctrl K : sous-pages visibles, réglages accessibles, compte. */
function paletteEntries(perms: any) {
  const out: { label: string; hint: string; to: string; words: string }[] = [];
  for (const s of visibleSections(perms)) for (const x of s.subs) out.push({ label: x.label, hint: s.label, to: x.to, words: `${x.label} ${s.label} ${x.keywords || ""}` });
  for (const [sid, list] of Object.entries(MODULE_SETTINGS)) for (const m of list) {
    if ((m.admin && !perms.admin) || (m.module && !canModule(perms, m.module))) continue;
    out.push({ label: `Réglages : ${m.label}`, hint: SECTIONS.find((x) => x.id === sid)?.label || "", to: `/parametres?onglet=${m.tab}`, words: `réglages paramètres ${m.label}` });
  }
  for (const [tab, label] of [["compte", "Mon compte, mot de passe et sessions"], ["agendas", "Agendas externes"], ["sync", "Synchronisation du poste"]] as const)
    out.push({ label, hint: "Compte", to: `/parametres?onglet=${tab}`, words: `${label} compte personnel` });
  return out;
}
const norm = (t: string) => t.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

function CommandPalette({ onClose }: { onClose: () => void }) {
  const { perms } = useApp();
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const [i, setI] = useState(0);
  const entries = paletteEntries(perms);
  const words = norm(q).split(/\s+/).filter(Boolean);
  const hits = (words.length ? entries.filter((e) => words.every((w) => norm(e.words).includes(w))) : entries).slice(0, 9);
  const rows = [...hits.map((h) => ({ ...h, search: false })), ...(q.trim() ? [{ label: `Rechercher « ${q.trim()} » dans l'agence`, hint: "Projets, documents, personnes…", to: `/recherche?q=${encodeURIComponent(q.trim())}`, words: "", search: true }] : [])];
  const go = (to: string) => { onClose(); nav(to); };
  useEffect(() => setI(0), [q]);
  return (
    <div className="fixed inset-0 z-[60] bg-black/30 flex items-start justify-center pt-[12vh] px-4" onMouseDown={onClose}>
      <div className="w-full max-w-xl card shadow-pop overflow-hidden" role="dialog" aria-label="Aller à une fonction ou rechercher" onMouseDown={(e) => e.stopPropagation()}>
        <div className="flex items-center gap-2 px-4 border-b border-line">
          <Search size={16} className="text-muted" />
          <input autoFocus className="flex-1 h-12 bg-transparent outline-none text-[15px]" placeholder="Aller à… ou rechercher un projet, un document, une personne"
            aria-label="Aller à une fonction ou rechercher" value={q} onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") onClose();
              else if (e.key === "ArrowDown") { e.preventDefault(); setI((v) => Math.min(v + 1, rows.length - 1)); }
              else if (e.key === "ArrowUp") { e.preventDefault(); setI((v) => Math.max(v - 1, 0)); }
              else if (e.key === "Enter" && rows[i]) go(rows[i].to);
            }} />
          <kbd className="text-mini text-muted border border-line rounded-lg px-1.5">Échap</kbd>
        </div>
        <ul className="max-h-[50vh] overflow-y-auto py-1" role="listbox" aria-label="Résultats">
          {rows.map((r, k) => (
            <li key={r.to + k} role="option" aria-selected={k === i}>
              <button className={`w-full flex items-center gap-3 px-4 py-2.5 text-left text-sm ${k === i ? "bg-sunken" : ""}`} onMouseEnter={() => setI(k)} onClick={() => go(r.to)}>
                {r.search ? <Search size={15} className="text-muted" /> : <ArrowRight size={15} className="text-muted" />}
                <span className="flex-1">{r.label}</span><span className="text-xs text-muted">{r.hint}</span>
                {k === i && <CornerDownLeft size={13} className="text-muted" />}
              </button>
            </li>
          ))}
          {!rows.length && <li className="px-4 py-6 text-sm text-muted">Tapez le nom d'une fonction (ex. « factures », « congés », « sauvegardes ») ou d'un projet.</li>}
        </ul>
      </div>
    </div>
  );
}

function UserMenu({ mini, onNavigate }: { mini: boolean; onNavigate: () => void }) {
  const { user, logout, theme, toggleTheme, mode } = useApp();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const close = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);
  useDismiss(open, () => setOpen(false), ref);
  const initials = (user?.full_name || "").split(" ").map((s) => s[0]).slice(0, 2).join("");
  const item = "flex w-full items-center gap-2.5 rounded-md px-3 py-2 text-sm hover:bg-sunken text-left";
  const go = () => { setOpen(false); onNavigate(); };
  return (
    <div className="relative" ref={ref}>
      <button className={`flex w-full items-center gap-2.5 rounded-lg px-2 py-2 hover:bg-sunken ${mini ? "justify-center" : ""}`} aria-haspopup="menu" aria-expanded={open}
        aria-label={mini ? `Menu personnel : ${user?.full_name || ""}` : undefined} title={mini ? user?.full_name : undefined} onClick={() => setOpen(!open)}>
        <span className="h-8 w-8 shrink-0 rounded-full flex items-center justify-center text-xs font-semibold text-white" style={{ background: user?.color || "#58675D" }}>{initials}</span>
        {!mini && <span className="min-w-0 flex-1 leading-tight text-left"><span className="block text-sm truncate">{user?.full_name}</span><span className="block text-mini text-muted">{user?.role_label}</span></span>}
      </button>
      {open && (
        <div className={`absolute bottom-12 z-40 w-60 card p-1.5 shadow-pop ${mini ? "left-1" : "left-0"}`} role="menu">
          <Link role="menuitem" className={item} to="/parametres?onglet=compte" onClick={go}><UserCircle size={16} /> Mon compte et sécurité</Link>
          <Link role="menuitem" className={item} to="/parametres?onglet=agendas" onClick={go}><CalendarDays size={16} /> Agendas externes</Link>
          {mode === "desktop" && <Link role="menuitem" className={item} to="/parametres?onglet=sync" onClick={go}><RefreshCcw size={16} /> Synchronisation du poste</Link>}
          <button role="menuitem" className={item} onClick={() => { toggleTheme(); setOpen(false); }}>{theme === "dark" ? <Sun size={16} /> : <Moon size={16} />} {theme === "dark" ? "Thème clair" : "Thème sombre"}</button>
          <div className="my-1 border-t border-line" />
          <button role="menuitem" className={item} onClick={logout}><LogOut size={16} /> Se déconnecter</button>
        </div>
      )}
    </div>
  );
}

export function NotFound() {
  const loc = useLocation();
  return (
    <div className="max-w-xl py-16">
      <h1 className="text-title font-semibold">Page introuvable</h1>
      <p className="text-muted mt-2">L'adresse <code className="text-ink">{loc.pathname}</code> ne correspond à aucune page de l'application. Le lien est peut-être ancien ou incomplet.</p>
      <div className="flex flex-wrap gap-2 mt-6"><Link className="btn-primary" to="/">Revenir à l'accueil</Link><button className="btn-secondary" onClick={() => window.dispatchEvent(new KeyboardEvent("keydown", { key: "k", ctrlKey: true }))}>Chercher une fonction (Ctrl K)</button></div>
    </div>
  );
}

/**
 * Lien interne portant un projet (« ?projet=… » ou « ?project=… », ex. rapports, recherche) : ce projet devient le
 * projet actif, une fois par navigation (changer ensuite de projet au sélecteur n'est pas annulé), et seulement s'il
 * fait partie des projets accessibles.
 */
function useProjetDuLien() {
  const { projects, projectId, setProjectId } = useApp();
  const loc = useLocation();
  const applied = useRef<string | null>(null);
  useEffect(() => {
    const sp = new URLSearchParams(loc.search);
    const pid = sp.get("projet") || sp.get("project");
    if (!pid || applied.current === loc.key || !projects.length) return;
    applied.current = loc.key;
    if (pid !== projectId && projects.some((p) => p.id === pid)) setProjectId(pid);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loc.key, loc.search, projects]);
}

export function Layout({ children }: { children: ReactNode }) {
  const { agency, setAssistantOpen, perms } = useApp();
  useProjetDuLien();
  const [mobile, setMobile] = useState(false);
  const [mini, setMini] = useState(() => { try { return localStorage.getItem("a41.nav.mini") === "1"; } catch { return false; } });
  const [palette, setPalette] = useState(false);
  const tiroir = useRef<HTMLElement>(null);
  useDismiss(mobile, () => setMobile(false), tiroir, { dialog: true });
  const loc = useLocation();
  const here = locate(loc.pathname, loc.search, perms);
  const sections = visibleSections(perms);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPalette(true); } };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  useEffect(() => setMobile(false), [loc.pathname, loc.search]);
  const toggleMini = () => { const v = !mini; setMini(v); try { localStorage.setItem("a41.nav.mini", v ? "1" : "0"); } catch { /* préférence non mémorisée */ } };
  const side = (compact: boolean) => {
    const entry = (s: (typeof sections)[number]) => {
      const active = here.section?.id === s.id;
      const Icon = s.icon;
      return (
        <Link key={s.id} to={s.subs[0].to} aria-current={active ? "page" : undefined} title={compact ? s.label : undefined}
          className={`relative flex items-center gap-3 rounded-lg h-10 text-sm transition-colors ${compact ? "justify-center px-0" : "px-3"} ${active ? "bg-forest/10 text-forest font-semibold" : "text-ink/85 hover:bg-sunken"}`}>
          {active && <span aria-hidden="true" className="absolute -left-3 top-2 bottom-2 w-[3px] rounded-full bg-forest" />}
          <Icon size={18} strokeWidth={1.8} className="shrink-0" />
          {!compact && <span className="truncate">{s.label}</span>}
        </Link>
      );
    };
    return (
      <nav className="flex flex-col h-full" aria-label="Navigation principale">
        <div className={`flex items-center h-14 shrink-0 border-b border-line ${compact ? "justify-center" : "gap-2.5 px-4"}`}>
          <img src={logo} alt="" className="h-7 w-7" />
          {!compact && <div className="leading-tight min-w-0 flex-1">
            <div className="font-semibold tracking-[0.16em] text-[13px] text-forest">ARCHIPEL41</div>
            <div className="text-mini text-muted truncate">{agency?.name}</div>
          </div>}
        </div>
        <div className="flex-1 overflow-y-auto scrollbar-thin px-3 py-3 space-y-1">{sections.filter((s) => !s.bottom).map(entry)}</div>
        <div className="px-3 py-2 border-t border-line space-y-1">
          {sections.filter((s) => s.bottom).map(entry)}
          <UserMenu mini={compact} onNavigate={() => setMobile(false)} />
          <button className={`hidden lg:flex w-full items-center gap-3 rounded-lg h-9 text-[13px] text-muted hover:bg-sunken hover:text-ink ${compact ? "justify-center" : "px-3"}`}
            onClick={toggleMini} aria-label={compact ? "Déplier la barre latérale" : "Réduire la barre latérale"} title={compact ? "Déplier la barre latérale" : undefined}>
            {compact ? <PanelLeftOpen size={17} /> : <><PanelLeftClose size={17} /> Réduire</>}
          </button>
        </div>
      </nav>
    );
  };
  return (
    <div className="h-full flex">
      {/* U21 : lien d'évitement (HashRouter : le focus est déplacé sans toucher à l'adresse) */}
      <a href="#contenu" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-[100] btn-primary"
        onClick={(e) => { e.preventDefault(); document.getElementById("contenu")?.focus(); }}>Aller au contenu</a>
      <aside className={`hidden lg:block shrink-0 border-r border-line bg-surface no-print transition-[width] duration-200 motion-reduce:transition-none ${mini ? "w-[68px]" : "w-60"}`}>{side(mini)}</aside>
      {mobile && (
        <div className="fixed inset-0 z-50 lg:hidden" onClick={() => setMobile(false)}>
          <div className="absolute inset-0 bg-black/40" />
          <aside ref={tiroir} role="dialog" aria-modal="true" aria-label="Menu de navigation" tabIndex={-1} className="absolute left-0 top-0 bottom-0 w-72 bg-surface border-r border-line shadow-pop focus:outline-none" onClick={(e) => e.stopPropagation()}>{side(false)}</aside>
        </div>
      )}
      <div className="flex-1 min-w-0 flex flex-col">
        {agency?.is_demo && (
          <div className="bg-warn/15 text-warn text-xs text-center py-1 px-3 font-medium no-print">
            ESPACE DE DÉMONSTRATION – données entièrement fictives, séparées de vos données réelles
          </div>
        )}
        <header className="relative z-40 h-14 shrink-0 border-b border-line bg-surface flex items-center gap-2 px-3 sm:px-5 no-print">
          <button className="btn-ghost p-1.5 lg:hidden" onClick={() => setMobile(true)} aria-label="Menu"><Menu size={19} /></button>
          <ProjectPicker />
          <button className="min-w-0 flex-1 max-w-md h-8 flex items-center gap-2 rounded-lg border border-line bg-bg px-2.5 text-sm text-muted hover:border-sage/60" onClick={() => setPalette(true)} aria-label="Rechercher ou aller à… Ctrl K" aria-keyshortcuts="Control+K">
            <Search size={15} className="shrink-0" /><span className="truncate hidden sm:inline">Rechercher ou aller à…</span><kbd className="ml-auto hidden lg:inline text-mini border border-line rounded-lg px-1.5 whitespace-nowrap">Ctrl K</kbd>
          </button>
          <div className="hidden lg:block flex-1" />
          <ConnectionBadge />
          <HelpPanel />
          <Notifications />
          {perms.read && (
            <button className="btn-primary h-8 px-3" aria-label="Assistant" onClick={() => setAssistantOpen(true)}>
              <Sparkles size={15} /> <span className="hidden sm:inline">Assistant</span>
            </button>
          )}
        </header>
        {/* U04 : sur smartphone, le projet actif reste nommé et modifiable, sur une rangée sous l'en-tête */}
        <div className="sm:hidden shrink-0 border-b border-line bg-surface px-3 py-1.5 no-print"><ProjectPicker className="relative" wide /></div>
        <main className="flex-1 overflow-y-auto scrollbar-thin" tabIndex={0} id="contenu">
          <div className="max-w-[1400px] mx-auto px-4 sm:px-6 lg:px-8 py-6">{children}</div>
        </main>
      </div>
      {palette && <CommandPalette onClose={() => setPalette(false)} />}
      <AssistantDrawer />
    </div>
  );
}

export function MobileClose({ onClick }: { onClick: () => void }) {
  return <button aria-label="Fermer" className="btn-ghost p-1.5" onClick={onClick}><X size={18} /></button>;
}
