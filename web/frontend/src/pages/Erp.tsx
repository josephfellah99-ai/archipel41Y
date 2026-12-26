/**
 * ERP d'agence : honoraires et facturation, temps passés, charge, pilotage économique, commercial.
 * Tout se rattache à l'opération (projet) ; les montants sont calculés par le serveur (jamais par l'IA) ;
 * les décisions qui engagent (signature, émission, avoir, validation des temps) sont réservées aux personnes habilitées.
 */
import { FileDown, Plus, Trash2, Send, CheckCircle2, XCircle, Receipt, Wand2, Timer, LineChart, Handshake, ArrowRight, AlertTriangle } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, download } from "../lib/api";
import { canModule, useApi, useApp } from "../lib/app";
import { dateFr, eur } from "../lib/format";
import { MenuPlus } from "../components/MenuPlus";
import { AsyncButton, Card, Empty, ErrorBox, Field, Markdown, Modal, Notice, NumberInput, PageHeader, Select, Spinner, Stat, Tabs } from "../components/ui";
import { confirmer } from "../lib/confirm";
import { RowLink, TableScroll } from "../components/ui";

const today = () => new Date().toISOString().slice(0, 10);
const h = (v: any) => (v == null ? "—" : `${Number(v).toLocaleString("fr-FR", { maximumFractionDigits: 1 })} h`);
const money = (v: any) => (v == null ? "—" : eur(Number(v)));
/** Somme qui reste inconnue (null) dès qu'une composante l'est : une donnée manquante n'est jamais comptée pour zéro. */
const sumKnown = (...vals: any[]) => (vals.some((v) => v == null) ? null : vals.reduce((a, b) => a + Number(b), 0));
const Chip = ({ cls = "bg-sunken", children }: any) => <span className={`chip text-xs ${cls}`}>{children}</span>;
const CONTRACT_TONE: Record<string, string> = { brouillon: "bg-sunken text-muted", signe: "bg-ok/15 text-ok", solde: "bg-forest/15 text-forest", resilie: "bg-danger/15 text-danger" };
const INV_TONE: Record<string, string> = { brouillon: "bg-sunken text-muted", emise: "bg-info/15 text-info", payee_partiellement: "bg-warn/15 text-warn", payee: "bg-ok/15 text-ok", annulee: "bg-danger/10 text-danger" };
const LEVEL_TONE: Record<string, string> = { urgent: "bg-danger/15 text-danger", action: "bg-warn/15 text-warn" };

function useFeesSettings() { return useApi<any>("/api/fees/settings").data; }
function monday(d = new Date()) { const x = new Date(d); const k = (x.getDay() + 6) % 7; x.setDate(x.getDate() - k); return x.toISOString().slice(0, 10); }
function addDays(iso: string, n: number) { const d = new Date(iso + "T12:00:00"); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10); }

// ============================================================================================== HONORAIRES (fiche opération)
function LinesEditor({ lines, setLines, phases, parties, allowNegative = false, withParty = true, withKind = false }: any) {
  const upd = (i: number, k: string, v: any) => setLines(lines.map((l: any, j: number) => (j === i ? { ...l, [k]: v } : l)));
  const total = lines.reduce((s: number, l: any) => s + (Number(String(l.amount_ht ?? "").replace(/\s/g, "").replace(",", ".")) || 0), 0);
  return (
    <div>
      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-sm"><thead><tr><th>Phase</th>{withParty && <th>Intervenant</th>}{withKind && <th>Nature</th>}<th>Libellé</th><th>Montant HT</th><th /></tr></thead>
        <tbody>{lines.map((l: any, i: number) => <tr key={i}>
          <td className="w-36"><Select value={l.phase_code || ""} onChange={(v) => upd(i, "phase_code", v)} placeholder="—" options={phases.map((p: any) => ({ value: p.code, label: `${p.code} – ${p.label}` }))} aria-label="Phase" /></td>
          {withParty && <td className="w-48"><Select value={l.party_id || ""} onChange={(v) => upd(i, "party_id", v)} placeholder="Notre agence" options={parties.map((p: any) => ({ value: p.id, label: p.name }))} aria-label="Intervenant" /></td>}
          {withKind && <td className="w-40"><Select value={l.kind || "base"} onChange={(v) => upd(i, "kind", v)} options={[{ value: "base", label: "Mission de base" }, { value: "complementaire", label: "Complémentaire" }]} aria-label="Nature" /></td>}
          <td><input className="input" value={l.label || ""} onChange={(e) => upd(i, "label", e.target.value)} aria-label="Libellé" /></td>
          <td className="w-40"><input className="input text-right" inputMode="decimal" value={l.amount_ht ?? ""} onChange={(e) => upd(i, "amount_ht", e.target.value)} aria-label="Montant HT" placeholder={allowNegative ? "± montant" : ""} /></td>
          <td><button className="btn-delete" onClick={() => setLines(lines.filter((_: any, j: number) => j !== i))} aria-label="Retirer la ligne"><Trash2 size={14} /></button></td></tr>)}</tbody></table></div>
      <div className="flex items-center gap-3 mt-2"><button className="btn-secondary py-1" onClick={() => setLines([...lines, { phase_code: "", party_id: "", label: "", amount_ht: "" }])}><Plus size={13} /> Ligne</button>
        <span className="ml-auto text-sm">Total : <b className="tabular-nums">{eur(total)}</b> HT</span></div>
    </div>
  );
}

function ContractModal({ initial, data, onClose, onSaved }: any) {
  const { toastError } = useApp();
  const st = useFeesSettings();
  const docs = useApi<any[]>(`/api/documents?project_id=${data.project.id}`);
  const [f, setF] = useState<any>({ title: "Contrat de maîtrise d'œuvre", mode: "forfait", vat_rate: 20, ...initial, lines: initial.lines || [] });
  const save = async () => {
    try {
      const body = { ...f, project_id: data.project.id, lines: f.lines.map((l: any) => ({ phase_code: l.phase_code || null, party_id: l.party_id || null, kind: l.kind || "base", label: l.label || null, amount_ht: l.amount_ht })) };
      if (f.id) await api.call("PUT", `/api/fee-contracts/${f.id}`, body); else await api.call("POST", "/api/fee-contracts", body);
      onSaved(); onClose();
    } catch (e) { toastError(e); }
  };
  return (
    <Modal open onClose={onClose} title={f.id ? "Modifier le contrat (brouillon)" : "Nouveau contrat d'honoraires"} wide footer={<><button className="btn-secondary" onClick={onClose}>Annuler</button><AsyncButton onClick={save}>Enregistrer le brouillon</AsyncButton></>}>
      <div className="grid sm:grid-cols-3 gap-3 mb-4">
        <Field label="Intitulé" className="sm:col-span-2"><input className="input" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
        <Field label="Référence"><input className="input" value={f.reference || ""} onChange={(e) => setF({ ...f, reference: e.target.value })} /></Field>
        <Field label="Mode de rémunération"><Select value={f.mode} onChange={(v) => setF({ ...f, mode: v })} options={Object.entries(st?.modes || {}).map(([value, label]: any) => ({ value, label }))} /></Field>
        <Field label="Coût des travaux (base)"><NumberInput min={0} suffix="€ HT" value={f.works_amount_ht ?? ""} onChange={(v) => setF({ ...f, works_amount_ht: v })} /></Field>
        <Field label="Taux"><NumberInput min={0} max={100} suffix="%" value={f.rate_percent ?? ""} onChange={(v) => setF({ ...f, rate_percent: v })} /></Field>
        <Field label="TVA"><NumberInput min={0} max={30} suffix="%" value={f.vat_rate} onChange={(v) => setF({ ...f, vat_rate: v })} /></Field>
        <Field label="Délai de paiement (jours)"><NumberInput integer min={0} max={120} value={f.payment_days ?? st?.payment_days ?? 30} onChange={(v) => setF({ ...f, payment_days: v })} /></Field>
        <Field label="Contrat signé (document)"><Select value={f.document_id || ""} onChange={(v) => setF({ ...f, document_id: v })} placeholder="—" options={(docs.data || []).map((d) => ({ value: d.id, label: d.name }))} /></Field>
      </div>
      {f.mode === "pourcentage" && f.works_amount_ht && f.rate_percent && <Notice tone="info">Montant indicatif : {eur(Number(String(f.works_amount_ht).replace(/\s/g, "").replace(",", ".")) * Number(String(f.rate_percent).replace(",", ".")) / 100)} HT — la ventilation ci-dessous fait foi.</Notice>}
      <h3 className="font-medium mt-3 mb-2">Ventilation par phase et par intervenant (cotraitance)</h3>
      <LinesEditor lines={f.lines} setLines={(l: any) => setF({ ...f, lines: l })} phases={data.phases} parties={data.parties} withKind />
      <p className="text-mini text-muted mt-2">À la signature, le montant initial et sa ventilation sont figés : toute évolution passera par un avenant.</p>
    </Modal>
  );
}

function ProposeFromDocument({ data, onUse, onClose }: any) {
  const { toastError } = useApp();
  const docs = useApi<any[]>(`/api/documents?project_id=${data.project.id}`);
  const [doc, setDoc] = useState("");
  const [res, setRes] = useState<any>(null);
  return (
    <Modal open onClose={onClose} title="Lire un contrat ou un avenant (proposition)" wide footer={<><button className="btn-secondary" onClick={onClose}>Fermer</button>
      {res?.lines?.length > 0 && <button className="btn-primary" onClick={() => onUse(res)}>Reprendre dans un contrat (brouillon)</button>}</>}>
      <div className="flex gap-2"><Select className="flex-1" value={doc} onChange={setDoc} placeholder="Document de l'opération…" options={(docs.data || []).map((d) => ({ value: d.id, label: d.name }))} aria-label="Document à lire" />
        <AsyncButton disabled={!doc} onClick={async () => { try { setRes(await api.call("POST", "/api/fee-contracts/propose", { document_id: doc })); } catch (e) { toastError(e); } }}><Wand2 size={14} /> Lire</AsyncButton></div>
      {res && <div className="mt-4 space-y-3 text-sm">
        <Notice tone="info">{res.notice}</Notice>
        {res.warnings.map((w: string) => <Notice key={w} tone="warn">{w}</Notice>)}
        <TableScroll><table className="table"><thead><tr><th>Élément</th><th>Valeur lue</th><th>Extrait du document</th></tr></thead><tbody>
          {res.lines.map((l: any) => <tr key={l.phase_code}><td>Phase {l.phase_code}</td><td className="tabular-nums">{eur(l.amount_ht)}</td><td className="text-xs text-muted">« {l.excerpt} »</td></tr>)}
          {["total", "rate_percent", "works_amount"].map((k) => res[k] && <tr key={k}><td>{({ total: "Total", rate_percent: "Taux", works_amount: "Coût des travaux" } as any)[k]}</td>
            <td className="tabular-nums">{k === "rate_percent" ? `${String(res[k].value).replace(".", ",")} %` : eur(res[k].value)}</td><td className="text-xs text-muted">« {res[k].excerpt} »</td></tr>)}</tbody></table></TableScroll>
      </div>}
    </Modal>
  );
}

