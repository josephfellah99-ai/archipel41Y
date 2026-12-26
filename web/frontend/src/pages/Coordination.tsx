/**
 * Coordination : tâches (actions), bordereaux de transmission, observations et réserves, comptes rendus de réunion,
 * pilotage. Tout est relié : une tâche connaît son origine (document, transmission, réserve, point de réunion),
 * une réserve son plan, son entreprise et ses preuves ; chaque changement est historisé par le serveur.
 */
import {
  ListChecks, Send, ShieldAlert, Users2, Gauge, Plus, CheckCircle2, Link2, Copy, Ban, RefreshCw, FileDown, Camera, MapPin,
  ArrowRight, CalendarClock, Columns3, List, CalendarDays, GanttChart,
} from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, blobUrl, download, isVersionConflict, VERSION_CONFLICT_TEXT } from "../lib/api";
import { canModule, useApi, useApp } from "../lib/app";
import { overlayTasks, PendingChip, usePending, useReloadWhenSent, type PendingKind } from "../lib/pending";
import { MenuPlus } from "../components/MenuPlus";
import { dateFr, dateTimeFr, OBS_STATUS_TONE, PRIORITY_TONE, TASK_STATUS_TONE, VALIDITY } from "../lib/format";
import { AsyncButton, Card, Empty, ErrorBox, Field, Modal, Notice, PageHeader, Select, Spinner, Stat, Tabs } from "../components/ui";
import { Comments } from "../components/Comments";
import { RowLink, TableScroll, Segmented } from "../components/ui";
import { PdfPages } from "./Documents";
import { QuickTimeModal } from "./Erp";
import { confirmer } from "../lib/confirm";

const today = () => new Date().toISOString().slice(0, 10);
/** Échec d'un changement de statut : un conflit de version (ou d'état) recharge l'élément pour montrer son état réel ;
 *  le motif saisi reste dans sa zone de texte. Les autres erreurs s'affichent telles quelles. */
function conflictOrError(e: any, toast: (t: string, k?: "ok" | "error" | "info") => void, toastError: (e: unknown) => void, reload: () => void, kept: boolean) {
  if (isVersionConflict(e)) toast(VERSION_CONFLICT_TEXT + (kept ? " Votre commentaire est conservé." : ""), "error");
  else toastError(e);
  if (e?.status === 409) reload();
}
function useLabels() { return useApi<any>("/api/coordination/labels").data; }
const Chip = ({ cls = "bg-sunken", children }: { cls?: string; children: ReactNode }) => <span className={`chip ${cls}`}>{children}</span>;

// ============================================================================================== TÂCHES
export function ActionForm({ initial, onClose, onSaved }: { initial: any; onClose: () => void; onSaved: (a: any) => void }) {
  const { projects, toast, toastError } = useApp();
  const L = useLabels();
  const users = useApi<any[]>("/api/users");
  const companies = useApi<any[]>("/api/companies");
  const [f, setF] = useState<any>({ priority: "normale", assignees: [], ...initial });
  const lots = useApi<any[]>(f.project_id ? `/api/lots?project_id=${f.project_id}` : null);
  const phases = useApi<any>(f.project_id ? `/api/projects/${f.project_id}/phases` : null);
  const editing = !!f.id;
  const save = async () => {
    try {
      const body: any = { title: f.title, description: f.description || null, expected_result: f.expected_result || null, project_id: f.project_id || null,
        lot_id: f.lot_id || null, company_id: f.company_id || null, recipient: f.recipient || null, responsible_id: f.responsible_id || null,
        assignees: f.assignees || [], validator_id: f.validator_id || null, due_date: f.due_date || null, start_date: f.start_date || null,
        priority: f.priority, parent_id: f.parent_id || null, depends_on: f.depends_on || [], document_ids: f.document_ids || [],
        source_kind: f.source_kind || null, source_id: f.source_id || null, source_label: f.source_label || null, phase_code: f.phase_code || null };
      if (editing) { body.version = f.version; if (f.reason) body.reason = f.reason; }
      // étape 2 (M1) : hors connexion, la tâche est conservée sur l'appareil et envoyée au retour du réseau
      const r = editing ? await api.put(`/api/actions/${f.id}`, body, `Modification de la tâche « ${f.title} »`, initial)
        : await api.post("/api/actions", body, `Nouvelle tâche « ${f.title} »`);
      if (r.__queued) toast(editing ? "Modification enregistrée sur cet appareil : elle partira au retour du réseau." : "Tâche enregistrée sur cet appareil : elle partira au retour du réseau.", "info");
      onSaved(r); onClose();
    } catch (e) { toastError(e); }
  };
  const uopts = (users.data || []).filter((u) => u.active).map((u) => ({ value: u.id, label: u.full_name }));
  const dueChanged = editing && initial.due_date && f.due_date !== initial.due_date;
  return (
    <Modal open onClose={onClose} title={editing ? "Modifier la tâche" : "Nouvelle tâche"} wide footer={<>
      <button className="btn-secondary" onClick={onClose}>Annuler</button>
      <AsyncButton onClick={save} disabled={!f.title?.trim() || (dueChanged && !f.reason?.trim())}>Enregistrer</AsyncButton></>}>
      {f.source_label && <div className="mb-3"><Notice tone="info">Origine : {f.source_label}</Notice></div>}
      <div className="grid sm:grid-cols-2 gap-3">
        <Field label="Titre (objectif)" required className="sm:col-span-2"><input className="input" value={f.title || ""} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
        <Field label="Description" className="sm:col-span-2"><textarea className="input" value={f.description || ""} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
        <Field label="Résultat attendu" className="sm:col-span-2"><input className="input" value={f.expected_result || ""} onChange={(e) => setF({ ...f, expected_result: e.target.value })} /></Field>
        <Field label="Opération"><Select value={f.project_id || ""} onChange={(v) => setF({ ...f, project_id: v, lot_id: "" })} placeholder="— Agence —" options={projects.map((p) => ({ value: p.id, label: `${p.code} – ${p.name}` }))} /></Field>
        <Field label="Lot"><Select value={f.lot_id || ""} onChange={(v) => setF({ ...f, lot_id: v })} placeholder="—" options={(lots.data || []).map((l) => ({ value: l.id, label: `${l.code} ${l.name}` }))} /></Field>
        <Field label="Phase de mission"><Select value={f.phase_code || ""} onChange={(v) => setF({ ...f, phase_code: v })} placeholder="—" options={(phases.data?.phases || []).filter((p: any) => p.enabled).map((p: any) => ({ value: p.code, label: `${p.code} – ${p.label}` }))} /></Field>
        <Field label="Responsable de l'exécution" hint="Une seule personne, clairement identifiée."><Select value={f.responsible_id || ""} onChange={(v) => setF({ ...f, responsible_id: v })} placeholder="— À attribuer —" options={uopts} /></Field>
        <Field label="Validateur du résultat" hint="Par défaut : le créateur de la tâche."><Select value={f.validator_id || ""} onChange={(v) => setF({ ...f, validator_id: v })} placeholder="— Créateur —" options={uopts} /></Field>
        <Field label="Collaborateurs associés" className="sm:col-span-2" group>
          <div className="flex flex-wrap gap-2">{uopts.map((u) => <label key={u.value} className="text-xs flex items-center gap-1 border border-line rounded-lg px-2 py-1">
            <input type="checkbox" checked={(f.assignees || []).includes(u.value)} onChange={(e) => setF({ ...f, assignees: e.target.checked ? [...(f.assignees || []), u.value] : f.assignees.filter((x: string) => x !== u.value) })} />{u.label}</label>)}</div></Field>
        <Field label="Entreprise concernée"><Select value={f.company_id || ""} onChange={(v) => setF({ ...f, company_id: v })} placeholder="—" options={(companies.data || []).map((c) => ({ value: c.id, label: c.name }))} /></Field>
        <Field label="Destinataire de l'information"><input className="input" value={f.recipient || ""} onChange={(e) => setF({ ...f, recipient: e.target.value })} placeholder="ex. MOA, BET structure" /></Field>
        <Field label="Échéance"><input className="input" type="date" value={f.due_date || ""} onChange={(e) => setF({ ...f, due_date: e.target.value })} /></Field>
        <Field label="Priorité"><Select value={f.priority} onChange={(v) => setF({ ...f, priority: v })} options={Object.entries(L?.priorities || { basse: "Basse", normale: "Normale", haute: "Haute", urgente: "Urgente" }).map(([value, label]: any) => ({ value, label }))} /></Field>
        {dueChanged && <Field label="Motif du changement d'échéance" required className="sm:col-span-2" hint="Conservé dans l'historique et communiqué au créateur et au validateur.">
          <input className="input" value={f.reason || ""} onChange={(e) => setF({ ...f, reason: e.target.value })} /></Field>}
      </div>
    </Modal>
  );
}

const NEXT_STEPS: Record<string, { to: string; label: string; needs?: boolean; primary?: boolean }[]> = {
  a_prendre: [{ to: "en_cours", label: "Prendre en charge", primary: true }],
  a_faire: [{ to: "en_cours", label: "Démarrer", primary: true }],
  en_cours: [{ to: "terminee", label: "Déclarer terminée", primary: true }, { to: "attente_info", label: "En attente d'information", needs: true },
    { to: "attente_tiers", label: "En attente d'un tiers", needs: true }, { to: "bloquee", label: "Signaler un blocage", needs: true }],
  attente_info: [{ to: "en_cours", label: "Reprendre", primary: true }],
  attente_tiers: [{ to: "en_cours", label: "Reprendre", primary: true }],
  bloquee: [{ to: "en_cours", label: "Débloquer", primary: true }],
  a_verifier: [{ to: "terminee", label: "Déclarer terminée", primary: true }],
};

