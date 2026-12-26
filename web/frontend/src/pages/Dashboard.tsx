import { AlertTriangle, ArrowDown, ArrowUp, CalendarClock, CheckCircle2, Circle, CloudRain, FolderKanban, HardHat, ListChecks, Settings2, ShieldAlert, Sparkles, Wind } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { canModule, useApi, useApp } from "../lib/app";
import { dateFr, eur, EVENT_COLORS, STATUS_PROJECT, STATUS_PROJECT_TONE, timeFr } from "../lib/format";
import { CoordinationPanel } from "./Coordination";
import { eur as eurFmt } from "../lib/format";

/** Économie de l'agence (opérations visibles à ce titre : équipe ou module « Coûts et rentabilité »). */
function AgencyEconomy() {
  const { data } = useApi<any>("/api/economie/overview");
  if (!data || !data.rows.length) return null;
  const t = data.totals;
  const urgent = data.alerts.filter((a: any) => a.level === "urgent").length;
  return (
    <Card title="Économie" actions={<Link to="/pilotage-economique" className="text-xs text-sage py-1 -my-1">Rentabilité</Link>}>
      <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
        <Stat label="Honoraires (part agence)" value={eurFmt(t.honoraires_agence_ht, 0)} /><Stat label="Facturé HT" value={eurFmt(t.facture_ht, 0)} tone="info" />
        <Stat label="Créances TTC" value={eurFmt(t.creances_ttc, 0)} tone="danger" /><Stat label="Marge prévisionnelle" value={t.marge_prev == null ? "—" : eurFmt(t.marge_prev, 0)} hint={t.marge_prev == null ? "incomplète : coûts horaires ou contrat manquants" : undefined} tone={t.marge_prev != null && t.marge_prev < 0 ? "danger" : "ok"} />
        <Stat label="Alertes" value={data.alerts.length} hint={urgent ? `${urgent} urgente(s)` : undefined} tone={urgent ? "danger" : "warn"} />
      </div>
    </Card>
  );
}
import { Card, Empty, ErrorBox, Markdown, Modal, PageHeader, Progress, Select, Spinner, Stat } from "../components/ui";

const ACTIONS: Record<string, string> = { create: "a créé", update: "a modifié", delete: "a supprimé", validate: "a validé", new_version: "a ajouté une version de" };
const ENTITIES: Record<string, string> = {
  projects: "le projet", quotes: "le devis", quote_lines: "une ligne de devis", tasks: "la tâche", events: "le rendez-vous", documents: "le document",
  clients: "le client", companies: "l'entreprise", finance_entries: "l'écriture", lots: "le lot", incidents: "l'incident", comparisons: "le comparatif",
  document_versions: "la version", dpgf_items: "une ligne DPGF", proposals: "la proposition", budget_lines: "la ligne budgétaire", reports: "le rapport",
  parcel_analyses: "l'analyse urbanistique", users: "l'utilisateur", conversations: "la conversation", cctp_requirements: "une exigence CCTP",
  fee_invoices: "la facture d'honoraires", fee_contracts: "le contrat d'honoraires", fee_contract_lines: "une ligne de contrat", mission_phases: "la phase",
  actions: "la tâche",
};