export function FeesPanel({ projectId }: { projectId: string }) {
  const { perms, toast, toastError } = useApp();
  const nav = useNavigate();
  const { data, error, reload } = useApi<any>(`/api/projects/${projectId}/fees`);
  const st = useFeesSettings();
  const [contract, setContract] = useState<any>(null);
  const [amend, setAmend] = useState<any>(null);
  const [plan, setPlan] = useState<any>(null);
  const [invoice, setInvoice] = useState<any>(null);
  const [pay, setPay] = useState<any>(null);
  const [credit, setCredit] = useState<any>(null);
  const [cost, setCost] = useState<any>(null);
  const [read, setRead] = useState(false);
  const [sign, setSign] = useState<any>(null);
  const decide = perms.admin || canModule(perms, "honoraires", "full");
  const write = canModule(perms, "honoraires", "write");
  if (error) return <ErrorBox error={error} />;
  if (!data) return <Spinner />;
  const s = data.summary;
  const call = async (fn: () => Promise<any>, ok?: string) => { try { const r = await fn(); if (ok) toast(ok); (r?.warnings || []).forEach((w: string) => toast(w, "error")); reload(); return r; } catch (e) { toastError(e); reload(); /* données à jour (ex. conflit) ; une fenêtre ouverte garde sa saisie */ } };
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
        <Stat label="Honoraires actuels" value={money(s.actuel_ht)} hint={`initial ${money(s.initial_ht)} · avenants ${money(s.avenants_ht)}`} />
        <Stat label="Part de l'agence" value={money(s.agence_ht)} tone="sage" />
        <Stat label="Facturé HT" value={money(s.facture_ht)} tone="info" />
        <Stat label="Encaissé TTC" value={money(s.encaisse_ttc)} tone="ok" />
        <Stat label="Reste à facturer HT" value={money(s.reste_a_facturer_ht)} tone="warn" />
        <Stat label="Créances TTC" value={money(s.creances_ttc)} tone={s.factures_en_retard.length ? "danger" : "forest"} hint={s.factures_en_retard.length ? `${s.factures_en_retard.length} facture(s) échue(s)` : undefined} />
      </div>
      {data.legacy_note && <Notice tone="warn">{data.legacy_note} ({data.legacy_entries.length} écriture(s))</Notice>}
      {s.facturation_en_retard.length > 0 && <Notice tone="warn">Échéances de facturation dépassées : {s.facturation_en_retard.map((b: any) => `${b.label} (${dateFr(b.planned_date)})`).join(" ; ")}.</Notice>}
      <Card title="Contrats d'honoraires" actions={write && <div className="flex gap-2">
        <button className="btn-primary py-1" onClick={() => setContract({ client_id: data.project.client_id })}><Plus size={13} /> Contrat</button>
        <MenuPlus className="py-1" testId="fees-plus" items={[{ label: "Lire un contrat (proposition tirée du document)", icon: <Wand2 size={13} />, onSelect: () => setRead(true) }]} /></div>}>
        {!data.contracts.length ? <Empty title="Aucun contrat">Créez le contrat de maîtrise d'œuvre et ventilez-le par phase : il alimente l'échéancier, la facturation et le pilotage.</Empty> :
          data.contracts.map((c: any) => <div key={c.id} className="border border-line rounded-lg p-4 mb-4">
            <div className="flex flex-wrap items-center gap-2 mb-2"><b>{c.title}</b>{c.reference && <span className="text-xs text-muted">réf. {c.reference}</span>}
              <Chip cls={CONTRACT_TONE[c.status]}>{c.status === "signe" ? `Signé le ${dateFr(c.signed_at)}` : c.status}</Chip><Chip>{c.mode_label}</Chip>
              <span className="ml-auto text-sm">Initial <b>{money(c.initial_ht)}</b> · avenants <b>{money(c.avenants_ht)}</b> · actuel <b>{money(c.actuel_ht)}</b> HT</span></div>
            <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-sm"><thead><tr><th>Phase</th><th>Intervenant</th><th className="text-right">Initial</th><th className="text-right">Avenants</th><th className="text-right">Actuel</th></tr></thead>
              <tbody>{c.grid.map((r: any, i: number) => <tr key={i}><td>{r.phase_code ? `${r.phase_code} – ${r.phase_label || ""}` : <span className="text-muted">hors phase</span>}</td><td>{r.party_name}</td>
                <td className="text-right tabular-nums">{money(r.initial)}</td><td className="text-right tabular-nums">{r.avenants ? money(r.avenants) : "—"}</td><td className="text-right tabular-nums font-medium">{money(r.actuel)}</td></tr>)}</tbody></table></div>
            {/* 1.10, lot 3 : 1 à 2 actions selon l'état du contrat ; les autres dans « Plus » (aucune retirée) */}
            <div className="flex flex-wrap gap-2 mt-3">
              {c.status === "brouillon" && decide && <button className="btn-primary py-1" onClick={() => setSign({ id: c.id, version: c.version, signed_at: today() })}><CheckCircle2 size={13} /> Enregistrer la signature</button>}
              {c.status === "brouillon" && write && <button className="btn-secondary py-1" onClick={() => setContract({ ...c, lines: c.lines.map((l: any) => ({ ...l, amount_ht: String(l.amount_ht).replace(".", ",") })) })}>Modifier</button>}
              {c.status === "signe" && write && <button className="btn-primary py-1" onClick={() => setInvoice({ contract: c, lines: c.billing.filter((b: any) => !b.invoice_id).slice(0, 1).map((b: any) => ({ phase_code: b.phase_code || "", label: b.label, amount_ht: String(b.amount_ht).replace(".", ","), billing_item_id: b.id })) })}><Receipt size={13} /> Préparer une facture</button>}
              <MenuPlus className="py-1" testId="contract-plus" items={[
                c.status === "signe" && write && { label: "Avenant", icon: <Plus size={13} />, onSelect: () => setAmend({ contract: c, title: "", kind: "avenant", reason: "", lines: [{ phase_code: "", party_id: "", label: "", amount_ht: "" }] }) },
                c.status !== "brouillon" && write && { label: "Proposer l'échéancier depuis les phases", onSelect: () => call(() => api.call("POST", `/api/fee-contracts/${c.id}/billing-plan/from-phases`), "Échéances proposées depuis les phases.") },
                c.status !== "brouillon" && write && { label: "Modifier l'échéancier", onSelect: () => setPlan({ contract: c, base: c.billing.filter((b: any) => !b.invoice_id).map((b: any) => ({ id: b.id, version: b.version })), items: c.billing.filter((b: any) => !b.invoice_id).map((b: any) => ({ ...b, amount_ht: String(b.amount_ht).replace(".", ",") })) }) },
                c.document_id && { label: "Ouvrir le contrat signé", onSelect: () => nav(`/documents?doc=${c.document_id}`) },
              ]} />
            </div>
            {c.amendments.length > 0 && <div className="mt-4"><h4 className="text-sm font-medium mb-1">Avenants</h4><ul className="space-y-1 text-sm">{c.amendments.map((a: any) => <li key={a.id} className="flex flex-wrap items-center gap-2">
              <span>n°{a.number} – {a.title}</span><Chip>{a.kind_label}</Chip><span className="tabular-nums">{Number(a.amount_ht) > 0 ? "+" : ""}{money(a.amount_ht)} HT</span>
              <Chip cls={a.status === "signe" ? "bg-ok/15 text-ok" : a.status === "annule" ? "bg-sunken text-muted" : "bg-warn/15 text-warn"}>{a.status === "signe" ? `signé le ${dateFr(a.signed_at)}` : a.status}</Chip>
              {a.status === "brouillon" && decide && <AsyncButton className="btn-ghost py-0.5" onClick={() => call(() => api.call("POST", `/api/fee-amendments/${a.id}/sign`, { version: a.version }), "Avenant signé : l'initial du contrat est conservé.")}>Signer</AsyncButton>}
              {a.status === "brouillon" && write && <AsyncButton className="btn-delete py-0.5" onClick={async () => { if (await confirmer("L'avenant brouillon sera annulé ; le contrat reste inchangé.", { title: "Annuler cet avenant ?", action: "Annuler l'avenant" })) await call(() => api.call("POST", `/api/fee-amendments/${a.id}/cancel`, { version: a.version })); }}>Annuler</AsyncButton>}</li>)}</ul></div>}
            {c.status !== "brouillon" && <div className="mt-4"><div className="flex items-center gap-2 mb-1"><h4 className="text-sm font-medium">Échéancier de facturation</h4>
              {write && !c.billing.length && <AsyncButton className="btn-ghost py-0.5 text-xs" onClick={() => call(() => api.call("POST", `/api/fee-contracts/${c.id}/billing-plan/from-phases`), "Échéances proposées depuis les phases.")}>Proposer depuis les phases</AsyncButton>}</div>
              {!c.billing.length ? <div className="text-xs text-muted">Aucune échéance.</div> : <TableScroll><table className="table text-sm"><tbody>{c.billing.map((b: any) => <tr key={b.id}>
                <td className={!b.invoice_id && b.planned_date && b.planned_date < today() ? "text-danger" : ""}>{dateFr(b.planned_date)}</td><td>{b.label}</td><td className="text-right tabular-nums">{money(b.amount_ht)}</td>
                <td>{b.invoice_id ? <Chip cls="bg-ok/15 text-ok">facturée</Chip> : write && <button className="btn-ghost py-0.5 text-xs" onClick={() => setInvoice({ contract: c, lines: [{ phase_code: b.phase_code || "", label: b.label, amount_ht: String(b.amount_ht).replace(".", ","), billing_item_id: b.id }] })}>Facturer</button>}</td></tr>)}</tbody></table></TableScroll>}</div>}
          </div>)}
      </Card>
      <Card title="Factures et avoirs d'honoraires" pad={false}>
        {!data.invoices.length ? <Empty title="Aucune facture" /> : <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-sm">
          <thead><tr><th>N°</th><th>Émise le</th><th>Échéance</th><th className="text-right">HT</th><th className="text-right">TTC</th><th className="text-right">Encaissé</th><th>Statut</th><th /></tr></thead>
          <tbody>{data.invoices.map((i: any) => <tr key={i.id}>
            <td className="font-mono text-xs">{i.number || <span className="text-muted">brouillon</span>}{i.kind === "avoir" && <Chip cls="bg-danger/10 text-danger ml-1">avoir</Chip>}</td>
            <td>{dateFr(i.issue_date)}</td><td className={i.overdue ? "text-danger font-medium" : ""}>{dateFr(i.due_date)}</td>
            <td className="text-right tabular-nums">{money(i.amount_ht)}</td><td className="text-right tabular-nums">{money(i.amount_ttc)}</td><td className="text-right tabular-nums">{i.kind === "facture" && i.status !== "brouillon" ? money(i.paid_ttc) : "—"}</td>
            <td><Chip cls={INV_TONE[i.status]}>{i.status_label}</Chip></td>
            <td className="whitespace-nowrap">
              <button className="btn-ghost p-1" title={i.number ? "PDF émis" : "Aperçu (brouillon)"} onClick={() => download(`/api/fee-invoices/${i.id}/pdf`).catch(toastError)}><FileDown size={14} /></button>
              {i.status === "brouillon" && decide && <AsyncButton className="btn-ghost py-0.5" onClick={async () => { if (await confirmer("Le numéro est définitif et la pièce ne sera plus modifiable (correction par avoir).", { title: "Émettre cette pièce ?", action: "Émettre", danger: false })) await call(() => api.call("POST", `/api/fee-invoices/${i.id}/issue`, {}), "Pièce émise."); }}><Send size={13} /> Émettre</AsyncButton>}
              {i.kind === "facture" && ["emise", "payee_partiellement"].includes(i.status) && write && <button className="btn-ghost py-0.5" onClick={() => setPay({ invoice: i, amount_ttc: String(i.remaining_ttc).replace(".", ","), paid_on: today() })}>Encaissement</button>}
              {write && <MenuPlus className="py-0.5 ml-1" label="Plus" items={[
                i.kind === "facture" && ["emise", "payee_partiellement"].includes(i.status) && { label: "Avoir", onSelect: () => setCredit({ invoice: i, reason: "", amount_ht: "" }) },
                i.status === "brouillon" && { label: "Supprimer le brouillon", icon: <Trash2 size={13} />, danger: true, onSelect: async () => { if (!(await confirmer("Le brouillon n'a pas encore de numéro ; il sera supprimé.", { title: "Supprimer ce brouillon ?", action: "Supprimer" }))) return; await call(() => api.del(`/api/fee-invoices/${i.id}`)); } },
              ]} />}</td></tr>)}</tbody></table></div>}
        <div className="px-4 py-2 text-mini text-muted">Numérotation continue ({st?.prefix || "FA"}-AAAA-NNNN) ; une pièce émise est conservée en PDF dans les documents de l'opération et ne se modifie plus.</div>
      </Card>
      <Card title="Coûts externes de l'agence" actions={write && <button className="btn-secondary py-1" onClick={() => setCost({ kind: "sous_traitance", label: "", amount_ht: "", cost_date: today(), status: "prevu" })}><Plus size={13} /> Coût</button>}>
        {!data.external_costs.length ? <div className="text-sm text-muted">Sous-traitance, frais, reprographie… rattachés à l'opération et à une phase.</div> :
          <TableScroll><table className="table text-sm"><tbody>{data.external_costs.map((x: any) => <tr key={x.id}><td>{dateFr(x.cost_date)}</td><td>{x.label}</td><td>{st?.cost_kinds?.[x.kind]}</td><td>{x.phase_code || "—"}</td>
            <td className="text-right tabular-nums">{money(x.amount_ht)}</td><td>{x.status}</td><td>{write && <button className="btn-delete p-1" onClick={async () => { if (!(await confirmer("Le coût sera retiré du suivi de l'opération.", { title: "Supprimer ce coût externe ?", action: "Supprimer" }))) return; await call(() => api.del(`/api/external-costs/${x.id}`)); }} aria-label="Supprimer le coût"><Trash2 size={13} /></button>}</td></tr>)}</tbody></table></TableScroll>}
      </Card>
      {contract && <ContractModal initial={contract} data={data} onClose={() => setContract(null)} onSaved={reload} />}
      {read && <ProposeFromDocument data={data} onClose={() => setRead(false)} onUse={(r: any) => { setRead(false); setContract({ client_id: data.project.client_id, works_amount_ht: r.works_amount?.value, rate_percent: r.rate_percent?.value, mode: r.rate_percent ? "pourcentage" : "forfait",
        lines: r.lines.map((l: any) => ({ phase_code: l.phase_code, label: "", amount_ht: String(l.amount_ht).replace(".", ",") })) }); }} />}
      {sign && <Modal open onClose={() => setSign(null)} title="Enregistrer la signature du contrat" footer={<><button className="btn-secondary" onClick={() => setSign(null)}>Annuler</button>
        <AsyncButton onClick={async () => { const r = await call(() => api.call("POST", `/api/fee-contracts/${sign.id}/sign`, { signed_at: sign.signed_at, version: sign.version }), "Contrat signé : montant initial figé."); if (r?.budgets_filled?.length) toast(`Budgets de phase renseignés : ${r.budgets_filled.join(", ")}`); setSign(null); }}>Enregistrer</AsyncButton></>}>
        <Field label="Date de signature"><input type="date" className="input" value={sign.signed_at} onChange={(e) => setSign({ ...sign, signed_at: e.target.value })} /></Field>
        <p className="text-xs text-muted mt-2">Le montant initial et sa ventilation seront figés. Les budgets des phases encore vides recevront la part de l'agence.</p></Modal>}
      {amend && <Modal open onClose={() => setAmend(null)} title={`Avenant au contrat « ${amend.contract.title} »`} wide footer={<><button className="btn-secondary" onClick={() => setAmend(null)}>Annuler</button>
        <AsyncButton onClick={async () => { await call(() => api.call("POST", `/api/fee-contracts/${amend.contract.id}/amendments`, { title: amend.title, kind: amend.kind, reason: amend.reason,
          lines: amend.lines.map((l: any) => ({ ...l, phase_code: l.phase_code || null, party_id: l.party_id || null })) }), "Avenant enregistré (brouillon)."); setAmend(null); }}>Enregistrer</AsyncButton></>}>
        <div className="grid sm:grid-cols-3 gap-3 mb-3"><Field label="Intitulé" className="sm:col-span-2"><input className="input" value={amend.title} onChange={(e) => setAmend({ ...amend, title: e.target.value })} /></Field>
          <Field label="Nature"><Select value={amend.kind} onChange={(v) => setAmend({ ...amend, kind: v })} options={Object.entries(st?.amendment_kinds || {}).map(([value, label]: any) => ({ value, label }))} /></Field>
          <Field label="Motif" className="sm:col-span-3"><textarea className="input" value={amend.reason} onChange={(e) => setAmend({ ...amend, reason: e.target.value })} /></Field></div>
        <h3 className="font-medium mb-2">Variations (positives ou négatives)</h3>
        <LinesEditor lines={amend.lines} setLines={(l: any) => setAmend({ ...amend, lines: l })} phases={data.phases} parties={data.parties} allowNegative />
        <p className="text-mini text-muted mt-2">Le montant initial du contrat n'est jamais modifié : le montant actuel = initial + avenants signés.</p></Modal>}
      {plan && <Modal open onClose={() => setPlan(null)} title="Échéancier de facturation" wide footer={<><button className="btn-secondary" onClick={() => setPlan(null)}>Annuler</button>
        <AsyncButton onClick={async () => { if (await call(() => api.call("PUT", `/api/fee-contracts/${plan.contract.id}/billing-plan`, { items: plan.items.map((x: any) => ({ ...x, phase_code: x.phase_code || null })), base: plan.base }), "Échéancier enregistré.")) setPlan(null); /* en cas d'erreur (conflit…), la saisie reste affichée */ }}>Enregistrer</AsyncButton></>}>
        {plan.items.map((x: any, i: number) => <div key={i} className="grid grid-cols-[150px_120px_1fr_140px_auto] gap-2 mb-2">
          <input type="date" className="input" value={x.planned_date || ""} onChange={(e) => setPlan({ ...plan, items: plan.items.map((y: any, j: number) => j === i ? { ...y, planned_date: e.target.value } : y) })} aria-label="Date prévue" />
          <Select value={x.phase_code || ""} onChange={(v) => setPlan({ ...plan, items: plan.items.map((y: any, j: number) => j === i ? { ...y, phase_code: v } : y) })} placeholder="—" options={data.phases.map((p: any) => ({ value: p.code, label: p.code }))} aria-label="Phase" />
          <input className="input" value={x.label || ""} onChange={(e) => setPlan({ ...plan, items: plan.items.map((y: any, j: number) => j === i ? { ...y, label: e.target.value } : y) })} aria-label="Libellé" />
          <input className="input text-right" value={x.amount_ht ?? ""} onChange={(e) => setPlan({ ...plan, items: plan.items.map((y: any, j: number) => j === i ? { ...y, amount_ht: e.target.value } : y) })} aria-label="Montant HT" />
          <button className="btn-delete" onClick={() => setPlan({ ...plan, items: plan.items.filter((_: any, j: number) => j !== i) })} aria-label="Retirer"><Trash2 size={14} /></button></div>)}
        <button className="btn-secondary py-1" onClick={() => setPlan({ ...plan, items: [...plan.items, { planned_date: "", phase_code: "", label: "", amount_ht: "" }] })}><Plus size={13} /> Échéance</button>
        <p className="text-mini text-muted mt-2">Les échéances déjà facturées sont conservées telles quelles.</p></Modal>}
      {invoice && <Modal open onClose={() => setInvoice(null)} title="Préparer une facture (brouillon)" wide footer={<><button className="btn-secondary" onClick={() => setInvoice(null)}>Annuler</button>
        <AsyncButton onClick={async () => { await call(() => api.call("POST", "/api/fee-invoices", { project_id: projectId, contract_id: invoice.contract.id, lines: invoice.lines.map((l: any) => ({ ...l, phase_code: l.phase_code || null })) }), "Brouillon de facture créé."); setInvoice(null); }}>Créer le brouillon</AsyncButton></>}>
        <LinesEditor lines={invoice.lines} setLines={(l: any) => setInvoice({ ...invoice, lines: l })} phases={data.phases} parties={[]} withParty={false} />
        <p className="text-mini text-muted mt-2">Le numéro est attribué à l'émission. Destinataire : le maître d'ouvrage de l'opération ou du contrat. TVA du contrat : {String(invoice.contract.vat_rate).replace(".", ",")} %.</p></Modal>}
      {pay && <Modal open onClose={() => setPay(null)} title={`Encaissement – ${pay.invoice.number}`} footer={<><button className="btn-secondary" onClick={() => setPay(null)}>Annuler</button>
        <AsyncButton onClick={async () => { await call(() => api.call("POST", `/api/fee-invoices/${pay.invoice.id}/payments`, pay), "Encaissement enregistré."); setPay(null); }}>Enregistrer</AsyncButton></>}>
        <div className="grid grid-cols-2 gap-3"><Field label="Date"><input type="date" className="input" value={pay.paid_on} onChange={(e) => setPay({ ...pay, paid_on: e.target.value })} /></Field>
          <Field label="Montant TTC"><input className="input text-right" value={pay.amount_ttc} onChange={(e) => setPay({ ...pay, amount_ttc: e.target.value })} /></Field>
          <Field label="Mode"><Select value={pay.method || ""} onChange={(v) => setPay({ ...pay, method: v })} placeholder="—" options={[{ value: "virement", label: "Virement" }, { value: "cheque", label: "Chèque" }, { value: "mandat", label: "Mandat administratif" }, { value: "autre", label: "Autre" }]} /></Field>
          <Field label="Référence"><input className="input" value={pay.reference || ""} onChange={(e) => setPay({ ...pay, reference: e.target.value })} /></Field></div></Modal>}
      {credit && <Modal open onClose={() => setCredit(null)} title={`Avoir sur la facture ${credit.invoice.number}`} footer={<><button className="btn-secondary" onClick={() => setCredit(null)}>Annuler</button>
        <AsyncButton disabled={!credit.reason.trim()} onClick={async () => { await call(() => api.call("POST", `/api/fee-invoices/${credit.invoice.id}/credit`, { reason: credit.reason, amount_ht: credit.amount_ht || undefined }), "Avoir préparé (brouillon) : émettez-le pour lui attribuer un numéro."); setCredit(null); }}>Préparer l'avoir</AsyncButton></>}>
        <Field label="Motif" required><input className="input" value={credit.reason} onChange={(e) => setCredit({ ...credit, reason: e.target.value })} /></Field>
        <Field label="Montant HT (vide = totalité)"><input className="input text-right" value={credit.amount_ht} onChange={(e) => setCredit({ ...credit, amount_ht: e.target.value })} /></Field></Modal>}
      {cost && <Modal open onClose={() => setCost(null)} title="Coût externe" footer={<><button className="btn-secondary" onClick={() => setCost(null)}>Annuler</button>
        <AsyncButton onClick={async () => { await call(() => api.call("POST", "/api/external-costs", { ...cost, project_id: projectId, phase_code: cost.phase_code || null })); setCost(null); }}>Enregistrer</AsyncButton></>}>
        <div className="grid grid-cols-2 gap-3"><Field label="Libellé" className="col-span-2"><input className="input" value={cost.label} onChange={(e) => setCost({ ...cost, label: e.target.value })} /></Field>
          <Field label="Nature"><Select value={cost.kind} onChange={(v) => setCost({ ...cost, kind: v })} options={Object.entries(st?.cost_kinds || {}).map(([value, label]: any) => ({ value, label }))} /></Field>
          <Field label="Phase"><Select value={cost.phase_code || ""} onChange={(v) => setCost({ ...cost, phase_code: v })} placeholder="—" options={data.phases.map((p: any) => ({ value: p.code, label: p.code }))} /></Field>
          <Field label="Montant HT"><input className="input text-right" value={cost.amount_ht} onChange={(e) => setCost({ ...cost, amount_ht: e.target.value })} /></Field>
          <Field label="Date"><input type="date" className="input" value={cost.cost_date} onChange={(e) => setCost({ ...cost, cost_date: e.target.value })} /></Field></div></Modal>}
    </div>
  );
}

// ============================================================================================== TEMPS (fiche opération)
export function QuickTimeModal({ initial, onClose, onSaved }: { initial: any; onClose: () => void; onSaved?: () => void }) {
  const { projects, toast, toastError } = useApp();
  const meta = useApi<any>("/api/time/meta").data;
  const [f, setF] = useState<any>({ work_date: today(), hours: "", category: "production", ...initial });
  const phases = useApi<any>(f.project_id ? `/api/projects/${f.project_id}/phases` : null);
  return (
    <Modal open onClose={onClose} title="Saisir du temps" footer={<><button className="btn-secondary" onClick={onClose}>Annuler</button>
      <AsyncButton disabled={!f.hours} onClick={async () => { try { await api.call("POST", "/api/time-entries", { ...f, project_id: f.project_id || null, phase_code: f.phase_code || null }); toast("Temps enregistré."); onSaved?.(); onClose(); } catch (e) { toastError(e); } }}>Enregistrer</AsyncButton></>}>
      <div className="grid grid-cols-2 gap-3">
        {!initial.action_id && <Field label="Opération" className="col-span-2"><Select value={f.project_id || ""} onChange={(v) => setF({ ...f, project_id: v, phase_code: "" })} placeholder="— Temps interne —" options={projects.map((p) => ({ value: p.id, label: `${p.code} – ${p.name}` }))} /></Field>}
        {f.project_id && !initial.action_id && <Field label="Phase"><Select value={f.phase_code || ""} onChange={(v) => setF({ ...f, phase_code: v })} placeholder="—" options={(phases.data?.phases || []).filter((p: any) => p.enabled).map((p: any) => ({ value: p.code, label: `${p.code} – ${p.label}` }))} /></Field>}
        {!f.project_id && <Field label="Catégorie"><Select value={f.category} onChange={(v) => setF({ ...f, category: v })} options={Object.entries(meta?.categories || {}).filter(([k]) => k !== "production").map(([value, label]: any) => ({ value, label }))} /></Field>}
        <Field label="Date"><input type="date" className="input" value={f.work_date} onChange={(e) => setF({ ...f, work_date: e.target.value })} /></Field>
        <Field label="Durée" hint="3,5 ou 3:30"><input className="input" value={f.hours} onChange={(e) => setF({ ...f, hours: e.target.value })} aria-label="Durée" /></Field>
        <Field label="Commentaire" className="col-span-2"><input className="input" value={f.comment || ""} onChange={(e) => setF({ ...f, comment: e.target.value })} /></Field>
      </div>
      {initial.action_id && <p className="text-xs text-muted mt-2">Opération et phase reprises de la tâche.</p>}
    </Modal>
  );
}

export function ProductionPanel({ projectId }: { projectId: string }) {
  const { perms } = useApp();
  const { data, error, reload } = useApi<any>(`/api/projects/${projectId}/production`);
  const [add, setAdd] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  if (error) return <ErrorBox error={error} />;
  if (!data) return <Spinner />;
  return (
    <Card title={`Temps prévus et passés · ${h(data.total_spent)} saisies / ${h(data.total_planned)} prévues`} pad={false}
      actions={canModule(perms, "temps", "write") && <button className="btn-secondary py-1" onClick={() => setAdd(true)}><Timer size={13} /> Saisir du temps</button>}>
      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-sm"><thead><tr><th>Phase</th><th className="text-right">Prévu</th><th className="text-right">Saisi</th><th className="text-right">Validé</th><th className="text-right">Reste</th><th>Consommation</th></tr></thead>
        <tbody>{data.phases.map((p: any) => [<tr key={p.code} className="cursor-pointer hover:bg-sunken/40" onClick={() => setOpen(open === p.code ? null : p.code)}>
          <td><button type="button" className="py-0.5 -my-0.5 text-left rounded-md hover:text-sage focus:outline-none focus-visible:ring-2 focus-visible:ring-sage/50" aria-expanded={open === p.code}><b>{p.code}</b> <span className="text-muted">{p.label}</span></button></td><td className="text-right tabular-nums">{h(p.planned_hours)}</td><td className="text-right tabular-nums">{h(p.spent_hours)}</td>
          <td className="text-right tabular-nums">{h(p.validated_hours)}</td><td className={`text-right tabular-nums ${p.overrun ? "text-danger font-medium" : ""}`}>{h(p.remaining_hours)}</td>
          <td className="w-40">{p.consumed_pct != null ? <><div className="h-1.5 bg-sunken rounded-lg"><div className={`h-1.5 rounded-lg ${p.overrun ? "bg-danger" : p.consumed_pct > 90 ? "bg-warn" : "bg-sage"}`} style={{ width: `${Math.min(100, p.consumed_pct)}%` }} /></div>
            <span className="text-mini text-muted">{p.consumed_pct} % du temps · avancement {p.progress} %</span></> : <span className="text-xs text-muted">pas de temps prévu</span>}</td></tr>,
          open === p.code && <tr key={p.code + "m"}><td colSpan={6} className="bg-sunken/40 text-xs">{!p.members.length ? "Aucune personne affectée ni temps saisi." : p.members.map((m: any) => <span key={m.user_id} className="mr-4">{m.name} : {h(m.spent_hours)} / {h(m.planned_hours)}</span>)}</td></tr>])}</tbody></table></div>
      {data.unassigned_hours > 0 && <div className="px-4 py-2 text-xs text-muted">{h(data.unassigned_hours)} saisies sur l'opération sans phase.</div>}
      {add && <QuickTimeModal initial={{ project_id: projectId }} onClose={() => setAdd(false)} onSaved={reload} />}
    </Card>
  );
}

// ============================================================================================== ÉCONOMIE (fiche opération)
export function EconomicsPanel({ projectId }: { projectId: string }) {
  const { data, error } = useApi<any>(`/api/projects/${projectId}/economie`);
  const [syn, setSyn] = useState<string | null>(null);
  if (error) return <Notice tone="info">{error}</Notice>;
  if (!data) return <Spinner />;
  const f = data.fees, c = data.costs, m = data.margin;
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
        <Stat label="Honoraires de l'agence" value={money(f.agence_ht)} hint="contrat + avenants signés" />
        <Stat label="Facturé / encaissé" value={money(f.facture_ht)} hint={`encaissé ${money(f.encaisse_ttc)} TTC`} tone="info" />
        <Stat label="Temps" value={h(data.hours.spent)} hint={`prévu ${h(data.hours.planned)}`} tone="sage" />
        <Stat label="Coût interne" value={money(c.internal)} hint={c.internal == null ? `non calculé · part valorisée ${money(c.internal_valued_part)}` : c.planned_internal != null ? `prévu ${money(c.planned_internal)}` : "coûts horaires non renseignés"} tone={c.internal == null ? "warn" : undefined} />
        <Stat label="Coûts externes" value={money(c.external)} />
        <Stat label="Marge prévisionnelle" value={m.forecast != null ? money(m.forecast) : "—"} hint={m.rate_forecast_pct != null ? `${String(m.rate_forecast_pct).replace(".", ",")} % des honoraires` : undefined} tone={m.forecast != null && m.forecast < 0 ? "danger" : "ok"} />
      </div>
      {data.notes.map((n: string) => <Notice key={n} tone="info">{n}</Notice>)}
      {data.alerts.length > 0 && <Card title={`Alertes (${data.alerts.length})`}><ul className="space-y-1.5 text-sm">{data.alerts.map((a: any, i: number) => <li key={i} className="flex gap-2 items-start">
        <Chip cls={LEVEL_TONE[a.level]}>{a.level === "urgent" ? "Urgent" : "À traiter"}</Chip><span>{a.message} <span className="text-xs text-muted">— source : {a.source}</span></span></li>)}</ul></Card>}
      <Card title="Par phase" pad={false}><div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-sm"><thead><tr><th>Phase</th><th className="text-right">Budget HT</th><th className="text-right">Heures prévues</th><th className="text-right">Heures saisies</th><th className="text-right">Coût interne</th><th className="text-right">Coûts externes</th><th className="text-right">Marge</th></tr></thead>
        <tbody>{data.phases.map((p: any) => <tr key={p.code}><td><b>{p.code}</b> <span className="text-muted">{p.label}</span></td><td className="text-right tabular-nums">{money(p.budget_ht)}</td>
          <td className="text-right tabular-nums">{h(p.planned_hours)}</td><td className={`text-right tabular-nums ${p.planned_hours && p.spent_hours > p.planned_hours ? "text-danger" : ""}`}>{h(p.spent_hours)}</td>
          <td className="text-right tabular-nums">{money(p.internal_cost)}</td><td className="text-right tabular-nums">{money(p.external_cost)}</td>
          <td className={`text-right tabular-nums ${p.margin != null && p.margin < 0 ? "text-danger font-medium" : ""}`}>{money(p.margin)}</td></tr>)}</tbody></table></div></Card>
      <div><AsyncButton className="btn-secondary" onClick={async () => setSyn((await api.get(`/api/projects/${projectId}/economie/synthese`)).text)}><Wand2 size={14} /> Synthèse proposée</AsyncButton></div>
      {syn && <Card title="Synthèse (à relire)"><Markdown text={syn} /></Card>}
      <p className="text-mini text-muted">Coûts agrégés : aucun coût horaire individuel n'est affiché ici. Visible de l'équipe de l'opération et des personnes habilitées.</p>
    </div>
  );
}

// ============================================================================================== PAGE TEMPS
function WeekSheet() {
  const { projects, toast, toastError } = useApp();
  const meta = useApi<any>("/api/time/meta").data;
  const [start, setStart] = useState(monday());
  const { data, reload } = useApi<any>(`/api/time-entries/week?start=${start}`);
  const [rows, setRows] = useState<any[]>([]);
  const [phases, setPhases] = useState<Record<string, any[]>>({});
  useEffect(() => { if (data) setRows(data.rows.map((r: any) => ({ ...r, days: r.days.map((m: number) => (m ? String(m / 60).replace(".", ",") : "")) }))); }, [data]);
  useEffect(() => { rows.forEach((r) => { if (r.project_id && !phases[r.project_id]) api.get(`/api/projects/${r.project_id}/phases`).then((x: any) => setPhases((p) => ({ ...p, [r.project_id]: x.phases.filter((y: any) => y.enabled) }))).catch(() => {}); }); }, [rows]); // eslint-disable-line
  if (!data) return <Spinner />;
  const num = (v: any) => Number(String(v || 0).replace(",", ".")) || 0;
  const totals = data.days.map((_: any, i: number) => rows.reduce((s, r) => s + num(r.days[i]), 0));
  const week = totals.reduce((a: number, b: number) => a + b, 0);
  const upd = (i: number, patch: any) => setRows(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const save = async () => {
    try { const r = await api.call("PUT", "/api/time-entries/week", { start, rows: rows.map((x) => ({ project_id: x.project_id || null, phase_code: x.phase_code || null, category: x.project_id ? "production" : x.category || "interne", action_id: x.action_id || null, unit: "hours", days: x.days.map(num) })) });
      toast(`Feuille enregistrée (${r.changed} modification(s))${r.locked.length ? ` — jours déjà soumis ou validés non modifiés : ${r.locked.join(", ")}` : ""}.`); reload(); }
    catch (e) { toastError(e); }
  };
  return (
    <Card title={`Semaine du ${dateFr(start)}`} actions={<div className="flex gap-2"><button className="btn-secondary py-1" onClick={() => setStart(addDays(start, -7))}>←</button>
      <button className="btn-secondary py-1" onClick={() => setStart(monday())}>Cette semaine</button><button className="btn-secondary py-1" onClick={() => setStart(addDays(start, 7))}>→</button></div>}>
      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-sm"><thead><tr><th>Opération / activité</th><th>Phase</th>{data.days.map((d: string) => <th key={d} className="text-center w-16">{new Date(d + "T12:00:00").toLocaleDateString("fr-FR", { weekday: "short", day: "numeric" })}</th>)}<th /></tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}>
          <td className="min-w-[220px]"><Select value={r.project_id || (r.category ? `cat:${r.category}` : "")} onChange={(v) => upd(i, v.startsWith("cat:") ? { project_id: null, phase_code: null, category: v.slice(4) } : { project_id: v, phase_code: "", category: "production" })}
            options={[...projects.map((p) => ({ value: p.id, label: `${p.code} – ${p.name}` })), ...Object.entries(meta?.categories || {}).filter(([k]) => k !== "production").map(([k, l]: any) => ({ value: `cat:${k}`, label: `Hors opération : ${l}` }))]} placeholder="Choisir…" aria-label="Opération ou activité" /></td>
          <td className="w-32">{r.project_id ? <Select value={r.phase_code || ""} onChange={(v) => upd(i, { phase_code: v })} placeholder="—" options={(phases[r.project_id] || []).map((p: any) => ({ value: p.code, label: p.code }))} aria-label="Phase" /> : "—"}</td>
          {r.days.map((d: string, k: number) => <td key={k}><input className={`input text-center px-1 ${r.statuses?.[k] === "valide" ? "bg-ok/10" : r.statuses?.[k] === "soumis" ? "bg-info/10" : ""}`} value={d} inputMode="decimal"
            disabled={["soumis", "valide"].includes(r.statuses?.[k])} onChange={(e) => upd(i, { days: r.days.map((x: string, j: number) => (j === k ? e.target.value : x)) })} aria-label={`Heures jour ${k + 1}`} /></td>)}
          <td><button className="btn-delete" onClick={() => setRows(rows.filter((_, j) => j !== i))} aria-label="Retirer la ligne"><Trash2 size={13} /></button></td></tr>)}
          <tr className="font-medium"><td colSpan={2}>Total ({week.toLocaleString("fr-FR")} h / {data.capacity_hours} h)</td>{totals.map((t: number, i: number) => <td key={i} className={`text-center tabular-nums ${t > 10 ? "text-warn" : ""}`}>{t ? t.toLocaleString("fr-FR") : ""}</td>)}<td /></tr></tbody></table></div>
      {data.absences.length > 0 && <Notice tone="info">Absence validée cette semaine : {data.absences.map((a: any) => `${dateFr(a.start_date)} → ${dateFr(a.end_date)}`).join(", ")}.</Notice>}
      <div className="flex flex-wrap gap-2 mt-3">
        <button className="btn-secondary py-1" onClick={() => setRows([...rows, { project_id: "", phase_code: "", category: "production", days: ["", "", "", "", "", "", ""] }])}><Plus size={13} /> Ligne</button>
        <AsyncButton className="btn-primary ml-auto" onClick={save}>Enregistrer la semaine</AsyncButton>
        <AsyncButton className="btn-secondary" onClick={async () => { try { await save(); const r = await api.call("POST", "/api/time-entries/submit", { date_from: start, date_to: addDays(start, 6) }); toast(`${r.submitted} saisie(s) soumise(s) à validation.`); reload(); } catch (e) { toastError(e); } }}><Send size={13} /> Soumettre à validation</AsyncButton>
      </div>
      <p className="text-mini text-muted mt-2">Fond bleu : soumis ; vert : validé (non modifiables). Les temps alimentent directement le suivi des phases et le pilotage économique.</p>
    </Card>
  );
}

function ToValidate() {
  const { toast, toastError } = useApp();
  const { data, reload } = useApi<any[]>("/api/time-entries?to_validate=true");
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [reason, setReason] = useState("");
  if (!data) return <Spinner />;
  const decide = async (decision: string) => { try { const r = await api.call("POST", "/api/time-entries/validate", { ids: [...sel], decision, reason }); toast(`${r.done} temps ${decision === "valide" ? "validé(s)" : "refusé(s)"}.`); setSel(new Set()); setReason(""); reload(); } catch (e) { toastError(e); } };
  return (
    <Card title={`Temps à valider (${data.length})`} pad={false}>
      {!data.length ? <Empty title="Rien à valider" /> : <><TableScroll><table className="table text-sm"><thead><tr><th /><th>Date</th><th>Collaborateur</th><th>Opération</th><th>Phase</th><th className="text-right">Durée</th><th>Commentaire</th></tr></thead>
        <tbody>{data.map((e) => <tr key={e.id}><td><label className="inline-flex h-6 w-6 items-center justify-center"><input type="checkbox" checked={sel.has(e.id)} onChange={(x) => { const s = new Set(sel); x.target.checked ? s.add(e.id) : s.delete(e.id); setSel(s); }} aria-label="Sélectionner" /></label></td>
          <td>{dateFr(e.work_date)}</td><td>{e.user}</td><td className="text-xs">{e.project || "—"}</td><td>{e.phase_code || "—"}</td><td className="text-right tabular-nums">{h(e.hours)}</td><td className="text-xs">{e.comment || ""}</td></tr>)}</tbody></table></TableScroll>
        <div className="flex flex-wrap gap-2 p-3 border-t border-line"><input className="input flex-1 min-w-[200px]" placeholder="Motif (obligatoire pour refuser)" value={reason} onChange={(e) => setReason(e.target.value)} aria-label="Motif" />
          <button className="btn-primary" disabled={!sel.size} onClick={() => decide("valide")}><CheckCircle2 size={14} /> Valider</button>
          <button className="btn-secondary" disabled={!sel.size || !reason.trim()} onClick={() => decide("refuse")}><XCircle size={14} /> Refuser</button></div></>}
    </Card>
  );
}

function MyEntries() {
  const { toastError } = useApp();
  const { data, reload } = useApi<any[]>(`/api/time-entries?date_from=${addDays(today(), -60)}`);
  const [add, setAdd] = useState(false);
  if (!data) return <Spinner />;
  return (
    <Card title="Mes temps (60 derniers jours)" pad={false} actions={<button className="btn-secondary py-1" onClick={() => setAdd(true)}><Plus size={13} /> Saisie</button>}>
      {!data.length ? <Empty title="Aucun temps saisi" /> : <TableScroll><table className="table text-sm"><thead><tr><th>Date</th><th>Opération</th><th>Phase</th><th className="text-right">Durée</th><th>Statut</th><th>Commentaire</th><th /></tr></thead>
        <tbody>{data.map((e) => <tr key={e.id}><td>{dateFr(e.work_date)}</td><td className="text-xs">{e.project || e.category}</td><td>{e.phase_code || "—"}</td><td className="text-right tabular-nums">{h(e.hours)}</td>
          <td><Chip cls={e.status === "valide" ? "bg-ok/15 text-ok" : e.status === "refuse" ? "bg-danger/15 text-danger" : e.status === "soumis" ? "bg-info/15 text-info" : ""}>{e.status}</Chip>{e.refusal_reason && <div className="text-mini text-danger">{e.refusal_reason}</div>}</td>
          <td className="text-xs">{e.comment || ""}</td><td>{["saisi", "refuse"].includes(e.status) && <button className="btn-delete p-1" onClick={async () => { if (!(await confirmer("La saisie de temps sera supprimée.", { title: "Supprimer cette saisie ?", action: "Supprimer" }))) return; try { await api.del(`/api/time-entries/${e.id}`); reload(); } catch (x) { toastError(x); } }} aria-label="Supprimer"><Trash2 size={13} /></button>}</td></tr>)}</tbody></table></TableScroll>}
      {add && <QuickTimeModal initial={{}} onClose={() => setAdd(false)} onSaved={reload} />}
    </Card>
  );
}

function Absences() {
  const { user, perms, toast, toastError } = useApp();
  const meta = useApi<any>("/api/time/meta").data;
  const { data, reload } = useApi<any[]>("/api/absences");
  const [f, setF] = useState<any>(null);
  const manager = perms.validate;
  if (!data) return <Spinner />;
  const act = async (id: string, d: string) => { try { await api.call("POST", `/api/absences/${id}/${d}`); reload(); } catch (e) { toastError(e); } };
  return (
    <Card title="Congés et absences" pad={false} actions={<button className="btn-secondary py-1" onClick={() => setF({ kind: "conges", start_date: today(), end_date: today(), half_day: false })}><Plus size={13} /> Demande</button>}>
      {!data.length ? <Empty title="Aucune absence" /> : <TableScroll><table className="table text-sm"><thead><tr><th>Collaborateur</th><th>Nature</th><th>Du</th><th>Au</th><th>Statut</th><th /></tr></thead>
        <tbody>{data.map((a) => <tr key={a.id}><td>{a.user}</td><td>{a.kind_label}{a.half_day ? " (demi-journée)" : ""}</td><td>{dateFr(a.start_date)}</td><td>{dateFr(a.end_date)}</td>
          <td><Chip cls={a.status === "validee" ? "bg-ok/15 text-ok" : a.status === "refusee" ? "bg-danger/15 text-danger" : ""}>{a.status}</Chip></td>
          <td className="whitespace-nowrap">{manager && a.status === "demandee" && a.user_id !== user?.id && <><button className="btn-ghost py-0.5" onClick={() => act(a.id, "valider")}>Valider</button><button className="btn-ghost py-0.5" onClick={() => act(a.id, "refuser")}>Refuser</button></>}
            {["demandee", "validee"].includes(a.status) && (a.user_id === user?.id || manager) && <button className="btn-delete py-0.5" onClick={() => act(a.id, "annuler")}>Annuler</button>}</td></tr>)}</tbody></table></TableScroll>}
      {f && <Modal open onClose={() => setF(null)} title="Demande d'absence" footer={<><button className="btn-secondary" onClick={() => setF(null)}>Annuler</button>
        <AsyncButton onClick={async () => { try { await api.call("POST", "/api/absences", f); toast("Demande transmise."); setF(null); reload(); } catch (e) { toastError(e); } }}>Envoyer</AsyncButton></>}>
        <div className="grid grid-cols-2 gap-3"><Field label="Nature" className="col-span-2"><Select value={f.kind} onChange={(v) => setF({ ...f, kind: v })} options={Object.entries(meta?.absence_kinds || {}).map(([value, label]: any) => ({ value, label }))} /></Field>
          <Field label="Du"><input type="date" className="input" value={f.start_date} onChange={(e) => setF({ ...f, start_date: e.target.value })} /></Field>
          <Field label="Au"><input type="date" className="input" value={f.end_date} onChange={(e) => setF({ ...f, end_date: e.target.value })} /></Field>
          <label className="text-sm flex items-center gap-2 col-span-2"><input type="checkbox" checked={f.half_day} onChange={(e) => setF({ ...f, half_day: e.target.checked })} /> Demi-journée</label></div></Modal>}
    </Card>
  );
}

export function TimePage() {
  const [params] = useSearchParams();
  const [tab, setTab] = useState(params.get("vue") === "valider" ? "valider" : params.get("vue") === "absences" ? "absences" : "semaine");
  return (
    <div>
      <PageHeader title="Temps" icon={<Timer size={22} />} subtitle="Saisie de la semaine, validation et absences." />
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "semaine", label: "Ma semaine" }, { id: "mes", label: "Mes temps" }, { id: "valider", label: "À valider" }, { id: "absences", label: "Absences" }]} />
      {tab === "semaine" && <WeekSheet />}{tab === "mes" && <MyEntries />}{tab === "valider" && <ToValidate />}{tab === "absences" && <Absences />}
    </div>
  );
}