export function ActionDetail({ id, onClose, onChanged }: { id: string; onClose: () => void; onChanged?: () => void }) {
  const { user, perms, toast, toastError } = useApp();
  const L = useLabels();
  const { data: a0, reload, error } = useApi<any>(`/api/actions/${id}`);
  const pending = usePending();
  useReloadWhenSent(pending, reload);
  const a = useMemo(() => (a0 ? { ...a0, ...overlayTasks([a0], pending).find((x) => x.id === a0.id) } : a0), [a0, pending]);
  const [tab, setTab] = useState("suivi");
  const [comment, setComment] = useState("");
  const [edit, setEdit] = useState(false);
  const [sub, setSub] = useState(false);
  const [time, setTime] = useState(false);
  if (error) return <Modal open onClose={onClose} title="Tâche"><ErrorBox error={error} /></Modal>;
  if (!a) return <Modal open onClose={onClose} title="Tâche"><Spinner /></Modal>;
  const go = async (to: string, needs?: boolean) => {
    if (needs && !comment.trim()) { toast("Indiquez le motif dans la zone de texte.", "error"); return; }
    // verrou optimiste (B10) : la version lue part avec la transition ; une tâche déjà modifiée sur cet appareil (en attente
    // d'envoi) n'en porte pas, sa version serveur n'étant plus celle affichée. Conflit : message, fiche rechargée, motif conservé.
    try { const r = await api.post(`/api/actions/${a.id}/transition`, { to, comment: comment || undefined, version: a.__pending ? undefined : a.version }, `Statut de « ${a.title} » : ${L?.task_statuses?.[to] || to}`);
      if (r.__queued) toast("Changement de statut enregistré sur cet appareil : il partira au retour du réseau.", "info");
      (r.warnings || []).forEach((w: string) => toast(w, "error")); setComment(""); if (!r.__queued) reload(); onChanged?.(); } catch (e) { conflictOrError(e, toast, toastError, reload, !!comment.trim()); }
  };
  const isResp = a.responsible_id === user?.id;
  const isValidator = a.validator_id === user?.id || a.creator_id === user?.id || (perms.validate && !isResp);
  const S = L?.task_statuses || {};
  return (
    <Modal open onClose={onClose} title={a.title} wide footer={<button className="btn-secondary" onClick={onClose}>Fermer</button>}>
      <div className="flex flex-wrap gap-1.5 mb-3 text-xs">
        <Chip cls={TASK_STATUS_TONE[a.status]}>{S[a.status] || a.status}</Chip>
        <Chip cls={`bg-sunken ${PRIORITY_TONE[a.priority]}`}>Priorité {L?.priorities?.[a.priority] || a.priority}</Chip>
        {a.overdue && <Chip cls="bg-danger/15 text-danger">En retard</Chip>}
        {a.project && <Chip>{a.project}</Chip>}
        {a.source_label && <Chip cls="bg-info/10 text-info">Origine : {a.source_label}</Chip>}
        <PendingChip kind={a.__pending} />
      </div>
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "suivi", label: "Suivi" }, { id: "sous", label: `Sous-tâches (${a.children.length})` },
        { id: "echanges", label: "Échanges" }, { id: "historique", label: "Historique" }]} />
      {tab === "suivi" && <div className="grid md:grid-cols-[1fr_280px] gap-5">
        <div className="space-y-3 text-sm">
          {a.description && <p className="whitespace-pre-wrap">{a.description}</p>}
          {a.expected_result && <p><b>Résultat attendu :</b> {a.expected_result}</p>}
          {a.result && <p><b>Résultat déclaré :</b> {a.result}</p>}
          {a.blocked_reason && a.status === "bloquee" && <Notice tone="danger">Blocage : {a.blocked_reason}</Notice>}
          {a.blocking.length > 0 && <Notice tone="warn">Dépend de tâches non terminées : {a.blocking.map((x: any) => x.title).join(", ")}</Notice>}
          {a.documents.length > 0 && canModule(perms, "documents") && <div><b>Documents :</b> {a.documents.map((d: any) => <Link key={d.id} className="text-sage mr-2" to={`/documents?doc=${d.id}`}>{d.name} (v{d.current_version})</Link>)}</div>}
          {(isResp || isValidator || perms.write) && <div className="border-t border-line pt-3 space-y-2">
            <textarea className="input" rows={2} placeholder="Motif (blocage, attente, refus) ou commentaire de l'étape…" value={comment} onChange={(e) => setComment(e.target.value)} aria-label="Motif" />
            {/* 1.10, lot 3 : l'étape principale reste visible ; les autres changements de statut et la saisie de temps
                passent dans « Plus » (aucun retiré ; le motif saisi ci-dessus reste exigé) */}
            <div className="flex flex-wrap gap-2">
              {(isResp || perms.validate) && (NEXT_STEPS[a.status] || []).filter((s) => s.primary).map((s) => <button key={s.to + s.label} className="btn-primary py-1" onClick={() => go(s.to, s.needs)}>{s.label}</button>)}
              {a.status === "a_valider" && isValidator && <><button className="btn-primary py-1" onClick={() => go("accepter")}><CheckCircle2 size={14} /> Valider et clôturer</button>
                <button className="btn-secondary py-1" onClick={() => go("refuser", true)}>Refuser le résultat</button></>}
              {perms.write && <button className="btn-secondary py-1" onClick={() => setEdit(true)}>Modifier</button>}
              <MenuPlus className="py-1" testId="task-plus" items={[
                ...((isResp || perms.validate) ? (NEXT_STEPS[a.status] || []).filter((s) => !s.primary).map((s) => ({ label: s.label + (s.needs ? " (motif requis)" : ""), onSelect: () => go(s.to, s.needs) })) : []),
                canModule(perms, "temps", "write") && { label: "Saisir du temps sur cette tâche", onSelect: () => setTime(true) },
                a.status !== "annulee" && a.status !== "terminee" && (a.creator_id === user?.id || perms.validate) && { label: "Annuler la tâche (motif requis)", danger: true, onSelect: () => go("annulee", true) },
              ]} />
            </div>
            <p className="text-mini text-muted">Un commentaire ne change jamais le statut. « Déclarer terminée » soumet le résultat au validateur ; seul lui clôt la tâche.</p>
          </div>}
        </div>
        <dl className="text-xs grid grid-cols-[auto_1fr] gap-x-3 gap-y-1.5 self-start card p-3">
          <dt className="text-muted">Créée par</dt><dd>{a.creator_name || "—"} · {dateFr(a.created_at)}</dd>
          <dt className="text-muted">Responsable</dt><dd className="font-medium">{a.responsible_name || <span className="text-warn">à attribuer</span>}</dd>
          <dt className="text-muted">Associés</dt><dd>{a.assignee_names.join(", ") || "—"}</dd>
          <dt className="text-muted">Validateur</dt><dd>{a.validator_name || "—"}</dd>
          <dt className="text-muted">Entreprise</dt><dd>{a.company_name || "—"}</dd>
          <dt className="text-muted">Destinataire</dt><dd>{a.recipient || "—"}</dd>
          <dt className="text-muted">Échéance</dt><dd className={a.overdue ? "text-danger font-medium" : ""}>{dateFr(a.due_date)}</dd>
          {a.closed_at && <><dt className="text-muted">Clôturée</dt><dd>{dateTimeFr(a.closed_at)}</dd></>}
          {a.phase_code && <><dt className="text-muted">Phase</dt><dd>{a.phase_code}</dd></>}
        </dl>
      </div>}
      {tab === "sous" && <div>
        {perms.write && <button className="btn-secondary mb-3" onClick={() => setSub(true)}><Plus size={14} /> Sous-tâche</button>}
        {!a.children.length ? <Empty title="Aucune sous-tâche" /> : <TaskTable rows={a.children} labels={L} onOpen={() => {}} />}
      </div>}
      {tab === "echanges" && <Comments entity="actions" entityId={a.id} />}
      {tab === "historique" && <ul className="space-y-1.5 text-xs">{a.history.map((h: any, i: number) => <li key={i}><b>{h.user}</b> · {dateTimeFr(h.at)} · {h.op}
        {h.changes && <span className="text-muted"> — {Object.entries(h.changes).map(([k, v]: any) => typeof v === "object" && v && "apres" in v ? `${k} : ${v.avant ?? "—"} → ${v.apres ?? "—"}` : `${k} : ${typeof v === "string" ? v : ""}`).join(" ; ")}</span>}</li>)}</ul>}
      {edit && <ActionForm initial={a} onClose={() => setEdit(false)} onSaved={() => { reload(); onChanged?.(); }} />}
      {time && <QuickTimeModal initial={{ action_id: a.id, project_id: a.project_id }} onClose={() => setTime(false)} />}
      {sub && <ActionForm initial={{ parent_id: a.id, project_id: a.project_id, title: "" }} onClose={() => setSub(false)} onSaved={() => reload()} />}
    </Modal>
  );
}

function TaskTable({ rows, labels, onOpen }: { rows: any[]; labels: any; onOpen: (id: string) => void }) {
  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-sm">
      <thead><tr><th>Tâche</th><th>Opération</th><th>Responsable</th><th>Échéance</th><th>Priorité</th><th>Statut</th></tr></thead>
      <tbody>{rows.map((a) => <tr key={a.id} className="hover:bg-sunken/50 cursor-pointer" onClick={() => onOpen(a.id)}>
        <td className="font-medium"><RowLink>{a.title}</RowLink>{a.__pending && <div><PendingChip kind={a.__pending} /></div>}{a.source_label && <div className="text-mini text-muted">{a.source_label}</div>}
          {a.blocking?.length > 0 && <div className="text-mini text-warn">Dépendances non terminées</div>}</td>
        <td className="text-muted text-xs">{a.project || "—"}</td>
        <td>{a.responsible_name || <span className="text-warn text-xs">à attribuer</span>}</td>
        <td className={a.overdue ? "text-danger font-medium" : ""}>{dateFr(a.due_date)}</td>
        <td className={PRIORITY_TONE[a.priority]}>{labels?.priorities?.[a.priority] || a.priority}</td>
        <td><Chip cls={TASK_STATUS_TONE[a.status]}>{labels?.task_statuses?.[a.status] || a.status}</Chip></td></tr>)}</tbody>
    </table></div>
  );
}

export function TasksPage() {
  const { projectId, setProjectId, projects, perms } = useApp();
  const [params, setParams] = useSearchParams();
  const L = useLabels();
  const users = useApi<any[]>("/api/users");
  const [mode, setMode] = useState("liste");
  const [view, setView] = useState(params.get("vue") || "mes");
  // l'opération filtrée est celle du sélecteur global : la changer ici la change aussi dans la barre du haut
  const scope = projectId || "";
  const setScope = (v: string) => setProjectId(v || null);
  const [status, setStatus] = useState("");
  const [resp, setResp] = useState("");
  const [prio, setPrio] = useState("");
  const [group, setGroup] = useState("");
  const [create, setCreate] = useState(false);
  const open = params.get("tache");
  const qs = new URLSearchParams({ ...(scope ? { project_id: scope } : {}), ...(view && view !== "toutes" ? { view } : {}), ...(status ? { status } : {}),
    ...(resp ? { responsible_id: resp } : {}), ...(prio ? { priority: prio } : {}) });
  const { data, loading, reload } = useApi<any[]>(`/api/actions?${qs}`);
  const pending = usePending();
  useReloadWhenSent(pending, reload);
  // étape 2 (M5) : les tâches saisies hors connexion apparaissent tout de suite, marquées « en attente d'envoi »
  const rows = useMemo(() => overlayTasks(data || [], pending, { projectId: scope || undefined }), [data, pending, scope]);
  const openPending = rows.find((r) => r.id === params.get("tache") && r.__pending === "creation");
  const setOpen = (id: string | null) => { const p = new URLSearchParams(params); if (id) p.set("tache", id); else p.delete("tache"); setParams(p); };
  const groups = useMemo(() => {
    if (!group) return [["", rows]] as [string, any[]][];
    const k = (a: any) => group === "operation" ? a.project || "Hors opération" : group === "collaborateur" ? a.responsible_name || "À attribuer" : a.company_name || "Sans entreprise";
    const m = new Map<string, any[]>();
    rows.forEach((a) => m.set(k(a), [...(m.get(k(a)) || []), a]));
    return [...m.entries()].sort();
  }, [rows, group]);
  return (
    <div>
      <PageHeader title="Tâches" icon={<ListChecks size={22} />} subtitle="Qui fait quoi, pour quand, à partir de quel document."
        actions={perms.write && <button className="btn-primary" onClick={() => setCreate(true)}><Plus size={15} /> Nouvelle tâche</button>} />
      <Segmented className="mb-3" label="Tâches affichées" value={view} onChange={setView}
        options={[["mes", "Mes tâches"], ["a_valider", "À valider par moi"], ["retard", "En retard"], ["bloquees", "Bloquées"], ["sans_responsable", "Sans responsable"], ["ouvertes", "Toutes les ouvertes"], ["toutes", "Toutes"]].map(([id, label]) => ({ id, label }))} />
      <div className="grid grid-cols-2 gap-2 mb-4 items-center sm:flex sm:flex-wrap">
        <Select className="w-full sm:w-56" value={scope} onChange={setScope} placeholder="Toutes les opérations" options={projects.map((p) => ({ value: p.id, label: `${p.code} – ${p.name}` }))} aria-label="Opération" />
        <Select className="w-full sm:w-48" value={status} onChange={setStatus} placeholder="Tous les statuts" options={Object.entries(L?.task_statuses || {}).map(([value, label]: any) => ({ value, label }))} aria-label="Statut" />
        <Select className="w-full sm:w-48" value={resp} onChange={setResp} placeholder="Tous les responsables" options={(users.data || []).map((u) => ({ value: u.id, label: u.full_name }))} aria-label="Responsable" />
        <Select className="w-full sm:w-40" value={prio} onChange={setPrio} placeholder="Toutes priorités" options={Object.entries(L?.priorities || {}).map(([value, label]: any) => ({ value, label }))} aria-label="Priorité" />
        <Select className="w-full sm:w-48" value={group} onChange={setGroup} placeholder="Sans regroupement" options={[{ value: "operation", label: "Par opération" }, { value: "collaborateur", label: "Par collaborateur" }, { value: "entreprise", label: "Par entreprise" }]} aria-label="Regroupement" />
        <Segmented className="col-span-2 justify-self-start sm:ml-auto" label="Mode d'affichage" value={mode} onChange={(m) => setMode(m as any)}
          options={[["liste", "Liste", List], ["kanban", "Tableau", Columns3], ["calendrier", "Calendrier", CalendarDays], ["chronologie", "Chronologie", GanttChart]].map(([id, l, I]: any) => ({ id, label: l, title: l, icon: <I size={14} /> }))} />
      </div>
      {loading && !data ? <Spinner /> : !rows.length ? <Card><Empty title="Aucune tâche dans cette vue">Créez une tâche ici, ou depuis un document, une transmission, une réserve ou un point de réunion.</Empty></Card> : (
        groups.map(([g, list]) => <Card key={g || "all"} title={g || undefined} pad={mode !== "liste"} className="mb-4">
          {mode === "liste" && <TaskTable rows={list} labels={L} onOpen={setOpen} />}
          {mode === "kanban" && <Kanban rows={list} labels={L} onOpen={setOpen} onMoved={reload} />}
          {mode === "calendrier" && <MonthCalendar rows={list} onOpen={setOpen} />}
          {mode === "chronologie" && <Timeline rows={list} labels={L} onOpen={setOpen} />}
        </Card>))}
      {create && <ActionForm initial={{ project_id: scope || projectId || "", title: "" }} onClose={() => setCreate(false)} onSaved={(a) => { reload(); if (!a.__queued) setOpen(a.id); }} />}
      {open && (openPending ? <PendingTask task={openPending} labels={L} onClose={() => setOpen(null)} />
        : <ActionDetail id={open} onClose={() => setOpen(null)} onChanged={reload} />)}
    </div>
  );
}

