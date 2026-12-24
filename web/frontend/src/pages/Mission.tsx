/**
 * Socle ERP de l'opération : phases de la mission (catalogue de l'agence, détail par phase) et intervenants.
 * Les phases sont celles de l'arborescence ARCHIPEL 41 (DIAG → AOR), modifiables par opération ; une personne
 * affectée à une phase rejoint l'équipe du projet ; la validation d'une phase est tracée.
 */
import { CheckCircle2, ChevronDown, ChevronRight, ArrowUp, ArrowDown, Plus, Trash2, RotateCcw, FolderOpen } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useApi, useApp } from "../lib/app";
import { dateFr, eur, toNum } from "../lib/format";
import { AsyncButton, Card, Empty, Field, Modal, Notice, NumberInput, Select, Spinner } from "../components/ui";
import { confirmer } from "../lib/confirm";

export function useMissionMeta() { return useApi<any>("/api/mission/meta").data; }

const STATUS_TONE: Record<string, string> = { a_venir: "bg-sunken text-muted", en_cours: "bg-info/15 text-info", terminee: "bg-ok/15 text-ok", validee: "bg-forest/15 text-forest" };

function PhaseEditor({ ph, users, docs, onSaved, canEdit }: { ph: any; projectId: string; users: any[]; docs: any[]; onSaved: () => void; canEdit: boolean }) {
  const { perms, toast, toastError } = useApp();
  const [f, setF] = useState<any>(() => ({ ...ph, members: ph.members.map((m: any) => ({ user_id: m.user_id, planned_hours: m.planned_hours ?? "" })),
    deliverables: ph.deliverables.map((d: any) => ({ label: d.label, due_date: d.due_date || "", document_ids: d.document_ids || [], done: !!d.done })) }));
  const [validate, setValidate] = useState<null | { force?: boolean; reopen?: boolean; comment: string; open?: string[] }>(null);
  const uopts = users.filter((u) => u.active).map((u) => ({ value: u.id, label: u.full_name }));
  const save = async () => {
    try {
      const body: any = { label: f.label, responsible_id: f.responsible_id || null, start_date: f.start_date || null, end_date: f.end_date || null,
        status: f.status === "validee" ? undefined : f.status, progress: toNum(f.progress, "Avancement") ?? 0, planned_hours: f.planned_hours === "" ? null : f.planned_hours,
        budget_ht: f.budget_ht === "" ? null : f.budget_ht, services: f.services || null, notes: f.notes || null, folder: f.folder || null,
        members: f.members.filter((m: any) => m.user_id), deliverables: f.deliverables.filter((d: any) => d.label?.trim()), version: ph.version };
      await api.call("PUT", `/api/mission-phases/${ph.id}`, body); toast(`Phase ${ph.code} enregistrée.`); onSaved();
    } catch (e) { toastError(e); }
  };
  const doValidate = async () => {
    try { await api.call("POST", `/api/mission-phases/${ph.id}/validate`, { ...validate, version: ph.version }); setValidate(null); onSaved(); toast(validate?.reopen ? "Phase rouverte." : "Phase validée."); }
    catch (e: any) { if (e.status === 409 && e.data?.detail?.open_deliverables) setValidate({ ...validate!, open: e.data.detail.open_deliverables, force: true }); else toastError(e); }
  };
  const locked = !canEdit || (ph.status === "validee" && !perms.validate);
  return (
    <div className="grid lg:grid-cols-2 gap-4 p-4 bg-sunken/40 border-t border-line">
      <div className="grid sm:grid-cols-2 gap-3 content-start">
        <Field label="Intitulé" className="sm:col-span-2"><input className="input" disabled={locked} value={f.label} onChange={(e) => setF({ ...f, label: e.target.value })} /></Field>
        <Field label="Responsable de la phase"><Select disabled={locked} value={f.responsible_id || ""} onChange={(v) => setF({ ...f, responsible_id: v })} placeholder="—" options={uopts} /></Field>
        <Field label="Statut"><Select disabled={locked || ph.status === "validee"} value={f.status} onChange={(v) => setF({ ...f, status: v })}
          options={[{ value: "a_venir", label: "À venir" }, { value: "en_cours", label: "En cours" }, { value: "terminee", label: "Terminée" }, ...(ph.status === "validee" ? [{ value: "validee", label: "Validée" }] : [])]} /></Field>
        <Field label="Début"><input type="date" className="input" disabled={locked} value={f.start_date || ""} onChange={(e) => setF({ ...f, start_date: e.target.value })} /></Field>
        <Field label="Fin (échéance)"><input type="date" className="input" disabled={locked} value={f.end_date || ""} onChange={(e) => setF({ ...f, end_date: e.target.value })} /></Field>
        <Field label="Temps prévisionnel" hint="Laissez vide pour additionner les heures des collaborateurs."><NumberInput disabled={locked} min={0} suffix="h" value={f.planned_hours ?? ""} onChange={(v) => setF({ ...f, planned_hours: v })} /></Field>
        <Field label="Budget d'honoraires de la phase"><NumberInput disabled={locked} min={0} suffix="€ HT" value={f.budget_ht ?? ""} onChange={(v) => setF({ ...f, budget_ht: v })} /></Field>
        <Field label="Avancement"><NumberInput integer disabled={locked} min={0} max={100} suffix="%" value={f.progress} onChange={(v) => setF({ ...f, progress: v })} /></Field>
        <Field label="Dossier des livrables"><input className="input" disabled={locked} value={f.folder || ""} onChange={(e) => setF({ ...f, folder: e.target.value })} /></Field>
        <Field label="Prestations attendues" className="sm:col-span-2"><textarea className="input" disabled={locked} value={f.services || ""} onChange={(e) => setF({ ...f, services: e.target.value })} /></Field>
      </div>
      <div className="space-y-4">
        <div><div className="text-sm font-medium mb-1">Collaborateurs affectés</div>
          {f.members.map((m: any, i: number) => <div key={i} className="flex gap-2 mb-1.5">
            <Select className="flex-1" disabled={locked} value={m.user_id} onChange={(v) => setF({ ...f, members: f.members.map((x: any, j: number) => j === i ? { ...x, user_id: v } : x) })} placeholder="Collaborateur…" options={uopts} aria-label="Collaborateur" />
            <NumberInput className="w-28" disabled={locked} min={0} suffix="h" value={m.planned_hours} onChange={(v) => setF({ ...f, members: f.members.map((x: any, j: number) => j === i ? { ...x, planned_hours: v } : x) })} aria-label="Heures prévues" />
            {!locked && <button className="btn-delete" onClick={() => setF({ ...f, members: f.members.filter((_: any, j: number) => j !== i) })} aria-label="Retirer"><Trash2 size={14} /></button>}</div>)}
          {!locked && <button className="btn-secondary py-1" onClick={() => setF({ ...f, members: [...f.members, { user_id: "", planned_hours: "" }] })}><Plus size={13} /> Collaborateur</button>}
          <p className="text-mini text-muted mt-1">Une personne affectée rejoint l'équipe du projet et reçoit une notification.</p></div>
        <div><div className="text-sm font-medium mb-1">Livrables</div>
          {f.deliverables.map((d: any, i: number) => <div key={i} className="border border-line rounded-lg p-2 mb-2 bg-surface">
            <div className="flex gap-2"><input className="input flex-1" disabled={locked} placeholder="Livrable (ex. plans PRO, notice)" value={d.label} onChange={(e) => setF({ ...f, deliverables: f.deliverables.map((x: any, j: number) => j === i ? { ...x, label: e.target.value } : x) })} aria-label="Livrable" />
              <input type="date" className="input w-40" disabled={locked} value={d.due_date} onChange={(e) => setF({ ...f, deliverables: f.deliverables.map((x: any, j: number) => j === i ? { ...x, due_date: e.target.value } : x) })} aria-label="Échéance du livrable" />
              <label className="text-xs flex items-center gap-1"><input type="checkbox" disabled={locked} checked={d.done} onChange={(e) => setF({ ...f, deliverables: f.deliverables.map((x: any, j: number) => j === i ? { ...x, done: e.target.checked } : x) })} /> remis</label>
              {!locked && <button className="btn-delete" onClick={() => setF({ ...f, deliverables: f.deliverables.filter((_: any, j: number) => j !== i) })} aria-label="Retirer le livrable"><Trash2 size={14} /></button>}</div>
            <div className="flex flex-wrap gap-1 mt-1.5">{d.document_ids.map((id: string) => { const doc = docs.find((x) => x.id === id);
              return <span key={id} className="chip bg-sunken text-xs"><Link className="hover:text-sage" to={`/documents?doc=${id}`}>{doc?.name || "document"}</Link>
                {!locked && <button className="btn-delete ml-1 p-0 px-0.5" onClick={() => setF({ ...f, deliverables: f.deliverables.map((x: any, j: number) => j === i ? { ...x, document_ids: x.document_ids.filter((y: string) => y !== id) } : x) })} aria-label="Retirer le document">×</button>}</span>; })}
              {!locked && <Select className="w-56 py-0.5 text-xs" value="" onChange={(v) => v && setF({ ...f, deliverables: f.deliverables.map((x: any, j: number) => j === i ? { ...x, document_ids: [...x.document_ids, v] } : x) })}
                placeholder="+ Relier un document…" options={docs.filter((x) => !d.document_ids.includes(x.id)).map((x) => ({ value: x.id, label: x.name }))} aria-label="Relier un document" />}</div>
          </div>)}
          {!locked && <button className="btn-secondary py-1" onClick={() => setF({ ...f, deliverables: [...f.deliverables, { label: "", due_date: "", document_ids: [], done: false }] })}><Plus size={13} /> Livrable</button>}</div>
        <div className="flex flex-wrap gap-2 pt-2 border-t border-line">
          {!locked && <AsyncButton onClick={save}>Enregistrer la phase</AsyncButton>}
          {perms.validate && ph.status !== "validee" && <button className="btn-secondary" onClick={() => setValidate({ comment: "" })}><CheckCircle2 size={14} /> Valider la phase</button>}
          {perms.validate && ph.status === "validee" && <button className="btn-ghost" onClick={() => setValidate({ reopen: true, comment: "" })}><RotateCcw size={14} /> Rouvrir</button>}
          {ph.validated_at && <span className="text-xs text-muted self-center">Validée le {dateFr(ph.validated_at)} par {ph.validated_by_name}</span>}
        </div>
      </div>
      {validate && <Modal open onClose={() => setValidate(null)} title={validate.reopen ? `Rouvrir la phase ${ph.code}` : `Valider la phase ${ph.code}`} footer={<>
        <button className="btn-secondary" onClick={() => setValidate(null)}>Annuler</button>
        <AsyncButton onClick={doValidate} disabled={validate.reopen && !validate.comment.trim()}>{validate.open ? "Valider malgré tout" : validate.reopen ? "Rouvrir" : "Valider"}</AsyncButton></>}>
        {validate.open && <Notice tone="warn">Livrables non remis : {validate.open.join(", ")}.</Notice>}
        <Field label={validate.reopen ? "Motif de la réouverture" : "Commentaire (facultatif)"} required={validate.reopen}>
          <textarea className="input" value={validate.comment} onChange={(e) => setValidate({ ...validate, comment: e.target.value })} /></Field>
        <p className="text-xs text-muted mt-2">La décision est enregistrée avec votre nom et la date.</p>
      </Modal>}
    </div>
  );
}