export function WorkloadPage() {
  const [from, setFrom] = useState(monday());
  const [weeks, setWeeks] = useState("4");
  const to = addDays(from, Number(weeks) * 7 - 1);
  const { data, error } = useApi<any>(`/api/workload?date_from=${from}&date_to=${to}`);
  return (
    <div>
      <PageHeader title="Charge et absences" icon={<Timer size={22} />} subtitle="Heures prévues comparées à la capacité de chacun." />
      <div className="flex flex-wrap gap-2 mb-4 items-center"><input type="date" className="input w-44" value={from} onChange={(e) => setFrom(e.target.value)} aria-label="Début" />
        <Select className="w-40" value={weeks} onChange={setWeeks} options={[["1", "1 semaine"], ["4", "4 semaines"], ["8", "8 semaines"], ["13", "Trimestre"]].map(([value, label]) => ({ value, label }))} aria-label="Durée" />
        <Link to="/temps?vue=absences" className="py-0.5 -my-0.5 text-sage text-sm ml-auto">Gérer les absences</Link></div>
      <ErrorBox error={error} />
      {!data ? <Spinner /> : <Card title={`${dateFr(data.date_from)} → ${dateFr(data.date_to)} · ${data.workdays} jours ouvrés`} pad={false}>
        <TableScroll><table className="table text-sm"><thead><tr><th>Collaborateur</th><th className="text-right">Capacité</th><th className="text-right">Absences</th><th className="text-right">Prévu</th><th className="text-right">Saisi</th><th>Charge</th><th>Par opération</th></tr></thead>
          <tbody>{data.users.map((u: any) => <tr key={u.user_id}><td className="font-medium">{u.name}</td><td className="text-right tabular-nums">{h(u.capacity_hours)}</td><td className="text-right">{u.absence_days ? `${u.absence_days} j` : "—"}</td>
            <td className="text-right tabular-nums">{h(u.planned_hours)}</td><td className="text-right tabular-nums">{h(u.spent_hours)}</td>
            <td className="w-48"><div className="h-2 bg-sunken rounded-lg"><div className={`h-2 rounded-lg ${u.overload ? "bg-danger" : (u.load_pct || 0) > 85 ? "bg-warn" : "bg-sage"}`} style={{ width: `${Math.min(100, u.load_pct || 0)}%` }} /></div>
              <span className={`text-mini ${u.overload ? "text-danger font-medium" : "text-muted"}`}>{u.load_pct != null ? `${u.load_pct} %` : "—"}{u.overload ? " · surcharge" : ""}</span></td>
            <td className="text-xs">{Object.entries(u.by_project).map(([k, v]: any) => `${k} ${String(v).replace(".", ",")} h`).join(" · ") || "—"}</td></tr>)}</tbody></table></TableScroll></Card>}
    </div>
  );
}

