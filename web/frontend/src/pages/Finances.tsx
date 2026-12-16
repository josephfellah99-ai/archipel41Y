import { Wallet, Plus, Trash2, FileText } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, download } from "../lib/api";
import { useApi, useApp } from "../lib/app";
import { dateFr, eur, FIN_ATTACHABLE, FIN_STATUS, FINANCE_KINDS, parseNum, toNum } from "../lib/format";
import { AsyncButton, Card, Empty, ErrorBox, Field, Modal, Notice, NumberInput, PageHeader, Select, Spinner, Stat, Tabs } from "../components/ui";
import { confirmer } from "../lib/confirm";

/** Écart engagé / budget : sans aucun marché signé, il n'y a pas encore d'écart à mesurer (« — », et non « −100 % »). */
export const ecartTxt = (r: { engage?: number | null; ecart_pct: number | null }) =>
  !r.engage || r.ecart_pct === null ? "—" : `${r.ecart_pct > 0 ? "+" : ""}${r.ecart_pct} %`;

function LotBars({ lots }: { lots: any[] }) {
  const max = Math.max(1, ...lots.map((l) => Math.max(l.budget || 0, l.engage || 0)));
  return (
    <div className="space-y-3">
      {lots.map((l) => (
        <div key={l.lot_id}>
          <div className="flex justify-between text-xs mb-1"><span className="font-medium">Lot {l.code} – {l.name}</span>
            <span className={l.ecart > 0 ? "text-danger" : "text-muted"}>{eur(l.engage, 0)} / {eur(l.budget, 0)}{ecartTxt(l) !== "—" ? ` (${ecartTxt(l)})` : ""}</span></div>
          <div className="relative h-3 rounded-full bg-sunken overflow-hidden" title={`Budget ${eur(l.budget)} · engagé ${eur(l.engage)} · facturé ${eur(l.facture)}`}>
            <div className="absolute inset-y-0 left-0 bg-sand dark:bg-line" style={{ width: `${(l.budget / max) * 100}%` }} />
            <div className={`absolute inset-y-0 left-0 ${l.ecart > 0 ? "bg-danger/70" : "bg-sage"}`} style={{ width: `${(l.engage / max) * 100}%`, height: "50%" }} />
            <div className="absolute bottom-0 left-0 bg-forest" style={{ width: `${(l.facture / max) * 100}%`, height: "50%" }} />
          </div>
        </div>))}
      <div className="flex gap-4 text-mini text-muted"><span className="flex items-center gap-1"><span className="h-2 w-4 rounded-lg bg-sand dark:bg-line" /> budget</span><span className="flex items-center gap-1"><span className="h-2 w-4 rounded-lg bg-sage" /> engagé</span><span className="flex items-center gap-1"><span className="h-2 w-4 rounded-lg bg-forest" /> facturé</span></div>
    </div>
  );
}