export function MissionPhases({ projectId, onChanged }: { projectId: string; onChanged?: () => void }) {
  const { perms, toastError } = useApp();
  const meta = useMissionMeta();
  const phasesApi = useApi<any>(`/api/projects/${projectId}/phases`);
  const data = phasesApi.data;
  // une action sur les phases change aussi la version du projet (phase en cours, phases) : la fiche est rechargée
  const reload = () => { phasesApi.reload(); onChanged?.(); };
  const users = useApi<any[]>("/api/users");
  const docs = useApi<any[]>(`/api/documents?project_id=${projectId}`);
  const [open, setOpen] = useState<string | null>(null);
  const [add, setAdd] = useState<any>(null);
  if (!data) return <Spinner />;
  const phases = data.phases as any[];
  const move = async (i: number, d: number) => {
    const ids = phases.map((p) => p.id); const j = i + d; if (j < 0 || j >= ids.length) return;
    [ids[i], ids[j]] = [ids[j], ids[i]];
    try { await api.call("POST", `/api/projects/${projectId}/phases/reorder`, { ids }); reload(); } catch (e) { toastError(e); }
  };
  const toggle = async (ph: any) => { try { await api.call("PUT", `/api/mission-phases/${ph.id}`, { enabled: !ph.enabled, version: ph.version }); reload(); } catch (e) { toastError(e); } };
  const missing = (meta?.catalog || []).filter((c: any) => !phases.some((p) => p.code === c.code));
  const totalBudget = phases.filter((p) => p.enabled).reduce((s, p) => s + (Number(p.budget_ht) || 0), 0);
  const totalHours = phases.filter((p) => p.enabled).reduce((s, p) => s + (Number(p.planned_hours_total) || 0), 0);
  return (
    <Card title="Mission et phases" pad={false} actions={perms.write && <button className="btn-secondary py-1" onClick={() => setAdd({ code: "", label: "" })}><Plus size={14} /> Ajouter une phase</button>}>
      <div className="px-4 py-2 text-xs text-muted border-b border-line">Ordre et phases de l'arborescence ARCHIPEL 41, modifiables pour cette opération. Phases actives : {phases.filter((p) => p.enabled).length} · temps prévu {totalHours ? `${totalHours.toLocaleString("fr-FR")} h` : "—"} · budget d'honoraires {totalBudget ? eur(totalBudget, 0) : "—"}</div>
      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-sm">
        <thead><tr><th /><th>Phase</th><th>Responsable</th><th>Dates</th><th>Temps prévu</th><th>Budget HT</th><th>Avancement</th><th>Statut</th><th /></tr></thead>
        <tbody>{phases.map((p, i) => [
          <tr key={p.id} className={`${p.enabled ? "" : "text-muted"} hover:bg-sunken/40`}>
            <td className="w-10"><button className="btn-ghost p-1" onClick={() => setOpen(open === p.id ? null : p.id)} aria-label={`Détail ${p.code}`} aria-expanded={open === p.id}>{open === p.id ? <ChevronDown size={15} /> : <ChevronRight size={15} />}</button></td>
            <td className="cursor-pointer" onClick={() => setOpen(open === p.id ? null : p.id)}><b>{p.code}</b> <span className="text-muted">{p.label}</span>{!p.enabled && <span className="chip bg-sunken text-muted ml-1.5">inactive</span>}
              {p.folder && <div className="text-mini text-muted flex items-center gap-1" title={p.folder}><FolderOpen size={11} className="shrink-0" /> {p.folder.split("/").pop()}</div>}</td>
            <td>{p.responsible_name || "—"}{p.members.length > 0 && <div className="text-mini text-muted">{p.members.map((m: any) => m.name).join(", ")}</div>}</td>
            <td className={`text-xs whitespace-nowrap ${p.late ? "text-danger font-medium" : ""}`}>{p.start_date ? dateFr(p.start_date) : "—"} → {p.end_date ? dateFr(p.end_date) : "—"}</td>
            <td className="tabular-nums">{p.planned_hours_total ? `${Number(p.planned_hours_total).toLocaleString("fr-FR")} h` : "—"}</td>
            <td className="tabular-nums">{p.budget_ht != null ? eur(Number(p.budget_ht), 0) : "—"}</td>
            <td className="w-24"><div className="h-1.5 bg-sunken rounded-lg"><div className="h-1.5 bg-sage rounded-lg" style={{ width: `${p.progress}%` }} /></div><span className="text-mini text-muted whitespace-nowrap">{p.progress} %</span></td>
            <td><span className={`chip text-xs ${STATUS_TONE[p.status]}`}>{meta?.phase_statuses?.[p.status] || p.status}</span></td>
            <td className="whitespace-nowrap">{perms.write && <>
              <label className="text-xs mr-2" title="Phase incluse dans la mission"><input type="checkbox" checked={p.enabled} onChange={() => toggle(p)} aria-label={`Activer ${p.code}`} /> active</label>
              <button className="btn-ghost p-1" disabled={i === 0} onClick={() => move(i, -1)} aria-label={`Monter ${p.code}`}><ArrowUp size={13} /></button>
              <button className="btn-ghost p-1" disabled={i === phases.length - 1} onClick={() => move(i, 1)} aria-label={`Descendre ${p.code}`}><ArrowDown size={13} /></button></>}</td>
          </tr>,
          open === p.id && <tr key={p.id + "-d"}><td colSpan={9} className="p-0"><PhaseEditor ph={p} projectId={projectId} users={users.data || []} docs={docs.data || []} canEdit={perms.write} onSaved={reload} /></td></tr>,
        ])}</tbody></table></div>
      {add && <Modal open onClose={() => setAdd(null)} title="Ajouter une phase" footer={<><button className="btn-secondary" onClick={() => setAdd(null)}>Annuler</button>
        <AsyncButton disabled={!add.code} onClick={async () => { try { await api.call("POST", `/api/projects/${projectId}/phases`, add); setAdd(null); reload(); } catch (e) { toastError(e); } }}>Ajouter</AsyncButton></>}>
        <Field label="Phase du catalogue"><Select value={missing.some((c: any) => c.code === add.code) ? add.code : ""} onChange={(v) => setAdd({ code: v, label: "" })} placeholder="—" options={missing.map((c: any) => ({ value: c.code, label: `${c.code} – ${c.label}` }))} /></Field>
        <p className="text-xs text-muted my-2">… ou une phase propre à cette opération :</p>
        <div className="grid grid-cols-3 gap-2"><input className="input" placeholder="Code" value={missing.some((c: any) => c.code === add.code) ? "" : add.code} onChange={(e) => setAdd({ ...add, code: e.target.value.toUpperCase() })} aria-label="Code" />
          <input className="input col-span-2" placeholder="Libellé" value={add.label} onChange={(e) => setAdd({ ...add, label: e.target.value })} aria-label="Libellé" /></div>
      </Modal>}
    </Card>
  );
}