// ============================================================================================== HONORAIRES (agence)
export function HonorairesPage() {
  const { data, error } = useApi<any>("/api/fees/overview");
  const { projects, projectId, perms } = useApp();
  const nav = useNavigate();
  const [cible, setCible] = useState<string>(projectId || "");
  return (
    <div>
      <PageHeader title="Honoraires" icon={<Receipt size={22} />} subtitle="Contrats, facturé, encaissé et reste à facturer de chaque opération." />
      <ErrorBox error={error} />
      {!data ? <Spinner /> : <>
        {/* sans aucun contrat, les cinq totaux valent zéro : on ne les affiche pas (le message vide suffit) */}
        {data.rows.length > 0 && <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-5 gap-3 mb-4">
          <Stat label="Honoraires actuels" value={money(data.totals.actuel_ht)} /><Stat label="Facturé HT" value={money(data.totals.facture_ht)} tone="info" />
          <Stat label="Encaissé TTC" value={money(data.totals.encaisse_ttc)} tone="ok" /><Stat label="Reste à facturer" value={money(data.totals.reste_a_facturer_ht)} tone="warn" />
          <Stat label="Créances TTC" value={money(data.totals.creances_ttc)} tone="danger" /></div>}
        <Card pad={false}>{!data.rows.length ? <Empty title="Aucun contrat d'honoraires">Le contrat se saisit dans l'opération concernée (onglet « Économie › Honoraires »).
          {perms.write && projects.length > 0 && <div className="mt-4 flex flex-wrap justify-center gap-2">
            <Select className="w-64" value={cible} onChange={setCible} placeholder="— Choisir l'opération —" aria-label="Opération du contrat"
              options={projects.map((p) => ({ value: p.id, label: `${p.code} – ${p.name}` }))} />
            <button className="btn-primary" disabled={!cible} onClick={() => nav(`/projets/${cible}?onglet=honoraires`)}><Plus size={15} /> Créer le contrat</button></div>}</Empty> :
          <TableScroll><table className="table text-sm"><thead><tr><th>Opération</th><th className="text-right">Actuel HT</th><th className="text-right">Facturé HT</th><th className="text-right">Encaissé TTC</th><th className="text-right">Reste à facturer</th><th className="text-right">Créances</th><th>Retards</th></tr></thead>
            <tbody>{data.rows.map((r: any) => <tr key={r.project_id}><td><Link className="py-1 hover:text-sage" to={`/projets/${r.project_id}?onglet=honoraires`}>{r.project}</Link></td>
              <td className="text-right tabular-nums">{money(r.actuel_ht)}</td><td className="text-right tabular-nums">{money(r.facture_ht)}</td><td className="text-right tabular-nums">{money(r.encaisse_ttc)}</td>
              <td className="text-right tabular-nums">{money(r.reste_a_facturer_ht)}</td><td className="text-right tabular-nums">{money(r.creances_ttc)}</td>
              <td className="text-xs">{[r.factures_en_retard.length && `${r.factures_en_retard.length} facture(s) échue(s)`, r.facturation_en_retard.length && `${r.facturation_en_retard.length} échéance(s) non facturée(s)`].filter(Boolean).join(" · ") || "—"}</td></tr>)}</tbody></table></TableScroll>}</Card>
      </>}
    </div>
  );
}