function EntryModal({ entry, projectId, lots, companies, contracts, onClose, onSaved }: any) {
  const { perms, toastError } = useApp();
  const [f, setF] = useState<any>(entry);
  const save = async () => {
    try {
      const amount = toNum(f.amount_ht, "Montant HT");
      if (amount === null) throw new Error("Montant HT : champ obligatoire.");
      if (!f.entry_date) throw new Error("Date : champ obligatoire.");
      const body = { ...f, project_id: projectId, amount_ht: amount, vat_rate: toNum(f.vat_rate, "TVA") ?? 20, lot_id: f.lot_id || null, company_id: f.company_id || null,
        due_date: f.due_date || null, amount_ttc: toNum(f.amount_ttc, "TTC indiqué sur la pièce"), situation_number: toNum(f.situation_number, "N° de situation"),
        progress_percent: toNum(f.progress_percent, "Avancement cumulé"), parent_id: FIN_ATTACHABLE.includes(f.kind) ? f.parent_id || null : null,
        document_id: f.document_id || null };
      for (const k of ["created_at", "updated_at", "deleted", "dirty", "base_version", "agency_id", "company_name"]) delete body[k];
      if (f.id) await api.put(`/api/finance-entries/${f.id}`, body, f.label); else await api.post("/api/finance-entries", body, f.label);
      onSaved(); onClose();
    } catch (e) { toastError(e); }
  };
  return (
    <Modal open onClose={onClose} title={f.id ? f.label : "Nouvelle écriture"} footer={<>
      {f.id && perms.delete && <button className="btn-ghost text-danger mr-auto" onClick={async () => { if (!(await confirmer("L'écriture sera retirée du suivi financier.", { title: "Supprimer cette écriture ?", action: "Supprimer" }))) return; try { await api.del(`/api/finance-entries/${f.id}`); onSaved(); onClose(); } catch (e) { toastError(e); } }}><Trash2 size={15} /> Supprimer</button>}
      <button className="btn-secondary" onClick={onClose}>Annuler</button>{perms.write && <AsyncButton onClick={save} disabled={!f.label?.trim() || parseNum(f.amount_ht) === null}>Enregistrer</AsyncButton>}</>}>
      <div className="grid sm:grid-cols-2 gap-3">
        <Field label="Nature"><Select value={f.kind} onChange={(v) => setF({ ...f, kind: v })} options={Object.entries(FINANCE_KINDS).map(([v, l]) => ({ value: v, label: l }))} /></Field>
        <Field label="Statut"><Select value={f.status} onChange={(v) => setF({ ...f, status: v })} options={Object.entries(FIN_STATUS).map(([v, l]) => ({ value: v, label: l }))} /></Field>
        <Field label="Libellé *" className="sm:col-span-2"><input className="input" value={f.label} onChange={(e) => setF({ ...f, label: e.target.value })} /></Field>
        <Field label="Lot"><Select value={f.lot_id || ""} onChange={(v) => setF({ ...f, lot_id: v })} placeholder="—" options={lots.map((l: any) => ({ value: l.id, label: `${l.code} ${l.name}` }))} /></Field>
        <Field label="Entreprise"><Select value={f.company_id || ""} onChange={(v) => setF({ ...f, company_id: v })} placeholder="—" options={companies.map((c: any) => ({ value: c.id, label: c.name }))} /></Field>
        <Field label="Montant HT (€) *" hint={parseNum(f.amount_ht) !== null ? `TTC estimé : ${eur(Math.round(parseNum(f.amount_ht)! * (1 + Number(f.vat_rate) / 100) * 100) / 100)}` : "Ex. 12 500,00 (un avoir peut être saisi en négatif ou en positif : il est toujours déduit)"}><NumberInput suffix="€" value={f.amount_ht} onChange={(v) => setF({ ...f, amount_ht: v })} /></Field>
        <Field label="TVA (%)" hint="Sans TTC indiqué, le TTC est calculé par le moteur (arrondi au centime)."><Select value={String(f.vat_rate)} onChange={(v) => setF({ ...f, vat_rate: v })} options={["20", "10", "5.5", "2.1", "0"].map((v) => ({ value: v, label: `${v.replace(".", ",")} %` }))} /></Field>
        <Field label="Date" required><input className="input" type="date" value={f.entry_date || ""} onChange={(e) => setF({ ...f, entry_date: e.target.value })} /></Field>
        <Field label="Échéance"><input className="input" type="date" value={f.due_date || ""} onChange={(e) => setF({ ...f, due_date: e.target.value })} /></Field>
        <Field label="Référence"><input className="input" value={f.reference || ""} onChange={(e) => setF({ ...f, reference: e.target.value })} /></Field>
        <Field label="TTC indiqué sur la pièce (€)" hint="Facultatif : conservé tel quel ; un écart avec HT × TVA est signalé, jamais corrigé.">
          <NumberInput suffix="€" value={f.amount_ttc ?? ""} onChange={(v) => setF({ ...f, amount_ttc: v })} /></Field>
        {FIN_ATTACHABLE.includes(f.kind) && <Field label="Marché ou bon de commande" className="sm:col-span-2" hint="Rattacher la pièce permet de suivre montant initial, avenants, facturé et reste à payer.">
          <Select value={f.parent_id || ""} onChange={(v) => setF({ ...f, parent_id: v })} placeholder="— Non rattachée —"
            options={(contracts || []).filter((c: any) => c.id !== f.id).map((c: any) => ({ value: c.id, label: `${FINANCE_KINDS[c.kind]} · ${c.label}${c.reference ? ` (${c.reference})` : ""} · ${eur(c.amount_ht, 0)} HT` }))} /></Field>}
        {f.document_id && <div className="sm:col-span-2 text-xs"><Link className="text-sage" to={`/documents?doc=${f.document_id}`}>Pièce justificative (document original conservé) →</Link></div>}
        {f.kind === "situation" && <><Field label="N° de situation"><NumberInput integer min={1} value={f.situation_number} onChange={(v) => setF({ ...f, situation_number: v })} /></Field>
          <Field label="Avancement cumulé (%)"><NumberInput min={0} max={100} suffix="%" value={f.progress_percent} onChange={(v) => setF({ ...f, progress_percent: v })} /></Field></>}
        <Field label="Notes" className="sm:col-span-2"><textarea className="input" value={f.notes || ""} onChange={(e) => setF({ ...f, notes: e.target.value })} /></Field>
      </div>
    </Modal>
  );
}