function Weather() {
  const { data, loading } = useApi<any[]>("/api/dashboard/weather");
  if (loading) return <Spinner />;
  if (!data?.length) return <Empty title="Aucun chantier en cours">La météo s'affiche pour les projets au statut « Chantier ».</Empty>;
  return (
    <div className="space-y-3">
      {data.map((w) => (
        <div key={w.project_id}>
          <div className="text-xs text-muted mb-1">{w.code} – {w.name}{w.simulated && <span className="chip bg-warn/15 text-warn ml-2">simulée</span>}</div>
          {w.error ? <div className="text-sm text-warn">{w.error}</div> : (
            <div className="grid grid-cols-3 gap-2">
              {w.days.map((d: any, i: number) => (
                <div key={d.date} className="rounded-lg bg-sunken px-2.5 py-2">
                  <div className="text-mini text-muted">{i === 0 ? "Aujourd'hui" : i === 1 ? "Demain" : dateFr(d.date)}</div>
                  <div className="text-sm font-medium">{Math.round(d.tmin)}° / {Math.round(d.tmax)}°</div>
                  <div className="text-mini text-muted truncate">{d.label}</div>
                  <div className="flex gap-2 text-mini text-muted mt-0.5"><span className="flex items-center gap-0.5"><CloudRain size={11} />{d.rain} mm</span><span className="flex items-center gap-0.5"><Wind size={11} />{Math.round(d.gust)}</span></div>
                </div>
              ))}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

function DailySummary() {
  const [s, setS] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const load = async () => {
    setBusy(true);
    try { setS(await api.get("/api/dashboard/daily-summary")); } catch { /* ignoré */ } finally { setBusy(false); }
  };
  useEffect(() => { load(); }, []);
  return (
    <Card title={<span className="flex items-center gap-2"><Sparkles size={15} className="text-sage" /> Synthèse du jour</span>}
      actions={<button className="btn-ghost text-xs px-2 py-1" onClick={load} disabled={busy}>Actualiser</button>}>
      {busy && !s ? <Spinner label="Analyse de la journée…" /> : s ? (
        <>
          <Markdown text={s.summary} />
          <div className="text-mini text-muted mt-2">{s.source === "ia" ? "Rédigée par l'assistant IA à partir des données de l'agence." : "Synthèse automatique (moteur de règles – aucun fournisseur d'IA configuré)."}</div>
        </>
      ) : null}
    </Card>
  );
}

/** Lot 4 : premier démarrage guidé (administrateurs). Chaque étape est cochée d'après les données réelles. */
function Demarrage({ data, onHide }: { data: any; onHide: () => void }) {
  // Agence déjà bien engagée (≥ 3 étapes sur 5) : la liste est repliée en une ligne pour laisser la place aux indicateurs.
  const [ouvert, setOuvert] = useState(data.done < Math.min(3, data.total));
  const reste = data.steps.filter((st: any) => !st.done);
  if (!ouvert) return (
    <div className="card px-5 py-3 flex flex-wrap items-center gap-x-4 gap-y-2" data-testid="demarrage" data-replie="1">
      <span className="flex items-center gap-2 text-sm font-semibold"><ListChecks size={15} className="text-sage" /> Premiers pas : {data.done} / {data.total}</span>
      <div className="w-32"><Progress value={Math.round((100 * data.done) / data.total)} /></div>
      {reste.length > 0 && <span className="text-xs text-muted min-w-0 truncate">Reste : {reste.map((st: any) => st.label.split(" (")[0].toLowerCase()).join(", ")}</span>}
      <span className="ml-auto flex gap-1">
        <button className="btn-ghost text-xs px-2 py-1" onClick={() => setOuvert(true)} aria-expanded={false}>Voir les étapes</button>
        <button className="btn-ghost text-xs px-2 py-1" onClick={onHide}>Masquer</button>
      </span>
    </div>);
  return (
    <Card title={<span className="flex items-center gap-2"><ListChecks size={15} className="text-sage" /> Premiers pas : {data.done} / {data.total}</span>}
      actions={<>{data.done >= Math.min(3, data.total) && <button className="btn-ghost text-xs px-2 py-1" onClick={() => setOuvert(false)} aria-expanded>Replier</button>}
        <button className="btn-ghost text-xs px-2 py-1" onClick={onHide}>Masquer la liste</button></>}>
      <div data-testid="demarrage">
        <Progress value={Math.round((100 * data.done) / data.total)} />
        <ul className="mt-3 divide-y divide-line">
          {data.steps.map((st: any) => (
            <li key={st.id} data-step={st.id} data-done={st.done ? "1" : "0"} className="py-2 flex items-center gap-3 text-sm">
              {st.done ? <CheckCircle2 size={18} className="text-ok shrink-0" aria-label="Fait" /> : <Circle size={18} className="text-muted shrink-0" aria-label="À faire" />}
              <div className="min-w-0 flex-1"><div className={st.done ? "text-muted" : "font-medium"}>{st.label}</div><div className="text-xs text-muted">{st.detail}</div></div>
              <Link to={st.link} className="text-xs text-sage shrink-0 py-1 -my-1">{st.done ? "Voir" : "Ouvrir"}</Link>
            </li>))}
        </ul>
        <div className="text-mini text-muted mt-2">Les étapes se cochent seules lorsque l'action est réellement faite. La liste peut être réaffichée depuis « Personnaliser ».</div>
      </div>
    </Card>
  );
}

/** Module dont relève chaque bloc de l'accueil : un bloc d'un module fermé (« Aucun accès ») n'est ni affiché, ni proposé
 *  dans les vues détaillées ou « Personnaliser » (le serveur en renvoie déjà les données vides). */
const BLOCK_MODULE: Record<string, string> = {
  projets: "projets", urgences: "planning", charge: "planning", coordination: "planning", meteo: "planning", planning: "planning",
  budgets: "finances", rendez_vous: "agenda", devis: "devis",
};

const URG: { id: string; label: string; dot: string }[] = [
  { id: "retard", label: "En retard", dot: "bg-danger" }, { id: "semaine", label: "Sous 7 jours", dot: "bg-warn" },
  { id: "plus_tard", label: "Plus tard", dot: "bg-sage" }, { id: "sans_echeance", label: "Sans échéance", dot: "bg-muted" },
];

function Urgences({ s }: { s: any }) {
  if (!s) return <Spinner />;
  if (!s.available) return <Empty title="Tâches non disponibles">{s.reason}</Empty>;
  if (!s.counts.ouvertes) return <Empty title="Aucune tâche ouverte">Les tâches créées dans « Tâches » apparaissent ici par urgence.</Empty>;
  return (
    <div className="grid sm:grid-cols-2 gap-4" data-testid="urgences">
      {URG.map((g) => (
        <div key={g.id} data-group={g.id}>
          <div className="flex items-center gap-2 text-xs font-medium mb-1.5"><span className={`h-2 w-2 rounded-full ${g.dot}`} />{g.label}<span className="text-muted tabular-nums ml-auto">{s.urgences[g.id].n}</span></div>
          {s.urgences[g.id].n === 0 ? <div className="text-xs text-muted">—</div> : (
            <ul className="space-y-1">{s.urgences[g.id].items.map((t: any) => (
              <li key={t.id}><Link to={`/taches?tache=${t.id}`} className="py-0.5 -my-0.5 text-sm flex gap-2 hover:text-sage">
                <span className="truncate flex-1">{t.title}</span><span className="text-xs text-muted shrink-0">{t.due_date ? dateFr(t.due_date) : ""}</span></Link>
                <div className="text-mini text-muted truncate">{[t.project, t.responsible_name].filter(Boolean).join(" · ") || "Sans projet ni responsable"}</div></li>))}</ul>)}
          {s.urgences[g.id].n > s.urgences[g.id].items.length && <Link to="/taches" className="text-mini text-sage">et {s.urgences[g.id].n - s.urgences[g.id].items.length} autre(s)</Link>}
        </div>))}
    </div>
  );
}

function Charge({ s }: { s: any }) {
  if (!s) return <Spinner />;
  if (!s.available) return <Empty title="Charge non disponible">{s.reason}</Empty>;
  const rows = s.charge.filter((x: any) => x.ouvertes > 0);
  const max = Math.max(1, ...rows.map((x: any) => x.ouvertes));
  if (!rows.length) return <Empty title="Aucune tâche attribuée">La charge se calcule sur les tâches ouvertes dont la personne est responsable.</Empty>;
  return (
    <div data-testid="charge">
      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Charge par collaborateur"><table className="table">
        <thead><tr><th>Collaborateur</th><th className="w-1/3"><span className="sr-only">Répartition</span></th><th className="text-right">Ouvertes</th><th className="text-right">En retard</th><th className="text-right">Sous 7 j</th><th className="text-right">Bloquées</th></tr></thead>
        <tbody>{rows.slice(0, 12).map((x: any) => (
          <tr key={x.user_id}><td className="whitespace-nowrap">{x.name}</td>
            <td><div className="h-2 rounded-full bg-sunken overflow-hidden" aria-hidden="true"><div className="h-2 bg-sage" style={{ width: `${(100 * x.ouvertes) / max}%` }} /></div></td>
            <td className="text-right tabular-nums">{x.ouvertes}</td><td className={`text-right tabular-nums ${x.retard ? "text-danger" : "text-muted"}`}>{x.retard}</td>
            <td className="text-right tabular-nums">{x.semaine}</td><td className={`text-right tabular-nums ${x.bloquees ? "text-warn" : "text-muted"}`}>{x.bloquees}</td></tr>))}</tbody>
      </table></div>
      <div className="text-mini text-muted mt-2">{s.perimetre}{s.sans_responsable ? ` ${s.sans_responsable} tâche(s) ouverte(s) sans responsable.` : ""}{rows.length > 12 ? ` ${rows.length - 12} autre(s) personne(s) : voir la charge détaillée.` : ""}</div>
    </div>
  );
}

export default function Dashboard() {
  const { user, projectId, perms, toast, toastError } = useApp();
  const users = useApi<any[]>("/api/users");
  const [period, setPeriod] = useState("30");
  // le projet est celui du sélecteur de la barre du haut (une seule source de vérité, pas de second sélecteur ici)
  const pid = projectId || "";
  const [uid, setUid] = useState("");
  const q = new URLSearchParams({ period, ...(pid ? { project_id: pid } : {}), ...(uid ? { user_id: uid } : {}) });
  const { data, error, loading } = useApi<any>(`/api/dashboard?${q}`);
  const synth = useApi<any>(`/api/dashboard/synthese${pid ? `?project_id=${pid}` : ""}`);
  const layout = useApi<any>("/api/me/accueil");
  const demarrage = useApi<any>(perms.admin ? "/api/demarrage" : null);
  const [opened, setOpened] = useState<string[]>([]);
  const [custom, setCustom] = useState<string[] | null>(null);
  const hello = new Date().getHours() < 18 ? "Bonjour" : "Bonsoir";
  // modules ouverts : réponse du tableau de bord (champ « modules ») quand elle le donne, sinon autorisations de la session
  const open = (m: string) => (data?.modules && m in data.modules ? !!data.modules[m] : canModule(perms, m));
  const visible = (b: string) => !BLOCK_MODULE[b] || open(BLOCK_MODULE[b]);
  const savedMain: string[] = layout.data?.principal || ["projets", "urgences", "charge", "activite"];
  const main = savedMain.filter(visible);
  const blocks: Record<string, string> = Object.fromEntries(Object.entries(layout.data?.blocs || {}).filter(([b]) => visible(b))) as Record<string, string>;
  const s = synth.data;
  const setDemarrage = async (masque: boolean) => {
    try { demarrage.setData(await api.call("PUT", "/api/demarrage", { masque })); } catch (e) { toastError(e); }
  };
  const saveLayout = async () => {
    try { layout.setData(await api.call("PUT", "/api/me/accueil", { principal: [...(custom || []), ...savedMain.filter((b) => !visible(b))] })); setCustom(null); toast("Disposition de l'accueil enregistrée."); } catch (e) { toastError(e); }
  };

  const render = (id: string) => {
    if (!data || !visible(id)) return null;
    switch (id) {
      case "projets": return (
        <Card key={id} title="Projets actifs" actions={<Link to="/projets" className="text-xs text-sage py-1 -my-1">Tous les projets</Link>}>
          {data.projects.length === 0 ? <Empty title="Aucun projet actif" /> : (
            <div className="grid sm:grid-cols-2 gap-3">
              {data.projects.slice(0, 6).map((p: any) => (
                <Link key={p.id} to={`/projets/${p.id}`} className="rounded-lg border border-line p-3 hover:border-sage transition">
                  <div className="flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-full" style={{ background: p.color || "#58675D" }} />
                    <span className="text-xs text-muted">{p.code}</span><span className={`chip ml-auto ${STATUS_PROJECT_TONE[p.status] || "bg-sunken text-muted"}`}>{STATUS_PROJECT[p.status]}</span></div>
                  <div className="text-sm font-medium mt-1.5 line-clamp-2">{p.name}</div>
                  <div className="text-xs text-muted mt-1">{p.city || "—"} · phase {p.current_phase || "—"}</div>
                  <div className="mt-2"><Progress value={p.progress} /></div>
                </Link>))}
            </div>)}
          {data.projects.length > 6 && <Link to="/projets" className="text-xs text-sage mt-1 -mb-1 py-1 inline-block">et {data.projects.length - 6} autre(s) projet(s)</Link>}
        </Card>);
      case "urgences": return <Card key={id} title="Tâches par urgence" actions={<Link to="/taches" className="text-xs text-sage py-1 -my-1">Tâches</Link>}><Urgences s={s} /></Card>;
      case "charge": return <Card key={id} title="Charge par collaborateur" actions={<Link to="/charge" className="text-xs text-sage py-1 -my-1">Charge détaillée</Link>}><Charge s={s} /></Card>;
      case "activite": return (
        <Card key={id} title="Activité récente" actions={<Link to="/historique" className="text-xs text-sage py-1 -my-1">Historique</Link>}>
          {data.activity.length === 0 ? <Empty title="Aucune activité récente" /> : (
            <ul className="space-y-2">{data.activity.slice(0, 8).map((a: any, i: number) => (
              <li key={i} className="text-xs [overflow-wrap:anywhere]"><span className="font-medium">{a.user}</span> {ACTIONS[a.action] || (a.action || "").replace(/_/g, " ")} {ENTITIES[a.entity] || "un élément"} <span className="text-ink/80">{/^[0-9a-f]{8}-[0-9a-f]{4}-/i.test((a.summary || "").trim()) ? "" : (a.summary || "").split(" : ")[0]}</span>
                <div className="text-muted">{dateFr(a.at)} {timeFr(a.at)}</div></li>))}</ul>)}
        </Card>);
      case "coordination": return (
        <Card key={id} title="Coordination : à faire, à valider, en attente" actions={<span className="flex gap-3 text-xs"><Link to="/taches" className="text-sage">Tâches</Link>{canModule(perms, "documents") && <Link to="/transmissions" className="text-sage">Transmissions</Link>}<Link to="/pilotage" className="text-sage">Pilotage</Link></span>}>
          <CoordinationPanel projectId={pid || null} />
        </Card>);
      case "economie": return <AgencyEconomy key={id} />;
      case "synthese_jour": return <DailySummary key={id} />;
      case "alertes": return (
        <Card key={id} id="bloc-alertes" title="Alertes" actions={<span className="text-xs text-muted">{data.alerts.length}</span>}>
          {data.alerts.length === 0 ? <Empty title="Aucune alerte">Tout est sous contrôle.</Empty> : (
            <ul className="divide-y divide-line">
              {data.alerts.slice(0, 10).map((a: any, i: number) => (
                <li key={i} className="py-2 flex items-start gap-3 text-sm">
                  <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${a.level === "haute" ? "bg-danger" : a.level === "moyenne" ? "bg-warn" : "bg-info"}`} />
                  <span className="flex-1">{a.message}</span>
                  {a.project && <span className="chip bg-sunken text-muted">{a.project}</span>}
                  <span className="chip bg-sunken text-muted hidden sm:inline-flex">{a.module}</span>
                </li>))}
            </ul>)}
        </Card>);
      case "budgets": return (
        <Card key={id} title="Budgets (HT)">
          <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table">
            <thead><tr><th>Projet</th><th className="text-right">Budget actualisé</th><th className="text-right">Engagé</th><th className="text-right">Facturé</th><th className="text-right">Écart</th></tr></thead>
            <tbody>{data.budgets.map((b: any) => (
              <tr key={b.project_id}><td>{b.code} – {b.name}</td><td className="text-right tabular-nums">{eur(b.budget, 0)}</td>
                <td className="text-right tabular-nums">{eur(b.engage, 0)}</td><td className="text-right tabular-nums">{eur(b.facture, 0)}</td>
                <td className={`text-right tabular-nums ${b.ecart_pct > 0 ? "text-danger" : "text-muted"}`}>{!b.engage || b.ecart_pct === null ? "—" : `${b.ecart_pct > 0 ? "+" : ""}${b.ecart_pct} %`}</td></tr>))}</tbody>
          </table></div>
        </Card>);
      case "meteo": return <Card key={id} title="Météo des chantiers"><Weather /></Card>;
      case "rendez_vous": return (
        <Card key={id} title="Prochains rendez-vous" actions={<Link to="/agenda" className="text-xs text-sage py-1 -my-1">Agenda</Link>}>
          {data.events.length === 0 ? <Empty title="Aucun rendez-vous" /> : (
            <ul className="space-y-2.5">{data.events.slice(0, 7).map((e: any) => (
              <li key={e.id} className="flex gap-3 text-sm">
                <div className="w-1 rounded-full" style={{ background: EVENT_COLORS[e.kind] }} />
                <div className="min-w-0"><div className="font-medium truncate">{e.title}</div>
                  <div className="text-xs text-muted">{dateFr(e.start)} · {timeFr(e.start)}–{timeFr(e.end)}{e.location ? ` · ${e.location}` : ""}</div></div>
              </li>))}</ul>)}
        </Card>);
      case "devis": return (
        <Card key={id} title="Devis en attente" actions={<Link to="/devis" className="text-xs text-sage py-1 -my-1">Devis</Link>}>
          {data.quotes.length === 0 ? <Empty title="Aucun devis à vérifier" /> : (
            <ul className="space-y-2">{data.quotes.map((qq: any) => (
              <li key={qq.id}><Link to={`/devis/${qq.id}`} className="text-sm flex justify-between gap-2 hover:text-sage">
                <span className="truncate">{qq.company || "Entreprise ?"} {qq.reference ? `· ${qq.reference}` : ""}</span>
                <span className="tabular-nums text-muted">{eur(qq.total_ht, 0)}</span></Link>
                {qq.anomalies > 0 && <div className="text-xs text-warn">{qq.anomalies} anomalie(s) détectée(s)</div>}</li>))}</ul>)}
        </Card>);
      case "planning": return (
        <Card key={id} title="Tâches du planning" actions={<Link to="/planning" className="text-xs text-sage py-1 -my-1">Planning</Link>}>
          {data.tasks.length === 0 ? <Empty title="Aucune tâche prioritaire" /> : (
            <ul className="space-y-2">{data.tasks.slice(0, 8).map((t: any) => (
              <li key={t.id} className="text-sm flex items-start gap-2">
                <span className={`mt-1.5 h-2 w-2 rounded-full shrink-0 ${t.late ? "bg-danger" : t.priority === "haute" ? "bg-warn" : "bg-sage"}`} />
                <div className="min-w-0"><div className="truncate">{t.name}</div>
                  <div className="text-xs text-muted">{t.project} · {dateFr(t.start_date)}{t.late ? " · en retard" : ""} · {t.progress} %</div></div>
              </li>))}</ul>)}
        </Card>);
      default: return null;
    }
  };
  const details = Object.keys(blocks).filter((b) => !main.includes(b));
  // le compteur « Alertes » ouvre le bloc des alertes (s'il est replié dans les vues détaillées) et y fait défiler la page
  const voirAlertes = () => {
    if (details.includes("alertes") && !opened.includes("alertes")) setOpened([...opened, "alertes"]);
    setTimeout(() => document.getElementById("bloc-alertes")?.scrollIntoView({ behavior: "smooth", block: "start" }), 60);
  };
  const na = (v: any) => (s && s.available ? v : "—");
  const naHint = s && !s.available ? "hors de vos accès" : undefined;
  return (
    <div>
      <PageHeader title={`${hello} ${user?.full_name.split(" ")[0]}`}
        subtitle={new Date().toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long", year: "numeric" })}
        actions={<>
          <Select className="h-9 py-1 w-40" value={period} onChange={setPeriod} aria-label="Période"
            options={[{ value: "7", label: "7 prochains jours" }, { value: "30", label: "30 jours" }, { value: "90", label: "90 jours" }]} />
          <Select className="h-9 py-1 w-52" value={uid} onChange={setUid} placeholder="Tous les collaborateurs" aria-label="Collaborateur"
            options={(users.data || []).map((u) => ({ value: u.id, label: u.full_name }))} />
          <button className="btn-ghost h-9" onClick={() => setCustom([...main])} disabled={!layout.data}><Settings2 size={15} /> Personnaliser</button>
        </>} />
      <ErrorBox error={error} />
      {loading && !data ? <Spinner /> : data && (
        <div className="space-y-6">
          {demarrage.data && !demarrage.data.masque && <Demarrage data={demarrage.data} onHide={() => setDemarrage(true)} />}
          <div className={`grid grid-cols-2 md:grid-cols-3 gap-3 ${open("planning") ? "xl:grid-cols-6" : ""}`} data-testid="kpis">
            <Stat label="Projets actifs" to={open("projets") ? "/projets" : undefined} value={data.kpis.projets_actifs} hint={data.kpis.suspendus ? `dont ${data.kpis.suspendus} suspendu${data.kpis.suspendus > 1 ? "s" : ""}` : undefined} icon={<FolderKanban size={18} />} />
            <Stat label="Chantiers en cours" value={data.kpis.chantiers} icon={<HardHat size={18} />} tone="sage" />
            {open("planning") && <>
            <Stat label="Tâches en retard" to="/taches?vue=retard" value={na(s?.counts?.retard ?? "…")} hint={naHint} icon={<AlertTriangle size={18} />} tone="danger" />
            <Stat label="Échéance sous 7 jours" value={na(s?.counts?.semaine ?? "…")} hint={naHint} icon={<CalendarClock size={18} />} tone="warn" />
            <Stat label="À valider par moi" to="/taches?vue=a_valider" value={na(s?.counts?.a_valider_moi ?? "…")} hint={naHint || (s?.counts?.bloquees ? `${s.counts.bloquees} tâche(s) bloquée(s)` : undefined)} icon={<ListChecks size={18} />} tone="info" />
            </>}
            <Stat label="Alertes" value={data.kpis.alertes} icon={<ShieldAlert size={18} />} tone="danger" onClick={voirAlertes} />
          </div>
          <div className="grid lg:grid-cols-2 gap-6 items-start" data-testid="blocs-principaux">{main.map(render)}</div>
          {details.length > 0 && (
            <section aria-labelledby="vues-detaillees">
              <h2 id="vues-detaillees" className="text-sm font-medium text-muted mb-2">Vues détaillées</h2>
              <div className="flex flex-wrap gap-2" data-testid="vues-detaillees">
                {details.map((b) => {
                  const on = opened.includes(b);
                  return <button key={b} className={on ? "btn-primary py-1 text-xs" : "btn-ghost py-1 text-xs border border-line"} aria-pressed={on} data-bloc={b}
                    onClick={() => setOpened(on ? opened.filter((x) => x !== b) : [...opened, b])}>{blocks[b]}</button>;
                })}
              </div>
              {opened.length > 0 && <div className="grid lg:grid-cols-2 gap-6 items-start mt-4">{details.filter((b) => opened.includes(b)).map(render)}</div>}
            </section>)}
        </div>
      )}
      <Modal open={!!custom} onClose={() => setCustom(null)} title="Personnaliser l'accueil"
        footer={<><button className="btn-ghost" onClick={() => setCustom((layout.data?.defaut || []).filter(visible))}>Disposition par défaut</button><button className="btn-ghost" onClick={() => setCustom(null)}>Annuler</button><button className="btn-primary" onClick={saveLayout}>Enregistrer</button></>}>
        {custom && (
          <div className="space-y-3" data-testid="personnaliser">
            <p className="text-sm text-muted">Les blocs cochés s'affichent d'emblée, dans cet ordre ; les autres restent accessibles dans « Vues détaillées ». Cette disposition n'est enregistrée que pour vous.</p>
            <ul className="divide-y divide-line">
              {[...custom, ...Object.keys(blocks).filter((b) => !custom.includes(b))].map((b) => {
                const k = custom.indexOf(b);
                return (
                  <li key={b} className="py-1.5 flex items-center gap-2 text-sm">
                    <label className="flex items-center gap-2 flex-1"><input type="checkbox" checked={k >= 0} onChange={() => setCustom(k >= 0 ? custom.filter((x) => x !== b) : [...custom, b])} />{blocks[b]}</label>
                    {k >= 0 && <>
                      <button className="btn-ghost p-1" disabled={k === 0} aria-label={`Monter ${blocks[b]}`} onClick={() => { const c = [...custom]; [c[k - 1], c[k]] = [c[k], c[k - 1]]; setCustom(c); }}><ArrowUp size={14} /></button>
                      <button className="btn-ghost p-1" disabled={k === custom.length - 1} aria-label={`Descendre ${blocks[b]}`} onClick={() => { const c = [...custom]; [c[k + 1], c[k]] = [c[k], c[k + 1]]; setCustom(c); }}><ArrowDown size={14} /></button>
                    </>}
                  </li>);
              })}
            </ul>
            {perms.admin && demarrage.data && (
              <label className="flex items-center gap-2 text-sm border-t border-line pt-3"><input type="checkbox" checked={!demarrage.data.masque} onChange={(e) => setDemarrage(!e.target.checked)} />Afficher la liste « Premiers pas » ({demarrage.data.done} / {demarrage.data.total})</label>)}
          </div>)}
      </Modal>
    </div>
  );
}