// ============================================================================================== PILOTAGE ÉCONOMIQUE (agence)
export function EconomicsPage() {
  const { data, error } = useApi<any>("/api/economie/overview");
  const [rule, setRule] = useState("");
  const RULES: Record<string, string> = { depassement_temps: "Dépassement de temps", operation_deficitaire: "Opération déficitaire", retard_facturation: "Retard de facturation",
    facture_impayee: "Facture impayée", honoraires_insuffisants: "Honoraires insuffisants", echeance_contractuelle: "Échéance contractuelle", surcharge_equipe: "Surcharge d'équipe" };
  return (
    <div>
      <PageHeader title="Rentabilité" icon={<LineChart size={22} />} subtitle="Honoraires, coûts et marge de chaque opération, avec les alertes." />
      <ErrorBox error={error} />
      {!data ? <Spinner /> : <>
        <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3 mb-4">
          <Stat label="Honoraires (part agence)" value={money(data.totals.honoraires_agence_ht)} /><Stat label="Facturé HT" value={money(data.totals.facture_ht)} tone="info" />
          <Stat label="Encaissé TTC" value={money(data.totals.encaisse_ttc)} tone="ok" /><Stat label="Créances TTC" value={money(data.totals.creances_ttc)} tone="danger" />
          <Stat label="Coûts (interne + externe)" value={money(sumKnown(data.totals.cout_interne, data.totals.cout_externe))} hint={data.totals.incomplets?.cout_interne ? `${data.totals.incomplets.cout_interne} opération(s) sans coût horaire : total non calculé` : undefined} /><Stat label="Marge prévisionnelle" value={money(data.totals.marge_prev)} hint={data.totals.incomplets?.marge_prev ? `${data.totals.incomplets.marge_prev} opération(s) sans marge calculable` : undefined} tone={data.totals.marge_prev != null && data.totals.marge_prev < 0 ? "danger" : "ok"} /></div>
        <div className="grid xl:grid-cols-[1fr_420px] gap-4 items-start">
          <Card title="Par opération" pad={false}>{!data.rows.length ? <Empty title="Aucune opération visible">Le tableau économique d'une opération est visible de son équipe et des personnes habilitées (Coûts et rentabilité).</Empty> :
            <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-sm"><thead><tr><th>Opération</th><th className="text-right">Honoraires</th><th className="text-right">Facturé</th><th className="text-right">Heures</th><th className="text-right">Coûts</th><th className="text-right">Marge prév.</th><th>Alertes</th></tr></thead>
              <tbody>{data.rows.map((r: any) => <tr key={r.project_id}><td><Link className="py-1 hover:text-sage" to={`/projets/${r.project_id}?onglet=economie`}>{r.project}</Link></td>
                <td className="text-right tabular-nums">{money(r.honoraires_agence_ht)}</td><td className="text-right tabular-nums">{money(r.facture_ht)}</td>
                <td className="text-right tabular-nums">{h(r.heures_saisies)} / {h(r.heures_prevues)}</td><td className="text-right tabular-nums">{money(sumKnown(r.cout_interne, r.cout_externe))}</td>
                <td className={`text-right tabular-nums ${r.marge_prev != null && r.marge_prev < 0 ? "text-danger font-medium" : ""}`}>{money(r.marge_prev)}{r.marge_pct != null && <div className="text-mini text-muted">{String(r.marge_pct).replace(".", ",")} %</div>}</td>
                <td>{r.alertes.length ? <Chip cls={r.alertes.some((a: any) => a.level === "urgent") ? LEVEL_TONE.urgent : LEVEL_TONE.action}>{r.alertes.length}</Chip> : "—"}</td></tr>)}</tbody></table></div>}</Card>
          <Card title={`Alertes (${data.alerts.length})`} actions={<Select className="w-48 py-1 text-xs" value={rule} onChange={setRule} placeholder="Toutes" options={Object.entries(RULES).map(([value, label]) => ({ value, label }))} aria-label="Type d'alerte" />}>
            {!data.alerts.length ? <div className="text-sm text-ok">Aucune alerte.</div> : <ul className="space-y-2 text-sm">{data.alerts.filter((a: any) => !rule || a.rule === rule).map((a: any, i: number) => <li key={i} className="flex gap-2 items-start">
              <AlertTriangle size={14} className={a.level === "urgent" ? "text-danger mt-0.5" : "text-warn mt-0.5"} /><div><div className="text-xs text-muted">{RULES[a.rule]}{a.project ? ` · ${a.project}` : ""}</div>{a.message}<div className="text-mini text-muted">source : {a.source}</div></div></li>)}</ul>}</Card>
        </div>
      </>}
    </div>
  );
}