const ALERT_TONE: Record<string, string> = { haute: "bg-danger/15 text-danger", moyenne: "bg-warn/15 text-warn", info: "bg-info/15 text-info" };

/** Contrats (marchés, bons de commande) : initial, avenants, actualisé, demandé, avoirs, réglé, reste à payer — et alertes. */
function Contracts({ data, onOpen }: { data: any; onOpen: (id: string) => void }) {
  if (!data) return <Spinner />;
  return (
    <div className="space-y-6">
      <Card title={`Alertes du circuit financier (${data.alerts.length})`} pad={false}>
        {!data.alerts.length ? <div className="p-4 text-sm text-ok">Aucune anomalie détectée : rattachements, montants et numérotation cohérents.</div> : (
          <table className="table text-xs"><thead><tr><th>Gravité</th><th className="min-w-[320px]">Constat</th><th>Action proposée</th><th>Pièces</th></tr></thead>
            <tbody>{data.alerts.map((a: any, i: number) => <tr key={i}>
              <td><span className={`chip ${ALERT_TONE[a.level] || "bg-sunken"}`}>{a.level === "haute" ? "Haute" : a.level === "moyenne" ? "Moyenne" : "Info"}</span></td>
              <td>{a.message}</td><td>{a.action}</td>
              <td className="whitespace-nowrap">{a.entry_ids.slice(0, 3).map((id: string, j: number) => <button key={id} className="text-sage underline mr-2" onClick={() => onOpen(id)}>pièce {j + 1}</button>)}</td>
            </tr>)}</tbody></table>)}
        <div className="p-3 text-mini text-muted">Les alertes signalent sans bloquer : la décision appartient à l'équipe.</div>
      </Card>
      <Card title="Marchés et bons de commande (HT, sauf mention)" pad={false}>
        {!data.contracts.length ? <Empty title="Aucun marché enregistré">Enregistrez les marchés (onglet Écritures) puis rattachez-leur avenants, situations, factures, avoirs et paiements.</Empty> : (
          <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-xs">
            <thead><tr><th>Marché</th><th className="text-right">Initial</th><th className="text-right">Avenants</th><th className="text-right">Actualisé</th><th className="text-right">Demandé</th>
              <th className="text-right">Avoirs</th><th className="text-right">Net demandé</th><th className="text-right">Disponible</th><th className="text-right">Réglé TTC</th><th className="text-right">Reste à payer TTC</th></tr></thead>
            <tbody>{data.contracts.map((c: any) => <tr key={c.id} className="hover:bg-sunken/50 cursor-pointer" onClick={() => onOpen(c.id)}>
              <td><span className="font-medium">{c.label}</span>{c.reference ? <span className="text-muted"> · {c.reference}</span> : null}
                <div className="text-muted">{[c.lot, c.company].filter(Boolean).join(" · ") || "—"} · {c.pieces.length} pièce(s) rattachée(s)</div></td>
              <td className="text-right tabular-nums">{eur(c.initial_ht, 0)}</td><td className="text-right tabular-nums">{eur(c.avenants_ht, 0)}</td>
              <td className="text-right tabular-nums font-medium">{eur(c.actualise_ht, 0)}</td><td className="text-right tabular-nums">{eur(c.demande_ht, 0)}</td>
              <td className="text-right tabular-nums">{c.avoirs_ht ? `− ${eur(c.avoirs_ht, 0)}` : "—"}</td><td className="text-right tabular-nums">{eur(c.net_demande_ht, 0)}</td>
              <td className={`text-right tabular-nums ${c.disponible_ht < 0 ? "text-danger" : ""}`}>{eur(c.disponible_ht, 0)}</td>
              <td className="text-right tabular-nums">{eur(c.regle_ttc, 0)}</td><td className="text-right tabular-nums">{eur(c.reste_a_payer_ttc, 0)}</td></tr>)}</tbody></table></div>)}
      </Card>
      {data.unattached.length > 0 && <Card title={`Pièces non rattachées à un marché (${data.unattached.length})`} pad={false}>
        <table className="table text-xs"><tbody>{data.unattached.map((u: any) => <tr key={u.id} className="hover:bg-sunken/50 cursor-pointer" onClick={() => onOpen(u.id)}>
          <td>{dateFr(u.date)}</td><td><span className="chip bg-sunken">{FINANCE_KINDS[u.kind] || u.kind}</span></td><td>{u.label}</td><td className="text-right tabular-nums">{eur(u.amount_ht)}</td></tr>)}</tbody></table>
      </Card>}
    </div>
  );
}