/** Tâche créée sur cet appareil et pas encore reçue par le serveur : consultable, pas encore modifiable. */
function PendingTask({ task, labels, onClose }: { task: any; labels: any; onClose: () => void }) {
  const { projects } = useApp();
  const p = projects.find((x) => x.id === task.project_id);
  return (
    <Modal open onClose={onClose} title={task.title} footer={<button className="btn-secondary" onClick={onClose}>Fermer</button>}>
      <div className="mb-3"><PendingChip kind={task.__pending} /></div>
      <Notice tone="info">Cette tâche est enregistrée sur cet appareil. Elle sera envoyée au serveur dès le retour du réseau ; vous pourrez alors
        la suivre et la modifier comme les autres. Rien n'est à refaire.</Notice>
      <dl className="mt-3 text-sm grid grid-cols-[auto_1fr] gap-x-3 gap-y-1.5">
        {task.description && <><dt className="text-muted">Description</dt><dd className="whitespace-pre-wrap">{task.description}</dd></>}
        <dt className="text-muted">Opération</dt><dd>{p ? `${p.code} – ${p.name}` : "—"}</dd>
        <dt className="text-muted">Échéance</dt><dd>{dateFr(task.due_date)}</dd>
        <dt className="text-muted">Priorité</dt><dd>{labels?.priorities?.[task.priority] || task.priority}</dd>
        <dt className="text-muted">Saisie le</dt><dd>{dateTimeFr(task.__pendingAt)}</dd>
      </dl>
    </Modal>
  );
}

/** Décision 3 du rapport préalable : les 10 statuts métier sont conservés ; le tableau les regroupe en 6 colonnes
 *  pour la lecture. Chaque carte garde son statut exact ; déposer dans une colonne à plusieurs statuts demande lequel. */
const KANBAN_COLUMNS: { id: string; label: string; statuses: string[]; drop: string[] }[] = [
  { id: "a_faire", label: "À faire", statuses: ["a_prendre", "a_faire"], drop: ["a_faire"] },
  { id: "en_cours", label: "En cours", statuses: ["en_cours"], drop: ["en_cours"] },
  { id: "attente", label: "En attente", statuses: ["attente_info", "attente_tiers"], drop: ["attente_info", "attente_tiers"] },
  { id: "bloquee", label: "Bloquée", statuses: ["bloquee"], drop: ["bloquee"] },
  { id: "validation", label: "À vérifier / valider", statuses: ["a_verifier", "a_valider"], drop: ["terminee"] },
  { id: "terminee", label: "Terminée", statuses: ["terminee"], drop: ["terminee"] },
];
const NEEDS_REASON = ["bloquee", "attente_info", "attente_tiers"];

function Kanban({ rows, labels, onOpen, onMoved }: { rows: any[]; labels: any; onOpen: (id: string) => void; onMoved: () => void }) {
  const { toast, toastError } = useApp();
  const [ask, setAsk] = useState<{ id: string; title: string; options: string[]; to: string; comment: string } | null>(null);
  const send = async (id: string, to: string, comment: string) => {
    const task = rows.find((x) => x.id === id);
    try { const r = await api.post(`/api/actions/${id}/transition`, { to, comment: comment || undefined, version: task?.__pending ? undefined : task?.version }, `Statut de « ${task?.title || "tâche"} » : ${labels?.task_statuses?.[to] || to}`);
      if (r.__queued) toast("Changement de statut enregistré sur cet appareil : il partira au retour du réseau.", "info");
      (r.warnings || []).forEach((w: string) => toast(w, "error")); onMoved(); } catch (e) { conflictOrError(e, toast, toastError, onMoved, false); }
  };
  const drop = (id: string, col: (typeof KANBAN_COLUMNS)[number]) => {
    const task = rows.find((x) => x.id === id);
    if (!task || col.statuses.includes(task.status)) return;
    if (task.__pending === "creation") { toast("Cette tâche n'est pas encore sur le serveur : son statut pourra être changé après l'envoi.", "error"); return; }
    if (col.drop.length > 1 || NEEDS_REASON.includes(col.drop[0])) { setAsk({ id, title: task.title, options: col.drop, to: col.drop[0], comment: "" }); return; }
    send(id, col.drop[0], "");
  };
  return (
    <>
      <div className="flex gap-3 overflow-x-auto pb-2">{KANBAN_COLUMNS.map((c) => {
        const list = rows.filter((a) => c.statuses.includes(a.status));
        return <div key={c.id} className="w-60 shrink-0 rounded-lg bg-sunken/60 p-2" onDragOver={(e) => e.preventDefault()} onDrop={(e) => drop(e.dataTransfer.getData("text/plain"), c)}
          aria-label={c.label} data-column={c.id}>
          <div className="text-xs font-medium mb-2 flex justify-between"><span>{c.label}</span><span className="text-muted">{list.length}</span></div>
          <div className="space-y-2 min-h-[40px]">{list.map((a) => <div key={a.id} draggable onDragStart={(e) => e.dataTransfer.setData("text/plain", a.id)} onClick={() => onOpen(a.id)}
            className="card p-2 text-xs cursor-pointer hover:ring-1 hover:ring-sage">
            <div className="font-medium text-sm"><RowLink>{a.title}</RowLink></div>
            {c.statuses.length > 1 && <div className="mt-1"><Chip cls={TASK_STATUS_TONE[a.status]}>{labels?.task_statuses?.[a.status] || a.status}</Chip></div>}
            <div className="text-muted mt-1">{a.responsible_name || "à attribuer"} · <span className={a.overdue ? "text-danger" : ""}>{dateFr(a.due_date)}</span></div>
            {a.__pending && <div className="mt-1"><PendingChip kind={a.__pending as PendingKind} /></div>}
          </div>)}</div></div>;
      })}</div>
      {ask && <Modal open onClose={() => setAsk(null)} title={`Changer le statut : ${ask.title}`} footer={<>
        <button className="btn-secondary" onClick={() => setAsk(null)}>Annuler</button>
        <AsyncButton disabled={NEEDS_REASON.includes(ask.to) && !ask.comment.trim()} onClick={async () => { await send(ask.id, ask.to, ask.comment.trim()); setAsk(null); }}>Enregistrer</AsyncButton></>}>
        {ask.options.length > 1 && <Field label="Nouveau statut"><Select value={ask.to} onChange={(v) => setAsk({ ...ask, to: v })}
          options={ask.options.map((o) => ({ value: o, label: labels?.task_statuses?.[o] || o }))} /></Field>}
        {NEEDS_REASON.includes(ask.to) && <Field label="Motif" required className="mt-3"><textarea className="input" rows={2} value={ask.comment}
          onChange={(e) => setAsk({ ...ask, comment: e.target.value })} /></Field>}
      </Modal>}
    </>
  );
}