// ============================================================================================== COMMERCIAL
function OpportunityModal({ initial, onClose, onSaved, meta }: any) {
  const { toastError } = useApp();
  const clients = useApi<any[]>("/api/clients");
  const [f, setF] = useState<any>({ stage: "demande", ...initial });
  const [newClient, setNewClient] = useState("");
  const save = async () => {
    try {
      let client_id = f.client_id;
      if (!client_id && newClient.trim()) client_id = (await api.call("POST", "/api/clients", { name: newClient.trim(), kind: "particulier", status: "prospect" })).id;
      const body = { ...f, client_id: client_id || null };
      const r = f.id ? await api.call("PUT", `/api/opportunities/${f.id}`, body) : await api.call("POST", "/api/opportunities", body);
      onSaved(r); onClose();
    } catch (e) { toastError(e); }
  };
  return (
    <Modal open onClose={onClose} title={f.id ? "Opportunité" : "Nouvelle opportunité"} wide footer={<><button className="btn-secondary" onClick={onClose}>Annuler</button><AsyncButton onClick={save} disabled={!f.title?.trim()}>Enregistrer</AsyncButton></>}>
      <div className="grid sm:grid-cols-3 gap-3">
        <Field label="Intitulé" required className="sm:col-span-3"><input className="input" value={f.title || ""} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
        <Field label="Client ou prospect"><Select value={f.client_id || ""} onChange={(v) => setF({ ...f, client_id: v })} placeholder="—" options={(clients.data || []).map((c) => ({ value: c.id, label: `${c.name}${c.status === "prospect" ? " (prospect)" : ""}` }))} /></Field>
        {!f.client_id && <Field label="… ou nouveau prospect"><input className="input" value={newClient} onChange={(e) => setNewClient(e.target.value)} placeholder="Nom" /></Field>}
        <Field label="Origine"><Select value={f.source || ""} onChange={(v) => setF({ ...f, source: v })} placeholder="—" options={Object.entries(meta?.sources || {}).map(([value, label]: any) => ({ value, label }))} /></Field>
        <Field label="Étape"><Select value={f.stage} onChange={(v) => setF({ ...f, stage: v })} options={Object.entries(meta?.stages || {}).map(([value, label]: any) => ({ value, label }))} /></Field>
        <Field label="Programme"><input className="input" value={f.program || ""} onChange={(e) => setF({ ...f, program: e.target.value })} /></Field>
        <Field label="Commune"><input className="input" value={f.city || ""} onChange={(e) => setF({ ...f, city: e.target.value })} /></Field>
        <Field label="Travaux estimés"><NumberInput min={0} suffix="€ HT" value={f.estimated_works_ht ?? ""} onChange={(v) => setF({ ...f, estimated_works_ht: v })} /></Field>
        <Field label="Honoraires estimés"><NumberInput min={0} suffix="€ HT" value={f.estimated_fees_ht ?? ""} onChange={(v) => setF({ ...f, estimated_fees_ht: v })} /></Field>
        <Field label="Probabilité"><NumberInput integer min={0} max={100} suffix="%" value={f.probability ?? ""} onChange={(v) => setF({ ...f, probability: v })} /></Field>
        <Field label="Réponse attendue le"><input type="date" className="input" value={f.response_date || ""} onChange={(e) => setF({ ...f, response_date: e.target.value })} /></Field>
        {["perdue", "abandonnee"].includes(f.stage) && <Field label="Motif" required className="sm:col-span-3"><input className="input" value={f.outcome_reason || ""} onChange={(e) => setF({ ...f, outcome_reason: e.target.value })} /></Field>}
        <Field label="Notes" className="sm:col-span-3"><textarea className="input" value={f.notes || ""} onChange={(e) => setF({ ...f, notes: e.target.value })} /></Field>
      </div>
    </Modal>
  );
}