export function PartiesPanel({ projectId }: { projectId: string }) {
  const { perms, toastError } = useApp();
  const meta = useMissionMeta();
  const { data, reload } = useApi<any>(`/api/projects/${projectId}/parties`);
  const clients = useApi<any[]>("/api/clients");
  const companies = useApi<any[]>("/api/companies");
  const [f, setF] = useState<any>(null);
  if (!data) return <Spinner />;
  const save = async () => {
    try {
      const body = { ...f, share_percent: f.share_percent === "" ? null : f.share_percent };
      if (f.id) await api.call("PUT", `/api/project-parties/${f.id}`, body); else await api.call("POST", `/api/projects/${projectId}/parties`, body);
      setF(null); reload();
    } catch (e) { toastError(e); }
  };
  const orgs = f?.org_kind === "client" ? clients.data || [] : companies.data || [];
  return (
    <Card title="Intervenants de l'opération" pad={false} actions={perms.write && <button className="btn-secondary py-1" onClick={() => setF({ org_kind: "company", org_id: "", role: "cotraitant", is_mandataire: false, share_percent: "" })}><Plus size={14} /> Intervenant</button>}>
      {data.warnings.map((w: string) => <div key={w} className="px-4 pt-3"><Notice tone="warn">{w}</Notice></div>)}
      {!data.parties.length ? <Empty title="Aucun intervenant">Ajoutez le mandataire, les cotraitants, BET, contrôleur technique, SPS… depuis l'annuaire.</Empty> : (
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-sm"><thead><tr><th>Rôle</th><th>Intervenant</th><th>Contact</th><th>Part d'honoraires</th><th>Mission</th><th /></tr></thead>
          <tbody>{data.parties.map((x: any) => <tr key={x.id || "moa"}>
            <td><b>{x.role_label}</b>{x.is_mandataire && <span className="chip bg-forest/15 text-forest text-xs ml-1">mandataire</span>}</td>
            <td>{x.org_kind === "client" && x.org_id ? <Link className="hover:text-sage" to={`/annuaire/clients/${x.org_id}`}>{x.name}</Link> : x.org_kind === "company" && x.org_id ? <Link className="hover:text-sage" to={`/annuaire/entreprises/${x.org_id}`}>{x.name}</Link> : x.name}
              {x.virtual && <div className="text-mini text-muted">issu de la fiche projet</div>}</td>
            <td className="text-xs">{[x.contact_name, x.contact_email, x.contact_phone].filter(Boolean).join(" · ") || "—"}</td>
            <td className="tabular-nums">{x.share_percent != null ? `${String(x.share_percent).replace(".", ",")} %` : "—"}</td>
            <td className="text-xs max-w-[260px]">{x.mission || "—"}</td>
            <td className="whitespace-nowrap">{perms.write && !x.virtual && <><button className="btn-ghost py-0.5" onClick={() => setF({ ...x, share_percent: x.share_percent ?? "" })}>Modifier</button>
              <button className="btn-delete py-0.5" onClick={async () => { if (!(await confirmer("La fiche reste dans l'annuaire.", { title: "Retirer cet intervenant de l'opération ?", action: "Retirer" }))) return; try { await api.del(`/api/project-parties/${x.id}`); reload(); } catch (e) { toastError(e); } }} aria-label="Retirer"><Trash2 size={13} /></button></>}</td></tr>)}</tbody></table></div>)}
      <div className="px-4 py-2 text-mini text-muted">Total des parts renseignées : {String(data.share_total).replace(".", ",")} %. Les fiches restent celles de l'annuaire (aucune copie).</div>
      {f && <Modal open onClose={() => setF(null)} title={f.id ? "Modifier l'intervenant" : "Nouvel intervenant"} wide footer={<><button className="btn-secondary" onClick={() => setF(null)}>Annuler</button><AsyncButton onClick={save}>Enregistrer</AsyncButton></>}>
        <div className="grid sm:grid-cols-2 gap-3">
          <Field label="Rôle"><Select value={f.role} onChange={(v) => setF({ ...f, role: v })} options={Object.entries(meta?.party_roles || {}).map(([value, label]: any) => ({ value, label }))} /></Field>
          <Field label="Source"><Select value={f.org_kind} onChange={(v) => setF({ ...f, org_kind: v, org_id: "" })} options={[{ value: "company", label: "Annuaire : entreprises et partenaires" }, { value: "client", label: "Annuaire : clients" }, { value: "libre", label: "Hors annuaire" }]} /></Field>
          {f.org_kind !== "libre" ? <Field label="Organisation" className="sm:col-span-2"><Select value={f.org_id || ""} onChange={(v) => setF({ ...f, org_id: v, name: "" })} placeholder="Choisir…" options={orgs.map((o: any) => ({ value: o.id, label: o.category && meta?.company_categories ? `${o.name} (${meta.company_categories[o.category] || o.category})` : o.name }))} /></Field>
            : <Field label="Nom" required className="sm:col-span-2"><input className="input" value={f.name || ""} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>}
          <Field label="Interlocuteur"><input className="input" value={f.contact_name || ""} onChange={(e) => setF({ ...f, contact_name: e.target.value })} /></Field>
          <Field label="E-mail"><input className="input" value={f.contact_email || ""} onChange={(e) => setF({ ...f, contact_email: e.target.value })} /></Field>
          <Field label="Téléphone"><input className="input" value={f.contact_phone || ""} onChange={(e) => setF({ ...f, contact_phone: e.target.value })} /></Field>
          <Field label="Part des honoraires (cotraitance)"><NumberInput min={0} max={100} suffix="%" value={f.share_percent} onChange={(v) => setF({ ...f, share_percent: v })} /></Field>
          <label className="text-sm flex items-center gap-2 sm:col-span-2"><input type="checkbox" checked={!!f.is_mandataire} onChange={(e) => setF({ ...f, is_mandataire: e.target.checked })} /> Mandataire du groupement (un seul par opération)</label>
          <Field label="Mission / prestations" className="sm:col-span-2"><textarea className="input" value={f.mission || ""} onChange={(e) => setF({ ...f, mission: e.target.value })} /></Field>
        </div>
      </Modal>}
    </Card>
  );
}

