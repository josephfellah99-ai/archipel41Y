import { Wallet, Plus, Trash2, FileText, Check, Ban, RotateCcw, Undo2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, download } from "../lib/api";
import { useApi, useApp } from "../lib/app";
import { dateFr, eur, FIN_ATTACHABLE, FIN_STATUS, FINANCE_KINDS, parseNum, toNum } from "../lib/format";
import { AsyncButton, Card, Empty, ErrorBox, Field, Modal, Notice, NumberInput, PageHeader, Select, Spinner, Stat, Tabs } from "../components/ui";
import { confirmer } from "../lib/confirm";
import { RowLink, TableScroll } from "../components/ui";
import { LotChip } from "./Quotes";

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
              <td><RowLink className="font-medium">{c.label}</RowLink>{c.reference ? <span className="text-muted"> · {c.reference}</span> : null}
                <div className="text-muted">{[c.lot, c.company].filter(Boolean).join(" · ") || "—"} · {c.pieces.length} pièce(s) rattachée(s)</div></td>
              <td className="text-right tabular-nums">{eur(c.initial_ht, 0)}</td><td className="text-right tabular-nums">{eur(c.avenants_ht, 0)}</td>
              <td className="text-right tabular-nums font-medium">{eur(c.actualise_ht, 0)}</td><td className="text-right tabular-nums">{eur(c.demande_ht, 0)}</td>
              <td className="text-right tabular-nums">{c.avoirs_ht ? `− ${eur(c.avoirs_ht, 0)}` : "—"}</td><td className="text-right tabular-nums">{eur(c.net_demande_ht, 0)}</td>
              <td className={`text-right tabular-nums ${c.disponible_ht < 0 ? "text-danger" : ""}`}>{eur(c.disponible_ht, 0)}</td>
              <td className="text-right tabular-nums">{eur(c.regle_ttc, 0)}</td><td className="text-right tabular-nums">{eur(c.reste_a_payer_ttc, 0)}</td></tr>)}</tbody></table></div>)}
      </Card>
      {data.unattached.length > 0 && <Card title={`Pièces non rattachées à un marché (${data.unattached.length})`} pad={false}>
        <TableScroll><table className="table text-xs"><tbody>{data.unattached.map((u: any) => <tr key={u.id} className="hover:bg-sunken/50 cursor-pointer" onClick={() => onOpen(u.id)}>
          <td>{dateFr(u.date)}</td><td><span className="chip bg-sunken">{FINANCE_KINDS[u.kind] || u.kind}</span></td><td><RowLink>{u.label}</RowLink></td><td className="text-right tabular-nums">{eur(u.amount_ht)}</td></tr>)}</tbody></table></TableScroll>
      </Card>}
    </div>
  );
}

const PIECE_STATUS: Record<string, [string, string]> = {
  lue: ["Lue, à examiner", "bg-info/15 text-info"], enregistree: ["Enregistrée", "bg-ok/15 text-ok"], ecartee: ["Écartée", "bg-sunken text-muted"] };
const num = (v: any) => (v === null || v === undefined || v === "" ? null : Number(v));
/** Quantité ou taux lus : « 2 », « 2,5 », « 10 » — jamais « 2,000 », qui se lirait deux mille. */
const qte = (v: any) => (num(v) === null ? "—" : Number(v).toLocaleString("fr-FR", { maximumFractionDigits: 3 }));
const niveau = (n: string) => <span className={`chip ${ALERT_TONE[n] || "bg-sunken"}`}>{n === "haute" ? "Haute" : n === "moyenne" ? "Moyenne" : "Info"}</span>;