function ProjectFinances({ projectId }: { projectId: string }) {
  const { perms, toast, toastError } = useApp();
  const s = useApi<any>(`/api/projects/${projectId}/finances`);
  const entries = useApi<any[]>(`/api/finance-entries?project_id=${projectId}`);
  const blines = useApi<any[]>(`/api/budget-lines?project_id=${projectId}`);
  const lots = useApi<any[]>(`/api/lots?project_id=${projectId}`);
  const companies = useApi<any[]>("/api/companies");
  const [kind, setKind] = useState("");
  const [edit, setEdit] = useState<any>(null);
  const [tab, setTab] = useState("synthese");
  const control = useApi<any>(`/api/finances/control?project_id=${projectId}`);
  const reload = () => { s.reload(); entries.reload(); blines.reload(); control.reload(); };
  useEffect(() => {
    // Écriture proposée depuis l'import d'une pièce financière (facture, avoir, situation…) : rien n'est enregistré sans validation
    if (!window.location.href.includes("proposition=1")) return;
    try {
      const raw = sessionStorage.getItem("a41.finance-proposal");
      sessionStorage.removeItem("a41.finance-proposal");
      const p = raw ? JSON.parse(raw) : null;
      if (p && p.project_id === projectId) {
        setTab("ecritures");
        setEdit({ kind: p.kind || "facture", label: p.label || "", reference: p.reference || "", entry_date: p.entry_date || new Date().toISOString().slice(0, 10),
          amount_ht: p.amount_ht ?? "", vat_rate: p.vat_rate ?? 20, amount_ttc: p.amount_ttc ?? "", lot_id: p.lot_id || "", company_id: p.company_id || "",
          document_id: p.document_id || null, status: "prevu", notes: p.company_name && !p.company_id ? `Émetteur lu sur la pièce : ${p.company_name}` : "" });
      }
    } catch { /* proposition illisible : ignorée */ }
  }, [projectId]);
  if (s.loading && !s.data) return <Spinner />;
  if (!s.data) return <ErrorBox error={s.error} />;
  const d = s.data;
  const company = Object.fromEntries((companies.data || []).map((c) => [c.id, c.name]));
  const rows = (entries.data || []).filter((e) => !kind || e.kind === kind);
  const saveBudget = async (b: any) => {
    try {
      await api.put(`/api/budget-lines/${b.id}`, { ...b, initial_amount: toNum(b.initial_amount, "Montant initial") ?? 0, current_amount: toNum(b.current_amount, "Montant actualisé") ?? 0 }, b.label);
      toast("Budget mis à jour."); reload();
    } catch (e) { toastError(e); }
  };
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 md:grid-cols-3 2xl:grid-cols-6 gap-3">
        <Stat label="Budget initial" value={eur(d.budget_initial, 0)} />
        <Stat label="Budget actualisé" value={eur(d.budget_actualise, 0)} />
        <Stat label="Engagé (marchés + TS)" value={eur(d.engage, 0)} hint={d.ecart_pct !== null && d.engage > 0 ? `${d.ecart_pct > 0 ? "+" : ""}${d.ecart_pct} % vs budget` : d.engage > 0 ? undefined : "aucun marché signé"} />
        <Stat label="Facturé" value={eur(d.facture, 0)} hint={`dont situations ${eur(d.situations, 0)}`} />
        <Stat label="Payé" value={eur(d.paye, 0)} hint={`reste à payer ${eur(d.reste_a_payer, 0)}`} />
        <Stat label="Échéances dépassées" value={d.en_retard} tone="danger" />
      </div>
      {d.alerts.length > 0 && <Notice tone="warn"><ul className="list-disc pl-4">{d.alerts.map((a: any, i: number) => <li key={i}>{a.message}</li>)}</ul></Notice>}
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "synthese", label: "Synthèse par lot" }, { id: "marches", label: `Marchés et contrôles${control.data?.alerts?.length ? ` (${control.data.alerts.length} alerte${control.data.alerts.length > 1 ? "s" : ""})` : ""}` },
        { id: "ecritures", label: `Écritures (${entries.data?.length || 0})` }, { id: "budget", label: "Budget" }]} />
      {tab === "marches" && <Contracts data={control.data} onOpen={(eid: string) => { const e = (entries.data || []).find((x) => x.id === eid); if (e) setEdit({ ...e }); }} />}
      {tab === "synthese" && <div className="grid lg:grid-cols-2 gap-6">
        <Card title="Budget, engagements et facturation par lot">{d.by_lot.length ? <LotBars lots={d.by_lot} /> : <Empty title="Aucun lot" />}</Card>
        <Card title="Détail par lot (HT)" pad={false}><div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-xs">
          <thead><tr><th>Lot</th><th className="text-right">Budget</th><th className="text-right">Marché</th><th className="text-right">TS</th><th className="text-right">Facturé</th><th className="text-right" title="Engagé comparé au budget actualisé ; « — » tant qu'aucun marché n'est signé">Écart</th></tr></thead>
          <tbody>{!d.by_lot.length && <tr><td colSpan={6} className="text-center text-muted py-6">Aucun lot défini pour cette opération.</td></tr>}{d.by_lot.map((l: any) => <tr key={l.lot_id}><td>{l.code} {l.name}<div className="text-muted">{l.company || "non attribué"}</div></td><td className="text-right tabular-nums">{eur(l.budget, 0)}</td>
            <td className="text-right tabular-nums">{eur(l.marche, 0)}</td><td className="text-right tabular-nums">{eur(l.travaux_supp, 0)}</td><td className="text-right tabular-nums">{eur(l.facture, 0)}</td>
            <td className={`text-right tabular-nums ${l.ecart > 0 ? "text-danger" : ""}`}>{eur(l.ecart, 0)}</td></tr>)}</tbody></table></div></Card>
      </div>}
      {tab === "ecritures" && (
        <Card pad={false} title={<Select className="py-1 w-56" value={kind} onChange={setKind} placeholder="Toutes les natures" options={Object.entries(FINANCE_KINDS).map(([v, l]) => ({ value: v, label: l }))} />}
          actions={perms.write && <button className="btn-primary" onClick={() => setEdit({ kind: kind || "facture", label: "", amount_ht: "", vat_rate: 20, entry_date: new Date().toISOString().slice(0, 10), status: "prevu" })}><Plus size={15} /> Écriture</button>}>
          {!rows.length ? <Empty title="Aucune écriture">Enregistrez marchés, bons de commande, avenants, situations, factures, avoirs, paiements et dépenses.</Empty> : (
            <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table">
              <thead><tr><th>Date</th><th>Nature</th><th>Libellé</th><th>Entreprise</th><th className="text-right">HT</th><th className="text-right">TTC</th><th>Échéance</th><th>Statut</th></tr></thead>
              <tbody>{rows.map((e) => (
                <tr key={e.id} className="hover:bg-sunken/50 cursor-pointer" onClick={() => setEdit({ ...e })}>
                  <td>{dateFr(e.entry_date)}</td><td><span className="chip bg-sunken">{FINANCE_KINDS[e.kind]}</span></td><td>{e.label}{e.situation_number ? ` (n°${e.situation_number})` : ""}</td>
                  <td className="text-muted">{company[e.company_id] || "—"}</td><td className="text-right tabular-nums">{eur(e.amount_ht)}</td><td className="text-right tabular-nums">{eur(e.amount_ttc)}</td>
                  <td className={e.due_date && e.status !== "paye" && e.due_date < new Date().toISOString().slice(0, 10) ? "text-danger" : "text-muted"}>{dateFr(e.due_date)}</td>
                  <td><span className={`chip ${e.status === "paye" ? "bg-ok/15 text-ok" : e.status === "annule" ? "bg-sunken text-muted" : "bg-info/15 text-info"}`}>{FIN_STATUS[e.status]}</span></td></tr>))}</tbody></table></div>)}
        </Card>)}
      {tab === "budget" && (
        <Card title="Lignes budgétaires (HT)" pad={false} actions={perms.write && <AsyncButton className="btn-secondary" onClick={async () => { try { await api.post("/api/budget-lines", { project_id: projectId, label: "Nouvelle ligne", initial_amount: 0, current_amount: 0 }); blines.reload(); } catch (e) { toastError(e); } }}><Plus size={15} /> Ligne</AsyncButton>}>
          {!blines.data?.length ? <Empty title="Aucune ligne budgétaire">Sans ligne détaillée, le budget actualisé = budget initial du projet + travaux supplémentaires.</Empty> : (
            <table className="table"><thead><tr><th>Libellé</th><th className="text-right">Initial</th><th className="text-right">Actualisé</th><th className="text-right">Écart</th><th /></tr></thead>
              <tbody>{blines.data.map((b, i) => (
                <tr key={b.id}><td><input className="input py-1" disabled={!perms.write} value={b.label} onChange={(e) => blines.setData(blines.data!.map((x, j) => (j === i ? { ...x, label: e.target.value } : x)))} /></td>
                  <td className="w-36"><NumberInput className="py-1 text-right" disabled={!perms.write} value={b.initial_amount} onChange={(v) => blines.setData(blines.data!.map((x, j) => (j === i ? { ...x, initial_amount: v } : x)))} aria-label="Montant initial" /></td>
                  <td className="w-36"><NumberInput className="py-1 text-right" disabled={!perms.write} value={b.current_amount} onChange={(v) => blines.setData(blines.data!.map((x, j) => (j === i ? { ...x, current_amount: v } : x)))} aria-label="Montant actualisé" /></td>
                  <td className="text-right tabular-nums">{eur((parseNum(b.current_amount) ?? 0) - (parseNum(b.initial_amount) ?? 0), 0)}</td>
                  <td>{perms.write && <AsyncButton className="btn-secondary py-1" onClick={() => saveBudget(b)}>Enregistrer</AsyncButton>}</td></tr>))}</tbody></table>)}
        </Card>)}
      {edit && <EntryModal entry={edit} projectId={projectId} lots={lots.data || []} companies={companies.data || []}
        contracts={(entries.data || []).filter((e) => ["marche", "bon_commande"].includes(e.kind) && e.status !== "annule")} onClose={() => setEdit(null)} onSaved={reload} />}
    </div>
  );
}