/** Administration › Réglages des modules › Missions et phases : catalogue des phases de l'agence (administrateur). */
export function MissionCatalogTab() {
  const { toast, toastError } = useApp();
  const m = useApi<any>("/api/mission/meta");
  const meta = m.data;
  const [items, setItems] = useState<any[] | null>(null);
  const list = items ?? meta?.catalog;
  if (!list) return <Spinner />;
  const upd = (i: number, k: string, v: any) => setItems(list.map((x: any, j: number) => (j === i ? { ...x, [k]: v } : x)));
  const mv = (i: number, d: number) => { const l = [...list]; const j = i + d; if (j < 0 || j >= l.length) return; [l[i], l[j]] = [l[j], l[i]]; setItems(l); };
  return (
    <Card title="Catalogue des phases de mission" className="mt-4">
      <p className="text-sm text-muted mb-3">Ordre de l'arborescence ARCHIPEL 41 par défaut. Le catalogue sert aux nouvelles opérations et à l'ajout d'une phase ; il ne modifie jamais une opération existante.</p>
      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-sm"><thead><tr><th>Code</th><th>Libellé</th><th>Dossier des livrables</th><th>Active par défaut</th><th /></tr></thead>
        <tbody>{list.map((c: any, i: number) => <tr key={i}>
          <td className="w-24"><input className="input py-1" value={c.code} onChange={(e) => upd(i, "code", e.target.value.toUpperCase())} aria-label="Code" /></td>
          <td><input className="input py-1" value={c.label} onChange={(e) => upd(i, "label", e.target.value)} aria-label="Libellé" /></td>
          <td><input className="input py-1 text-xs" value={c.folder || ""} onChange={(e) => upd(i, "folder", e.target.value)} aria-label="Dossier" /></td>
          <td><label className="inline-flex h-6 w-6 items-center justify-center"><input type="checkbox" checked={c.default !== false} onChange={(e) => upd(i, "default", e.target.checked)} aria-label={`Active par défaut ${c.code}`} /></label></td>
          <td className="whitespace-nowrap"><button className="btn-ghost p-1" onClick={() => mv(i, -1)} aria-label="Monter"><ArrowUp size={13} /></button><button className="btn-ghost p-1" onClick={() => mv(i, 1)} aria-label="Descendre"><ArrowDown size={13} /></button>
            <button className="btn-delete p-1" onClick={() => setItems(list.filter((_: any, j: number) => j !== i))} aria-label="Retirer"><Trash2 size={13} /></button></td></tr>)}</tbody></table></div>
      <div className="flex flex-wrap gap-2 mt-3">
        <button className="btn-secondary" onClick={() => setItems([...list, { code: "", label: "", folder: "", default: true }])}><Plus size={14} /> Phase</button>
        <button className="btn-ghost" onClick={() => setItems(meta.default_catalog)}>Revenir au catalogue ARCHIPEL 41</button>
        <AsyncButton className="btn-primary ml-auto" onClick={async () => { try { await api.call("PUT", "/api/mission/catalog", { items: list }); toast("Catalogue enregistré."); await m.reload(); setItems(null); } catch (e) { toastError(e); } }}>Enregistrer</AsyncButton>
      </div>
    </Card>
  );
}