/** Pièces financières lues ligne par ligne : ventilation par lot, contrôles « à examiner », enregistrement au suivi financier. */
function PiecesLues({ projectId, lots, onOpen, tick }: { projectId: string; lots: any[]; onOpen: (id: string) => void; tick: number }) {
  const [lotId, setLotId] = useState("");
  const list = useApi<any[]>(`/api/analysis/pieces?project_id=${projectId}${lotId ? `&lot_id=${lotId}` : ""}`, [tick]);
  return (
    <Card pad={false} title={<Select className="py-1 w-64" value={lotId} onChange={setLotId} placeholder="Tous les lots" options={lots.map((l) => ({ value: l.id, label: `${l.code} ${l.name}` }))} />}>
      {list.loading && !list.data ? <Spinner /> : !list.data?.length ? <Empty title="Aucune pièce lue">Les factures, situations, marchés et avenants importés (page Devis et marchés) sont lus ligne par ligne et apparaissent ici. Le document original est conservé tel quel.</Empty> : (
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-xs">
          <thead><tr><th>Date</th><th>Pièce</th><th>Répartition par lot (HT)</th><th className="text-right">HT lu</th><th>À examiner</th><th>Statut</th></tr></thead>
          <tbody>{list.data.map((p) => <tr key={p.id} className="hover:bg-sunken/50 cursor-pointer" onClick={() => onOpen(p.id)}>
            <td>{dateFr(p.date)}</td>
            <td><RowLink className="font-medium">{p.label}</RowLink><div className="text-muted">{p.company || "Émetteur non identifié"}{p.document ? ` · ${p.document.name}` : ""}</div></td>
            <td><div className="flex flex-wrap gap-1">{p.ventilation.par_lot.map((v: any) => <span key={v.lot_id} className="chip bg-sunken">{v.lot.split(" ").slice(0, 2).join(" ")} · {eur(num(v.ht), 0)}</span>)}
              {p.ventilation.non_ventile && <span className="chip bg-warn/15 text-warn">{p.ventilation.non_ventile.lignes.length} ligne(s) sans lot</span>}
              {p.ventilation.sans_lot && <span className="chip bg-sunken" title="Lignes déclarées « sans lot » lors de la validation du classement : enregistrées dans une écriture à part, sans lot">Sans lot (confirmé) · {eur(num(p.ventilation.sans_lot.ht), 0)}</span>}</div></td>
            <td className="text-right tabular-nums">{eur(num(p.declared_ht))}</td>
            <td>{p.compteurs.alertes ? <span className={`chip ${p.compteurs.hautes ? ALERT_TONE.haute : ALERT_TONE.moyenne}`}>{p.compteurs.alertes} point(s){p.compteurs.hautes ? ` dont ${p.compteurs.hautes} haut(s)` : ""}</span> : <span className="text-muted">—</span>}</td>
            <td><span className={`chip ${PIECE_STATUS[p.status]?.[1]}`}>{PIECE_STATUS[p.status]?.[0] || p.status}</span></td></tr>)}</tbody></table></div>)}
      <div className="p-3 text-mini text-muted">Les écarts sont des points à examiner avec les pièces justificatives et les conditions du marché : aucun n'est une conclusion.</div>
    </Card>
  );
}