function ProposalModal({ opp, onClose, onSaved }: any) {
  const { toastError } = useApp();
  const st = useFeesSettings();
  const cat = useApi<any>("/api/mission/meta").data?.catalog || [];
  const [f, setF] = useState<any>({ mode: "forfait", lines: [] });
  return (
    <Modal open onClose={onClose} title={`Nouvelle proposition – ${opp.title}`} wide footer={<><button className="btn-secondary" onClick={onClose}>Annuler</button>
      <AsyncButton onClick={async () => { try { await api.call("POST", `/api/opportunities/${opp.id}/proposals`, { ...f, lines: f.lines.map((l: any) => ({ ...l, phase_code: l.phase_code || null })) }); onSaved(); onClose(); } catch (e) { toastError(e); } }}>Enregistrer (brouillon)</AsyncButton></>}>
      <div className="grid sm:grid-cols-3 gap-3 mb-3">
        <Field label="Mode"><Select value={f.mode} onChange={(v) => setF({ ...f, mode: v })} options={Object.entries(st?.modes || {}).map(([value, label]: any) => ({ value, label }))} /></Field>
        <Field label="Travaux (base)"><NumberInput min={0} suffix="€ HT" value={f.works_amount_ht ?? opp.estimated_works_ht ?? ""} onChange={(v) => setF({ ...f, works_amount_ht: v })} /></Field>
        <Field label="Taux"><NumberInput min={0} max={100} suffix="%" value={f.rate_percent ?? ""} onChange={(v) => setF({ ...f, rate_percent: v })} /></Field></div>
      <LinesEditor lines={f.lines} setLines={(l: any) => setF({ ...f, lines: l })} phases={cat} parties={[]} withParty={false} />
    </Modal>
  );
}