function MonthCalendar({ rows, onOpen }: { rows: any[]; onOpen: (id: string) => void }) {
  const [m, setM] = useState(() => { const d = new Date(); return new Date(d.getFullYear(), d.getMonth(), 1); });
  const first = (m.getDay() + 6) % 7;
  const days = new Date(m.getFullYear(), m.getMonth() + 1, 0).getDate();
  const cells = Array.from({ length: Math.ceil((first + days) / 7) * 7 }, (_, i) => i - first + 1);
  const iso = (d: number) => `${m.getFullYear()}-${String(m.getMonth() + 1).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
  return (
    <div>
      <div className="flex items-center gap-2 mb-2"><button className="btn-secondary py-1" onClick={() => setM(new Date(m.getFullYear(), m.getMonth() - 1, 1))}>←</button>
        <b className="text-sm capitalize">{m.toLocaleDateString("fr-FR", { month: "long", year: "numeric" })}</b>
        <button className="btn-secondary py-1" onClick={() => setM(new Date(m.getFullYear(), m.getMonth() + 1, 1))}>→</button>
        <span className="text-xs text-muted ml-2">Tâches placées à leur échéance.</span></div>
      <div className="grid grid-cols-7 gap-1 text-xs">{["lun", "mar", "mer", "jeu", "ven", "sam", "dim"].map((d) => <div key={d} className="text-muted text-center">{d}</div>)}
        {cells.map((d, i) => <div key={i} className={`min-h-[76px] rounded-lg border border-line p-1 ${d < 1 || d > days ? "opacity-30" : ""} ${d >= 1 && d <= days && iso(d) === today() ? "ring-1 ring-sage" : ""}`}>
          {d >= 1 && d <= days && <><div className="text-muted">{d}</div>
            {rows.filter((a) => a.due_date === iso(d)).map((a) => <button key={a.id} onClick={() => onOpen(a.id)} className={`block w-full text-left truncate rounded-lg px-1 mt-0.5 ${a.overdue ? "bg-danger/15 text-danger" : "bg-sage/15"}`}>{a.title}</button>)}</>}
        </div>)}</div>
    </div>
  );
}

function Timeline({ rows, labels, onOpen }: { rows: any[]; labels: any; onOpen: (id: string) => void }) {
  const dated = rows.filter((a) => a.due_date);
  if (!dated.length) return <Empty title="Aucune tâche datée" />;
  const start = (a: any) => new Date(a.start_date || a.created_at).getTime();
  const min = Math.min(...dated.map(start), Date.now());
  const max = Math.max(...dated.map((a) => new Date(a.due_date).getTime()), Date.now()) + 86400000;
  const pct = (t: number) => ((t - min) / (max - min)) * 100;
  return (
    <div className="space-y-1.5 text-xs">
      <div className="relative h-4 text-muted"><span className="absolute" style={{ left: 0 }}>{dateFr(new Date(min).toISOString())}</span>
        <span className="absolute -translate-x-1/2 text-sage" style={{ left: `${pct(Date.now())}%` }}>aujourd'hui</span><span className="absolute right-0">{dateFr(new Date(max).toISOString())}</span></div>
      {dated.map((a) => <div key={a.id} className="flex items-center gap-2 cursor-pointer" onClick={() => onOpen(a.id)}>
        <div className="w-56 truncate" title={a.title}><RowLink>{a.title}</RowLink></div>
        <div className="relative flex-1 h-4 bg-sunken rounded-lg">
          <div className={`absolute h-4 rounded-lg ${a.overdue ? "bg-danger/60" : a.status === "terminee" ? "bg-ok/50" : "bg-sage/60"}`}
            style={{ left: `${pct(start(a))}%`, width: `${Math.max(1, pct(new Date(a.due_date).getTime() + 86400000) - pct(start(a)))}%` }} title={labels?.task_statuses?.[a.status]} />
          <div className="absolute top-0 bottom-0 w-px bg-sage" style={{ left: `${pct(Date.now())}%` }} /></div>
      </div>)}
    </div>
  );
}

// ============================================================================================== TRANSMISSIONS
export function TransmitModal({ initial, onClose, onDone }: { initial: { project_id?: string; document_ids?: string[] }; onClose: () => void; onDone: (t: any) => void }) {
  const { projects, toastError } = useApp();
  const L = useLabels();
  const users = useApi<any[]>("/api/users");
  const companies = useApi<any[]>("/api/companies");
  const [pid, setPid] = useState(initial.project_id || "");
  const docs = useApi<any[]>(pid ? `/api/documents?project_id=${pid}` : null);
  const [items, setItems] = useState<any[]>((initial.document_ids || []).map((id) => ({ document_id: id, purpose: "verification", observation: "" })));
  const [rec, setRec] = useState<string[]>([]);
  const [ext, setExt] = useState<any[]>([]);
  const [f, setF] = useState<any>({ subject: "", message: "", due_date: "", share_days: 30 });
  const [links, setLinks] = useState<any[] | null>(null);
  const send = async () => {
    try {
      const r = await api.call("POST", "/api/transmittals", { project_id: pid || null, subject: f.subject, message: f.message || null, due_date: f.due_date || null,
        items, recipients: [...rec.map((user_id) => ({ user_id })), ...ext.filter((x) => x.name?.trim())], issue: true, share_days: Number(f.share_days) || 30 });
      onDone(r);
      if (r.links?.length) setLinks(r.links); else onClose();
    } catch (e) { toastError(e); }
  };
  if (links) return (
    <Modal open onClose={onClose} title="Liens de consultation externes" footer={<button className="btn-primary" onClick={onClose}>Terminé</button>}>
      <Notice tone="warn">Aucun courriel n'est envoyé par l'application : transmettez chaque lien à son destinataire. Il ne sera plus affiché (il peut être renouvelé, l'ancien étant alors révoqué).</Notice>
      <ul className="mt-3 space-y-2">{links.map((l) => { const url = window.location.origin + window.location.pathname + l.url.slice(1);
        return <li key={l.recipient_id} className="text-sm"><b>{l.name}</b><div className="flex gap-2 mt-1"><input className="input text-xs font-mono" readOnly value={url} aria-label={`Lien pour ${l.name}`} />
          <button aria-label="Copier" className="btn-secondary" onClick={() => navigator.clipboard?.writeText(url)}><Copy size={14} /></button></div></li>; })}</ul>
    </Modal>);
  const docOpts = (docs.data || []).map((d) => ({ value: d.id, label: `${d.name}${d.revision ? ` – ind. ${d.revision}` : ""} (v${d.current_version})` }));
  return (
    <Modal open onClose={onClose} title="Nouvelle transmission (bordereau)" wide footer={<>
      <button className="btn-secondary" onClick={onClose}>Annuler</button>
      <AsyncButton onClick={send} disabled={!f.subject.trim() || !items.length || (!rec.length && !ext.some((x) => x.name?.trim()))}><Send size={15} /> Émettre</AsyncButton></>}>
      <div className="grid sm:grid-cols-2 gap-3">
        <Field label="Opération"><Select value={pid} onChange={(v) => { setPid(v); setItems([]); }} placeholder="— Agence —" options={projects.map((p) => ({ value: p.id, label: `${p.code} – ${p.name}` }))} /></Field>
        <Field label="Réponse attendue le"><input className="input" type="date" value={f.due_date} onChange={(e) => setF({ ...f, due_date: e.target.value })} /></Field>
        <Field label="Objet" required className="sm:col-span-2"><input className="input" value={f.subject} onChange={(e) => setF({ ...f, subject: e.target.value })} /></Field>
        <Field label="Message" className="sm:col-span-2"><textarea className="input" value={f.message} onChange={(e) => setF({ ...f, message: e.target.value })} /></Field>
      </div>
      <h3 className="font-medium mt-4 mb-2">Documents transmis (version figée à l'envoi)</h3>
      {items.map((it, i) => <div key={i} className="grid sm:grid-cols-[1fr_180px_1fr_auto] gap-2 mb-2">
        <Select value={it.document_id} onChange={(v) => setItems(items.map((x, j) => j === i ? { ...x, document_id: v } : x))} options={docOpts} placeholder="Document…" aria-label="Document" />
        <Select value={it.purpose} onChange={(v) => setItems(items.map((x, j) => j === i ? { ...x, purpose: v } : x))} options={Object.entries(L?.purposes || {}).map(([value, label]: any) => ({ value, label }))} aria-label="Motif" />
        <input className="input" placeholder="Observation" value={it.observation} onChange={(e) => setItems(items.map((x, j) => j === i ? { ...x, observation: e.target.value } : x))} />
        <button className="btn-delete" onClick={() => setItems(items.filter((_, j) => j !== i))} aria-label="Retirer">×</button></div>)}
      <button className="btn-secondary py-1" disabled={!pid && !docOpts.length} onClick={() => setItems([...items, { document_id: "", purpose: "information", observation: "" }])}><Plus size={14} /> Document</button>
      <h3 className="font-medium mt-4 mb-2">Destinataires internes</h3>
      <div className="flex flex-wrap gap-2">{(users.data || []).filter((u) => u.active).map((u) => <label key={u.id} className="text-xs flex items-center gap-1 border border-line rounded-lg px-2 py-1">
        <input type="checkbox" checked={rec.includes(u.id)} onChange={(e) => setRec(e.target.checked ? [...rec, u.id] : rec.filter((x) => x !== u.id))} />{u.full_name}</label>)}</div>
      <h3 className="font-medium mt-4 mb-1">Destinataires externes</h3>
      <p className="text-xs text-muted mb-2">Ils reçoivent un lien sécurisé limité à ce bordereau (consultation, accusé de réception, réponse), révocable et valable {f.share_days} jours. Ils n'accèdent jamais au reste de l'application.</p>
      {ext.map((x, i) => <div key={i} className="grid sm:grid-cols-4 gap-2 mb-2">
        <input className="input" placeholder="Nom *" value={x.name || ""} onChange={(e) => setExt(ext.map((y, j) => j === i ? { ...y, name: e.target.value } : y))} />
        <input className="input" placeholder="E-mail" value={x.email || ""} onChange={(e) => setExt(ext.map((y, j) => j === i ? { ...y, email: e.target.value } : y))} />
        <Select value={x.company_id || ""} onChange={(v) => setExt(ext.map((y, j) => j === i ? { ...y, company_id: v, organisation: (companies.data || []).find((c) => c.id === v)?.name } : y))} placeholder="Entreprise…" options={(companies.data || []).map((c) => ({ value: c.id, label: c.name }))} />
        <input className="input" placeholder="Organisation (MOA, BET…)" value={x.organisation || ""} onChange={(e) => setExt(ext.map((y, j) => j === i ? { ...y, organisation: e.target.value } : y))} /></div>)}
      <div className="flex items-center gap-3"><button className="btn-secondary py-1" onClick={() => setExt([...ext, { name: "" }])}><Plus size={14} /> Destinataire externe</button>
        {ext.length > 0 && <label className="text-xs">Validité du lien (jours) <input className="input w-20 inline-block py-1" type="number" min={1} max={180} value={f.share_days} onChange={(e) => setF({ ...f, share_days: e.target.value })} /></label>}</div>
    </Modal>
  );
}

function TransmittalDetail({ id, onClose, onChanged }: { id: string; onClose: () => void; onChanged: () => void }) {
  const { user, perms, toast, toastError } = useApp();
  const L = useLabels();
  const { data: t, reload } = useApi<any>(`/api/transmittals/${id}`);
  const [tab, setTab] = useState("documents");
  const [comment, setComment] = useState("");
  const [newLink, setNewLink] = useState<string | null>(null);
  if (!t) return <Modal open onClose={onClose} title="Transmission"><Spinner /></Modal>;
  const mine = t.recipients.find((r: any) => r.user_id === user?.id);
  const isSender = t.sender_id === user?.id;
  const state = async (s: string) => {
    try { await api.call("POST", `/api/transmittals/${t.id}/recipients/${mine.id}/state`, { state: s, comment: comment || undefined }); setComment(""); reload(); onChanged(); toast("Avancement enregistré."); }
    catch (e) { toastError(e); }
  };
  const link = async (rid: string, action: string) => {
    try { const r = await api.call("POST", `/api/transmittals/${t.id}/recipients/${rid}/link`, { action, days: 30 });
      if (r.links?.[0]) setNewLink(window.location.origin + window.location.pathname + r.links[0].url.slice(1)); reload(); } catch (e) { toastError(e); }
  };
  return (
    <Modal open onClose={onClose} title={`${t.number} – ${t.subject}`} wide footer={<>
      <button className="btn-secondary mr-auto" onClick={() => download(`/api/transmittals/${t.id}/pdf`, `Bordereau_${t.number}.pdf`).catch(toastError)}><FileDown size={15} /> Bordereau PDF</button>
      {isSender && !["clos", "annule"].includes(t.status) && <button className="btn-secondary" onClick={async () => { if (!(await confirmer("Le bordereau passera à l'état « clos » : plus aucune réponse ni relance n'y sera attendue.", { title: "Clore cette transmission ?", action: "Clore", danger: false }))) return; try { await api.call("POST", `/api/transmittals/${t.id}/close`, {}); reload(); onChanged(); } catch (e) { toastError(e); } }}>Clore</button>}
      <button className="btn-secondary" onClick={onClose}>Fermer</button></>}>
      <div className="flex flex-wrap gap-1.5 mb-3 text-xs"><Chip>{t.kind === "externe" ? "Externe" : "Interne"}</Chip><Chip cls="bg-info/15 text-info">{t.status}</Chip>
        {t.project && <Chip>{t.project}</Chip>}<Chip>Émis par {t.sender_name} {t.issued_at ? `le ${dateFr(t.issued_at)}` : ""}</Chip>
        {t.due_date && <Chip cls={t.overdue ? "bg-danger/15 text-danger" : ""}>Réponse attendue le {dateFr(t.due_date)}</Chip>}
        {t.obsolete_items > 0 && <Chip cls="bg-warn/15 text-warn">{t.obsolete_items} document(s) remplacé(s) depuis l'envoi</Chip>}</div>
      {mine && !["clos", "annule"].includes(t.status) && <Card title={`Votre traitement : ${L?.recipient_states?.[mine.state] || mine.state}`} className="mb-4">
        <textarea className="input mb-2" rows={2} placeholder="Commentaire, précision demandée ou motif du refus…" value={comment} onChange={(e) => setComment(e.target.value)} aria-label="Commentaire de traitement" />
        <div className="flex flex-wrap gap-2">
          {!mine.ack_at && <button className="btn-primary py-1" onClick={() => state("recu")}>Accuser réception</button>}
          <button className="btn-secondary py-1" onClick={() => state("en_traitement")}>En cours de traitement</button>
          <button className="btn-secondary py-1" onClick={() => state("precision")}>Demander une précision</button>
          <button className="btn-secondary py-1" onClick={() => state("refuse")}>Refuser (motif)</button>
          <button className="btn-secondary py-1" onClick={() => state("corrige")}>Version corrigée transmise</button>
          <button className="btn-primary py-1" onClick={() => state("termine")}>Traitement terminé</button>
        </div>
        <p className="text-mini text-muted mt-2">L'accusé de réception atteste la réception, pas la validation du contenu.</p></Card>}
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "documents", label: `Documents (${t.items.length})` }, { id: "destinataires", label: `Destinataires (${t.recipients.length})` },
        { id: "echanges", label: "Échanges" }, { id: "historique", label: "Historique" }]} />
      {tab === "documents" && <TableScroll><table className="table text-sm"><thead><tr><th>Document</th><th>Indice</th><th>Version transmise</th><th>Motif</th><th>Validité</th></tr></thead>
        <tbody>{t.items.map((i: any) => <tr key={i.id}><td><Link className="hover:text-sage" to={`/documents?doc=${i.document_id}`}>{i.reference || i.document_name}</Link>{i.observation && <div className="text-xs text-muted">{i.observation}</div>}</td>
          <td>{i.revision || "—"}</td><td>v{i.version_number}{i.current_version > i.version_number && <span className="text-xs text-warn"> (actuelle : v{i.current_version})</span>}</td>
          <td>{L?.purposes?.[i.purpose] || i.purpose}</td><td><Chip cls={VALIDITY[i.validity]?.cls}>{VALIDITY[i.validity]?.label || i.validity}</Chip></td></tr>)}</tbody></table></TableScroll>}
      {tab === "destinataires" && <div>
        {newLink && <Notice tone="warn"><div className="text-xs mb-1">Nouveau lien (à transmettre ; il ne sera plus affiché) :</div><div className="flex gap-2"><input className="input text-xs font-mono" readOnly value={newLink} /><button aria-label="Copier" className="btn-secondary" onClick={() => navigator.clipboard?.writeText(newLink)}><Copy size={14} /></button></div></Notice>}
        <TableScroll><table className="table text-sm mt-2"><thead><tr><th>Destinataire</th><th>État</th><th>Accusé de réception</th><th>Réponse</th><th>Lien externe</th></tr></thead>
          <tbody>{t.recipients.map((r: any) => <tr key={r.id}><td>{r.name}<div className="text-xs text-muted">{r.organisation || (r.user_id ? "Agence" : "")}{r.role === "copie" ? " · copie" : ""}</div></td>
            <td><Chip cls={["termine", "corrige"].includes(r.state) ? "bg-ok/15 text-ok" : ["refuse", "precision"].includes(r.state) ? "bg-warn/15 text-warn" : ""}>{L?.recipient_states?.[r.state] || r.state}</Chip></td>
            <td>{r.ack_at ? dateTimeFr(r.ack_at) : "—"}</td><td className="text-xs max-w-[240px]">{r.response || "—"}</td>
            <td className="text-xs">{r.share ? <div><Chip cls={r.share.state === "actif" ? "bg-ok/15 text-ok" : "bg-sunken text-muted"}>{r.share.state}</Chip> <span className="text-muted">jusqu'au {dateFr(r.share.expires_at)} · {r.share.access_count} accès</span>
              {perms.write && <div className="flex gap-1 mt-1">{r.share.state === "actif" && <button className="btn-delete py-0.5" onClick={() => link(r.id, "revoke")}><Ban size={12} /> Révoquer</button>}
                <button className="btn-ghost py-0.5" onClick={() => link(r.id, "renew")}><RefreshCw size={12} /> Nouveau lien</button></div>}</div> : "—"}</td></tr>)}</tbody></table></TableScroll></div>}
      {tab === "echanges" && <Comments entity="transmittals" entityId={t.id} allowExternal={t.kind === "externe"} />}
      {tab === "historique" && <ul className="space-y-1 text-xs">{t.history.map((h: any, i: number) => <li key={i}><b>{h.user}</b> · {dateTimeFr(h.at)} — {h.summary}</li>)}</ul>}
    </Modal>
  );
}

export function TransmittalsPage() {
  const { projectId, setProjectId, projects, perms } = useApp();
  const [params, setParams] = useSearchParams();
  const [box, setBox] = useState("recus");
  const scope = projectId || "";
  const setScope = (v: string) => setProjectId(v || null);
  const [create, setCreate] = useState(false);
  const { data, loading, reload } = useApi<any[]>(`/api/transmittals?box=${box === "toutes" ? "" : box}${scope ? `&project_id=${scope}` : ""}`);
  const open = params.get("bordereau");
  const setOpen = (id: string | null) => { const p = new URLSearchParams(params); if (id) p.set("bordereau", id); else p.delete("bordereau"); setParams(p); };
  return (
    <div>
      <PageHeader title="Transmissions" icon={<Send size={22} />} subtitle="Envois de documents par bordereau et suivi des réponses."
        actions={perms.write && <button className="btn-primary" onClick={() => setCreate(true)}><Plus size={15} /> Nouvelle transmission</button>} />
      <div className="flex flex-wrap gap-2 mb-4">
        <Segmented label="Transmissions affichées" value={box} onChange={setBox} options={[["recus", "Reçues"], ["envoyes", "Envoyées"], ["toutes", "Toutes"]].map(([id, label]) => ({ id, label }))} />
        <Select className="w-64" value={scope} onChange={setScope} placeholder="Toutes les opérations" options={projects.map((p) => ({ value: p.id, label: `${p.code} – ${p.name}` }))} aria-label="Opération" />
      </div>
      <Card pad={false}>
        {loading && !data ? <Spinner /> : !data?.length ? <Empty title="Aucune transmission">Transmettez des documents depuis cette page ou depuis la fiche d'un document.</Empty> : (
          <TableScroll><table className="table text-sm"><thead><tr><th>N°</th><th>Objet</th><th>Opération</th><th>Émetteur</th><th>Émis le</th><th>Réponse attendue</th><th>En attente</th><th>Statut</th></tr></thead>
            <tbody>{data.map((t) => <tr key={t.id} className="hover:bg-sunken/50 cursor-pointer" onClick={() => setOpen(t.id)}>
              <td className="font-mono text-xs">{t.number}</td><td className="font-medium"><RowLink>{t.subject}</RowLink>{t.obsolete_items > 0 && <div className="text-mini text-warn">version remplacée depuis l'envoi</div>}</td>
              <td className="text-xs text-muted">{t.project || "—"}</td><td>{t.sender_name}</td><td>{dateFr(t.issued_at)}</td>
              <td className={t.overdue ? "text-danger font-medium" : ""}>{dateFr(t.due_date)}</td><td>{t.pending || "—"}</td><td><Chip>{t.status}</Chip></td></tr>)}</tbody></table></TableScroll>)}
      </Card>
      {create && <TransmitModal initial={{ project_id: scope || projectId || "" }} onClose={() => setCreate(false)} onDone={() => reload()} />}
      {open && <TransmittalDetail id={open} onClose={() => setOpen(null)} onChanged={reload} />}
    </div>
  );
}

// ============================================================================================== OBSERVATIONS ET RÉSERVES
function AnchorPicker({ projectId, value, onChange }: { projectId: string; value: any; onChange: (a: any) => void }) {
  const docs = useApi<any[]>(`/api/documents?project_id=${projectId}`);
  const plans = (docs.data || []).filter((d) => ["pdf", "png", "jpg", "jpeg"].includes((d.extension || "").toLowerCase()));
  const doc = plans.find((d) => d.id === value?.document_id);
  const place = (page: number) => (e: React.MouseEvent<HTMLDivElement>) => {
    const r = (e.currentTarget as HTMLDivElement).getBoundingClientRect();
    onChange({ document_id: doc.id, version_number: doc.current_version, page, x: +((e.clientX - r.left) / r.width).toFixed(4), y: +((e.clientY - r.top) / r.height).toFixed(4) });
  };
  return (
    <div>
      <Select value={value?.document_id || ""} onChange={(v) => onChange(v ? { document_id: v } : null)} placeholder="— Aucun plan —" options={plans.map((d) => ({ value: d.id, label: `${d.name} (v${d.current_version})` }))} aria-label="Plan" />
      {doc && (doc.extension || "").toLowerCase() === "pdf" && <div className="mt-2 max-h-[420px] overflow-y-auto border border-line rounded-lg p-2">
        <p className="text-xs text-muted mb-1">Cliquez sur le plan pour placer le repère.</p>
        <PdfPages docId={doc.id} overlay={(n) => <div className="absolute inset-0 cursor-crosshair" onClick={place(n)} aria-label={`Placer un repère page ${n}`}>
          {value?.page === n && value?.x != null && <MapPin size={22} className="absolute -translate-x-1/2 -translate-y-full text-danger drop-shadow" style={{ left: `${value.x * 100}%`, top: `${value.y * 100}%` }} />}</div>} /></div>}
      {doc && (doc.extension || "").toLowerCase() !== "pdf" && <p className="text-xs text-muted mt-1">Repère sur image : page 1 ; position indicative au centre (placement précis disponible pour les plans PDF).</p>}
    </div>
  );
}

function ObservationForm({ projectId, initial, onClose, onSaved }: { projectId: string; initial?: any; onClose: () => void; onSaved: (o: any) => void }) {
  const { toastError } = useApp();
  const L = useLabels();
  const companies = useApi<any[]>("/api/companies");
  const users = useApi<any[]>("/api/users");
  const lots = useApi<any[]>(`/api/lots?project_id=${projectId}`);
  const [f, setF] = useState<any>({ kind: "observation", observed_at: today(), priority: "normale", ...initial });
  const [files, setFiles] = useState<File[]>([]);
  const save = async () => {
    try {
      const anchor = f.anchor?.document_id ? { x: 0.5, y: 0.5, page: 1, ...f.anchor } : null;
      const o = await api.call("POST", "/api/observations", { ...f, project_id: projectId, anchor, lot_id: f.lot_id || null, company_id: f.company_id || null,
        responsible_id: f.responsible_id || null, due_date: f.due_date || null });
      if (files.length) { const fd = new FormData(); files.forEach((x) => fd.append("files", x)); fd.append("phase", "constat"); await api.upload(`/api/observations/${o.id}/photos`, fd); }
      onSaved(o); onClose();
    } catch (e) { toastError(e); }
  };
  return (
    <Modal open onClose={onClose} title="Nouveau constat" wide footer={<><button className="btn-secondary" onClick={onClose}>Annuler</button><AsyncButton onClick={save} disabled={!f.title?.trim()}>Enregistrer</AsyncButton></>}>
      <Notice tone="info">Par défaut, un constat est une <b>observation</b>. Le qualifier en réserve ou en non-conformité est un choix explicite et justifié, fait ensuite dans sa fiche.</Notice>
      <div className="grid sm:grid-cols-3 gap-3 mt-3">
        <Field label="Constat (titre)" required className="sm:col-span-3"><input className="input" value={f.title || ""} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
        <Field label="Description détaillée" className="sm:col-span-3"><textarea className="input" value={f.description || ""} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
        <Field label="Catégorie"><Select value={f.kind} onChange={(v) => setF({ ...f, kind: v })} options={(L?.obs_kinds_enabled || ["observation"]).filter((k: string) => !["reserve", "reserve_reception", "non_conformite"].includes(k)).map((k: string) => ({ value: k, label: L?.obs_kinds?.[k] || k }))} /></Field>
        <Field label="Bâtiment / zone"><input className="input" value={f.building || ""} onChange={(e) => setF({ ...f, building: e.target.value })} /></Field>
        <Field label="Niveau"><input className="input" value={f.level || ""} onChange={(e) => setF({ ...f, level: e.target.value })} /></Field>
        <Field label="Local"><input className="input" value={f.room || ""} onChange={(e) => setF({ ...f, room: e.target.value })} /></Field>
        <Field label="Localisation précise" className="sm:col-span-2"><input className="input" value={f.location_text || ""} onChange={(e) => setF({ ...f, location_text: e.target.value })} /></Field>
        <Field label="Lot"><Select value={f.lot_id || ""} onChange={(v) => setF({ ...f, lot_id: v })} placeholder="—" options={(lots.data || []).map((l) => ({ value: l.id, label: `${l.code} ${l.name}` }))} /></Field>
        <Field label="Entreprise"><Select value={f.company_id || ""} onChange={(v) => setF({ ...f, company_id: v })} placeholder="— À désigner —" options={(companies.data || []).map((c) => ({ value: c.id, label: c.name }))} /></Field>
        <Field label="Suivi par (agence)"><Select value={f.responsible_id || ""} onChange={(v) => setF({ ...f, responsible_id: v })} placeholder="—" options={(users.data || []).map((u) => ({ value: u.id, label: u.full_name }))} /></Field>
        <Field label="Constaté le"><input className="input" type="date" value={f.observed_at} onChange={(e) => setF({ ...f, observed_at: e.target.value })} /></Field>
        <Field label="Échéance"><input className="input" type="date" value={f.due_date || ""} onChange={(e) => setF({ ...f, due_date: e.target.value })} /></Field>
        <Field label="Priorité"><Select value={f.priority} onChange={(v) => setF({ ...f, priority: v })} options={Object.entries(L?.priorities || {}).map(([value, label]: any) => ({ value, label }))} /></Field>
        <Field label="Photographies"><input type="file" multiple accept="image/*" onChange={(e) => setFiles(Array.from(e.target.files || []))} aria-label="Photographies" /></Field>
        <Field label="Repère sur un plan" className="sm:col-span-3" group><AnchorPicker projectId={projectId} value={f.anchor} onChange={(a) => setF({ ...f, anchor: a })} /></Field>
      </div>
    </Modal>
  );
}

function ObservationDetail({ id, onClose, onChanged }: { id: string; onClose: () => void; onChanged: () => void }) {
  const { perms, toast, toastError } = useApp();
  const L = useLabels();
  const { data: o, reload } = useApi<any>(`/api/observations/${id}`);
  const pending = usePending();
  const companies = useApi<any[]>("/api/companies");
  const [tab, setTab] = useState("fiche");
  const [comment, setComment] = useState("");
  const [qualif, setQualif] = useState<{ kind: string; reason: string } | null>(null);
  const [task, setTask] = useState(false);
  if (!o) return <Modal open onClose={onClose} title="Observation"><Spinner /></Modal>;
  const S = L?.obs_statuses || {};
  const go = async (to: string) => {
    try { const r = await api.post(`/api/observations/${o.id}/transition`, { to, comment: comment || undefined, version: pending.some((it) => it.url.startsWith(`/api/observations/${o.id}`)) ? undefined : o.version }, `Réserve « ${o.title || o.number || ""} » : ${to}`);
      if (r.__queued) toast("Changement enregistré sur cet appareil : il partira au retour du réseau.", "info");
      setComment(""); if (!r.__queued) reload(); onChanged(); } catch (e) { conflictOrError(e, toast, toastError, () => { reload(); onChanged(); }, !!comment.trim()); }
  };
  const patch = async (data: any) => { try { await api.call("PUT", `/api/observations/${o.id}`, { ...data, version: o.version }); reload(); onChanged(); return true; } catch (e) { toastError(e); return false; } };
  const addPhotos = async (files: File[], phase: string) => {
    const fd = new FormData(); files.forEach((x) => fd.append("files", x)); fd.append("phase", phase);
    try { await api.upload(`/api/observations/${o.id}/photos`, fd); toast("Photos ajoutées (originaux conservés)."); reload(); } catch (e) { toastError(e); }
  };
  const decide = perms.validate;
  return (
    <Modal open onClose={onClose} title={`${o.ref} – ${o.title}`} wide footer={<button className="btn-secondary" onClick={onClose}>Fermer</button>}>
      <div className="flex flex-wrap gap-1.5 mb-3 text-xs">
        <Chip cls={["reserve", "reserve_reception", "non_conformite"].includes(o.kind) ? "bg-danger/10 text-danger" : ""}>{L?.obs_kinds?.[o.kind] || o.kind}</Chip>
        <Chip cls={OBS_STATUS_TONE[o.status]}>{S[o.status] || o.status}</Chip>
        {o.overdue && <Chip cls="bg-danger/15 text-danger">Échéance dépassée</Chip>}
        {o.company_name && <Chip>{o.company_name}</Chip>}{o.lot && <Chip>{o.lot}</Chip>}
      </div>
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "fiche", label: "Fiche et suivi" }, { id: "photos", label: `Photos (${o.photos.length})` }, { id: "plan", label: "Plan" },
        { id: "echanges", label: "Échanges" }, { id: "historique", label: `Historique (${o.events.length})` }]} />
      {tab === "fiche" && <div className="grid md:grid-cols-[1fr_300px] gap-5 text-sm">
        <div className="space-y-3">
          {o.description && <p className="whitespace-pre-wrap">{o.description}</p>}
          <p className="text-muted">{[o.building, o.zone, o.level, o.room, o.location_text].filter(Boolean).join(" · ") || "Localisation non précisée"}</p>
          {o.similar.length > 0 && <Notice tone="info">Constats proches (doublon possible ?) : {o.similar.map((x: any) => `${x.ref} ${x.title}`).join(" ; ")}</Notice>}
          {perms.write && <div className="border-t border-line pt-3 space-y-2">
            <textarea className="input" rows={2} placeholder="Commentaire de l'étape (obligatoire pour refuser une levée ou rouvrir)…" value={comment} onChange={(e) => setComment(e.target.value)} aria-label="Commentaire de l'étape" />
            <div className="flex flex-wrap gap-2">
              {["attribuee", "notifiee"].includes(o.status) && <button className="btn-secondary py-1" onClick={() => go("intervention_programmee")}>Intervention programmée</button>}
              {["attribuee", "notifiee", "intervention_programmee", "rouverte"].includes(o.status) && <button className="btn-secondary py-1" onClick={() => go("correction_en_cours")}>Correction en cours</button>}
              {["intervention_programmee", "correction_en_cours", "rouverte", "notifiee", "attribuee"].includes(o.status) && <button className="btn-secondary py-1" onClick={() => go("correction_declaree")}>Correction déclarée réalisée</button>}
              {decide && ["correction_declaree", "correction_en_cours", "rouverte", "intervention_programmee"].includes(o.status) && <>
                <button className="btn-primary py-1" onClick={() => go("levee")}><CheckCircle2 size={14} /> Vérifié : lever</button>
                <button className="btn-secondary py-1" onClick={() => go("refuser_levee")}>Refuser la levée</button></>}
              {decide && o.status === "levee" && <button className="btn-primary py-1" onClick={() => go("close")}>Clôturer</button>}
              {decide && ["levee", "close"].includes(o.status) && <button className="btn-ghost py-1" onClick={() => go("rouverte")}>Rouvrir</button>}
              <button className="btn-ghost py-1" onClick={() => setTask(true)}><ListChecks size={14} /> Créer une tâche</button>
            </div>
            {!decide && <p className="text-mini text-muted">La levée, le refus et la clôture sont réservés à la personne habilitée (maîtrise d'œuvre).</p>}
          </div>}
          {o.verified_at && <Notice tone={o.verification_result === "acceptee" ? "ok" : "warn"}>Vérification du {dateTimeFr(o.verified_at)} par {o.verified_by_name} : {o.verification_result === "acceptee" ? "correction acceptée" : "levée refusée"}.</Notice>}
        </div>
        <dl className="text-xs grid grid-cols-[auto_1fr] gap-x-3 gap-y-1.5 self-start card p-3">
          <dt className="text-muted">Constaté</dt><dd>{dateFr(o.observed_at)} par {o.author_name}</dd>
          <dt className="text-muted">Suivi par</dt><dd>{o.responsible_name || "—"}</dd>
          <dt className="text-muted">Échéance</dt><dd>{perms.write ? <input className="input py-0.5 text-xs" type="date" defaultValue={o.due_date || ""} onBlur={(e) => e.target.value !== (o.due_date || "") && patch({ due_date: e.target.value || null })} aria-label="Échéance" /> : dateFr(o.due_date)}</dd>
          <dt className="text-muted">Entreprise</dt><dd>{perms.write ? <Select className="py-0.5 text-xs" value={o.company_id || ""} onChange={(v) => patch({ company_id: v || null })} placeholder="— À désigner —" options={(companies.data || []).map((c) => ({ value: c.id, label: c.name }))} aria-label="Entreprise" /> : o.company_name || "—"}</dd>
          <dt className="text-muted">Qualification</dt><dd>{perms.write ? <button className="text-sage underline" onClick={() => setQualif({ kind: o.kind, reason: "" })}>Requalifier…</button> : L?.obs_kinds?.[o.kind]}</dd>
          {o.kind === "reserve_reception" && <><dt className="text-muted">Procès-verbal</dt><dd>{o.reception?.pv_reference || "—"} {o.reception?.reception_date ? `du ${dateFr(o.reception.reception_date)}` : ""}</dd></>}
          {o.actions.length > 0 && <><dt className="text-muted">Tâches</dt><dd>{o.actions.map((a: any) => <Link key={a.id} className="text-sage block" to={`/taches?tache=${a.id}`}>{a.title}</Link>)}</dd></>}
        </dl>
      </div>}
      {tab === "photos" && <div>
        {perms.write && <div className="flex gap-3 mb-3 text-xs">{["constat", "correction", "verification"].map((ph) => <label key={ph} className="btn-secondary py-1 cursor-pointer"><Camera size={13} /> Ajouter ({ph})
          <input type="file" hidden multiple accept="image/*" onChange={(e) => addPhotos(Array.from(e.target.files || []), ph)} /></label>)}</div>}
        {!o.photos.length ? <Empty title="Aucune photo" /> : <div className="grid grid-cols-2 md:grid-cols-4 gap-3">{o.photos.map((p: any) => <PhotoThumb key={p.id} p={p} />)}</div>}
        <p className="text-mini text-muted mt-2">Une photographie documente ; elle ne vaut jamais levée sans vérification par la personne habilitée.</p>
      </div>}
      {tab === "plan" && (o.anchor_state ? <div>
        {o.anchor_state.outdated && <Notice tone="warn">{o.anchor_state.message}</Notice>}
        <p className="text-xs text-muted my-2">{o.anchor_state.document_name} · version {o.anchor_state.version_number} · page {o.anchor_state.page}</p>
        <div className="max-h-[520px] overflow-y-auto"><PdfPages docId={o.anchor_state.document_id} version={o.anchor_state.version_number} overlay={(n) => n === o.anchor_state.page ?
          <MapPin size={24} className="absolute -translate-x-1/2 -translate-y-full text-danger drop-shadow" style={{ left: `${o.anchor_state.x * 100}%`, top: `${o.anchor_state.y * 100}%` }} /> : null} /></div>
      </div> : <Empty title="Aucun repère sur plan" />)}
      {tab === "echanges" && <Comments entity="observations" entityId={o.id} allowExternal />}
      {tab === "historique" && <ol className="space-y-2 text-xs border-l border-line pl-3">{o.events.map((e: any) => <li key={e.id}><b>{e.actor_label}</b>{e.external && <Chip cls="bg-warn/15 text-warn ml-1">externe</Chip>} · {dateTimeFr(e.created_at)} · {e.kind}
        {e.to_status && <> → {S[e.to_status] || e.to_status}</>}{e.comment && <div className="text-muted">{e.comment}</div>}</li>)}</ol>}
      {qualif && <Modal open onClose={() => setQualif(null)} title="Qualification du constat" footer={<><button className="btn-secondary" onClick={() => setQualif(null)}>Annuler</button>
        <AsyncButton onClick={async () => { if (await patch({ kind: qualif.kind, reason: qualif.reason })) setQualif(null); }} disabled={qualif.kind === o.kind}>Requalifier</AsyncButton></>}>
        <Field label="Catégorie"><Select value={qualif.kind} onChange={(v) => setQualif({ ...qualif, kind: v })} options={(L?.obs_kinds_enabled || []).map((k: string) => ({ value: k, label: L?.obs_kinds?.[k] || k }))} /></Field>
        <Field label="Justification" hint="Obligatoire pour une réserve ou une non-conformité : elle engage la procédure de l'opération."><textarea className="input" value={qualif.reason} onChange={(e) => setQualif({ ...qualif, reason: e.target.value })} /></Field>
      </Modal>}
      {task && <ActionForm initial={{ project_id: o.project_id, title: `${o.ref} – ${o.title}`, company_id: o.company_id, due_date: o.due_date, source_kind: "reserve", source_id: o.id, source_label: `${L?.obs_kinds?.[o.kind]} ${o.ref}` }}
        onClose={() => setTask(false)} onSaved={() => reload()} />}
    </Modal>
  );
}

function PhotoThumb({ p }: { p: any }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => { let u: string | null = null; blobUrl(`/api/documents/${p.document_id}/download?inline=true`).then((x) => { u = x; setUrl(x); }).catch(() => {});
    return () => { if (u) URL.revokeObjectURL(u); }; }, [p.document_id]);
  return <figure className="text-xs"><div className="aspect-square bg-sunken rounded-lg overflow-hidden">{url && <img src={url} alt={p.caption || "photo"} className="w-full h-full object-cover" />}</div>
    <figcaption className="mt-1"><Chip>{p.phase}</Chip> {p.caption}<div className="text-muted">{p.taken_at ? `Pris le ${dateTimeFr(p.taken_at)}` : "Date de prise de vue inconnue"} · {p.uploaded_by}</div></figcaption></figure>;
}

export function ReservesPage() {
  const { projectId, perms, toastError } = useApp();
  const [params, setParams] = useSearchParams();
  const L = useLabels();
  const companies = useApi<any[]>("/api/companies");
  const [kind, setKind] = useState("");
  const [status, setStatus] = useState("");
  const [company, setCompany] = useState("");
  const [openOnly, setOpenOnly] = useState(false);
  const [create, setCreate] = useState(false);
  const [share, setShare] = useState<string | null>(null);
  const [shareCo, setShareCo] = useState("");
  const qs = new URLSearchParams({ ...(projectId ? { project_id: projectId } : {}), ...(kind ? { kind } : {}), ...(status ? { status } : {}), ...(company ? { company_id: company } : {}), ...(openOnly ? { open: "true" } : {}) });
  const { data, loading, reload } = useApi<any[]>(projectId ? `/api/observations?${qs}` : null);
  const links = useApi<any[]>(projectId ? `/api/observations-links?project_id=${projectId}` : null);
  const open = params.get("obs");
  const setOpen = (id: string | null) => { const p = new URLSearchParams(params); if (id) p.set("obs", id); else p.delete("obs"); setParams(p); };
  if (!projectId) return <><PageHeader title="Réserves" icon={<ShieldAlert size={22} />} /><Card><Empty title="Choisissez une opération">Sélectionnez l'opération en haut de l'écran.</Empty></Card></>;
  const rows = data || [];
  const count = (f: (o: any) => boolean) => rows.filter(f).length;
  const exp = (fmt: string, group: string, scope: string) => download(`/api/observations/export/${fmt}?project_id=${projectId}&group=${group}&scope=${scope}`).catch(toastError);
  return (
    <div>
      <PageHeader title="Réserves" icon={<ShieldAlert size={22} />} subtitle="Observations et réserves : constater, attribuer, vérifier, lever."
        actions={perms.write && <button className="btn-primary" onClick={() => setCreate(true)}><Plus size={15} /> Nouveau constat</button>} />
      <div className="grid grid-cols-2 md:grid-cols-5 gap-3 mb-4">
        <Stat label="Ouvertes" value={count((o) => ["enregistree", "qualifiee", "attribuee", "notifiee"].includes(o.status))} />
        <Stat label="En traitement" value={count((o) => ["intervention_programmee", "correction_en_cours", "rouverte"].includes(o.status))} />
        <Stat label="À vérifier" value={count((o) => o.status === "correction_declaree")} tone="warn" />
        <Stat label="Levées / clôturées" value={count((o) => ["levee", "close"].includes(o.status))} tone="ok" />
        <Stat label="Échéance dépassée" value={count((o) => o.overdue)} tone="danger" />
      </div>
      <div className="flex flex-wrap gap-2 mb-3 items-center">
        <Select className="w-52" value={kind} onChange={setKind} placeholder="Toutes catégories" options={Object.entries(L?.obs_kinds || {}).map(([value, label]: any) => ({ value, label }))} aria-label="Catégorie" />
        <Select className="w-52" value={status} onChange={setStatus} placeholder="Tous statuts" options={Object.entries(L?.obs_statuses || {}).map(([value, label]: any) => ({ value, label }))} aria-label="Statut" />
        <Select className="w-52" value={company} onChange={setCompany} placeholder="Toutes entreprises" options={(companies.data || []).map((c) => ({ value: c.id, label: c.name }))} aria-label="Entreprise" />
        <label className="text-xs flex items-center gap-1.5"><input type="checkbox" checked={openOnly} onChange={(e) => setOpenOnly(e.target.checked)} /> Non levées seulement</label>
        <div className="ml-auto flex flex-wrap gap-1">
          <button className="btn-secondary py-1" onClick={() => exp("pdf", "lot", "toutes")}><FileDown size={13} /> Liste générale</button>
          <button className="btn-secondary py-1" onClick={() => exp("pdf", "entreprise", "non_levees")}>Non levées par entreprise</button>
          <button className="btn-secondary py-1" onClick={() => exp("pdf", "lot", "levees")}>Rapport de levée</button>
          <button className="btn-secondary py-1" onClick={() => exp("xlsx", "entreprise", "toutes")}>Excel</button>
        </div>
      </div>
      <Card pad={false}>{loading && !data ? <Spinner /> : !rows.length ? <Empty title="Aucun constat" /> : (
        <TableScroll><table className="table text-sm"><thead><tr><th>N°</th><th>Catégorie</th><th>Constat</th><th>Localisation</th><th>Entreprise</th><th>Échéance</th><th>Statut</th></tr></thead>
          <tbody>{rows.map((o) => <tr key={o.id} className="hover:bg-sunken/50 cursor-pointer" onClick={() => setOpen(o.id)}>
            <td className="font-mono text-xs">{o.ref}</td><td className="text-xs">{L?.obs_kinds?.[o.kind] || o.kind}</td>
            <td className="font-medium"><RowLink>{o.title}</RowLink>{o.photo_count > 0 && <span className="text-xs text-muted"> · {o.photo_count} photo(s)</span>}{o.anchor_state?.outdated && <div className="text-mini text-warn">repère sur une version antérieure du plan</div>}</td>
            <td className="text-xs text-muted">{[o.building, o.level, o.room].filter(Boolean).join(" · ") || "—"}</td><td>{o.company_name || <span className="text-warn text-xs">à désigner</span>}</td>
            <td className={o.overdue ? "text-danger font-medium" : ""}>{dateFr(o.due_date)}</td><td><Chip cls={OBS_STATUS_TONE[o.status]}>{L?.obs_statuses?.[o.status] || o.status}</Chip></td></tr>)}</tbody></table></TableScroll>)}
      </Card>
      {perms.write && <Card title="Espaces de suivi des entreprises" className="mt-4">
        <p className="text-xs text-muted mb-2">Lien sécurisé limité aux réserves attribuées à une entreprise sur cette opération : elle consulte et déclare ses corrections, elle ne peut jamais lever une réserve. Aucun courriel n'est envoyé : transmettez le lien.</p>
        <div className="flex gap-2 items-center mb-3"><Select className="w-64" value={shareCo} onChange={setShareCo} placeholder="Entreprise…" options={(companies.data || []).map((c) => ({ value: c.id, label: c.name }))} aria-label="Entreprise du lien" />
          <AsyncButton disabled={!shareCo} onClick={async () => { try { const r = await api.call("POST", "/api/observations/share", { project_id: projectId, company_id: shareCo });
            setShare(window.location.origin + window.location.pathname + r.url.slice(1)); links.reload(); reload(); } catch (e) { toastError(e); } }}><Link2 size={14} /> Créer le lien</AsyncButton></div>
        {share && <Notice tone="warn"><div className="flex gap-2"><input className="input text-xs font-mono" readOnly value={share} aria-label="Lien de l'entreprise" /><button aria-label="Copier" className="btn-secondary" onClick={() => navigator.clipboard?.writeText(share)}><Copy size={14} /></button></div></Notice>}
        <table className="table text-xs mt-2"><tbody>{(links.data || []).map((l) => <tr key={l.id}><td>{l.company}</td><td><Chip cls={l.state === "actif" ? "bg-ok/15 text-ok" : "bg-sunken text-muted"}>{l.state}</Chip></td>
          <td>jusqu'au {dateFr(l.expires_at)} · {l.access_count} accès</td><td>{l.state === "actif" && <button className="btn-delete py-0.5" onClick={async () => { if (!(await confirmer(`Le lien de ${l.company} cessera aussitôt de fonctionner. Il faudra en créer un nouveau pour rétablir l'accès.`, { title: "Révoquer ce lien ?", action: "Révoquer" }))) return; try { await api.call("POST", `/api/observations-links/${l.id}/revoke`); links.reload(); } catch (e) { toastError(e); } }}><Ban size={12} /> Révoquer</button>}</td></tr>)}</tbody></table>
      </Card>}
      {create && <ObservationForm projectId={projectId} onClose={() => setCreate(false)} onSaved={(o) => { reload(); setOpen(o.id); }} />}
      {open && <ObservationDetail id={open} onClose={() => setOpen(null)} onChanged={reload} />}
    </div>
  );
}