function PieceModal({ id, lots, onClose, onChanged }: { id: string; lots: any[]; onClose: () => void; onChanged: () => void }) {
  const { perms, toast, toastError } = useApp();
  const p = useApi<any>(`/api/analysis/pieces/${id}`);
  const [ask, setAsk] = useState<null | "ecarter" | "retablir" | "annuler" | "doublon">(null);
  const [motif, setMotif] = useState("");
  const lotMap = Object.fromEntries(lots.map((l) => [l.id, l]));
  const d = p.data;
  const changed = () => { p.reload(); onChanged(); };
  const lineAction = async (ln: any, action: string, lot_id?: string) => {
    try { await api.call("POST", `/api/analysis/pieces/lignes/${ln.id}/lot`, { action, lot_id: lot_id || null, version: ln.version }); changed(); } catch (e) { toastError(e); }
  };
  const record = async (motif_doublon?: string) => {
    try {
      const r = await api.call("POST", `/api/analysis/pieces/${id}/enregistrer`, { version: d.version, motif_doublon: motif_doublon || null });
      toast(`${r.entries.length} écriture(s) créée(s) dans le suivi financier${r.entries.length > 1 ? " : une par lot" : ""}.`); setAsk(null); setMotif(""); changed();
    } catch (e) { toastError(e); }
  };
  const withMotif = async () => {
    if (ask === "doublon") return record(motif);
    const path = ask === "annuler" ? "annuler-enregistrement" : ask;
    try { await api.call("POST", `/api/analysis/pieces/${id}/${path}`, { motif }); toast(ask === "annuler" ? "Enregistrement annulé : les écritures sont retirées du suivi financier." : ask === "ecarter" ? "Pièce écartée : le motif est consigné." : "Pièce rétablie."); setAsk(null); setMotif(""); changed(); } catch (e) { toastError(e); }
  };
  const editable = perms.write && d?.status === "lue";
  const ASK_TITLE = { ecarter: "Écarter la pièce", retablir: "Rétablir la pièce", annuler: "Annuler l'enregistrement", doublon: "Enregistrer malgré le doublon probable" };
  return (
    <Modal open wide onClose={onClose} title={d ? `${d.label}${d.company ? ` – ${d.company}` : ""}` : "Pièce lue"} footer={d && <>
      {perms.write && d.status === "lue" && <button className="btn-ghost text-danger mr-auto" onClick={() => setAsk("ecarter")}><Ban size={15} /> Écarter</button>}
      {perms.write && d.status === "ecartee" && <button className="btn-ghost mr-auto" onClick={() => setAsk("retablir")}><RotateCcw size={15} /> Rétablir</button>}
      {perms.write && d.status === "enregistree" && <button className="btn-ghost mr-auto" onClick={() => setAsk("annuler")}><Undo2 size={15} /> Annuler l'enregistrement</button>}
      <button className="btn-secondary" onClick={onClose}>Fermer</button>
      {editable && <AsyncButton disabled={!d.ventilation.complete} title={d.ventilation.complete ? "" : "Rattachez d'abord chaque ligne à son lot"}
        onClick={() => (d.doublon_de?.length ? setAsk("doublon") : record())}>Enregistrer dans le suivi financier</AsyncButton>}</>}>
      {!d ? (p.error ? <ErrorBox error={p.error} /> : <Spinner />) : <div className="space-y-5">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className={`chip ${PIECE_STATUS[d.status]?.[1]}`}>{PIECE_STATUS[d.status]?.[0]}</span>
          <span className="chip bg-sunken">{d.kind_label}</span>
          {d.reference && <span className="text-muted">Réf. {d.reference}</span>}{d.date && <span className="text-muted">· {dateFr(d.date)}</span>}
          <span className="text-muted">· HT {eur(num(d.declared_ht))} · TVA {eur(num(d.declared_tva))} · TTC {eur(num(d.declared_ttc))} (lus sur la pièce)</span>
          {d.document && <Link className="text-sage ml-auto" to={`/documents?doc=${d.document.id}`}>Document original conservé : {d.document.name} →</Link>}
        </div>
        {(d.lecture?.avertissements || []).length > 0 && <Notice tone="warn"><ul className="list-disc pl-4">{d.lecture.avertissements.map((w: string, i: number) => <li key={i}>{w}</li>)}</ul></Notice>}
        <Notice>Base de comparaison : {d.base_contractuelle === "marche" ? "marché et avenants enregistrés de l'entreprise." : d.base_contractuelle === "devis" ? "aucun marché enregistré : comparaison indicative avec le devis de l'entreprise." : "aucune pièce contractuelle de l'entreprise : prix et quantités ne sont pas comparés."}</Notice>

        <Card title={`Lignes lues (${d.lignes.length})`} pad={false}><div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-xs">
          <thead><tr><th>N°</th><th className="min-w-[200px]">Désignation</th><th className="text-right">Qté</th><th className="text-right">PU HT</th><th className="text-right">Total HT</th><th className="text-right">TVA</th><th>Lot</th><th>Pièce contractuelle</th></tr></thead>
          <tbody>{d.lignes.map((ln: any) => { const c = ln.classification || {}; return <tr key={ln.id} className={ln.alertes.length ? "bg-warn/5" : ""}>
            <td className="tabular-nums">{ln.position + 1}</td>
            <td>{ln.designation}<div className="text-micro text-muted">{ln.code ? `${ln.code} · ` : ""}page {ln.page || "—"}{ln.alertes.length ? ` · ${ln.alertes.length} point(s) à examiner` : ""}</div></td>
            <td className="text-right tabular-nums whitespace-nowrap">{qte(ln.quantity)} {ln.unit || ""}</td><td className="text-right tabular-nums">{eur(num(ln.unit_price))}</td>
            <td className="text-right tabular-nums">{eur(num(ln.total_ht))}</td><td className="text-right tabular-nums">{ln.vat_rate ? <span className="whitespace-nowrap">{qte(ln.vat_rate)} %</span> : "—"}</td>
            <td className="min-w-[170px]"><LotChip l={{ ...ln, lot_classification: c }} lots={lotMap} />
              {editable && <div className="flex items-center gap-1 mt-1">
                {c.statut === "a_valider" && c.proposition?.lot_id && <button className="btn-secondary py-0.5 px-2" onClick={() => lineAction(ln, "accepter")}><Check size={13} /> Lot {c.proposition.code}</button>}
                <Select className="py-0.5 text-xs w-28" value="" onChange={(v) => v && lineAction(ln, "corriger", v)} placeholder="Corriger…" aria-label={`Lot de la ligne ${ln.position + 1}`}
                  options={lots.map((l) => ({ value: l.id, label: `${l.code} ${l.name}` }))} />
                {c.validation && <button className="btn-ghost py-0.5 px-1" title="Annuler la dernière décision" aria-label="Annuler la dernière décision" onClick={() => lineAction(ln, "annuler")}><Undo2 size={13} /></button>}
              </div>}</td>
            <td className="min-w-[150px]">{ln.globale ? <span className="text-muted">Avancement global : non rapproché poste par poste</span> : ln.contrat ? <span title={ln.contrat.designation}>{ln.contrat.piece}<div className="text-micro text-muted">poste {ln.contrat.code || "—"} · {qte(ln.contrat.quantity)} × {eur(num(ln.contrat.unit_price))}</div></span>
              : d.base_contractuelle === "aucun" ? <span className="text-muted">—</span> : <span className="chip bg-warn/15 text-warn">Absente des pièces contractuelles</span>}</td></tr>; })}</tbody></table></div></Card>

        <Card title="Répartition par lot" pad={false}><table className="table text-xs">
          <thead><tr><th>Lot</th><th>Lignes</th><th className="text-right">HT</th><th className="text-right">TVA</th><th className="text-right">TTC</th></tr></thead>
          <tbody>{d.ventilation.par_lot.map((v: any) => <tr key={v.lot_id}><td>{v.lot}</td><td>{v.lignes.map((i: number) => i + 1).join(", ")}</td>
            <td className="text-right tabular-nums">{eur(num(v.ht))}</td><td className="text-right tabular-nums">{eur(num(v.tva))}</td><td className="text-right tabular-nums">{eur(num(v.ttc))}</td></tr>)}
            {d.ventilation.sans_lot && <tr data-testid="ventilation-sans-lot"><td>Sans lot (confirmé)</td><td>{d.ventilation.sans_lot.lignes.map((i: number) => i + 1).join(", ")}</td>
              <td className="text-right tabular-nums">{eur(num(d.ventilation.sans_lot.ht))}</td><td className="text-right tabular-nums">{eur(num(d.ventilation.sans_lot.tva))}</td><td className="text-right tabular-nums">{eur(num(d.ventilation.sans_lot.ttc))}</td></tr>}
            {d.ventilation.non_ventile && <tr className="text-warn"><td>Sans lot (à rattacher)</td><td>{d.ventilation.non_ventile.lignes.map((i: number) => i + 1).join(", ")}</td><td className="text-right tabular-nums">{eur(num(d.ventilation.non_ventile.ht))}</td><td /><td /></tr>}</tbody></table>
          <div className="p-3 text-mini text-muted">{d.ventilation.multi_lots ? "La pièce couvre plusieurs lots : elle sera enregistrée en une écriture par lot, jamais en entier sur un seul." : "Montants calculés ligne par ligne (quantité × prix unitaire lus), TVA au taux de chaque ligne, arrondis au centime."}
            {d.ventilation.sans_lot ? " Les lignes déclarées sans lot forment une écriture à part, sans lot : leur montant n'est versé dans aucun lot." : ""}</div></Card>

        <Card title={`Points à examiner (${d.alertes.length})`} pad={false}>
          {!d.alertes.length ? <div className="p-4 text-sm text-ok">Aucun écart relevé par les contrôles (calculs, TVA, pièces contractuelles, situations, retenue, doublons).</div> : (
            <table className="table text-xs"><thead><tr><th>Niveau</th><th className="min-w-[320px]">Constat</th><th>Action proposée</th><th>Source</th></tr></thead>
              <tbody>{d.alertes.map((a: any, i: number) => <tr key={i}><td>{niveau(a.niveau)}</td><td>{a.message}</td><td>{a.action || "—"}</td>
                <td className="text-muted whitespace-nowrap">{[a.lignes.length ? `ligne(s) ${a.lignes.map((x: number) => x + 1).join(", ")}` : "", a.source?.page ? `p. ${a.source.page}` : "", a.source?.piece || ""].filter(Boolean).join(" · ") || "—"}</td></tr>)}</tbody></table>)}
        </Card>
        {d.status === "enregistree" && <div className="text-xs text-muted">Enregistrée le {dateFr(d.recorded_at)} : {d.entries.length} écriture(s) dans le suivi financier (onglet Écritures).</div>}
      </div>}
      <Modal open={!!ask} top onClose={() => setAsk(null)} title={ask ? ASK_TITLE[ask] : ""} footer={<>
        <button className="btn-secondary" onClick={() => setAsk(null)}>Annuler</button>
        <AsyncButton disabled={ask !== "retablir" && !motif.trim()} onClick={withMotif}>{ask === "doublon" ? "Enregistrer" : ask ? ASK_TITLE[ask].split(" ")[0] : ""}</AsyncButton></>}>
        {ask === "doublon" && <Notice tone="warn">Cette pièce ressemble à une pièce déjà lue. Si c'est un second envoi, écartez-la plutôt. Sinon, dites pourquoi elle est distincte.</Notice>}
        <Field label="Motif" required={ask !== "retablir"}><textarea autoFocus className="input" value={motif} onChange={(e) => setMotif(e.target.value)} /></Field>
      </Modal>
    </Modal>
  );
}

/** Chaîne du lot : offre → marché → avenants → situations → factures → solde, poste par poste. */
function ChaineLot({ projectId, lots }: { projectId: string; lots: any[] }) {
  const [lotId, setLotId] = useState("");
  const ch = useApi<any>(lotId ? `/api/analysis/chaine?project_id=${projectId}&lot_id=${lotId}` : null);
  return (
    <div className="space-y-6">
      <Card title={<Select className="py-1 w-72" value={lotId} onChange={setLotId} placeholder="Choisir un lot…" options={lots.map((l) => ({ value: l.id, label: `${l.code} ${l.name}` }))} />}>
        <div className="text-xs text-muted">Pour chaque entreprise du lot : l'offre retenue, le marché, les avenants, les situations et factures lues, et ce qui reste à facturer poste par poste. Seules les lignes rattachées au lot sont comptées.</div>
      </Card>
      {lotId && (ch.loading && !ch.data ? <Spinner /> : ch.error ? <ErrorBox error={ch.error} /> : !ch.data?.entreprises?.length ? <Empty title="Aucune pièce pour ce lot">Aucune pièce financière ou contractuelle lue ne porte sur ce lot.</Empty> :
        ch.data.entreprises.map((e: any) => { const t = e.totaux; return <Card key={e.company_id || e.company} title={e.company || "Émetteur non identifié"} pad={false}>
          <div className="grid grid-cols-2 md:grid-cols-3 2xl:grid-cols-6 gap-3 p-4">
            <Stat label="Offre retenue" value={eur(num(t.offre_ht), 0)} hint={e.etapes[0].pieces[0] || "aucune"} />
            <Stat label="Marché" value={eur(num(t.marche_ht), 0)} />
            <Stat label="Avenants" value={eur(num(t.avenants_ht), 0)} hint={`actualisé ${eur(num(t.actualise_ht), 0)}`} />
            <Stat label="Demandé net" value={eur(num(t.net_demande_ht), 0)} hint={[num(t.avoirs_ht) ? `avoirs − ${eur(num(t.avoirs_ht), 0)}` : "", t.avancement_pct !== null && t.avancement_pct !== undefined ? `marché consommé à ${qte(t.avancement_pct)} %` : ""].filter(Boolean).join(" · ") || undefined} />
            <Stat label="Hors pièces contractuelles" value={eur(num(t.hors_contrat_ht), 0)} />
            <Stat label="Solde du marché à facturer" value={t.solde_ht === null ? "—" : eur(num(t.solde_ht), 0)} />
          </div>
          {e.notes.length > 0 && <div className="px-4 pb-3"><Notice tone="warn"><ul className="list-disc pl-4">{e.notes.map((n: string, i: number) => <li key={i}>{n}</li>)}</ul></Notice></div>}
          <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-xs">
            <thead><tr><th>Poste</th><th className="min-w-[220px]">Désignation</th><th className="text-right">Offre</th><th className="text-right">Marché</th><th className="text-right">Avenants</th><th className="text-right">Facturé</th><th className="text-right">Reste</th></tr></thead>
            <tbody>{e.postes.map((r: any, i: number) => <tr key={i} className={r.origine === "hors_contrat" ? "bg-warn/5" : ""}>
              <td className="tabular-nums">{r.code || "—"}</td>
              <td>{r.designation}{r.origine !== "marche" && <span className={`chip ml-2 ${r.origine === "hors_contrat" ? "bg-warn/15 text-warn" : "bg-info/15 text-info"}`}>{r.origine === "avenant" ? "avenant" : "hors pièces contractuelles"}</span>}</td>
              <td className="text-right tabular-nums">{r.offre ? eur(num(r.offre.total_ht)) : "—"}</td><td className="text-right tabular-nums">{r.marche ? eur(num(r.marche.total_ht)) : "—"}</td>
              <td className="text-right tabular-nums">{num(r.avenants) ? eur(num(r.avenants)) : "—"}</td><td className="text-right tabular-nums">{eur(num(r.facture_ht))}</td>
              <td className="text-right tabular-nums">{r.reste_ht === null ? "—" : eur(num(r.reste_ht))}</td></tr>)}</tbody></table></div>
          <div className="p-3 text-mini text-muted">Étapes : {e.etapes.map((s: any) => `${s.libelle} (${s.pieces.length})`).join(" → ")}. Une situation à l'avancement global n'est pas détaillée par poste.</div>
        </Card>; }))}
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
  const [piece, setPiece] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  // montants budgétaires en cours de saisie, par ligne : un enregistrement (et le rechargement qui suit) ne remplace
  // que la ligne enregistrée, jamais les saisies non enregistrées des autres lignes
  const [bdraft, setBdraft] = useState<Record<string, any>>({});
  const editLine = (id: string, k: string, v: any) => setBdraft((d) => ({ ...d, [id]: { ...(d[id] || {}), [k]: v } }));
  const pieces = useApi<any[]>(`/api/analysis/pieces?project_id=${projectId}`);
  const control = useApi<any>(`/api/finances/control?project_id=${projectId}`);
  const reload = () => { s.reload(); entries.reload(); blines.reload(); control.reload(); pieces.reload(); setTick((t) => t + 1); };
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
      setBdraft((d) => { const n = { ...d }; delete n[b.id]; return n; });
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
        { id: "pieces", label: `Pièces lues (${pieces.data?.length || 0})` }, { id: "chaine", label: "Chaîne du lot" },
        { id: "ecritures", label: `Écritures (${entries.data?.length || 0})` }, { id: "budget", label: "Budget" }]} />
      {tab === "pieces" && <PiecesLues tick={tick} projectId={projectId} lots={lots.data || []} onOpen={setPiece} />}
      {tab === "chaine" && <ChaineLot projectId={projectId} lots={lots.data || []} />}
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
                  <td>{dateFr(e.entry_date)}</td><td><span className="chip bg-sunken">{FINANCE_KINDS[e.kind]}</span></td><td><RowLink>{e.label}{e.situation_number ? ` (n°${e.situation_number})` : ""}</RowLink></td>
                  <td className="text-muted">{company[e.company_id] || "—"}</td><td className="text-right tabular-nums">{eur(e.amount_ht)}</td><td className="text-right tabular-nums">{eur(e.amount_ttc)}</td>
                  <td className={e.due_date && e.status !== "paye" && e.due_date < new Date().toISOString().slice(0, 10) ? "text-danger" : "text-muted"}>{dateFr(e.due_date)}</td>
                  <td><span className={`chip ${e.status === "paye" ? "bg-ok/15 text-ok" : e.status === "annule" ? "bg-sunken text-muted" : "bg-info/15 text-info"}`}>{FIN_STATUS[e.status]}</span></td></tr>))}</tbody></table></div>)}
        </Card>)}
      {tab === "budget" && (
        <Card title="Lignes budgétaires (HT)" pad={false} actions={perms.write && <AsyncButton className="btn-secondary" onClick={async () => { try { await api.post("/api/budget-lines", { project_id: projectId, label: "Nouvelle ligne", initial_amount: 0, current_amount: 0 }); blines.reload(); } catch (e) { toastError(e); } }}><Plus size={15} /> Ligne</AsyncButton>}>
          {!blines.data?.length ? <Empty title="Aucune ligne budgétaire">Sans ligne détaillée, le budget actualisé = budget initial du projet + travaux supplémentaires.</Empty> : (
            <table className="table"><thead><tr><th>Libellé</th><th className="text-right">Initial</th><th className="text-right">Actualisé</th><th className="text-right">Écart</th><th /></tr></thead>
              <tbody>{blines.data.map((b0) => { const b = { ...b0, ...(bdraft[b0.id] || {}) }; return (
                <tr key={b.id}><td><input className="input py-1" disabled={!perms.write} value={b.label} onChange={(e) => editLine(b.id, "label", e.target.value)} aria-label="Libellé" /></td>
                  <td className="w-36"><NumberInput className="py-1 text-right" disabled={!perms.write} value={b.initial_amount} onChange={(v) => editLine(b.id, "initial_amount", v)} aria-label="Montant initial" /></td>
                  <td className="w-36"><NumberInput className="py-1 text-right" disabled={!perms.write} value={b.current_amount} onChange={(v) => editLine(b.id, "current_amount", v)} aria-label="Montant actualisé" /></td>
                  <td className="text-right tabular-nums">{eur((parseNum(b.current_amount) ?? 0) - (parseNum(b.initial_amount) ?? 0), 0)}</td>
                  <td>{perms.write && <AsyncButton className="btn-secondary py-1" onClick={() => saveBudget(b)}>Enregistrer</AsyncButton>}</td></tr>); })}</tbody></table>)}
        </Card>)}
      {piece && <PieceModal id={piece} lots={lots.data || []} onClose={() => setPiece(null)} onChanged={reload} />}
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
              <td className="font-medium"><RowLink label={`Choisir le projet ${p.code} – ${p.name}`}>{p.code} – {p.name}</RowLink></td><td className="text-right tabular-nums">{eur(p.budget_actualise, 0)}</td><td className="text-right tabular-nums">{eur(p.engage, 0)}</td>
              <td className="text-right tabular-nums">{eur(p.facture, 0)}</td><td className="text-right tabular-nums">{eur(p.paye, 0)}</td>
              <td className={`text-right tabular-nums ${p.ecart_pct > 0 ? "text-danger" : "text-muted"}`} title={!p.engage ? "Aucun marché signé : pas encore d'écart à mesurer" : "Engagé comparé au budget actualisé"}>{ecartTxt(p)}</td><td>{p.alerts || ""}</td></tr>)}</tbody></table></div>}
        </Card>)}
      {/* clé = projet : onglet, lots choisis (« Pièces lues », « Chaîne du lot ») et brouillons repartent à neuf au changement de projet */}
      {projectId && <ProjectFinances key={projectId} projectId={projectId} />}
    </div>
  );
}