export function CommercialPage() {
  const { perms, toast, toastError } = useApp();
  const meta = useApi<any>("/api/commercial/meta").data;
  const { data, error, reload } = useApi<any>("/api/opportunities");
  const [edit, setEdit] = useState<any>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [prop, setProp] = useState<any>(null);
  const [convert, setConvert] = useState<any>(null);
  const nav = useNavigate();
  const write = canModule(perms, "commercial", "write");
  const cur = useMemo(() => data?.rows.find((r: any) => r.id === open), [data, open]);
  const pAct = async (id: string, a: string, ok: string) => { try { await api.call("POST", `/api/fee-proposals/${id}/${a}`, {}); toast(ok); reload(); } catch (e) { toastError(e); } };
  return (
    <div>
      <PageHeader title="Commercial" icon={<Handshake size={22} />} subtitle="Prospects, propositions d'honoraires et négociations."
        actions={write && <button className="btn-primary" onClick={() => setEdit({})}><Plus size={15} /> Opportunité</button>} />
      <ErrorBox error={error} />
      {!data ? <Spinner /> : <>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-4"><Stat label="En cours" value={data.rows.filter((r: any) => !["gagnee", "perdue", "abandonnee"].includes(r.stage)).length} />
          <Stat label="Honoraires en jeu" value={money(data.open_fees)} /><Stat label="Pondérés par la probabilité" value={money(data.weighted_fees)} tone="sage" />
          <Stat label="Gagnées / perdues" value={`${data.won} / ${data.lost}`} tone="info" /></div>
        <div className="flex flex-wrap gap-1 mb-3 text-xs">{Object.entries(meta?.stages || {}).map(([k, l]: any) => <Chip key={k}>{l} : {data.pipeline[k] || 0}</Chip>)}</div>
        <Card pad={false}>{!data.rows.length ? <Empty title="Aucune opportunité" /> : <TableScroll><table className="table text-sm"><thead><tr><th>Affaire</th><th>Client / prospect</th><th>Étape</th><th className="text-right">Honoraires est.</th><th className="text-right">Probabilité</th><th>Réponse le</th><th>Opération</th></tr></thead>
          <tbody>{data.rows.map((r: any) => <tr key={r.id} className="cursor-pointer hover:bg-sunken/50" onClick={() => setOpen(r.id)}>
            <td className="font-medium"><RowLink>{r.title}</RowLink><div className="text-mini text-muted">{meta?.sources?.[r.source] || ""}</div></td><td>{r.client_name || "—"}</td>
            <td><Chip cls={r.stage === "gagnee" ? "bg-ok/15 text-ok" : ["perdue", "abandonnee"].includes(r.stage) ? "bg-sunken text-muted" : "bg-info/15 text-info"}>{r.stage_label}</Chip></td>
            <td className="text-right tabular-nums">{money(r.estimated_fees_ht)}</td><td className="text-right">{r.probability != null ? `${r.probability} %` : "—"}</td><td>{dateFr(r.response_date)}</td>
            <td>{r.project_id ? <Link className="text-sage" to={`/projets/${r.project_id}`} onClick={(e) => e.stopPropagation()}>Ouvrir</Link> : "—"}</td></tr>)}</tbody></table></TableScroll>}</Card>
      </>}
      {cur && <Modal open onClose={() => setOpen(null)} title={cur.title} wide footer={<button className="btn-secondary" onClick={() => setOpen(null)}>Fermer</button>}>
        <div className="flex flex-wrap gap-2 mb-3 text-xs"><Chip>{cur.stage_label}</Chip>{cur.client_name && <Chip>{cur.client_name}</Chip>}{cur.estimated_fees_ht && <Chip>{money(cur.estimated_fees_ht)} HT estimés</Chip>}</div>
        <div className="flex flex-wrap gap-2 mb-4">{write && !cur.project_id && <><button className="btn-secondary py-1" onClick={() => setEdit(cur)}>Modifier</button>
          <button className="btn-secondary py-1" onClick={() => setProp(cur)}><Plus size={13} /> Proposition d'honoraires</button></>}
          {cur.stage === "gagnee" && !cur.project_id && write && <button className="btn-primary py-1" onClick={() => setConvert({ id: cur.id, code: "", name: cur.title })}><ArrowRight size={13} /> Créer l'opération</button>}</div>
        <h3 className="font-medium mb-2">Propositions (versions)</h3>
        {!cur.proposals.length ? <div className="text-sm text-muted">Aucune proposition.</div> : <TableScroll><table className="table text-sm"><thead><tr><th>Version</th><th>Intitulé</th><th className="text-right">Total HT</th><th>Statut</th><th /></tr></thead>
          <tbody>{cur.proposals.map((x: any) => <tr key={x.id}><td>v{x.version_number}</td><td>{x.title}<div className="text-mini text-muted">{x.lines.map((l: any) => `${l.phase_code || l.label} ${eur(l.amount_ht)}`).join(" · ")}</div></td>
            <td className="text-right tabular-nums">{money(x.total_ht)}</td><td><Chip cls={x.status === "acceptee" ? "bg-ok/15 text-ok" : x.status === "envoyee" ? "bg-info/15 text-info" : ""}>{x.status_label}{x.sent_at ? ` le ${dateFr(x.sent_at)}` : ""}</Chip></td>
            <td className="whitespace-nowrap">{write && x.status === "brouillon" && <button className="btn-ghost py-0.5" onClick={() => pAct(x.id, "send", "Proposition marquée transmise.")}><Send size={13} /> Transmise</button>}
              {write && x.status === "envoyee" && <><button className="btn-ghost py-0.5" onClick={() => pAct(x.id, "accept", "Proposition acceptée : affaire gagnée.")}>Acceptée</button><button className="btn-ghost py-0.5" onClick={() => pAct(x.id, "refuse", "Proposition refusée.")}>Refusée</button></>}</td></tr>)}</tbody></table></TableScroll>}
        <p className="text-mini text-muted mt-2">L'application n'envoie pas les offres : « Transmise » enregistre que vous l'avez envoyée. Une version transmise n'est plus modifiable.</p>
      </Modal>}
      {edit && <OpportunityModal initial={edit} meta={meta} onClose={() => setEdit(null)} onSaved={() => reload()} />}
      {prop && <ProposalModal opp={prop} onClose={() => setProp(null)} onSaved={reload} />}
      {convert && <Modal open onClose={() => setConvert(null)} title="Créer l'opération" footer={<><button className="btn-secondary" onClick={() => setConvert(null)}>Annuler</button>
        <AsyncButton disabled={!convert.code.trim()} onClick={async () => { try { const r = await api.call("POST", `/api/opportunities/${convert.id}/convert`, convert); toast("Opération créée avec ses phases et un contrat d'honoraires en brouillon."); nav(`/projets/${r.project_id}?onglet=honoraires`); } catch (e) { toastError(e); } }}>Créer</AsyncButton></>}>
        <Field label="Code de l'opération" required hint="ex. 26-12 NOR - CON"><input className="input" value={convert.code} onChange={(e) => setConvert({ ...convert, code: e.target.value })} /></Field>
        <Field label="Nom"><input className="input" value={convert.name} onChange={(e) => setConvert({ ...convert, name: e.target.value })} /></Field>
        <p className="text-xs text-muted mt-2">Repris sans ressaisie : client (devient client), phases de la proposition acceptée, contrat d'honoraires en brouillon à vérifier puis signer.</p></Modal>}
    </div>
  );
}

// ============================================================================================== PARAMÈTRES
export function BillingSettingsTab() {
  const { toast, toastError } = useApp();
  const { data, reload } = useApi<any>("/api/fees/settings");
  const [f, setF] = useState<any>(null);
  useEffect(() => { if (data) setF({ prefix: data.prefix, payment_days: data.payment_days, iban: data.iban, vat_number: data.vat_number, legal_form: data.legal_form, penalty_text: data.penalty_text, footer: data.footer }); }, [data]);
  if (!f) return <Spinner />;
  return (
    <Card title="Facturation des honoraires" className="mt-4">
      <div className="grid sm:grid-cols-2 gap-3">
        <Field label="Préfixe de numérotation" hint="Série continue : PRÉFIXE-AAAA-NNNN"><input className="input" value={f.prefix} onChange={(e) => setF({ ...f, prefix: e.target.value })} /></Field>
        <Field label="Délai de paiement par défaut (jours)"><NumberInput integer min={0} max={120} value={f.payment_days} onChange={(v) => setF({ ...f, payment_days: v })} /></Field>
        <Field label="Forme juridique et capital"><input className="input" value={f.legal_form} onChange={(e) => setF({ ...f, legal_form: e.target.value })} placeholder="SARL d'architecture au capital de …" /></Field>
        <Field label="N° de TVA intracommunautaire"><input className="input" value={f.vat_number} onChange={(e) => setF({ ...f, vat_number: e.target.value })} /></Field>
        <Field label="IBAN (règlement par virement)" className="sm:col-span-2"><input className="input" value={f.iban} onChange={(e) => setF({ ...f, iban: e.target.value })} /></Field>
        <Field label="Mention de pénalités de retard" className="sm:col-span-2"><textarea className="input" value={f.penalty_text} onChange={(e) => setF({ ...f, penalty_text: e.target.value })} /></Field>
        <Field label="Pied de facture" className="sm:col-span-2"><textarea className="input" value={f.footer} onChange={(e) => setF({ ...f, footer: e.target.value })} placeholder="Inscription à l'Ordre des architectes, assurance professionnelle…" /></Field>
      </div>
      <p className="text-xs text-muted mt-2">Nom, adresse et SIRET de l'agence sont repris de l'onglet « Agence ». Ces mentions sont figées sur chaque facture au moment de son émission.</p>
      <AsyncButton className="btn-primary mt-3" onClick={async () => { try { await api.call("PUT", "/api/fees/settings", f); toast("Réglages de facturation enregistrés."); reload(); } catch (e) { toastError(e); } }}>Enregistrer</AsyncButton>
    </Card>
  );
}

export function CostRatesTab() {
  const { perms, toast, toastError } = useApp();
  const { data, error, reload } = useApi<any[]>("/api/cost-rates");
  const users = useApi<any[]>("/api/users");
  const [f, setF] = useState<any>({ user_id: "", hourly_cost: "", valid_from: today() });
  if (error) return <div className="mt-4"><Notice tone="info">{error}</Notice></div>;
  return (
    <Card title="Coûts horaires internes (confidentiel)" className="mt-4">
      <p className="text-sm text-muted mb-3">Utilisés pour valoriser les temps passés. Un nouveau coût s'applique à partir de sa date d'effet : les temps antérieurs gardent le coût en vigueur à leur date. Accès réservé (module « Coûts et rentabilité »).</p>
      {!data ? <Spinner /> : <TableScroll><table className="table text-sm"><thead><tr><th>Collaborateur</th><th>À partir du</th><th className="text-right">Coût horaire</th><th>Note</th><th /></tr></thead>
        <tbody>{data.map((r) => <tr key={r.id}><td>{r.user}</td><td>{dateFr(r.valid_from)}</td><td className="text-right tabular-nums">{eur(Number(r.hourly_cost))}</td><td className="text-xs">{r.notes || ""}</td>
          <td>{perms.delete && <button className="btn-delete p-1" onClick={async () => { if (!(await confirmer("Les temps déjà valorisés gardent leur montant.", { title: "Supprimer ce taux ?", action: "Supprimer" }))) return; try { await api.del(`/api/cost-rates/${r.id}`); reload(); } catch (e) { toastError(e); } }} aria-label="Supprimer"><Trash2 size={13} /></button>}</td></tr>)}</tbody></table></TableScroll>}
      {canModule(perms, "couts", "write") && <div className="grid sm:grid-cols-[1fr_160px_160px_auto] gap-2 mt-3 items-end">
        <Field label="Collaborateur"><Select value={f.user_id} onChange={(v) => setF({ ...f, user_id: v })} placeholder="—" options={(users.data || []).map((u) => ({ value: u.id, label: u.full_name }))} /></Field>
        <Field label="Coût horaire"><NumberInput min={0} suffix="€/h" value={f.hourly_cost} onChange={(v) => setF({ ...f, hourly_cost: v })} /></Field>
        <Field label="À partir du"><input type="date" className="input" value={f.valid_from} onChange={(e) => setF({ ...f, valid_from: e.target.value })} /></Field>
        <AsyncButton disabled={!f.user_id || !f.hourly_cost} onClick={async () => { try { await api.call("POST", "/api/cost-rates", f); toast("Coût horaire enregistré."); setF({ ...f, hourly_cost: "" }); reload(); } catch (e) { toastError(e); } }}>Ajouter</AsyncButton></div>}
    </Card>
  );
}