export default function Finances() {
  const { projectId, setProjectId, perms, toastError } = useApp();
  const ov = useApi<any[]>("/api/finances/overview");
  return (
    <div>
      <PageHeader title="Budget des travaux" icon={<Wallet size={22} />} subtitle="Marchés, avenants, situations et factures des entreprises."
        actions={projectId && perms.write && <button className="btn-secondary" onClick={async () => { try { const r = await api.call("POST", "/api/reports", { kind: "financier", fmt: "xlsx", project_id: projectId }); await download(r.download_url); } catch (e) { toastError(e); } }}><FileText size={15} /> Rapport financier (Excel)</button>} />
      {!projectId && (
        <Card title="Vue d'ensemble des projets" pad={false}>
          {!ov.data?.length ? <Empty title="Aucun projet" /> : <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table">
            <thead><tr><th>Projet</th><th className="text-right">Budget actualisé</th><th className="text-right">Engagé</th><th className="text-right">Facturé</th><th className="text-right">Payé</th><th className="text-right">Écart</th><th>Alertes</th></tr></thead>
            <tbody>{ov.data.map((p) => <tr key={p.project_id} className="hover:bg-sunken/50 cursor-pointer" onClick={() => setProjectId(p.project_id)}>
              <td className="font-medium">{p.code} – {p.name}</td><td className="text-right tabular-nums">{eur(p.budget_actualise, 0)}</td><td className="text-right tabular-nums">{eur(p.engage, 0)}</td>
              <td className="text-right tabular-nums">{eur(p.facture, 0)}</td><td className="text-right tabular-nums">{eur(p.paye, 0)}</td>
              <td className={`text-right tabular-nums ${p.ecart_pct > 0 ? "text-danger" : "text-muted"}`} title={!p.engage ? "Aucun marché signé : pas encore d'écart à mesurer" : "Engagé comparé au budget actualisé"}>{ecartTxt(p)}</td><td>{p.alerts || ""}</td></tr>)}</tbody></table></div>}
        </Card>)}
      {projectId && <ProjectFinances projectId={projectId} />}
    </div>
  );
}