// ============================================================================================== RÉUNIONS
export function MeetingsPage() {
  const { projectId, perms, toast, toastError } = useApp();
  const L = useLabels();
  const users = useApi<any[]>("/api/users");
  const companies = useApi<any[]>("/api/companies");
  const meetings = useApi<any[]>(projectId ? `/api/meetings?project_id=${projectId}` : null);
  const [sel, setSel] = useState<string | null>(null);
  const pts = useApi<any>(sel ? `/api/meetings/${sel}/points` : null);
  const [np, setNp] = useState<any>({ text: "", kind: "action" });
  const [props, setProps] = useState<any[] | null>(null);
  const [conv, setConv] = useState<any>(null);
  const [newM, setNewM] = useState<any>(null);
  useEffect(() => { if (!sel && meetings.data?.length) setSel(meetings.data[0].id); }, [meetings.data]);
  if (!projectId) return <><PageHeader title="Réunions" icon={<Users2 size={22} />} /><Card><Empty title="Choisissez une opération" /></Card></>;
  const addPoint = async (p: any) => { try { await api.call("POST", `/api/meetings/${sel}/points`, p); pts.reload(); meetings.reload(); } catch (e) { toastError(e); } };
  return (
    <div>
      <PageHeader title="Réunions" icon={<Users2 size={22} />} subtitle="Points de réunion, comptes rendus et suites à donner."
        actions={perms.write && <button className="btn-primary" onClick={() => setNewM({ title: "", kind: "reunion_chantier", date: today() })}><Plus size={15} /> Nouvelle réunion</button>} />
      <div className="grid lg:grid-cols-[300px_1fr] gap-6 items-start">
        <Card title="Réunions" pad={false}>{!meetings.data?.length ? <Empty title="Aucune réunion" /> : <ul>{meetings.data.map((m) => <li key={m.id}>
          <button className={`w-full text-left px-4 py-2 text-sm border-b border-line ${sel === m.id ? "bg-sage/10" : "hover:bg-sunken/50"}`} onClick={() => setSel(m.id)}>
            <div className="font-medium">{m.title}</div><div className="text-xs text-muted">{dateFr(m.start)} · {m.points} point(s), {m.open_points} ouvert(s)</div></button></li>)}</ul>}</Card>
        {sel && pts.data && <Card title={pts.data.meeting.title} actions={perms.write && <div className="flex gap-2">
          <AsyncButton className="btn-secondary" onClick={async () => { try { const r = await api.call("POST", `/api/meetings/${sel}/carry-over`); toast(r.carried ? `${r.carried} point(s) non résolu(s) reporté(s) depuis « ${r.from} ».` : r.message || "Aucun point à reporter."); pts.reload(); meetings.reload(); } catch (e) { toastError(e); } }}><ArrowRight size={14} /> Reporter les points non résolus</AsyncButton>
          <AsyncButton className="btn-secondary" onClick={async () => { try { setProps((await api.call("POST", `/api/meetings/${sel}/extract`, {})).proposals); } catch (e) { toastError(e); } }}>Proposer des actions depuis le texte</AsyncButton></div>}>
          {props && <Notice tone="info"><div className="font-medium mb-1">Propositions à relire (rien n'est créé sans vous) :</div>
            {!props.length ? "Aucune action repérée dans le texte du compte rendu." : <ul className="space-y-1">{props.map((p, i) => <li key={i} className="flex gap-2 items-start text-xs"><span className="flex-1">{p.text} <span className="text-muted">({p.reason})</span></span>
              <button className="btn-secondary py-0.5" onClick={() => { addPoint({ text: p.text, kind: "action", due_date: p.due_date, company_id: p.company_id }); setProps(props.filter((_, j) => j !== i)); }}>Ajouter</button></li>)}</ul>}</Notice>}
          <TableScroll><table className="table text-sm mt-2"><thead><tr><th>N°</th><th>Point</th><th>Nature</th><th>Responsable / échéance</th><th>Suite donnée</th><th>État</th></tr></thead>
            <tbody>{pts.data.points.map((p: any) => <tr key={p.id}>
              <td className="font-mono text-xs">{String(p.number).padStart(2, "0")}{p.carried && <div className="text-micro text-muted">reporté</div>}</td>
              <td>{p.text}</td><td className="text-xs">{L?.point_kinds?.[p.kind] || p.kind}</td>
              <td className="text-xs">{p.responsible_name || "—"}{p.due_date ? ` · ${dateFr(p.due_date)}` : ""}</td>
              <td className="text-xs">{p.action ? <Link className="text-sage" to={`/taches?tache=${p.action.id}`}>Tâche : {L?.task_statuses?.[p.action.status]}</Link>
                : p.observation ? <Link className="text-sage" to={`/reserves?obs=${p.observation.id}`}>{p.observation.ref} : {L?.obs_statuses?.[p.observation.status]}</Link>
                : perms.write && p.status === "ouvert" ? <button className="btn-secondary py-0.5" onClick={() => setConv(p)}>Transformer…</button> : "—"}</td>
              <td><Chip cls={p.status === "resolu" ? "bg-ok/15 text-ok" : p.status === "reporte" ? "bg-sunken text-muted" : "bg-info/15 text-info"}>{p.status === "resolu" ? "Résolu" : p.status === "reporte" ? "Reporté" : "Ouvert"}</Chip></td></tr>)}</tbody></table></TableScroll>
          {perms.write && <div className="grid sm:grid-cols-[1fr_160px_auto] gap-2 mt-3">
            <input className="input" placeholder="Nouveau point…" value={np.text} onChange={(e) => setNp({ ...np, text: e.target.value })} aria-label="Nouveau point" />
            <Select value={np.kind} onChange={(v) => setNp({ ...np, kind: v })} options={Object.entries(L?.point_kinds || {}).map(([value, label]: any) => ({ value, label }))} aria-label="Nature du point" />
            <AsyncButton disabled={!np.text.trim()} onClick={async () => { await addPoint(np); setNp({ text: "", kind: np.kind }); }}><Plus size={14} /> Ajouter</AsyncButton></div>}
        </Card>}
      </div>
      {conv && <Modal open onClose={() => setConv(null)} title={`Transformer le point ${String(conv.number).padStart(2, "0")}`} footer={<><button className="btn-secondary" onClick={() => setConv(null)}>Annuler</button>
        <AsyncButton disabled={conv.to === "reserve" && !conv.reason?.trim()} onClick={async () => { try { await api.call("POST", `/api/meeting-points/${conv.id}/convert`, { to: conv.to || "action", responsible_id: conv.responsible_id || null,
          company_id: conv.company_id || null, due_date: conv.due_date || null, reason: conv.reason }); setConv(null); pts.reload(); } catch (e) { toastError(e); } }}>Transformer</AsyncButton></>}>
        <p className="text-sm mb-3">{conv.text}</p>
        <div className="grid sm:grid-cols-2 gap-3">
          <Field label="En"><Select value={conv.to || "action"} onChange={(v) => setConv({ ...conv, to: v })} options={[{ value: "action", label: "Tâche" }, { value: "precision", label: "Demande de précision" }, { value: "observation", label: "Observation" },
            { value: "reserve", label: "Réserve (qualification justifiée)" }, { value: "decision", label: "Décision" }, { value: "suivi", label: "Point à suivre" }]} /></Field>
          <Field label="Responsable"><Select value={conv.responsible_id || ""} onChange={(v) => setConv({ ...conv, responsible_id: v })} placeholder="—" options={(users.data || []).map((u) => ({ value: u.id, label: u.full_name }))} /></Field>
          <Field label="Entreprise"><Select value={conv.company_id || ""} onChange={(v) => setConv({ ...conv, company_id: v })} placeholder="—" options={(companies.data || []).map((c) => ({ value: c.id, label: c.name }))} /></Field>
          <Field label="Échéance"><input className="input" type="date" value={conv.due_date || ""} onChange={(e) => setConv({ ...conv, due_date: e.target.value })} /></Field>
          {conv.to === "reserve" && <Field label="Justification de la qualification" required className="sm:col-span-2"><input className="input" value={conv.reason || ""} onChange={(e) => setConv({ ...conv, reason: e.target.value })} /></Field>}
        </div></Modal>}
      {newM && <Modal open onClose={() => setNewM(null)} title="Nouvelle réunion" footer={<><button className="btn-secondary" onClick={() => setNewM(null)}>Annuler</button>
        <AsyncButton disabled={!newM.title.trim()} onClick={async () => { try { const r = await api.call("POST", "/api/events", { title: newM.title, kind: newM.kind, project_id: projectId, start: `${newM.date}T09:00:00`, end: `${newM.date}T10:00:00` });
          setNewM(null); await meetings.reload(); setSel(r.event.id); } catch (e) { toastError(e); } }}>Créer</AsyncButton></>}>
        <div className="grid gap-3"><Field label="Titre" required><input className="input" value={newM.title} placeholder="ex. Réunion de chantier n°13" onChange={(e) => setNewM({ ...newM, title: e.target.value })} /></Field>
          <Field label="Date"><input className="input" type="date" value={newM.date} onChange={(e) => setNewM({ ...newM, date: e.target.value })} /></Field>
          <Field label="Type"><Select value={newM.kind} onChange={(v) => setNewM({ ...newM, kind: v })} options={[{ value: "reunion_chantier", label: "Réunion de chantier" }, { value: "reunion_entreprise", label: "Réunion entreprises" }, { value: "visite_chantier", label: "Visite de chantier" }, { value: "interne", label: "Réunion interne" }]} /></Field></div>
      </Modal>}
    </div>
  );
}

// ============================================================================================== PILOTAGE
export function CoordinationPanel({ projectId }: { projectId?: string | null }) {
  const { perms } = useApp();
  const { data } = useApi<any>(`/api/coordination/overview${projectId ? `?project_id=${projectId}` : ""}`);
  if (!data) return <Spinner />;
  // Transmissions et documents relèvent du module Documents : fermé (« Aucun accès »), ni compteur ni lien qui y mène
  const docs = canModule(perms, "documents");
  const c = (k: string, list: string) => data.compteurs?.[k] ?? data[list].length;
  // une seule rangée de compteurs (cliquables vers la liste filtrée), puis seulement les listes qui contiennent quelque chose
  const lists = [
    { title: "À faire", rows: data.mes_taches, link: (r: any) => `/taches?tache=${r.id}`, render: (r: any) => <>{r.title} <span className="text-xs text-muted">· {dateFr(r.due_date)}</span></> },
    { title: "En retard", rows: data.taches_en_retard, link: (r: any) => `/taches?tache=${r.id}`, render: (r: any) => <><span className="text-danger">{dateFr(r.due_date)}</span> {r.title} <span className="text-xs text-muted">· {r.responsible || "à attribuer"}</span></> },
    { title: "Bloqué", rows: data.taches_bloquees, link: (r: any) => `/taches?tache=${r.id}`, render: (r: any) => <>{r.title} <span className="text-xs text-muted">· {r.reason}</span></> },
    { title: "En attente de réponse", rows: docs ? data.transmissions_en_attente : [], link: (r: any) => `/transmissions?bordereau=${r.id}`, render: (r: any) => <>{r.number} {r.subject} <span className={`text-xs ${r.overdue ? "text-danger" : "text-muted"}`}>· {r.pending} en attente</span></> },
    { title: "À valider", rows: [...data.a_valider_par_moi, ...(docs ? data.documents_a_valider : []).map((d: any) => ({ ...d, doc: true }))], link: (r: any) => r.doc ? `/documents?doc=${r.id}` : `/taches?tache=${r.id}`, render: (r: any) => r.doc ? <>Document : {r.name}</> : <>Tâche : {r.title}</> },
    { title: "Échéances (14 jours)", rows: docs ? data.echeances : data.echeances.filter((r: any) => r.kind !== "transmission"), link: (r: any) => r.kind === "tache" ? `/taches?tache=${r.id}` : r.kind === "reserve" ? `/reserves?obs=${r.id}` : `/transmissions?bordereau=${r.id}`, render: (r: any) => <><CalendarClock size={12} className="inline" /> {dateFr(r.date)} · {r.label}</> },
  ].filter((l) => l.rows.length > 0);
  return (
    <div className="space-y-4">
      <div className={`grid grid-cols-2 md:grid-cols-4 gap-3 ${docs ? "xl:grid-cols-8" : "xl:grid-cols-7"}`} data-testid="coordination-compteurs">
        <Stat label="Mes tâches" value={c("mes_taches", "mes_taches")} to={`/taches?vue=mes`} /><Stat label="À valider par moi" value={c("a_valider_par_moi", "a_valider_par_moi")} to={`/taches?vue=a_valider`} />
        <Stat label="En retard" value={c("taches_en_retard", "taches_en_retard")} tone="danger" to={`/taches?vue=retard`} /><Stat label="Bloquées" value={c("taches_bloquees", "taches_bloquees")} tone="danger" to={`/taches?vue=bloquees`} />
        <Stat label="Sans responsable" value={c("taches_sans_responsable", "taches_sans_responsable")} tone="warn" to={`/taches?vue=sans_responsable`} />{docs && <Stat label="Réponses attendues" value={c("transmissions_en_attente", "transmissions_en_attente")} to="/transmissions" />}
        <Stat label="Réserves à vérifier" value={data.reserves.a_verifier} tone="warn" to="/reserves" /><Stat label="Réserves ouvertes" value={data.reserves.ouvertes + data.reserves.en_traitement} to="/reserves" />
      </div>
      {lists.length === 0 ? <Card><Empty title="Rien à traiter pour l'instant">Aucune tâche, réponse, validation ou échéance dans les 14 prochains jours{projectId ? " sur cette opération" : ""}.</Empty></Card> : (
        <div className="grid lg:grid-cols-3 gap-4" data-testid="coordination-listes">
          {lists.map((l) => <Card key={l.title} title={`${l.title} (${l.rows.length})`}>
            <ul className="space-y-1 text-sm">{l.rows.slice(0, 8).map((r: any, i: number) => <li key={r.id || i}><Link className="py-1 hover:text-sage" to={l.link(r)}>{l.render(r)}</Link></li>)}</ul></Card>)}
        </div>)}
    </div>
  );
}

export function PilotagePage() {
  const { data } = useApi<any>("/api/coordination/overview");
  return (
    <div>
      <PageHeader title="Coordination" icon={<Gauge size={22} />} subtitle="À faire, bloqué, en attente et à valider, par opération et par personne." />
      <CoordinationPanel />
      {/* sans aucune ligne, le message « Rien à traiter » du panneau suffit : pas de deux tableaux vides en plus */}
      {data && ((data.par_operation || []).length > 0 || (data.par_collaborateur || []).length > 0) && <div className="grid lg:grid-cols-2 gap-4 mt-4">
        <Card title="Par opération" pad={false}>{!(data.par_operation || []).length ? <Empty title="Aucune opération à suivre">Aucune tâche ouverte, réserve ou réponse attendue.</Empty> :
          <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Par opération (défilement horizontal)"><table className="table text-sm"><thead><tr><th>Opération</th><th className="text-right" title="Tâches ouvertes">Tâches</th><th className="text-right">Retard</th><th className="text-right">Bloquées</th><th className="text-right" title="Réserves ouvertes">Réserves</th><th className="text-right" title="Réponses attendues">Réponses</th></tr></thead>
          <tbody>{(data.par_operation || []).map((r: any) => <tr key={r.project_id || "none"}><td>{r.project}</td><td className="text-right tabular-nums">{r.taches}</td><td className={`text-right tabular-nums ${r.retard ? "text-danger" : ""}`}>{r.retard}</td><td className="text-right tabular-nums">{r.bloquees}</td><td className="text-right tabular-nums">{r.reserves_ouvertes}</td><td className="text-right tabular-nums">{r.transmissions}</td></tr>)}</tbody></table></div>}</Card>
        <Card title="Par collaborateur" pad={false}>{!(data.par_collaborateur || []).length ? <Empty title="Aucune tâche attribuée">Les tâches de coordination ouvertes apparaissent ici par responsable.</Empty> :
          <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Par collaborateur (défilement horizontal)"><table className="table text-sm"><thead><tr><th>Collaborateur</th><th className="text-right">Tâches</th><th className="text-right">Retard</th><th className="text-right">À valider</th></tr></thead>
          <tbody>{(data.par_collaborateur || []).map((r: any) => <tr key={r.user_id}><td>{r.user}</td><td className="text-right tabular-nums">{r.taches}</td><td className={`text-right tabular-nums ${r.retard ? "text-danger" : ""}`}>{r.retard}</td><td className="text-right tabular-nums">{r.a_valider}</td></tr>)}</tbody></table></div>}</Card>
      </div>}
    </div>
  );
}
