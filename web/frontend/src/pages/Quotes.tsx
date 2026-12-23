import {
  FileSpreadsheet, Upload, Scale, CheckCircle2, AlertTriangle, Trash2, Plus, Save, RefreshCw, Sparkles, Download, FileText, Building2, Eye, Filter, Camera, Mail,
  MapPin, Square, ArrowUpRight, Crosshair, X, ScanLine,
} from "lucide-react";
import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, blobUrl, download } from "../lib/api";
import { useApi, useApp } from "../lib/app";
import { saisir } from "../lib/confirm";
import { CMP_STATUS, dateFr, DOC_KINDS, eur, LINE_STATUS, num, OFFER_KINDS, parseNum, QUOTE_STATUS, toNum } from "../lib/format";
import { AsyncButton, Card, Empty, ErrorBox, Field, Markdown, Modal, Notice, NumberInput, PageHeader, Select, Spinner, Tabs } from "../components/ui";
import { PageImage, PdfPages } from "./Documents";
import { AnnotLayer, type Annotation, type Outil } from "../components/DocViewers";

export function NeedProject({ what }: { what: string }) {
  const { projects, setProjectId } = useApp();
  return (
    <div className="card p-8 max-w-xl mx-auto text-center">
      <div className="font-medium">Sélectionnez un projet</div>
      <p className="text-sm text-muted mt-1 mb-4">{what} se rattache à un projet. Choisissez-le ci-dessous ou dans le sélecteur en haut de l'écran.</p>
      <Select value="" onChange={(v) => setProjectId(v || null)} placeholder="— Choisir un projet —" options={projects.map((p) => ({ value: p.id, label: `${p.code} – ${p.name}` }))} />
    </div>
  );
}

const CLAUSE_STATUS: Record<string, string> = { present: "Trouvée", ambigu: "À préciser", absent: "Non communiquée" };

/** Clauses contractuelles repérées dans le texte de la pièce (lecture seule) : valeur, page source, ou « Information non communiquée ». */
function Clauses({ c }: { c: any }) {
  const rows = Object.entries(c.clauses || {}) as [string, any][];
  return (
    <Card title="Clauses contractuelles" pad={false}>
      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-xs">
        <thead><tr><th>Clause</th><th>Valeur lue</th><th>Constat</th><th>Page</th></tr></thead>
        <tbody>{rows.map(([k, v]) => (
          <tr key={k}>
            <td className="font-medium">{v.label}</td>
            <td className={v.status === "absent" ? "text-muted" : ""} title={v.text || undefined}>{v.value}</td>
            <td className={v.status === "present" ? "" : "text-warn"}>{CLAUSE_STATUS[v.status] || v.status}</td>
            <td className="text-muted">{v.page ?? "—"}</td>
          </tr>))}</tbody>
      </table></div>
      <p className="text-xs text-muted px-4 py-3">{c.avertissement}</p>
    </Card>
  );
}

function Dropzone({ onFiles, accept, label, camera = false }: { onFiles: (f: File[]) => void; accept?: string; label: string; camera?: boolean }) {
  const [over, setOver] = useState(false);
  const ref = useRef<HTMLInputElement>(null);
  // un seul champ de fichier : le bouton « Prendre une photo » lui demande l'appareil photo, le temps d'une prise
  const reset = (el: HTMLInputElement) => { el.removeAttribute("capture"); if (accept) el.accept = accept; else el.removeAttribute("accept"); el.multiple = true; };
  const photo = () => { const el = ref.current; if (!el) return; el.setAttribute("capture", "environment"); el.accept = "image/*"; el.multiple = false; el.click(); };
  return (
    <div onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); onFiles(Array.from(e.dataTransfer.files)); }}
      onClick={() => { const el = ref.current; if (el) { reset(el); el.click(); } }} role="button" tabIndex={0}
      className={`rounded-xl border-2 border-dashed p-6 text-center cursor-pointer transition ${over ? "border-sage bg-sage/10" : "border-line hover:border-sage"}`}>
      <Upload className="mx-auto text-muted" size={22} />
      <div className="text-sm font-medium mt-2">{label}</div>
      <div className="text-xs text-muted mt-1">Glissez-déposez ou cliquez · PDF (natifs ou scannés), photos (JPG, PNG, HEIC), XLS, XLSX, ODS, CSV, DOC, DOCX, ODT, RTF, courriels .eml, ZIP</div>
      <input ref={ref} type="file" multiple hidden accept={accept} onChange={(e) => { onFiles(Array.from(e.target.files || [])); e.target.value = ""; reset(e.target); }} />
      {camera && <button type="button" className="btn-secondary mt-3" onClick={(e) => { e.stopPropagation(); photo(); }}><Camera size={15} /> Prendre une photo</button>}
    </div>
  );
}

function Totals({ q }: { q: any }) {
  const c = q.computed || {};
  const rows = [["Total HT", c.total_ht, q.declared_ht], ["TVA", c.total_tva, q.declared_tva], ["Total TTC", c.total_ttc, q.declared_ttc]];
  return (
    <table className="table">
      <thead><tr><th></th><th className="text-right">Recalculé (moteur)</th><th className="text-right">Déclaré (devis)</th><th className="text-right">Écart</th></tr></thead>
      <tbody>
        {rows.map(([l, a, b]: any) => {
          const gap = a !== undefined && b !== null && b !== undefined ? Math.round((b - a) * 100) / 100 : null;
          return <tr key={l}><td className="font-medium">{l}</td><td className="text-right tabular-nums">{eur(a)}</td><td className="text-right tabular-nums">{eur(b)}</td>
            <td className={`text-right tabular-nums ${gap && Math.abs(gap) > 1 ? "text-danger font-medium" : "text-muted"}`}>{gap === null ? "—" : eur(gap)}</td></tr>;
        })}
        {(c.by_rate || []).map((r: any) => <tr key={r.rate}><td className="text-muted">dont TVA {String(r.rate).replace(".", ",")} %</td><td className="text-right tabular-nums text-muted">base {eur(r.base)} → {eur(r.tva)}</td><td /><td /></tr>)}
        {c.options_ht > 0 && <tr><td className="text-muted">Options (non comprises)</td><td className="text-right tabular-nums">{eur(c.options_ht)}</td><td /><td /></tr>}
        {c.variants_ht > 0 && <tr><td className="text-muted">Variantes (non comprises)</td><td className="text-right tabular-nums">{eur(c.variants_ht)}</td><td /><td /></tr>}
        {c.to_check_ht > 0 && <tr><td className="text-muted">Lignes à vérifier (non comprises)</td><td className="text-right tabular-nums">{eur(c.to_check_ht)}</td><td /><td /></tr>}
      </tbody>
    </table>
  );
}

function Specs({ projectId, lotId, lots }: { projectId: string; lotId: string; lots: any[] }) {
  const { perms, toast, toastError } = useApp();
  const dp = useApi<any[]>(`/api/dpgf-items?project_id=${projectId}${lotId ? `&lot_id=${lotId}` : ""}`);
  const cc = useApi<any[]>(`/api/cctp?project_id=${projectId}${lotId ? `&lot_id=${lotId}` : ""}`);
  const [busy, setBusy] = useState(false);
  const upload = async (kind: "dpgf" | "cctp", files: File[]) => {
    if (!files[0]) return;
    const fd = new FormData();
    fd.append("file", files[0]);
    fd.append("project_id", projectId);
    if (lotId) fd.append("lot_id", lotId);
    setBusy(true);
    try {
      const r = await api.upload(`/api/${kind}/import`, fd);
      toast(`${kind.toUpperCase()} importé : ${r.count} ${kind === "dpgf" ? "ligne(s)" : "article(s)"} reconnu(s).`);
      kind === "dpgf" ? dp.reload() : cc.reload();
    } catch (e) { toastError(e); } finally { setBusy(false); }
  };
  const lotName = lots.find((l) => l.id === lotId);
  return (
    <div className="grid lg:grid-cols-2 gap-6">
      <Card title={`DPGF ${lotName ? `– Lot ${lotName.code}` : "(tous lots)"}`} actions={<span className="text-xs text-muted">{dp.data?.length || 0} ligne(s)</span>}>
        {perms.write && <div className="mb-3"><Dropzone label={busy ? "Import en cours…" : "Importer la DPGF (Excel, CSV ou PDF)"} onFiles={(f) => upload("dpgf", f)} /></div>}
        {!dp.data?.length ? <Empty title="Aucune DPGF">La DPGF sert de référence au comparateur (quantités, unités, prix estimés).</Empty> : (
          <div className="overflow-x-auto max-h-96 scrollbar-thin" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table">
            <thead><tr><th>N°</th><th>Désignation</th><th>U</th><th className="text-right">Qté</th><th className="text-right">PU estimé</th><th>CCTP</th></tr></thead>
            <tbody>{dp.data.map((d) => <tr key={d.id}><td>{d.code}</td><td>{d.designation}</td><td>{d.unit}</td><td className="text-right tabular-nums">{num(d.quantity)}</td>
              <td className="text-right tabular-nums">{eur(d.estimated_unit_price)}</td><td className="text-muted">{d.cctp_ref}</td></tr>)}</tbody>
          </table></div>)}
      </Card>
      <Card title={`CCTP ${lotName ? `– Lot ${lotName.code}` : "(tous lots)"}`} actions={<span className="text-xs text-muted">{cc.data?.length || 0} article(s)</span>}>
        {perms.write && <div className="mb-3"><Dropzone label={busy ? "Import en cours…" : "Importer le CCTP (PDF ou Word)"} onFiles={(f) => upload("cctp", f)} /></div>}
        {!cc.data?.length ? <Empty title="Aucun CCTP analysé">Les articles et exigences techniques (classes de béton, DTU, épaisseurs…) sont repérés pour contrôler les offres.</Empty> : (
          <ul className="divide-y divide-line max-h-96 overflow-y-auto scrollbar-thin">{cc.data.map((r) => (
            <li key={r.id} className="py-2"><div className="text-sm font-medium">Art. {r.article} – {r.title}</div>
              <div className="flex flex-wrap gap-1 mt-1">{(r.keywords || []).map((k: string) => <span key={k} className="chip bg-sunken text-muted">{k}</span>)}</div></li>))}</ul>)}
      </Card>
    </div>
  );
}

/* ---------------------------------------------------------------- phase 2 : lot de chaque ligne */
const MOTIF_TONE: Record<string, string> = {
  confiance_insuffisante: "bg-warn/15 text-warn", ambigue: "bg-warn/15 text-warn", lot_different: "bg-danger/15 text-danger",
  commune: "bg-info/15 text-info", sans_lot: "bg-sunken text-muted", non_reconnue: "bg-sunken text-muted",
};
const pct = (x: number | null | undefined) => (x === null || x === undefined ? "—" : `${Math.round(x * 100)} %`);
const Key = ({ k }: { k: string }) => <kbd className="text-mini border border-line rounded-lg px-1.5">{k}</kbd>;
const lotLabel = (l: any) => `Lot ${l.code} – ${l.name}`;

/** Puce du lot d'une ligne de devis : classée par le moteur, à valider, confirmée ou rejetée par une personne. */
export function LotChip({ l, lots }: { l: any; lots: Record<string, any> }) {
  const c = l.lot_classification;
  if (!c) return <span className="text-muted">—</span>;
  const lot = l.lot_id ? lots[l.lot_id] : null;
  const prop = c.proposition;
  const v = c.validation;
  if (c.statut === "rejetee") return <span className="chip bg-sunken text-muted" title={v?.note || ""}>Aucun lot</span>;
  if (c.statut === "confirmee" && lot) return <span className="chip bg-ok/15 text-ok" title={`Confirmé le ${dateFr(v?.le)}`}>Lot {lot.code} · confirmé</span>;
  if (c.statut === "classee" && lot) return <span className="chip bg-sunken text-muted" title={c.explication}>Lot {lot.code} · {pct(c.confiance)}</span>;
  return <span><span className="chip bg-warn/15 text-warn" title={c.explication}>À valider</span>
    {prop?.code && <div className="text-micro text-muted mt-0.5">proposé : lot {prop.code}</div>}</span>;
}

/** File « À valider » : J/K suivant/précédent, A accepter, C corriger, R rejeter, S passer ; Ctrl Z annule la dernière décision. */
function LotQueue({ projectId, lotId, lots, onChanged }: { projectId: string; lotId: string; lots: any[]; onChanged: () => void }) {
  const { perms, toast, toastError } = useApp();
  const items = useApi<any[]>(`/api/analysis/a-valider?project_id=${projectId}${lotId ? `&lot_id=${lotId}` : ""}`);
  const [idx, setIdx] = useState(0);
  const [corr, setCorr] = useState<string | null>(null);
  const [undo, setUndo] = useState<{ id: string; label: string } | null>(null);
  const [batch, setBatch] = useState<{ min: string; apercu?: any } | null>(null);
  const undoTimer = useRef<number | null>(null);
  const list = items.data || [];
  const cur = list[Math.min(idx, Math.max(0, list.length - 1))];
  const lotName = lots.find((l) => l.id === lotId);
  const after = (label: string, it: any) => {
    if (undoTimer.current) window.clearTimeout(undoTimer.current);
    setUndo({ id: it.line_id, label });
    undoTimer.current = window.setTimeout(() => setUndo(null), 10000);
    setCorr(null);
    items.reload(); onChanged();
  };
  const act = async (action: string, extra: any = {}) => {
    if (!cur || !perms.write) return;
    try {
      await api.call("POST", `/api/analysis/lignes/${cur.line_id}/lot`, { action, version: cur.version, ...extra });
      const lot = lots.find((l) => l.id === (extra.lot_id || cur.classement.proposition?.lot_id));
      after(action === "rejeter" ? "Rejeté : la ligne ne relève d'aucun lot" : `${action === "corriger" ? "Corrigé" : "Accepté"} : lot ${lot?.code ?? ""}`, cur);
    } catch (e) { toastError(e); }
  };
  const cancel = async () => {
    if (!undo) return;
    try {
      await api.call("POST", `/api/analysis/lignes/${undo.id}/lot`, { action: "annuler" });
      if (undoTimer.current) window.clearTimeout(undoTimer.current);
      setUndo(null); toast("Décision annulée : la ligne est de nouveau à valider."); items.reload(); onChanged();
    } catch (e) { toastError(e); }
  };
  const keys = useRef<(e: KeyboardEvent) => void>(() => {});
  keys.current = (e: KeyboardEvent) => {
    const t = e.target as HTMLElement;
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z" && undo && !["INPUT", "TEXTAREA"].includes(t.tagName)) { e.preventDefault(); cancel(); return; }
    if (e.ctrlKey || e.metaKey || e.altKey || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName) || t.isContentEditable || document.querySelector("[role=dialog]")) return;
    const k = e.key.toLowerCase();
    if (k === "j") setIdx((i) => Math.min(i + 1, list.length - 1));
    else if (k === "k") setIdx((i) => Math.max(i - 1, 0));
    else if (k === "s") setIdx((i) => (i + 1 < list.length ? i + 1 : 0));
    else if (k === "a" && cur?.classement.proposition?.lot_id) act("accepter");
    else if (k === "r") act("rejeter");
    else if (k === "c" && perms.write) setCorr(cur?.classement.proposition?.lot_id || "");
    else return;
    e.preventDefault();
  };
  useEffect(() => {
    const h = (e: KeyboardEvent) => keys.current(e);
    window.addEventListener("keydown", h);
    return () => { window.removeEventListener("keydown", h); if (undoTimer.current) window.clearTimeout(undoTimer.current); };
  }, []);
  useEffect(() => { setIdx(0); setBatch(null); }, [lotId]);
  useEffect(() => { document.querySelector("[data-lot-queue] [aria-current=true]")?.scrollIntoView({ block: "nearest" }); }, [idx, list.length]);
  const preview = async () => {
    try {
      const r = await api.call("POST", "/api/analysis/a-valider/accepter-en-lot", { project_id: projectId, lot_id: lotId, confiance_min: (parseNum(batch?.min || "") ?? 90) / 100, apercu: true });
      setBatch({ min: batch?.min || "90", apercu: r });
    } catch (e) { toastError(e); }
  };
  const runBatch = async () => {
    try {
      const r = await api.call("POST", "/api/analysis/a-valider/accepter-en-lot", { project_id: projectId, lot_id: lotId, confiance_min: (parseNum(batch?.min || "") ?? 90) / 100 });
      toast(`${r.nombre} ligne(s) acceptée(s) en lot ${lotName?.code}.`); setBatch(null); items.reload(); onChanged();
    } catch (e) { toastError(e); }
  };
  if (items.loading && !items.data) return <Spinner />;
  if (!list.length) return <Card><Empty title={lotId ? "Tout est validé pour ce lot" : "Tout est validé pour ce projet"} icon={<CheckCircle2 size={20} />}>
    Aucune ligne n'attend de décision sur son lot. Les lignes classées par le moteur restent modifiables depuis la fiche de chaque devis.</Empty></Card>;
  const c = cur.classement;
  return (
    <div className="space-y-4">
      {undo && <Notice tone="ok"><span>{undo.label}.</span><button className="underline ml-2" onClick={cancel}>Annuler (Ctrl Z)</button></Notice>}
      <div className="grid lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-6">
        <Card title={`${list.length} ligne(s) à valider${lotName ? ` – Lot ${lotName.code}` : ""}`} pad={false}
          actions={perms.write && lotId && <button className="btn-secondary py-1" onClick={() => setBatch(batch ? null : { min: "90" })}>Accepter en lot…</button>}>
          {batch && <div className="p-3 border-b border-line space-y-2">
            <div className="text-xs text-muted">Seules les lignes proposées au lot {lotName?.code} pour une confiance inférieure au seuil sont concernées : jamais une ligne ambiguë, commune, sans lot ou d'un autre lot que celui de sa pièce.</div>
            <div className="flex flex-wrap items-end gap-2">
              <Field label="Confiance minimale"><NumberInput className="w-24" value={batch.min} onChange={(v) => setBatch({ min: v })} min={50} max={100} integer suffix="%" /></Field>
              <AsyncButton className="btn-secondary" onClick={preview}>Compter</AsyncButton>
              {batch.apercu && (batch.apercu.nombre > 0
                ? <AsyncButton className="btn-primary" onClick={runBatch}>{batch.apercu.message}</AsyncButton>
                : <span className="text-xs text-muted">Aucune ligne ne remplit ces conditions.</span>)}
            </div></div>}
          <ul data-lot-queue className="divide-y divide-line max-h-[32rem] overflow-y-auto scrollbar-thin">{list.map((it, i) => (
            <li key={it.line_id}><button className={`w-full text-left px-4 py-2 ${it === cur ? "bg-sunken" : "hover:bg-sunken/50"}`} aria-current={it === cur} onClick={() => setIdx(i)}>
              <div className="text-sm truncate">{it.designation}</div>
              <div className="flex flex-wrap items-center gap-1 mt-0.5 text-micro text-muted"><span className={`chip ${MOTIF_TONE[it.classement.motif_file] || "bg-sunken text-muted"}`}>{it.classement.motif_libelle}</span>
                <span>{it.company || "Entreprise non identifiée"}</span>{it.classement.proposition?.code && <span>· proposé : lot {it.classement.proposition.code} ({pct(it.classement.confiance)})</span>}</div>
            </button></li>))}</ul>
          <div className="p-3 text-mini text-muted flex flex-wrap gap-x-3 gap-y-1"><span><Key k="J" /> <Key k="K" /> suivante / précédente</span><span><Key k="A" /> accepter</span>
            <span><Key k="C" /> corriger</span><span><Key k="R" /> rejeter</span><span><Key k="S" /> passer</span></div>
        </Card>
        <Card title={cur.designation} actions={<span className={`chip ${MOTIF_TONE[c.motif_file] || "bg-sunken text-muted"}`}>{c.motif_libelle}</span>}>
          <div className="space-y-4">
            <div className="grid sm:grid-cols-3 gap-3 text-sm">
              <div><div className="label">Proposition</div>{c.proposition ? <span className="font-medium">{lotLabel(c.proposition)}</span> : <span className="text-muted">Aucune</span>}</div>
              <div><div className="label">Confiance</div><span className="tabular-nums">{c.proposition ? pct(c.confiance) : "—"}</span> <span className="text-xs text-muted">seuil {pct(c.seuil)}</span></div>
              <div><div className="label">Provenance</div><span className="text-muted">Moteur de règles, à partir du libellé{c.famille ? ` (« ${c.famille.libelle} »)` : ""}</span></div>
            </div>
            <p className="text-sm">{c.explication}</p>
            {(c.candidats || []).length > 0 && <div><div className="label">Indices par lot</div>
              <ul className="space-y-1">{c.candidats.map((k: any) => (
                <li key={k.lot_id} className="text-xs"><span className="font-medium">Lot {k.code}</span> <span className="text-muted">({pct(k.score)})</span> : {(k.indices || []).map((x: any) => x.texte).join(" ; ")}</li>))}</ul></div>}
            <div><div className="label">Extrait du document source</div>
              <pre className="text-xs whitespace-pre-wrap bg-sunken rounded-md p-3">{cur.raw || cur.designation}</pre>
              <div className="text-xs text-muted mt-1">{[cur.company, cur.quote_reference, cur.page ? `p. ${cur.page}` : null].filter(Boolean).join(" · ")} · <Link className="text-sage" to={`/devis/${cur.quote_id}`}>ouvrir le devis</Link></div></div>
            {perms.write && (corr !== null ? (
              <div className="flex flex-wrap items-end gap-2">
                <Field label="Lot de la ligne" className="w-72"><Select autoFocus value={corr} onChange={setCorr} placeholder="Choisir le lot…" options={lots.map((l) => ({ value: l.id, label: lotLabel(l) }))} /></Field>
                <AsyncButton disabled={!corr} onClick={() => act("corriger", { lot_id: corr })}>Confirmer ce lot</AsyncButton>
                <button className="btn-secondary" onClick={() => setCorr(null)}>Annuler</button>
              </div>) : (
              <div className="flex flex-wrap gap-2">
                <AsyncButton disabled={!c.proposition?.lot_id} onClick={() => act("accepter")} title={c.proposition ? "" : "Aucune proposition : corrigez ou rejetez"}>Accepter <Key k="A" /></AsyncButton>
                <button className="btn-secondary" onClick={() => setCorr(c.proposition?.lot_id || "")}>Corriger <Key k="C" /></button>
                <AsyncButton className="btn-secondary" onClick={() => act("rejeter")}>Aucun lot <Key k="R" /></AsyncButton>
                <button className="btn-ghost" onClick={() => setIdx((i) => (i + 1 < list.length ? i + 1 : 0))}>Passer <Key k="S" /></button>
              </div>))}
          </div>
          <div className="mt-4 text-mini text-muted">Le classement est une proposition du moteur de règles : la ligne n'est rattachée à un lot qu'une fois acceptée ou corrigée. Chaque décision est tracée (auteur, date) et peut être annulée.</div>
        </Card>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------------------------------ phase 5 : observations */
const OBS_STATUS_CLS: Record<string, string> = {
  proposee: "border border-dashed border-info bg-info/10 text-info", a_revoir: "bg-warn/15 text-warn", validee: "bg-ok/15 text-ok",
  rejetee: "bg-sunken text-muted line-through", resolue: "bg-sunken text-muted",
};
const OBS_FILTRES = [{ value: "a_traiter", label: "À traiter (à valider, à revoir)" }, { value: "validee", label: "Validées" },
  { value: "rejetee", label: "Rejetées" }, { value: "resolue", label: "Résolues" }, { value: "toutes", label: "Toutes" }];
const ANNOT_TYPES = [{ value: "erreur", label: "Erreur" }, { value: "omission", label: "Omission" }, { value: "prix_suspect", label: "Prix suspect" },
  { value: "question", label: "Question" }, { value: "recommandation", label: "Recommandation" }, { value: "a_verifier", label: "À vérifier" }, { value: "valide", label: "Validé" }];
const OUTILS: { id: Exclude<Outil, null>; label: string; key: string; icon: ReactNode }[] = [
  { id: "repere", label: "Note", key: "N", icon: <MapPin size={14} /> }, { id: "zone", label: "Zone", key: "Z", icon: <Square size={14} /> },
  { id: "fleche", label: "Flèche", key: "F", icon: <ArrowUpRight size={14} /> }];
const aTraiter = (o: any) => o.status === "proposee" || o.status === "a_revoir";
const recentKey = (pid: string, lot: string) => `a41.obs.recent.${pid}.${lot || "tous"}`;

/** File des observations du projet (ou du lot) : de chaque observation au document source, et de chaque annotation à
 *  ses observations. Les propositions de l'analyse restent « à valider » tant qu'une personne n'a pas décidé. */
function ObservationsQueue({ projectId, lotId, obs, initialObs }: { projectId: string; lotId: string; obs: ReturnType<typeof useApi<any[]>>; initialObs?: string | null }) {
  const { perms, toast, toastError } = useApp();
  const [filtre, setFiltre] = useState("a_traiter");
  const [curId, setCurId] = useState<string | null>(initialObs || null);
  const [flashKey, setFlashKey] = useState(0);
  const [tool, setTool] = useState<Outil>(null);
  const [atype, setAtype] = useState("a_verifier");
  const [undo, setUndo] = useState<{ id: string; label: string } | null>(null);
  const [recent, setRecent] = useState<string[]>([]);
  const undoTimer = useRef<number | null>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const all = useMemo(() => (obs.data || []).filter((o) => !lotId || o.lot_id === lotId), [obs.data, lotId]);
  const numero = useMemo(() => Object.fromEntries((obs.data || []).map((o, i) => [o.id, i + 1])), [obs.data]);
  const list = all.filter((o) => filtre === "toutes" || (filtre === "a_traiter" ? aTraiter(o) : o.status === filtre));
  const cur = list.find((o) => o.id === curId) || all.find((o) => o.id === curId) || list[0];
  const idx = list.indexOf(cur);
  useEffect(() => { try { setRecent(JSON.parse(localStorage.getItem(recentKey(projectId, lotId)) || "[]")); } catch { setRecent([]); } }, [projectId, lotId]);
  useEffect(() => { if (initialObs) { setCurId(initialObs); setFiltre("toutes"); setFlashKey((k) => k + 1); } }, [initialObs]);
  useEffect(() => { listRef.current?.querySelector("[aria-current=true]")?.scrollIntoView({ block: "nearest" }); }, [cur?.id, list.length]);
  useEffect(() => { setTool(null); }, [cur?.id]);
  const select = (o: any, open = false) => {
    if (!o) return;
    setCurId(o.id);
    if (open) {
      setFlashKey((k) => k + 1);
      const r = [o.id, ...recent.filter((x) => x !== o.id)].slice(0, 5);
      setRecent(r); localStorage.setItem(recentKey(projectId, lotId), JSON.stringify(r));
      window.setTimeout(() => panelRef.current?.focus(), 0);
    }
  };
  const pickObservation = (id: string) => {
    const o = all.find((x) => x.id === id) || (obs.data || []).find((x) => x.id === id);
    if (!o) { toast("Cette observation n'est pas dans la liste du lot affiché : choisissez « Tous les lots ».", "info"); return; }
    if (!list.includes(o)) setFiltre("toutes");
    select(o, true);
  };
  const decide = async (action: "valider" | "rejeter" | "resoudre") => {
    if (!cur) return;
    let note: string | null = null;
    if (action === "rejeter") {
      note = await saisir("Motif du rejet (conservé dans l'historique de l'observation) :", { title: `Rejeter ${cur.reference}`, action: "Rejeter", long: true });
      if (!note || !note.trim()) return;
    }
    try {
      await api.call("POST", `/api/analysis/observations/${cur.id}/${action}`, { version: cur.version, ...(note ? { note } : {}) });
      const next = list[idx + 1] || list[idx - 1];
      if (action !== "resoudre") {
        if (undoTimer.current) window.clearTimeout(undoTimer.current);
        setUndo({ id: cur.id, label: `${cur.reference} ${action === "valider" ? "validée" : "rejetée"}` });
        undoTimer.current = window.setTimeout(() => setUndo(null), 10000);
      } else toast(`${cur.reference} résolue.`);
      if (filtre === "a_traiter" && next) setCurId(next.id);
      obs.reload();
    } catch (e) { toastError(e); }
  };
  const cancel = async () => {
    if (!undo) return;
    try {
      await api.call("POST", `/api/analysis/observations/${undo.id}/annuler_decision`, {});
      if (undoTimer.current) window.clearTimeout(undoTimer.current);
      setCurId(undo.id); setUndo(null); toast("Décision annulée : l'observation est de nouveau à valider."); obs.reload();
    } catch (e) { toastError(e); }
  };
  const proposer = async () => {
    try {
      const r = await api.call("POST", "/api/analysis/proposer", { project_id: projectId, lot_id: lotId || null });
      toast(r.creees ? `${r.creees} observation(s) proposée(s) par l'analyse, dont ${r.annotations_proposees} avec une zone à valider sur le document.`
        : `Aucun nouveau constat${r.deja_proposees ? ` (${r.deja_proposees} déjà proposé(s))` : ""}.`);
      setFiltre("a_traiter"); obs.reload();
    } catch (e) { toastError(e); }
  };
  const keys = useRef<(e: KeyboardEvent) => void>(() => {});
  keys.current = (e: KeyboardEvent) => {
    const t = e.target as HTMLElement;
    const typing = ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName) || t.isContentEditable || !!document.querySelector("[role=dialog]");
    if (e.key === "Escape" && tool) { e.preventDefault(); setTool(null); return; }
    if (e.altKey && e.key === "ArrowLeft" && !typing) {
      e.preventDefault(); setTool(null);
      (listRef.current?.querySelector("[aria-current=true]") as HTMLElement | null)?.focus();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z" && undo && !typing) { e.preventDefault(); cancel(); return; }
    if (e.ctrlKey || e.metaKey || e.altKey || typing) return;
    const k = e.key.toLowerCase();
    if (k === "j") select(list[Math.min(idx + 1, list.length - 1)]);
    else if (k === "k") select(list[Math.max(idx - 1, 0)]);
    else if (e.key === "Enter" && t.closest("[data-obs-list]")) select(cur, true);
    else if (k === "v" && perms.validate && cur && ["proposee", "a_revoir"].includes(cur.status)) decide("valider");
    else if (k === "r" && perms.validate && cur && ["proposee", "a_revoir"].includes(cur.status)) decide("rejeter");
    else if (perms.write && OUTILS.some((x) => x.key.toLowerCase() === k)) setTool(OUTILS.find((x) => x.key.toLowerCase() === k)!.id);
    else return;
    e.preventDefault();
  };
  useEffect(() => {
    const h = (e: KeyboardEvent) => keys.current(e);
    window.addEventListener("keydown", h);
    return () => { window.removeEventListener("keydown", h); if (undoTimer.current) window.clearTimeout(undoTimer.current); };
  }, []);
  if (obs.loading && !obs.data) return <Spinner />;
  const head = (
    <div className="flex flex-wrap items-center gap-2">
      <Select className="w-64" value={filtre} onChange={setFiltre} options={OBS_FILTRES} aria-label="Observations affichées" />
      {perms.write && <AsyncButton className="btn-secondary py-1" onClick={proposer}><Sparkles size={14} /> Proposer depuis l'analyse</AsyncButton>}
    </div>);
  if (!all.length) return <Card><Empty title="Aucune observation" icon={<CheckCircle2 size={20} />}>
    L'analyse propose des observations sourcées à partir des contrôles des devis, de la comparaison des offres et des pièces financières lues. Rien n'est posé définitivement sans votre accord.
    {perms.write && <div className="mt-3"><AsyncButton onClick={proposer}><Sparkles size={14} /> Proposer depuis l'analyse</AsyncButton></div>}</Empty></Card>;
  const recents = recent.map((id) => all.find((o) => o.id === id)).filter(Boolean) as any[];
  return (
    <div className="space-y-4">
      {undo && <Notice tone="ok"><span>{undo.label}.</span><button className="underline ml-2" onClick={cancel}>Annuler (Ctrl Z)</button></Notice>}
      <div className="grid lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-6">
        <Card title={`${list.length} observation(s)`} pad={false}>
          <div className="px-4 pb-3 border-b border-line">{head}</div>
          {!list.length ? <div className="p-4"><Empty title={filtre === "a_traiter" ? "Rien à traiter" : "Aucune observation dans ce filtre"} icon={<CheckCircle2 size={20} />}>
            {filtre === "a_traiter" ? "Toutes les observations ont reçu une décision." : "Changez de filtre pour voir les autres."}</Empty></div> : (
            <ul data-obs-list ref={listRef} className="divide-y divide-line max-h-[36rem] overflow-y-auto scrollbar-thin" aria-label="Observations">{list.map((o) => {
              const s = (o.sources || []).find((x: any) => x.type === "document");
              return (
                <li key={o.id}><button className={`w-full text-left px-4 py-2 ${o === cur ? "bg-sunken" : "hover:bg-sunken/50"} ${o.status === "resolue" || o.status === "rejetee" ? "opacity-60" : ""}`}
                  aria-current={o === cur} data-obs-id={o.id} onClick={() => select(o, true)}>
                  <div className="text-sm truncate"><span className="text-muted tabular-nums">n° {numero[o.id]}</span> {o.title}</div>
                  <div className="flex flex-wrap items-center gap-1 mt-0.5 text-micro text-muted">
                    <span className={`chip ${OBS_STATUS_CLS[o.status] || "bg-sunken text-muted"}`}>{o.status === "proposee" ? "À valider" : o.status_label}</span>
                    <span>{o.nature_label}</span><span>· {o.origin === "regle" ? "proposée par l'analyse" : o.origin_label}</span>
                    {s?.page && <span>· p. {s.page}</span>}{s && !s.bbox && <span>· position non disponible</span>}
                  </div>
                </button></li>);
            })}</ul>)}
          {recents.length > 0 && <div className="px-4 py-2 border-t border-line text-mini text-muted flex flex-wrap items-center gap-1">Consultées récemment :
            {recents.map((o) => <button key={o.id} className="underline" onClick={() => pickObservation(o.id)}>n° {numero[o.id]}</button>)}</div>}
          <div className="p-3 border-t border-line text-mini text-muted flex flex-wrap gap-x-3 gap-y-1"><span><Key k="J" /> <Key k="K" /> suivante / précédente</span>
            <span><Key k="Entrée" /> ouvrir la source</span><span><Key k="V" /> valider</span><span><Key k="R" /> rejeter</span><span><Key k="Ctrl Z" /> annuler</span>
            <span><Key k="N" /> <Key k="Z" /> <Key k="F" /> annoter</span><span><Key k="Échap" /> abandonner</span><span><Key k="Alt ←" /> retour à la liste</span></div>
        </Card>
        {cur && <div className="space-y-4 min-w-0">
          <ObservationDetail o={cur} n={numero[cur.id]} onDecide={decide} onOpen={() => select(cur, true)} />
          <SourcePanel key={cur.id} o={cur} numero={numero} flashKey={flashKey} tool={tool} setTool={setTool} atype={atype} setAtype={setAtype}
            panelRef={panelRef} onPick={pickObservation} onChanged={obs.reload} />
        </div>}
      </div>
    </div>
  );
}

function ObservationDetail({ o, n, onDecide, onOpen }: { o: any; n: number; onDecide: (a: "valider" | "rejeter" | "resoudre") => void; onOpen: () => void }) {
  const { perms } = useApp();
  const open = ["proposee", "a_revoir"].includes(o.status);
  return (
    <Card title={<span><span className="text-muted tabular-nums">n° {n}</span> {o.title}</span>}
      actions={<span className={`chip ${OBS_STATUS_CLS[o.status] || "bg-sunken text-muted"}`}>{o.status === "proposee" ? "À valider" : o.status_label}</span>}>
      <div className="space-y-3 text-sm">
        {o.status === "a_revoir" && <Notice tone="warn">Le document source a changé depuis ce constat : vérifiez qu'il tient toujours sur la nouvelle version, puis validez ou rejetez.</Notice>}
        <p>{o.observation}</p>
        <div className="grid sm:grid-cols-3 gap-3">
          <div><div className="label">Nature</div>{o.nature_label}</div>
          <div><div className="label">Confiance</div><span className="tabular-nums">{pct(o.confidence)}</span></div>
          <div><div className="label">Provenance</div><span className="text-muted">{o.origin === "regle" ? `Règle de l'application (${o.rule_id})` : o.origin_label}</span></div>
        </div>
        {o.context && <p className="text-xs text-muted">{o.context}</p>}
        {(o.values || []).length > 0 && <div><div className="label">Valeurs citées</div>
          <ul className="text-xs space-y-0.5">{o.values.map((v: any, i: number) => <li key={i}><span className="font-medium">{v.label}</span> : <span className="tabular-nums">{v.value ?? "non disponible"}</span>{v.unit ? ` ${v.unit}` : ""}
            <span className="text-muted"> · {v.provenance === "calcule" ? `calculé (${v.formula})` : v.provenance === "extrait" ? "lu dans le document" : v.provenance}</span></li>)}</ul></div>}
        {o.recommendation && <div><div className="label">Action proposée</div>{o.recommendation}</div>}
        {o.question && o.question !== o.observation && <div><div className="label">Question à poser</div>{o.question}</div>}
        {(o.missing_info || []).length > 0 && <div><div className="label">Limites</div><ul className="list-disc pl-5 text-xs text-muted">{o.missing_info.map((x: string, i: number) => <li key={i}>{x}</li>)}</ul></div>}
        {o.decision_note && <div><div className="label">Motif de la décision</div>{o.decision_note}</div>}
        <div className="flex flex-wrap gap-2 pt-1">
          {perms.validate && open && <AsyncButton onClick={() => onDecide("valider")}>Valider <Key k="V" /></AsyncButton>}
          {perms.validate && open && <AsyncButton className="btn-secondary" onClick={() => onDecide("rejeter")}>Rejeter <Key k="R" /></AsyncButton>}
          {perms.write && o.status === "validee" && <AsyncButton className="btn-secondary" onClick={() => onDecide("resoudre")}>Marquer comme résolue</AsyncButton>}
          <button className="btn-ghost" onClick={onOpen}><Crosshair size={14} /> Ouvrir la source <Key k="Entrée" /></button>
        </div>
        {!perms.validate && open && <div className="text-mini text-muted">Valider ou rejeter une observation est réservé aux gestionnaires et administrateurs.</div>}
      </div>
    </Card>
  );
}

/** Document source d'une observation, à la version citée et à la page de la ligne : zone surlignée 2 s puis entourée,
 *  annotations du document (cliquer = ses observations), outils d'annotation à usage unique. Le fichier n'est jamais modifié. */
function SourcePanel({ o, numero, flashKey, tool, setTool, atype, setAtype, panelRef, onPick, onChanged }: {
  o: any; numero: Record<string, number>; flashKey: number; tool: Outil; setTool: (t: Outil) => void; atype: string; setAtype: (t: string) => void;
  panelRef: React.RefObject<HTMLDivElement>; onPick: (id: string) => void; onChanged: () => void;
}) {
  const { perms, toast, toastError } = useApp();
  const src = useApi<any>(`/api/analysis/observations/${o.id}/source?v=${o.version}`);
  const [si, setSi] = useState(0);
  const s = src.data?.sources?.[si];
  const [ver, setVer] = useState<number | undefined>(undefined);
  const [page, setPage] = useState(1);
  const [flash, setFlash] = useState(false);
  const [picked, setPicked] = useState<Annotation | null>(null);
  useEffect(() => { if (s && !s.introuvable) { setVer(s.version); setPage(s.page || 1); } }, [s?.document?.id, s?.version, s?.page]);
  useEffect(() => {
    if (!s?.bbox) return;
    setFlash(true);
    const t = window.setTimeout(() => setFlash(false), 2000);
    return () => window.clearTimeout(t);
  }, [flashKey, s?.document?.id]);
  const docId = s?.document?.id;
  const ann = useApi<Annotation[]>(docId && ver ? `/api/analysis/documents/${docId}/annotations?version=${ver}` : null);
  if (src.loading && !src.data) return <Card><Spinner /></Card>;
  if (src.error) return <Card><ErrorBox error={src.error} /></Card>;
  if (!s) return <Card title="Source"><div className="text-sm text-muted">Cette observation ne cite pas de document : ouvrez la ligne ou le poste cité depuis sa fiche.</div></Card>;
  if (s.introuvable) return <Card title="Source"><Notice tone="warn">Le document cité n'est plus disponible (supprimé ou hors de vos droits).</Notice></Card>;
  const isPdf = (s.document.extension || "").toLowerCase() === "pdf";
  const onCited = ver === s.version && page === (s.page || 1);
  const items = ann.data || [];
  const mine = items.filter((a) => (a.observation_ids || []).includes(o.id));
  const create = async (pg: number, g: any, arrow?: any, kind?: string) => {
    const k = kind || tool || "zone";
    setTool(null); // l'outil sert une fois, puis retour à la sélection
    const label = ANNOT_TYPES.find((x) => x.value === atype)?.label;
    const text = await saisir("Texte de l'annotation (rattachée à l'observation ouverte) :", { title: `${label} – n° ${numero[o.id]}`, action: "Enregistrer", long: true, defaut: o.title });
    if (!text || !text.trim()) return;
    try {
      await api.call("POST", "/api/analysis/annoter", { document_id: docId, version_number: ver, page: pg, kind: k, geometry: g, arrow, annotation_type: atype, observation_ids: [o.id], text });
      toast("Annotation enregistrée et rattachée à l'observation (le fichier original n'est pas modifié)."); ann.reload(); src.reload(); onChanged();
    } catch (e) { toastError(e); }
  };
  const decideAnnot = async (a: Annotation, action: "accepter" | "rejeter") => {
    try { await api.call("POST", `/api/analysis/annotations/${a.id}/${action}`, { version: a.version }); ann.reload(); src.reload(); setPicked(null); }
    catch (e) { toastError(e); }
  };
  const label = (a: Annotation) => (a.observations || []).map((x) => numero[x.id] ?? "?").join(",") || "•";
  return (
    <Card title="Document source" pad={false}
      actions={src.data.sources.length > 1 && <Select className="w-48" value={String(si)} onChange={(v) => setSi(Number(v))} aria-label="Source affichée"
        options={src.data.sources.map((x: any, i: number) => ({ value: String(i), label: `Source ${i + 1}${x.document ? ` : ${x.document.name}` : ""}` }))} />}>
      <div ref={panelRef} tabIndex={-1} data-testid="source-panel" className="p-4 space-y-3 outline-none" aria-label={`Source de l'observation n° ${numero[o.id]}`}>
        <nav aria-label="Emplacement de la source" className="text-xs text-muted flex flex-wrap items-center gap-1">
          <span className="font-medium text-ink">{s.document.name}</span><span>· version {ver}</span>{s.fil && <span>· {s.fil}</span>}</nav>
        {s.avertissement && <Notice tone="warn"><span>{s.avertissement}</span>
          {ver === s.version ? <button className="underline ml-2" onClick={() => setVer(s.document.current_version)}>Voir la version {s.document.current_version}</button>
            : <button className="underline ml-2" onClick={() => setVer(s.version)}>Revenir à la version {s.version}</button>}</Notice>}
        {!s.bbox && <Notice tone="warn">{s.page ? `Page ${s.page} : ` : "Constat portant sur l'ensemble du document : "}{s.position}.</Notice>}
        {s.bbox && s.excerpt && <div><div className="label">Texte lu à cet endroit</div><pre className="text-xs whitespace-pre-wrap bg-sunken rounded-md p-3">{s.excerpt}</pre></div>}
        {perms.write && isPdf && <div className="flex flex-wrap items-center gap-2" role="toolbar" aria-label="Outils d'annotation">
          <Select className="w-44" value={atype} onChange={setAtype} options={ANNOT_TYPES} aria-label="Type d'annotation" />
          {OUTILS.map((x) => <button key={x.id} className={`btn-secondary py-1 ${tool === x.id ? "!bg-forest !text-white" : ""}`} aria-pressed={tool === x.id}
            onClick={() => setTool(tool === x.id ? null : x.id)}>{x.icon} {x.label} <Key k={x.key} /></button>)}
          {s.bbox && <button className="btn-ghost py-1" disabled={!onCited} onClick={() => create(s.page, s.bbox, undefined, "zone")}><ScanLine size={14} /> Annoter la ligne sélectionnée</button>}
          {tool && <span className="text-xs text-muted">{tool === "repere" ? "Cliquez sur la page" : "Faites glisser sur la page"} – <Key k="Échap" /> pour abandonner</span>}
        </div>}
        {mine.filter((a) => a.status === "proposee").map((a) => (
          <div key={a.id} className="rounded-md border border-dashed border-info px-3 py-2 text-xs flex flex-wrap items-center gap-2">
            <span>Annotation proposée par l'analyse ({a.type_label}) : à valider.</span>
            {perms.validate && <><AsyncButton className="btn-secondary py-0.5" onClick={() => decideAnnot(a, "accepter")}>Accepter</AsyncButton>
              <AsyncButton className="btn-ghost py-0.5" onClick={() => decideAnnot(a, "rejeter")}>Rejeter</AsyncButton></>}
          </div>))}
        {picked && <div data-testid="annot-obs" className="rounded-md border border-line p-3 text-sm space-y-1">
          <div className="flex items-center justify-between gap-2"><span className="font-medium">{picked.type_label || "Annotation"} : {picked.text}</span>
            <button className="btn-ghost p-1" aria-label="Fermer" onClick={() => setPicked(null)}><X size={14} /></button></div>
          <div className="label">{(picked.observations || []).length > 1 ? `${picked.observations!.length} observations liées` : "Observation liée"}</div>
          <ul className="space-y-1">{(picked.observations || []).map((x) => <li key={x.id}>
            <button className="text-left text-sage underline" onClick={() => { setPicked(null); onPick(x.id); }}>n° {numero[x.id] ?? "?"} – {x.title}</button>
            <span className={`chip ml-1 ${OBS_STATUS_CLS[x.status] || "bg-sunken text-muted"}`}>{x.status === "proposee" ? "À valider" : x.status}</span></li>)}</ul></div>}
        {isPdf ? <>
          <div className="flex items-center justify-between text-xs text-muted">
            <button className="btn-ghost py-0.5" disabled={page <= 1} onClick={() => setPage(page - 1)}>‹ Page précédente</button>
            <span>Page {page}{s.document.page_count ? ` / ${s.document.page_count}` : ""}</span>
            <button className="btn-ghost py-0.5" disabled={!!s.document.page_count && page >= s.document.page_count} onClick={() => setPage(page + 1)}>Page suivante ›</button>
          </div>
          <PageImage docId={docId} n={page} version={ver} overlay={<AnnotLayer page={page} items={items} drawing={false} tool={tool} onCreate={(pg, g, arrow) => create(pg, g, arrow)}
            onPick={(a) => setPicked(a)} label={label} cible={onCited && s.bbox ? { ...s.bbox, flash } : null} />} />
          <div className="text-mini text-muted">Cadre bleu : ligne citée par l'observation. Pointillés : annotation proposée par l'analyse, à valider. Le numéro sur chaque annotation est celui de son observation.</div>
        </> : <div>{s.excerpt && <><div className="label">Texte lu</div><pre className="text-xs whitespace-pre-wrap bg-sunken rounded-md p-3">{s.excerpt}</pre></>}
          <div className="text-xs text-muted mt-1">Aperçu page par page disponible pour les PDF seulement : ouvrez le document dans la GED pour le consulter.</div></div>}
        <Link className="text-xs text-sage" to={`/documents?doc=${docId}`}>Ouvrir le document dans la GED →</Link>
      </div>
    </Card>
  );
}

/** Référentiel des lots du projet : catégories, mots-clés, exclusions de chaque lot et seuil de confiance. */
function LotReferential({ projectId, onChanged }: { projectId: string; onChanged: () => void }) {
  const { perms, toast, toastError } = useApp();
  const ref = useApi<any>(`/api/analysis/referentiel-lots?project_id=${projectId}`);
  const [seuil, setSeuil] = useState<string>("");
  const [add, setAdd] = useState<Record<string, string>>({});
  useEffect(() => { if (ref.data) setSeuil(String(Math.round(ref.data.seuil * 100))); }, [ref.data?.seuil]);
  if (ref.loading && !ref.data) return <Spinner />;
  if (!ref.data) return <ErrorBox error={ref.error} />;
  const d = ref.data;
  const nodes: any[] = d.noeuds || [];
  const root = nodes.find((n) => n.level === "projet");
  const byId = Object.fromEntries(nodes.map((n) => [n.id, n]));
  const saveNode = async (n: any, body: any) => {
    try { await api.call("PUT", `/api/analysis/referentiel-lots/noeuds/${n.id}`, { ...body, version: n.version }); ref.reload(); }
    catch (e) { toastError(e); ref.reload(); }
  };
  const generate = async () => {
    try {
      const r = await api.call("POST", "/api/analysis/referentiel-lots/generer", { project_id: projectId });
      const k = r.crees;
      toast(k.lot + k.poste + k.sous_lot + k.projet ? `Référentiel complété : ${k.lot} lot(s), ${k.sous_lot} chapitre(s), ${k.poste} poste(s) ajoutés.` : "Le référentiel était déjà complet : rien n'a été ajouté.");
      ref.reload();
    } catch (e) { toastError(e); }
  };
  const reclass = async () => {
    try {
      const r = await api.call("POST", "/api/analysis/classer", { project_id: projectId });
      toast(`${r.pieces} pièce(s) reclassée(s) : ${r.classee} ligne(s) classée(s), ${r.a_valider} à valider. Les décisions déjà prises sont conservées.`);
      onChanged();
    } catch (e) { toastError(e); }
  };
  const childrenOf = (id: string) => nodes.filter((n) => n.parent_id === id);
  const postesOf = (id: string): any[] => childrenOf(id).flatMap((n) => (n.level === "poste" ? [n] : postesOf(n.id)));
  return (
    <div className="space-y-6">
      <Card title="Classement des lignes par lot" actions={perms.write && <div className="flex gap-2">
        <AsyncButton className="btn-secondary" onClick={generate}>Compléter depuis les lots et la DPGF</AsyncButton>
        <AsyncButton onClick={reclass}>Reclasser les lignes</AsyncButton></div>}>
        <div className="grid sm:grid-cols-3 gap-3 items-end">
          <Field label="Seuil de confiance" hint={`Sous ce seuil, une ligne attend une personne (${Math.round(d.seuil_min * 100)} à ${Math.round(d.seuil_max * 100)} %).`}>
            <NumberInput value={seuil} onChange={setSeuil} min={Math.round(d.seuil_min * 100)} max={Math.round(d.seuil_max * 100)} integer suffix="%" disabled={!perms.write || !root} /></Field>
          {perms.write && root && <AsyncButton className="btn-secondary w-fit" disabled={parseNum(seuil) === Math.round(d.seuil * 100)}
            onClick={async () => { await saveNode(root, { seuil_confiance: (parseNum(seuil) ?? 80) / 100 }); toast("Seuil enregistré : reclassez les lignes pour l'appliquer."); }}>Enregistrer le seuil</AsyncButton>}
        </div>
        {!root && <div className="mt-3"><Notice tone="info">Le référentiel n'est pas encore créé : les lots sont reconnus d'après leur intitulé et les postes de la DPGF. « Compléter depuis les lots et la DPGF » permet de régler chaque lot et le seuil.</Notice></div>}
      </Card>
      <Card title={`Lots du projet (${d.lots.length})`} pad={false}>
        {!d.lots.length ? <Empty title="Aucun lot">Créez les lots du projet : le classement des lignes s'appuie sur eux.</Empty> : (
          <ul className="divide-y divide-line">{d.lots.map((l: any) => {
            const n = l.noeud_id ? byId[l.noeud_id] : null;
            const edit = perms.write && !!n;
            const postes = n ? postesOf(n.id) : [];
            return (
              <li key={l.id} className="p-4 space-y-3">
                <div className="flex flex-wrap items-center gap-2"><span className="font-medium">{lotLabel(l)}</span>
                  <span className="text-xs text-muted">{l.postes} poste(s) de référence</span></div>
                <div><div className="label">Catégories de prestations</div>
                  <div className="flex flex-wrap items-center gap-1">{l.categories.map((c: string) => (
                    <span key={c} className="chip bg-sunken text-muted">{d.categories[c] || c}
                      {edit && <button className="ml-1" aria-label={`Retirer ${d.categories[c] || c}`} onClick={() => saveNode(n, { categories: l.categories.filter((x: string) => x !== c) })}>×</button>}</span>))}
                    {!l.categories.length && <span className="text-xs text-muted">Aucune catégorie reconnue dans l'intitulé : ajoutez-en une, sans quoi les lignes de ce lot iront en validation.</span>}
                    {edit && <Select className="py-1 w-56" value={add[l.id] || ""} placeholder="Ajouter une catégorie…"
                      onChange={(v) => { setAdd({ ...add, [l.id]: "" }); if (v) saveNode(n, { categories: [...l.categories, v] }); }}
                      options={Object.entries(d.categories).filter(([k]) => !l.categories.includes(k)).map(([k, v]) => ({ value: k, label: String(v) }))} />}</div>
                  {(l.categories_postes || []).filter((c: string) => !l.categories.includes(c)).length > 0 && <div className="text-micro text-muted mt-1">
                    Reconnues aussi par ses postes : {l.categories_postes.filter((c: string) => !l.categories.includes(c)).map((c: string) => d.categories[c] || c).join(", ")}</div>}</div>
                {n && <div className="grid md:grid-cols-2 gap-4">
                  <ListEditor label="Mots-clés propres au lot" items={n.keywords || []} empty="Aucun mot-clé." disabled={!edit} onChange={(v) => saveNode(n, { keywords: v })} />
                  <ListEditor label="Exclusions (ne relève pas de ce lot)" items={n.exclusions || []} empty="Aucune exclusion." disabled={!edit} onChange={(v) => saveNode(n, { exclusions: v })} /></div>}
                {postes.length > 0 && <details><summary className="text-xs text-muted cursor-pointer">Postes du référentiel ({postes.length})</summary>
                  <ul className="mt-2 space-y-0.5 text-xs">{postes.map((p) => <li key={p.id}><span className="text-muted">{p.code}</span> {p.name}{p.unit ? <span className="text-muted"> ({p.unit})</span> : null}
                    {p.parent_id && byId[p.parent_id]?.level === "sous_lot" ? <span className="text-micro text-muted"> · {byId[p.parent_id].name}</span> : null}</li>)}</ul></details>}
              </li>);
          })}</ul>)}
        <div className="p-3 text-mini text-muted">Les catégories viennent du lexique d'Archipel41 ; l'agence les ajuste pour chaque lot. Un mot-clé rapproche une ligne du lot, une exclusion l'en écarte. Le moteur ne classe seul une ligne qu'au-dessus du seuil ; les décisions prises sur la file « À valider » ne sont jamais recalculées.</div>
      </Card>
    </div>
  );
}

/** Signaler une mauvaise extraction, une nature erronée ou une analyse incorrecte (tracé, transmis aux responsables). */
function FeedbackButton({ entity, id }: { entity: "quotes" | "comparisons"; id: string }) {
  const { toast, toastError } = useApp();
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState(entity === "quotes" ? "extraction" : "analyse");
  const [msg, setMsg] = useState("");
  return (<>
    <button className="btn-secondary" onClick={() => setOpen(true)}><AlertTriangle size={15} /> Signaler une erreur</button>
    <Modal open={open} onClose={() => setOpen(false)} title="Signaler une erreur" footer={<>
      <button className="btn-secondary" onClick={() => setOpen(false)}>Annuler</button>
      <button className="btn-primary" disabled={msg.trim().length < 5} onClick={async () => {
        try { const r = await api.call("POST", "/api/quotes/feedback", { entity, entity_id: id, kind, message: msg }); toast(r.message); setOpen(false); setMsg(""); } catch (e) { toastError(e); }
      }}>Envoyer</button></>}>
      <div className="space-y-3">
        <Field label="Nature du problème"><Select value={kind} onChange={setKind} options={[{ value: "extraction", label: "Erreur d'extraction (montant, quantité, ligne…)" },
          { value: "classement", label: "Nature de pièce erronée" }, { value: "analyse", label: "Analyse ou recommandation incorrecte" }]} /></Field>
        <Field label="Description"><textarea className="input" rows={4} value={msg} onChange={(e) => setMsg(e.target.value)} placeholder="Ex. ligne 12 : quantité lue 42 au lieu de 24 (page 2)" /></Field>
        <p className="text-xs text-muted">Le signalement est enregistré dans l'historique et transmis aux responsables. Rien n'est modifié automatiquement.</p>
      </div>
    </Modal>
  </>);
}

/** Écriture financière proposée pour une pièce non-offre : transmise au module Finances, jamais enregistrée sans validation. */
export function openFinanceProposal(nav: (to: string) => void, proposal: any) {
  try { sessionStorage.setItem("a41.finance-proposal", JSON.stringify(proposal)); } catch { /* stockage indisponible */ }
  nav("/finances?proposition=1");
}

function KindChip({ q }: { q: any }) {
  const pending = q.doc_kind === "a_classer" || (q.classification?.pending && !q.classification?.validated_by);
  return <span className={`chip ${pending ? "bg-warn/15 text-warn" : q.doc_kind === "devis" ? "bg-sunken" : "bg-info/15 text-info"}`}
    title={pending ? "Nature à confirmer : la pièce est exclue des comparaisons" : ""}>{pending ? "À classer" : DOC_KINDS[q.doc_kind] || "Devis"}</span>;
}

/** Décision humaine sur la nature d'une pièce (devis, facture, avoir…) – tracée dans l'historique. */
function KindDecision({ q, onDone }: { q: any; onDone: (r: any) => void }) {
  const { toast, toastError } = useApp();
  const [kind, setKind] = useState(q.doc_kind && q.doc_kind !== "a_classer" ? q.doc_kind : "");
  const [reason, setReason] = useState("");
  const clues = (q.classification?.reasons || []).slice(0, 4);
  return (
    <div className="space-y-2 text-sm">
      {clues.length > 0 && <ul className="text-xs text-muted list-disc pl-4">{clues.map((c: any, i: number) => (
        <li key={i}>{DOC_KINDS[c.kind] || c.kind} : {c.motif} ({c.zone}{c.page ? `, p. ${c.page}` : ""}) – « {c.extrait} »</li>))}</ul>}
      {(q.classification?.notes || []).map((n: string, i: number) => <div key={i} className="text-xs text-warn">{n}</div>)}
      <div className="grid sm:grid-cols-[minmax(0,14rem)_1fr_auto] gap-2 items-end">
        <Field label="Nature de la pièce"><Select value={kind} onChange={setKind} placeholder="— Choisir —" options={Object.entries(DOC_KINDS).filter(([k]) => k !== "a_classer").map(([value, label]) => ({ value, label }))} /></Field>
        <Field label="Motif (facultatif)"><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Ex. devis manuscrit, titre illisible" /></Field>
        <button className="btn-primary" disabled={!kind} onClick={async () => {
          try {
            const r = await api.call("POST", `/api/quotes/${q.id}/classify`, { doc_kind: kind, reason: reason || null });
            toast(r.message || "Nature confirmée.");
            onDone(r);
          } catch (e) { toastError(e); }
        }}>Confirmer la nature</button>
      </div>
      {kind && !OFFER_KINDS.includes(kind) && <div className="text-xs text-muted">Une pièce qui n'est pas une offre est retirée du comparateur (le document est conservé) et une écriture vous est proposée dans le suivi financier.</div>}
    </div>
  );
}

export function QuotesPage() {
  const { projectId, setProjectId, projects, perms, toast, toastError } = useApp();
  const [lotId, setLotId] = useState("");
  const [tab, setTab] = useState("devis");
  const lots = useApi<any[]>(projectId ? `/api/lots?project_id=${projectId}` : null);
  const quotes = useApi<any[]>(projectId ? `/api/quotes?project_id=${projectId}${lotId ? `&lot_id=${lotId}` : ""}` : null);
  const cmps = useApi<any[]>(projectId ? `/api/comparisons?project_id=${projectId}` : null);
  const cnt = useApi<any>(projectId ? `/api/analysis/a-valider/compteurs?project_id=${projectId}` : null);
  const obs = useApi<any[]>(projectId ? `/api/analysis/observations?project_id=${projectId}` : null);
  const [params] = useSearchParams();
  const initialObs = params.get("obs");
  // lien d'un rapport (« #/devis?obs=…&projet=… ») : le projet de l'observation devient le projet actif
  const projetLien = params.get("projet");
  useEffect(() => { if (projetLien && projetLien !== projectId && projects.some((p) => p.id === projetLien)) setProjectId(projetLien); }, [projetLien, projects]);
  useEffect(() => { if (initialObs) setTab("observations"); }, [initialObs]);
  const nObs = (obs.data || []).filter((o) => (!lotId || o.lot_id === lotId) && (o.status === "proposee" || o.status === "a_revoir")).length;
  const ai = useApi<any>("/api/assistant/status");
  const [importLot, setImportLot] = useState("");
  const [method, setMethod] = useState("regles");
  const [busy, setBusy] = useState<string | null>(null);
  const [report, setReport] = useState<any[] | null>(null);
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [useAi, setUseAi] = useState(false);
  const nav = useNavigate();
  useEffect(() => { setImportLot(lotId); }, [lotId]);
  if (!projectId) return <><PageHeader title="Devis et marchés" icon={<FileSpreadsheet size={22} />} /><NeedProject what="L'analyse des devis" /></>;
  const lotMap = Object.fromEntries((lots.data || []).map((l) => [l.id, l]));
  const doImport = async (files: File[]) => {
    if (!files.length) return;
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    fd.append("project_id", projectId);
    if (importLot) fd.append("lot_id", importLot);
    fd.append("method", method);
    setBusy(`Analyse de ${files.length} fichier(s) : lecture, OCR si nécessaire, reconnaissance des tableaux…`);
    try {
      const r = await api.upload<any[]>("/api/quotes/import", fd);
      setReport(r);
      const nq = r.filter((x) => x.quote).length, nf = r.filter((x) => x.redirected).length;
      toast(`${nq} devis importé(s)${nf ? `, ${nf} pièce(s) financière(s) orientée(s) vers le suivi financier` : ""} – vérifiez les données extraites avant validation.`);
      quotes.reload(); cnt.reload();
    } catch (e) { toastError(e); } finally { setBusy(null); }
  };
  const compareNow = async () => {
    setBusy("Comparaison des offres…");
    try {
      const r = await api.call("POST", "/api/comparisons", { project_id: projectId, lot_id: lotId || null, quote_ids: [...sel], use_ai: useAi });
      nav(`/comparatifs/${r.id}`);
    } catch (e) { toastError(e); } finally { setBusy(null); }
  };
  const toggle = (id: string) => setSel((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });
  return (
    <div>
      <PageHeader title="Devis et marchés" icon={<FileSpreadsheet size={22} />}
        subtitle="Importez les offres, corrigez les données extraites, comparez-les à la DPGF et au CCTP."
        actions={<Select className="w-64" value={lotId} onChange={setLotId} placeholder="Tous les lots" options={(lots.data || []).map((l) => ({ value: l.id, label: `Lot ${l.code} – ${l.name}` }))} />} />
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "devis", label: `Devis (${quotes.data?.length || 0})` }, { id: "valider", label: `À valider (${(lotId ? cnt.data?.par_lot?.[lotId] : cnt.data?.total) || 0})` }, { id: "observations", label: `Observations (${nObs})` }, { id: "lots", label: "Référentiel des lots" }, { id: "ref", label: "DPGF et CCTP" }, { id: "cmp", label: `Comparatifs (${cmps.data?.length || 0})` }]} />
      {busy && <div className="mb-4"><Notice><span className="flex items-center gap-2"><RefreshCw size={14} className="animate-spin" /> {busy}</span></Notice></div>}
      {tab === "devis" && (
        <div className="space-y-6">
          {perms.write && (
            <Card title="Importer des devis">
              <div className="grid sm:grid-cols-3 gap-3 mb-3">
                <Field label="Lot concerné"><Select value={importLot} onChange={setImportLot} placeholder="— Non précisé —" options={(lots.data || []).map((l) => ({ value: l.id, label: `Lot ${l.code} – ${l.name}` }))} /></Field>
                <Field label="Méthode d'extraction" hint={method === "ia" ? "Le texte du devis est transmis au fournisseur d'IA configuré." : "Moteur de règles local : aucune donnée ne quitte l'agence."}>
                  <Select value={method} onChange={setMethod} options={[{ value: "regles", label: "Moteur de règles (local)" }, ...(ai.data?.available ? [{ value: "ia", label: "Assistant IA (" + ai.data.provider + ")" }] : [])]} /></Field>
              </div>
              <Dropzone label="Déposer un ou plusieurs devis" onFiles={doImport} camera />
              {report && <div className="mt-4 space-y-2">{report.map((r, i) => r.email ? (
                <Notice key={i}><span className="flex flex-wrap items-center gap-2"><Mail size={15} /> {r.message}</span>
                  {(r.warnings || []).length > 0 && <ul className="list-disc pl-5 mt-1 text-xs">{r.warnings.map((w: string, j: number) => <li key={j}>{w}</li>)}</ul>}</Notice>
              ) : r.redirected ? (
                <Notice key={i} tone="warn"><div className="flex flex-wrap items-center gap-2">
                  <span><b>{r.document.name}</b> : {r.message}</span>
                  {perms.write && r.finance_proposal?.kind && <button className="btn-secondary py-1" onClick={() => openFinanceProposal(nav, { ...r.finance_proposal, project_id: projectId })}>Préparer l'écriture financière →</button>}
                </div></Notice>
              ) : (
                <div key={r.quote.id} className="text-sm">
                  <div className="flex flex-wrap items-center gap-2">
                    {r.pending_classification ? <AlertTriangle size={15} className="text-warn" /> : <CheckCircle2 size={15} className="text-ok" />}
                    <span className="font-medium">{r.extraction.filename}</span><KindChip q={r.quote} />
                    <span className="text-muted">· {r.extraction.method} · {r.quote.lines.length} ligne(s) · {eur(r.quote.computed.total_ht)} HT</span>
                    {r.extraction.ocr_used && <span className="chip bg-warn/15 text-warn">OCR</span>}
                    {(r.extraction.pages_illisibles || []).length > 0 && <span className="chip bg-warn/15 text-warn">{r.extraction.pages_illisibles.length === 1 ? `Page ${r.extraction.pages_illisibles[0]} illisible` : `Pages ${r.extraction.pages_illisibles.join(", ")} illisibles`}</span>}
                    {r.quote.anomalies.length > 0 && <span className="chip bg-danger/15 text-danger">{r.quote.anomalies.length} anomalie(s)</span>}
                    <Link className="text-sage text-xs" to={`/devis/${r.quote.id}`}>Vérifier →</Link>
                  </div>
                  {r.pending_classification && <div className="ml-6 mt-1 text-xs text-warn">Nature incertaine : la pièce est exclue des comparaisons tant qu'elle n'est pas confirmée (ouvrez-la pour décider).</div>}
                  {r.notice && <div className="ml-6 mt-1 text-xs text-info">{r.notice}</div>}
                </div>))}</div>}
            </Card>
          )}
          <Card title="Devis du projet" actions={perms.write && sel.size >= 2 && (
            <div className="flex items-center gap-3">
              <label className="text-xs flex items-center gap-1.5" title={ai.data?.available ? "" : "Aucun fournisseur d'IA configuré : conclusion par le moteur de règles"}>
                <input type="checkbox" checked={useAi} disabled={!ai.data?.available} onChange={(e) => setUseAi(e.target.checked)} /> Conclusion rédigée par l'IA</label>
              <button className="btn-primary" onClick={compareNow}><Scale size={15} /> Comparer {sel.size} offres</button>
            </div>)} pad={false}>
            {quotes.loading && !quotes.data ? <Spinner /> : !quotes.data?.length ? <Empty title="Aucun devis importé">Déposez vos devis ci-dessus pour lancer l'extraction automatique.</Empty> : (
              <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table">
                <thead><tr><th className="w-8"></th><th>Entreprise</th><th>Nature</th><th>Référence</th><th>Date</th><th>Lot</th><th className="text-right">Total HT recalculé</th><th>Contrôle</th><th>Fiabilité</th><th>Statut</th></tr></thead>
                <tbody>{quotes.data.map((q) => {
                  const high = (q.anomalies || []).filter((a: any) => a.severity === "haute").length;
                  const pending = q.doc_kind === "a_classer" || (q.classification?.pending && !q.classification?.validated_by);
                  const replacedBy = quotes.data!.find((x) => x.supersedes_id === q.id);
                  return (
                    <tr key={q.id} className={`hover:bg-sunken/50 ${replacedBy ? "opacity-60" : ""}`}>
                      <td><input type="checkbox" checked={sel.has(q.id)} disabled={pending} onChange={() => toggle(q.id)} aria-label="Sélectionner pour comparaison"
                        title={pending ? "Confirmez d'abord la nature de la pièce" : ""} /></td>
                      <td><Link className="font-medium hover:text-sage" to={`/devis/${q.id}`}>{q.company_name || <span className="text-warn">Entreprise non identifiée</span>}</Link>
                        {replacedBy && <div className="text-mini text-muted">Remplacé par le devis {replacedBy.reference || "rectificatif"}</div>}</td>
                      <td><KindChip q={q} /></td>
                      <td className="text-muted">{q.reference || "—"}</td><td className="text-muted">{dateFr(q.quote_date)}</td>
                      <td>{q.lot_id ? `Lot ${lotMap[q.lot_id]?.code || ""}` : "—"}</td>
                      <td className="text-right tabular-nums font-medium">{eur(q.computed?.total_ht)}</td>
                      <td>{high ? <span className="chip bg-danger/15 text-danger"><AlertTriangle size={11} /> {high} anomalie(s)</span> : <span className="chip bg-ok/15 text-ok">Cohérent</span>}</td>
                      <td className="text-xs text-muted">{q.extraction?.confidence ? `${Math.round(q.extraction.confidence * 100)} %` : "—"}{(q.extraction?.method || "").includes("ocr") ? " · OCR" : ""}</td>
                      <td><span className={`chip ${q.status === "valide" || q.status === "retenu" ? "bg-ok/15 text-ok" : q.status === "rejete" ? "bg-danger/15 text-danger" : "bg-warn/15 text-warn"}`}>{QUOTE_STATUS[q.status]}</span></td>
                    </tr>);
                })}</tbody>
              </table></div>)}
          </Card>
        </div>
      )}
      {tab === "observations" && <ObservationsQueue projectId={projectId} lotId={lotId} obs={obs} initialObs={initialObs} />}
      {tab === "valider" && <LotQueue projectId={projectId} lotId={lotId} lots={lots.data || []} onChanged={cnt.reload} />}
      {tab === "lots" && <LotReferential projectId={projectId} onChanged={cnt.reload} />}
      {tab === "ref" && <Specs projectId={projectId} lotId={lotId} lots={lots.data || []} />}
      {tab === "cmp" && (
        <Card title="Comparatifs enregistrés" pad={false}>
          {!cmps.data?.length ? <Empty title="Aucun comparatif">Sélectionnez au moins deux devis dans l'onglet « Devis » puis cliquez sur « Comparer ».</Empty> : (
            <table className="table"><thead><tr><th>Titre</th><th>Entreprises</th><th>Date</th><th>Statut</th><th>Conclusion</th></tr></thead>
              <tbody>{cmps.data.map((c) => <tr key={c.id} className="hover:bg-sunken/50 cursor-pointer" onClick={() => nav(`/comparatifs/${c.id}`)}>
                <td className="font-medium">{c.title}</td><td className="text-muted">{c.companies.join(", ")}</td><td>{dateFr(c.created_at)}</td>
                <td>{c.status === "valide" ? <span className="chip bg-ok/15 text-ok">Validée</span> : <span className="chip bg-warn/15 text-warn">Provisoire</span>}</td>
                <td>{c.conclusion_source === "moteur_regles" ? "Moteur de règles" : "IA + moteur de règles"}</td></tr>)}</tbody></table>)}
        </Card>
      )}
    </div>
  );
}

function ListEditor({ label, items, onChange, disabled, empty = "Aucun élément détecté." }: { label: string; items: string[]; onChange: (v: string[]) => void; disabled?: boolean; empty?: string }) {
  const [v, setV] = useState("");
  return (
    <div>
      <div className="label">{label}</div>
      <ul className="space-y-1">{items.map((it, i) => (
        <li key={i} className="flex items-start gap-2 text-sm bg-sunken rounded-md px-2.5 py-1.5"><span className="flex-1">{it}</span>
          {!disabled && <button className="btn-delete p-1" onClick={() => onChange(items.filter((_, j) => j !== i))} aria-label="Retirer"><Trash2 size={13} /></button>}</li>))}
        {!items.length && <li className="text-xs text-muted">{empty}</li>}</ul>
      {!disabled && <div className="flex gap-2 mt-1.5"><input className="input py-1" value={v} onChange={(e) => setV(e.target.value)} placeholder="Ajouter…"
        onKeyDown={(e) => { if (e.key === "Enter" && v.trim()) { onChange([...items, v.trim()]); setV(""); } }} />
        <button aria-label="Ajouter" className="btn-secondary py-1" onClick={() => { if (v.trim()) { onChange([...items, v.trim()]); setV(""); } }}><Plus size={14} /></button></div>}
    </div>
  );
}

export function QuoteReview() {
  const { id } = useParams();
  const nav = useNavigate();
  const { perms, toast, toastError } = useApp();
  const { data: q, loading, error, reload, setData } = useApi<any>(`/api/quotes/${id}`);
  const companies = useApi<any[]>("/api/companies");
  const ai = useApi<any>("/api/assistant/status");
  const [lines, setLines] = useState<any[]>([]);
  const [head, setHead] = useState<any>(null);
  const [dirty, setDirty] = useState(false);
  const [preview, setPreview] = useState<string | null>(null);
  const [showDoc, setShowDoc] = useState(true);
  const [busy, setBusy] = useState(false);
  const dpgf = useApi<any[]>(q ? `/api/dpgf-items?project_id=${q.project_id}${q.lot_id ? `&lot_id=${q.lot_id}` : ""}` : null);
  const projectLots = useApi<any[]>(q ? `/api/lots?project_id=${q.project_id}` : null);
  const lotById = Object.fromEntries((projectLots.data || []).map((l) => [l.id, l]));
  const dirtyRef = useRef(false);
  useEffect(() => { dirtyRef.current = dirty; }, [dirty]);
  const [newer, setNewer] = useState(false);
  const loadedVersion = useRef<number | null>(null);
  useEffect(() => {
    if (!q) return;
    // une saisie non enregistrée n'est jamais écrasée par un rechargement
    if (dirtyRef.current && loadedVersion.current !== null && q.version !== loadedVersion.current) { setNewer(true); return; }
    loadedVersion.current = q.version;
    setNewer(false);
    setLines(q.lines.map((l: any) => ({ ...l })));
    setHead({ company_id: q.company_id || "", reference: q.reference || "", quote_date: q.quote_date || "", delay_text: q.delay_text || "", delay_days: q.delay_days ?? "",
      validity_days: q.validity_days ?? "", payment_terms: q.payment_terms || "", conditions: q.conditions || [], exclusions: q.exclusions || [], reserves: q.reserves || [],
      variants: q.variants || [], declared_ht: q.declared_ht ?? "", declared_tva: q.declared_tva ?? "", declared_ttc: q.declared_ttc ?? "", notes: q.notes || "", status: q.status });
    setDirty(false);
  }, [q]);
  const [docExt, setDocExt] = useState("");
  const [docText, setDocText] = useState("");
  useEffect(() => {
    if (!q?.document_id) return;
    api.get(`/api/documents/${q.document_id}`).then((d: any) => setDocExt(d.extension || "")).catch(() => {});
    api.get(`/api/documents/${q.document_id}/text`).then((d: any) => setDocText(d.text || "")).catch(() => {});
  }, [q?.document_id]);
  useEffect(() => {
    let url: string | null = null;
    if (q?.document_id) blobUrl(`/api/documents/${q.document_id}/download?inline=true`).then((u) => { url = u; setPreview(u); }).catch(() => setPreview(null));
    return () => { if (url) URL.revokeObjectURL(url); };
  }, [q?.document_id]);
  const canEdit = perms.write;
  const upd = (i: number, k: string, v: any) => { setLines(lines.map((l, j) => (j === i ? { ...l, [k]: v } : l))); setDirty(true); };
  const liveTotal = useMemo(() => lines.reduce((s, l) => {
    if (l.status !== "inclus") return s;
    const qn = parseNum(String(l.quantity ?? "")), pu = parseNum(String(l.unit_price ?? "")), t = parseNum(String(l.total_ht ?? ""));
    return s + (qn !== null && pu !== null ? Math.round(qn * pu * 100) / 100 : t ?? 0);
  }, 0), [lines]);
  const saveAll = async () => {
    setBusy(true);
    try {
      const h = { ...head, company_id: head.company_id || null, quote_date: head.quote_date || null };
      const lab: Record<string, string> = { delay_days: "Délai", validity_days: "Validité", declared_ht: "Total HT déclaré", declared_tva: "TVA déclarée", declared_ttc: "Total TTC déclaré" };
      for (const k of Object.keys(lab)) h[k] = toNum(h[k], lab[k]);
      const clean = lines.map((l, i) => ({ ...l, quantity: toNum(l.quantity, `Ligne ${i + 1} – quantité`), unit_price: toNum(l.unit_price, `Ligne ${i + 1} – prix unitaire`),
        total_ht: toNum(l.total_ht, `Ligne ${i + 1} – montant`), vat_rate: toNum(l.vat_rate, `Ligne ${i + 1} – TVA`) }));
      let r = await api.call("PUT", `/api/quotes/${id}`, { ...h, version: q.version });
      r = await api.call("PUT", `/api/quotes/${id}/lines`, { lines: clean });
      dirtyRef.current = false;
      setDirty(false);
      setData(r);
      toast("Corrections enregistrées – totaux recalculés par le moteur déterministe.");
    } catch (e: any) {
      if (e.status === 409) { toast("Conflit : le devis a été modifié par ailleurs, il a été rechargé.", "error"); reload(); } else toastError(e);
    } finally { setBusy(false); }
  };
  const action = async (path: string, msg: string) => {
    setBusy(true);
    try { setData(await api.call("POST", path)); toast(msg); } catch (e) { toastError(e); } finally { setBusy(false); }
  };
  if (loading && !q) return <Spinner />;
  if (error || !q || !head) return <ErrorBox error={error} />;
  const anomalies = q.anomalies || [];
  return (
    <div>
      <PageHeader title={q.company_name || "Devis – entreprise non identifiée"} icon={<FileSpreadsheet size={22} />}
        subtitle={<>{DOC_KINDS[q.doc_kind] || "Devis"} {q.reference || "sans référence"} · {dateFr(q.quote_date)} · extraction « {q.extraction?.method} » · fiabilité {Math.round((q.extraction?.confidence || 0) * 100)} %</>}
        actions={<>
          <Link className="btn-secondary" to="/devis">← Devis du projet</Link>
          <FeedbackButton entity="quotes" id={q.id} />
          {q.document_id && <button className="btn-secondary" onClick={() => setShowDoc(!showDoc)}><Eye size={15} /> {showDoc ? "Masquer" : "Afficher"} le document</button>}
          {canEdit && <button className="btn-secondary" disabled={busy} onClick={() => action(`/api/quotes/${id}/reextract?method=regles`, "Extraction relancée (moteur de règles).")}><RefreshCw size={15} /> Ré-extraire</button>}
          {canEdit && ai.data?.available && <button className="btn-secondary" disabled={busy} onClick={() => action(`/api/quotes/${id}/reextract?method=ia`, "Extraction relancée par l'IA – vérifiez chaque ligne.")}><Sparkles size={15} /> Extraire avec l'IA</button>}
          {canEdit && <button className="btn-primary" disabled={busy || !dirty} onClick={saveAll}><Save size={15} /> Enregistrer les corrections</button>}
          {perms.validate && <button className="btn-primary" disabled={busy || dirty || q.doc_kind === "a_classer" || (q.classification?.pending && !q.classification?.validated_by)}
            title={dirty ? "Enregistrez d'abord vos corrections" : q.doc_kind === "a_classer" ? "Confirmez d'abord la nature de la pièce" : ""} onClick={() => action(`/api/quotes/${id}/validate`, "Devis validé.")}><CheckCircle2 size={15} /> Valider</button>}
        </>} />
      {(q.doc_kind === "a_classer" || (q.classification?.pending && !q.classification?.validated_by)) && canEdit && (
        <div className="mb-4"><Card title="Nature de la pièce à confirmer">
          <p className="text-sm text-muted mb-2">L'analyse n'a pas pu établir avec certitude s'il s'agit d'un devis, d'une facture ou d'une autre pièce. Tant que la nature n'est pas confirmée, la pièce n'entre dans aucune comparaison.</p>
          <KindDecision q={q} onDone={(r) => { if (r.redirected) openFinanceProposal(nav, { ...r.finance_proposal, project_id: q.project_id }); else reload(); }} />
        </Card></div>)}
      {(q.classification?.previous_candidates || []).length > 0 && !q.supersedes_id && canEdit && (
        <div className="mb-4"><Notice tone="info"><div className="flex flex-wrap items-center gap-2">
          <span>Une offre antérieure de la même entreprise existe pour ce lot. Ce devis la remplace-t-il ?</span>
          {q.classification.previous_candidates.map((c: any) => <button key={c.id} className="btn-secondary py-1" onClick={async () => {
            try { setData(await api.call("PUT", `/api/quotes/${id}`, { supersedes_id: c.id, version: q.version })); toast("Lien enregistré : l'offre antérieure n'est plus comparée par défaut."); } catch (e) { toastError(e); }
          }}>Oui, il remplace {c.reference || "l'offre"}{c.date ? ` du ${dateFr(c.date)}` : ""}</button>)}
          <span className="text-xs text-muted">Sinon, laissez les deux offres (variante distincte).</span>
        </div></Notice></div>)}
      {q.supersedes_id && <div className="mb-4"><Notice tone="info">Ce devis remplace une offre antérieure, conservée et consultable mais exclue des comparaisons par défaut.
        {canEdit && <button className="underline ml-2" onClick={async () => { try { setData(await api.call("PUT", `/api/quotes/${id}`, { supersedes_id: null, version: q.version })); toast("Lien supprimé."); } catch (e) { toastError(e); } }}>Défaire ce lien</button>}</Notice></div>}
      {newer && <div className="mb-4"><Notice tone="warn">Ce devis a été modifié entre-temps. Votre saisie est conservée ; enregistrez-la ou <button className="underline" onClick={() => { dirtyRef.current = false; setDirty(false); loadedVersion.current = null; reload(); }}>chargez la version la plus récente</button>.</Notice></div>}
      {(q.extraction?.warnings || []).length > 0 && <div className="mb-4"><Notice tone="warn"><ul className="list-disc pl-4">{q.extraction.warnings.map((w: string, i: number) => <li key={i}>{w}</li>)}</ul></Notice></div>}
      <div className={`grid gap-6 ${showDoc && preview ? "xl:grid-cols-[1fr_minmax(380px,40%)]" : ""}`}>
        <div className="space-y-6 min-w-0">
          <div className={`grid gap-6 ${showDoc && preview ? "2xl:grid-cols-2" : "lg:grid-cols-2"}`}>
            <Card title="Totaux et contrôle des calculs"><Totals q={q} />
              {dirty && <div className="text-xs text-info mt-2">Aperçu du total HT des lignes incluses après vos corrections : <b>{eur(liveTotal)}</b> (enregistrez pour recalculer TVA et contrôles).</div>}</Card>
            <Card title={`Anomalies détectées (${anomalies.length})`}>
              {!anomalies.length ? <div className="text-sm text-ok flex items-center gap-2"><CheckCircle2 size={16} /> Aucune anomalie : calculs, totaux et taux de TVA cohérents.</div> : (
                <ul className="space-y-2">{anomalies.map((a: any, i: number) => (
                  <li key={i} className="text-sm flex gap-2"><span className={`mt-1.5 h-2 w-2 rounded-full shrink-0 ${a.severity === "haute" ? "bg-danger" : a.severity === "moyenne" ? "bg-warn" : "bg-info"}`} />
                    <span>{a.message}{a.designation && <span className="text-muted"> — {a.designation}</span>}</span></li>))}</ul>)}
            </Card>
          </div>
          <Card title="Informations générales">
            <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3">
              <Field label="Entreprise" className="sm:col-span-2" hint={!head.company_id && q.company_name_raw ? <>Détectée : « {q.company_name_raw} » — {canEdit && <button className="text-sage underline" onClick={() => action(`/api/quotes/${id}/create-company`, "Fiche entreprise créée.")}>créer la fiche</button>}</> : undefined}>
                <Select disabled={!canEdit} value={head.company_id} onChange={(v) => { setHead({ ...head, company_id: v }); setDirty(true); }} placeholder="— Non rattachée —" options={(companies.data || []).map((c) => ({ value: c.id, label: c.name }))} /></Field>
              <Field label="Référence"><input className="input" disabled={!canEdit} value={head.reference} onChange={(e) => { setHead({ ...head, reference: e.target.value }); setDirty(true); }} /></Field>
              <Field label="Date du devis"><input className="input" type="date" disabled={!canEdit} value={head.quote_date} onChange={(e) => { setHead({ ...head, quote_date: e.target.value }); setDirty(true); }} /></Field>
              <Field label="Délai annoncé" className="sm:col-span-2"><input className="input" disabled={!canEdit} value={head.delay_text} onChange={(e) => { setHead({ ...head, delay_text: e.target.value }); setDirty(true); }} /></Field>
              <Field label="Délai (jours calendaires)"><input className="input" disabled={!canEdit} value={head.delay_days} onChange={(e) => { setHead({ ...head, delay_days: e.target.value }); setDirty(true); }} /></Field>
              <Field label="Validité (jours)"><input className="input" disabled={!canEdit} value={head.validity_days} onChange={(e) => { setHead({ ...head, validity_days: e.target.value }); setDirty(true); }} /></Field>
              <Field label="Total HT déclaré"><input className="input" disabled={!canEdit} value={head.declared_ht} onChange={(e) => { setHead({ ...head, declared_ht: e.target.value }); setDirty(true); }} /></Field>
              <Field label="TVA déclarée"><input className="input" disabled={!canEdit} value={head.declared_tva} onChange={(e) => { setHead({ ...head, declared_tva: e.target.value }); setDirty(true); }} /></Field>
              <Field label="Total TTC déclaré"><input className="input" disabled={!canEdit} value={head.declared_ttc} onChange={(e) => { setHead({ ...head, declared_ttc: e.target.value }); setDirty(true); }} /></Field>
              <Field label="Statut"><Select disabled={!perms.validate} value={head.status} onChange={(v) => { setHead({ ...head, status: v }); setDirty(true); }} options={Object.entries(QUOTE_STATUS).map(([v, l]) => ({ value: v, label: l }))} /></Field>
              <Field label="Conditions de paiement" className="sm:col-span-2 lg:col-span-4"><input className="input" disabled={!canEdit} value={head.payment_terms} onChange={(e) => { setHead({ ...head, payment_terms: e.target.value }); setDirty(true); }} /></Field>
            </div>
            <div className="grid md:grid-cols-2 gap-4 mt-4">
              <ListEditor label="Exclusions (expressément non comprises)" items={head.exclusions} disabled={!canEdit} onChange={(v) => { setHead({ ...head, exclusions: v }); setDirty(true); }} />
              <ListEditor label="Réserves" items={head.reserves} disabled={!canEdit} onChange={(v) => { setHead({ ...head, reserves: v }); setDirty(true); }} />
              <ListEditor label="Conditions particulières" items={head.conditions} disabled={!canEdit} onChange={(v) => { setHead({ ...head, conditions: v }); setDirty(true); }} />
              <ListEditor label="Variantes proposées" items={head.variants} disabled={!canEdit} onChange={(v) => { setHead({ ...head, variants: v }); setDirty(true); }} />
            </div>
          </Card>
          {q.clauses?.clauses && <Clauses c={q.clauses} />}
          <Card title={`Lignes extraites (${lines.length})`} pad={false} actions={canEdit && <button className="btn-secondary" onClick={() => { setLines([...lines, { designation: "", status: "inclus", quantity: "", unit: "", unit_price: "", total_ht: "", vat_rate: q.computed?.by_rate?.[0]?.rate ?? 20 }]); setDirty(true); }}><Plus size={15} /> Ligne</button>}>
            <div className="overflow-x-auto scrollbar-thin" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-xs">
              <thead><tr><th>N°</th><th className="min-w-[260px]">Désignation</th><th>Qté</th><th>U</th><th>PU HT</th><th>Montant HT</th><th>TVA %</th><th>Statut</th><th>Lot</th><th>DPGF</th><th>Fiab.</th><th></th></tr></thead>
              <tbody>{lines.map((l, i) => {
                const qn = parseNum(String(l.quantity ?? "")), pu = parseNum(String(l.unit_price ?? "")), t = parseNum(String(l.total_ht ?? ""));
                const calc = qn !== null && pu !== null ? Math.round(qn * pu * 100) / 100 : null;
                const mismatch = calc !== null && t !== null && Math.abs(calc - t) > 0.02;
                return (
                  <tr key={l.id || `n${i}`} className={l.confidence !== undefined && l.confidence < 0.7 && !l.corrected ? "bg-warn/5" : ""} title={l.raw || ""}>
                    <td><input className="input py-1 w-14" disabled={!canEdit} value={l.code || ""} onChange={(e) => upd(i, "code", e.target.value)} /></td>
                    <td><textarea rows={1} className="input py-1 min-h-[30px]" disabled={!canEdit} value={l.designation} onChange={(e) => upd(i, "designation", e.target.value)} />
                      {l.section && <div className="text-micro text-muted mt-0.5">{l.section}</div>}</td>
                    <td><input className="input py-1 w-16 text-right" disabled={!canEdit} value={l.quantity ?? ""} onChange={(e) => upd(i, "quantity", e.target.value)} /></td>
                    <td><input className="input py-1 w-12" disabled={!canEdit} value={l.unit || ""} onChange={(e) => upd(i, "unit", e.target.value)} /></td>
                    <td><input className="input py-1 w-20 text-right" disabled={!canEdit} value={l.unit_price ?? ""} onChange={(e) => upd(i, "unit_price", e.target.value)} /></td>
                    <td><input className={`input py-1 w-24 text-right ${mismatch ? "border-danger text-danger" : ""}`} disabled={!canEdit} value={l.total_ht ?? ""} onChange={(e) => upd(i, "total_ht", e.target.value)} />
                      {mismatch && <div className="text-micro text-danger">calcul : {num(calc)}</div>}
                      {!mismatch && calc !== null && t !== null && <div className="text-micro text-ok" title="Quantité × prix unitaire = montant : les trois nombres sont cohérents">✓ {num(qn)} × {num(pu)}</div>}</td>
                    <td><input className="input py-1 w-14 text-right" disabled={!canEdit} value={l.vat_rate ?? ""} onChange={(e) => upd(i, "vat_rate", e.target.value)} /></td>
                    <td><Select className="py-1 w-28" disabled={!canEdit} value={l.status} onChange={(v) => upd(i, "status", v)} options={Object.entries(LINE_STATUS).map(([v, lb]) => ({ value: v, label: lb }))} /></td>
                    <td className="whitespace-nowrap"><LotChip l={l} lots={lotById} /></td>
                    <td><Select className="py-1 w-36" disabled={!canEdit} value={l.dpgf_item_id || ""} onChange={(v) => upd(i, "dpgf_item_id", v || null)} placeholder="Auto" options={(dpgf.data || []).map((d) => ({ value: d.id, label: `${d.code || ""} ${d.designation}`.slice(0, 50) }))} /></td>
                    <td className="text-muted whitespace-nowrap">{l.corrected ? <span className="text-ok">corrigée</span> : l.confidence !== undefined && l.confidence !== null ? `${Math.round(l.confidence * 100)} %` : ""}</td>
                    <td>{canEdit && <button className="btn-delete p-1" onClick={() => { setLines(lines.filter((_, j) => j !== i)); setDirty(true); }} aria-label="Supprimer la ligne"><Trash2 size={14} /></button>}</td>
                  </tr>);
              })}</tbody>
            </table></div>
            <div className="px-5 py-3 text-xs text-muted border-t border-line">Survolez une ligne pour voir le texte source. Les lignes surlignées ont une fiabilité d'extraction inférieure à 70 %. Statut « Exclu » : uniquement pour une prestation expressément exclue par l'entreprise. Lot : proposé par le moteur d'après le libellé ; une ligne « À valider » se décide dans l'onglet « À valider » de la page Devis et marchés.</div>
          </Card>
        </div>
        {showDoc && preview && (
          <div className="card overflow-hidden xl:sticky xl:top-4 h-[80vh]">
            {docExt.toLowerCase() === "pdf" ? <div className="h-full overflow-y-auto scrollbar-thin p-3"><PdfPages docId={q.document_id} /></div>
              : ["png", "jpg", "jpeg", "webp", "gif"].includes(docExt.toLowerCase())
              ? <div className="h-full overflow-auto p-3"><img src={preview} alt="Document source" className="w-full" /></div>
              : <div className="p-4 overflow-auto h-full"><div className="text-xs text-muted mb-2">Texte extrait du document source</div><pre className="text-xs whitespace-pre-wrap">{docText}</pre></div>}
          </div>
        )}
      </div>
    </div>
  );
}

export function ComparisonView() {
  const { id } = useParams();
  const { toast, toastError, perms } = useApp();
  const { data: c, loading, error, reload } = useApi<any>(`/api/comparisons/${id}`);
  const [filter, setFilter] = useState("tous");
  const [validating, setValidating] = useState(false);
  const [vComment, setVComment] = useState("");
  const [showPU, setShowPU] = useState(false);
  const [tab, setTab] = useState("tableau");
  const nav = useNavigate();
  if (loading && !c) return <Spinner />;
  if (error || !c) return <ErrorBox error={error} />;
  const r = c.result;
  const S = r.summaries;
  const rows = r.rows.filter((row: any) => {
    const st = S.map((s: any) => row.cells[s.quote_id].status);
    if (filter === "ecarts") return S.some((s: any) => row.cells[s.quote_id].flag) || new Set(st).size > 1;
    if (filter === "manquants") return st.some((x: string) => ["non_renseigne", "non_inclus"].includes(x));
    if (filter === "verifier") return st.some((x: string) => ["a_verifier", "non_comparable"].includes(x));
    return true;
  });
  const exp = async (fmt: string) => { try { await download(`/api/comparisons/${id}/export?fmt=${fmt}`); } catch (e) { toastError(e); } };
  const report = async () => {
    try { const rep = await api.call("POST", "/api/reports", { kind: "devis", fmt: "pdf", comparison_id: id }); toast("Rapport PDF généré et classé dans les documents du projet."); await download(rep.download_url); } catch (e) { toastError(e); }
  };
  return (
    <div>
      <PageHeader title={c.title} icon={<Scale size={22} />} subtitle={<>{S.length} offres · {r.has_reference ? "référence : DPGF du projet" : "référence : offre la plus détaillée (pas de DPGF)"} · {dateFr(c.created_at)}{c.created_by_name ? ` · ${c.created_by_name}` : ""}{" · "}
          {c.status === "valide" ? <span className="chip bg-ok/15 text-ok">Validée par {c.validated_by_name || "—"} le {dateFr(c.validated_at)}</span> : <span className="chip bg-warn/15 text-warn">Provisoire</span>}</>}
        actions={<>
          <button className="btn-secondary" onClick={() => nav("/devis")}>← Devis</button>
          <FeedbackButton entity="comparisons" id={c.id} />
          {perms.validate && c.status !== "valide" && <button className="btn-primary" disabled={(c.stale || []).length > 0} title={(c.stale || []).length ? "Des devis ont changé : relancez la comparaison" : ""}
            onClick={() => setValidating(true)}><CheckCircle2 size={15} /> Valider l'analyse</button>}
          <button className="btn-secondary" onClick={() => exp("xlsx")}><Download size={15} /> Excel</button>
          <button className="btn-secondary" onClick={() => exp("csv")}>CSV</button>
          <button className="btn-secondary" onClick={() => exp("docx")}>Word</button>
          {perms.write && <button className="btn-primary" onClick={report}><FileText size={15} /> Rapport PDF</button>}
        </>} />
      <Modal open={validating} onClose={() => setValidating(false)} title="Valider l'analyse comparative" footer={<>
        <button className="btn-secondary" onClick={() => setValidating(false)}>Annuler</button>
        <button className="btn-primary" onClick={async () => { try { await api.call("POST", `/api/comparisons/${id}/validate`, { comment: vComment }); toast("Analyse validée : elle est figée avec les versions des devis utilisées."); setValidating(false); reload(); } catch (e) { toastError(e); } }}>Valider</button></>}>
        <p className="text-sm mb-3">La validation atteste que l'analyse a été relue. Elle fige les versions des devis utilisées et votre nom. <b>Ce n'est pas l'attribution du marché</b> : le choix de l'entreprise reste une décision distincte de l'équipe.</p>
        <Field label="Commentaire (facultatif)"><textarea className="input" value={vComment} onChange={(e) => setVComment(e.target.value)} /></Field>
      </Modal>
      {((r.warnings || []).length > 0 || (c.stale || []).length > 0) && <div className="mb-4 space-y-2">
        {(c.stale || []).length > 0 && <Notice tone="danger"><b>Pièces modifiées depuis l'analyse :</b> {c.stale.join(" ")} Relancez la comparaison pour une analyse à jour.</Notice>}
        {(r.warnings || []).length > 0 && <Notice tone="warn"><ul className="list-disc pl-4">{r.warnings.map((w: string, i: number) => <li key={i}>{w}</li>)}</ul></Notice>}
      </div>}
      <div className="text-xs text-muted mb-2">{r.disclaimer || "Aide à la décision : le classement ne retient aucune entreprise."}</div>
      <div className="grid sm:grid-cols-2 xl:grid-cols-4 gap-3 mb-6">
        {r.ranking.map((x: any) => {
          const s = S.find((y: any) => y.quote_id === x.quote_id);
          return (
            <div key={x.quote_id} className={`card p-4 ${x.rank === 1 ? "ring-2 ring-sage" : ""}`}>
              <div className="flex items-center gap-2"><span className="chip bg-forest text-white dark:text-bg">#{x.rank}</span><Building2 size={14} className="text-muted" /><span className="text-sm font-medium truncate">{s.company}</span></div>
              <div className="text-2xl font-semibold mt-2 tabular-nums">{eur(s.total_ht, 0)} <span className="text-xs font-normal text-muted">HT</span></div>
              <div className="text-xs text-muted">Recalculé · annoncé {s.declared_ht != null ? eur(s.declared_ht, 0) : "n.c."}{s.declared_gap_ht ? <span className="text-danger"> (écart {eur(s.declared_gap_ht)})</span> : null}</div>
              <div className="text-xs text-muted">Périmètre comparable : {eur(s.adjusted_ht, 0)} · délai {s.delay_days ? `${s.delay_days} j` : "n.c."}</div>
              <div className="flex flex-wrap gap-1 mt-2">
                <span className="chip bg-ok/15 text-ok">{s.counts.inclus} inclus</span>
                {s.counts.non_renseigne > 0 && <span className="chip bg-warn/15 text-warn">{s.counts.non_renseigne} non renseigné(s)</span>}
                {s.counts.non_inclus > 0 && <span className="chip bg-danger/15 text-danger">{s.counts.non_inclus} exclu(s)</span>}
                {s.anomalies > 0 && <span className="chip bg-danger/15 text-danger">{s.anomalies} anomalie(s)</span>}
              </div>
              <div className="text-xs mt-2 text-muted">Score {x.score}/100 — prix {x.details.prix} · complétude {x.details.completude} · risques {x.details.risques} · délai {x.details.delai}</div>
            </div>);
        })}
      </div>
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "tableau", label: "Tableau comparatif" }, { id: "reco", label: `Points à éclaircir (${r.recommendations?.length ?? 0})` },
        { id: "sources", label: "Documents analysés" }, { id: "optim", label: "Coût réel et économies" },
        { id: "remarques", label: `Remarques techniques (${r.optimization?.remarks?.length ?? 0})` }, { id: "conclusion", label: "Conclusion argumentée" },
        { id: "cctp", label: `Contrôle CCTP (${r.cctp.length})` }, { id: "offres", label: "Conditions des offres" },
        { id: "decision", label: r.decision?.etat === "validee" ? "Décision (validée)" : "Décision" }]} />
      {tab === "decision" && <Decision c={c} reload={reload} />}
      {(tab === "optim" || tab === "remarques") && !r.optimization && <Card><Notice tone="warn">Ce comparatif a été créé avant l'analyse technique et économique : relancez la comparaison depuis la liste des devis pour l'obtenir.</Notice></Card>}
      {tab === "reco" && <Recommendations recs={r.recommendations} />}
      {tab === "sources" && <Card title="Documents et versions ayant servi à l'analyse" pad={false}>
        {!r.sources ? <div className="p-4"><Notice tone="warn">Comparatif antérieur au suivi des versions : relancez la comparaison pour l'obtenir.</Notice></div> : (
          <table className="table"><thead><tr><th>Entreprise</th><th>Référence</th><th>Document</th><th>Version du document</th><th>Version du devis</th><th>Nature</th><th>Statut</th><th className="text-right">HT annoncé</th><th className="text-right">HT recalculé</th></tr></thead>
            <tbody>{r.sources.map((x: any) => <tr key={x.quote_id}>
              <td><Link className="hover:text-sage" to={`/devis/${x.quote_id}`}>{x.company}</Link></td><td className="text-muted">{x.reference || "—"}</td>
              <td>{x.document_id ? <Link className="hover:text-sage" to={`/documents?doc=${x.document_id}`}>{x.document_name}</Link> : "—"}</td>
              <td>v{x.document_version ?? "—"}</td><td>{x.quote_version}</td><td>{DOC_KINDS[x.doc_kind] || x.doc_kind}</td><td>{QUOTE_STATUS[x.status] || x.status}</td>
              <td className="text-right tabular-nums">{eur(x.declared_ht)}</td><td className="text-right tabular-nums">{eur(x.computed_ht)}</td></tr>)}</tbody></table>)}
      </Card>}
      {tab === "optim" && r.optimization && <Optimization opt={r.optimization} />}
      {tab === "remarques" && r.optimization && <Remarks remarks={r.optimization.remarks} />}
      {tab === "tableau" && (
        <Card pad={false} title={<span className="flex items-center gap-2"><Filter size={14} /> {rows.length} prestation(s)</span>}
          actions={<div className="flex items-center gap-3">
            <label className="text-xs flex items-center gap-1.5"><input type="checkbox" checked={showPU} onChange={(e) => setShowPU(e.target.checked)} /> Prix unitaires</label>
            <Select className="py-1 w-56" value={filter} onChange={setFilter} options={[{ value: "tous", label: "Toutes les prestations" }, { value: "ecarts", label: "Écarts et divergences" }, { value: "manquants", label: "Non renseignés / exclus" }, { value: "verifier", label: "À vérifier / non comparables" }]} />
          </div>}>
          <div className="overflow-x-auto scrollbar-thin" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-xs">
            <thead><tr><th>N°</th><th className="min-w-[240px]">Prestation</th><th>U</th><th className="text-right">Qté réf.</th>
              {S.map((s: any) => <th key={s.quote_id} className="text-right min-w-[150px]">{s.company}</th>)}<th className="text-right">Médiane</th></tr></thead>
            <tbody>{rows.map((row: any) => (
              <tr key={row.key} className={row.extra ? "bg-sunken/40" : ""}>
                <td className="text-muted">{row.code}</td>
                <td>{row.designation}{row.extra && <div className="text-micro text-muted">Hors référence – proposé par {row.origin}</div>}</td>
                <td>{row.unit}</td><td className="text-right tabular-nums">{num(row.quantity)}</td>
                {S.map((s: any) => {
                  const cell = row.cells[s.quote_id];
                  const st = CMP_STATUS[cell.status];
                  return (
                    <td key={s.quote_id} className="text-right" title={[cell.designation ? `Libellé de l'offre : ${cell.designation}` : "", cell.note || ""].filter(Boolean).join("\n")}>
                      <div className={`tabular-nums ${row.is_min === s.quote_id ? "font-semibold text-ok" : ""}`}>{cell.amount !== null && cell.amount !== undefined ? eur(cell.amount) : ""}</div>
                      {showPU && cell.unit_price !== null && cell.unit_price !== undefined && <div className="text-micro text-muted">{num(cell.quantity)} × {eur(cell.unit_price)}</div>}
                      {(cell.specs || []).length > 0 && <div className="flex justify-end gap-1 mt-0.5 flex-wrap">{cell.specs.map((sp: any, k: number) => (
                        <span key={k} title={`${sp.label} lu dans le libellé : « ${sp.text} »`} className={`chip ${cell.quality === "inferieur" ? "bg-danger/15 text-danger" : cell.quality === "different" ? "bg-warn/15 text-warn" : "bg-sunken text-muted"}`}>{sp.display}</span>))}</div>}
                      <div className="flex justify-end gap-1 mt-0.5 flex-wrap">
                        {cell.status !== "inclus" && <span className={`chip ${st.cls}`}>{st.label}</span>}
                        {cell.deviation !== null && cell.deviation !== undefined && Math.abs(cell.deviation) >= 0.05 &&
                          <span className={`chip ${cell.flag ? "bg-danger/15 text-danger" : "bg-sunken text-muted"}`}>{cell.deviation > 0 ? "+" : ""}{Math.round(cell.deviation * 100)} %</span>}
                      </div>
                    </td>);
                })}
                <td className="text-right tabular-nums text-muted">{eur(row.median)}</td>
              </tr>))}
              <tr className="font-semibold bg-sunken/60"><td /><td>Total HT (lignes incluses, recalculé)</td><td /><td />
                {S.map((s: any) => <td key={s.quote_id} className="text-right tabular-nums">{eur(s.total_ht)}</td>)}<td /></tr>
              <tr className="bg-sunken/60"><td /><td>Montant à périmètre comparable (estimation)</td><td /><td />
                {S.map((s: any) => <td key={s.quote_id} className="text-right tabular-nums">{eur(s.adjusted_ht)}</td>)}<td /></tr>
            </tbody>
          </table></div>
          <div className="px-5 py-3 border-t border-line flex flex-wrap gap-2 text-xs">{Object.entries(CMP_STATUS).map(([k, v]) => <span key={k} className={`chip ${v.cls}`}>{v.label}</span>)}
            <span className="text-muted">· Survolez une cellule pour le libellé exact de l'offre. « Non renseigné » ≠ « Non inclus » : une absence n'est jamais assimilée à une exclusion.</span></div>
        </Card>
      )}
      {tab === "conclusion" && <Card><Markdown text={c.conclusion || ""} /><div className="text-xs text-muted mt-3">Source : {c.conclusion_source === "moteur_regles" ? "moteur de règles d'Archipel41 (calculs déterministes)" : "assistant IA à partir des faits calculés, suivi de la conclusion du moteur de règles"}.</div></Card>}
      {tab === "cctp" && (
        <Card pad={false}>{!r.cctp.length ? <Empty title="Aucun CCTP importé">Importez le CCTP dans l'onglet « DPGF et CCTP » pour contrôler la mention des exigences techniques.</Empty> : (
          <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-xs"><thead><tr><th>Article</th><th>Exigences repérées</th>{S.map((s: any) => <th key={s.quote_id}>{s.company}</th>)}</tr></thead>
            <tbody>{r.cctp.map((x: any) => <tr key={x.article}><td className="font-medium">{x.article} {x.title}</td><td className="text-muted">{[...x.specs, ...x.references].join(", ") || "—"}</td>
              {S.map((s: any) => { const v = x.quotes[s.quote_id]; return <td key={s.quote_id}><span className={`chip ${v.status === "mentionne" ? "bg-ok/15 text-ok" : v.status === "absent" ? "bg-danger/15 text-danger" : "bg-warn/15 text-warn"}`}>{v.status === "mentionne" ? "Mentionné" : v.status === "absent" ? "Ouvrage absent" : "À vérifier"}</span>
                {v.missing.length > 0 && <div className="text-micro text-muted mt-0.5">Non cité : {v.missing.join(", ")}</div>}</td>; })}</tr>)}</tbody></table></div>)}
        </Card>
      )}
      {tab === "offres" && (
        <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-4">{S.map((s: any) => (
          <Card key={s.quote_id} title={s.company}>
            <div className="text-sm space-y-2">
              <div><span className="text-muted">Délai :</span> {s.delay_text || "non renseigné"}</div>
              <div><span className="text-muted">Validité :</span> {s.validity_days ? `${s.validity_days} jours` : "non renseignée"}</div>
              <div><div className="text-muted">Exclusions :</div>{s.exclusions.length ? <ul className="list-disc pl-5">{s.exclusions.map((e: string, i: number) => <li key={i}>{e}</li>)}</ul> : <div className="text-xs text-muted">Aucune</div>}</div>
              <div><div className="text-muted">Réserves :</div>{s.reserves.length ? <ul className="list-disc pl-5">{s.reserves.map((e: string, i: number) => <li key={i}>{e}</li>)}</ul> : <div className="text-xs text-muted">Aucune</div>}</div>
              <div><div className="text-muted">Écarts de prix inhabituels :</div>{s.unusual.length ? <ul className="list-disc pl-5">{s.unusual.map((u: any, i: number) => <li key={i}>{u.designation} ({u.deviation > 0 ? "+" : ""}{Math.round(u.deviation * 100)} %)</li>)}</ul> : <div className="text-xs text-muted">Aucun</div>}</div>
              <Link className="text-sage text-xs" to={`/devis/${s.quote_id}`}>Voir et corriger le devis →</Link>
            </div>
          </Card>))}</div>
      )}
    </div>
  );
}

const CONCLUSION_TONE: Record<string, "danger" | "warn" | "ok" | "info"> = {
  non_comparables_en_l_etat: "danger", comparables_sous_reserve: "warn", comparables: "ok", insuffisant: "info",
};
const VERDICT_CLS: Record<string, string> = {
  non_comparable_en_l_etat: "bg-danger/15 text-danger", comparable_sous_reserve: "bg-warn/15 text-warn", comparable: "bg-ok/15 text-ok",
  non_applicable: "bg-sunken text-muted",
};
const ETAT_CCTP_CLS: Record<string, string> = {
  conforme_apparent: "bg-ok/15 text-ok", equivalence_possible: "bg-info/15 text-info", a_clarifier: "bg-warn/15 text-warn",
  non_renseigne: "bg-warn/15 text-warn", proposition_non_retrouvee: "bg-danger/15 text-danger", non_conforme_presume: "bg-danger/15 text-danger",
  non_evalue: "bg-sunken text-muted",
};
const METRE_CLS: Record<string, string> = {
  ok: "bg-ok/15 text-ok", metre_reference_a_verifier: "bg-danger/15 text-danger", ecart_isole: "bg-warn/15 text-warn",
  ecarts_partages: "bg-warn/15 text-warn", une_seule_offre: "bg-sunken text-muted", non_chiffre: "bg-sunken text-muted",
};
const STATUT_CLS: Record<string, string> = { retenir: "bg-ok/15 text-ok", retenir_sous_reserve: "bg-warn/15 text-warn", a_departager: "bg-info/15 text-info" };
const STATUT_LABEL: Record<string, string> = { retenir: "Retenir", retenir_sous_reserve: "Retenir sous réserve", a_departager: "À départager" };
const CONF_CLS: Record<string, string> = { haute: "bg-ok/15 text-ok", moyenne: "bg-warn/15 text-warn", faible: "bg-danger/15 text-danger" };
const SECTION = "text-xs font-medium uppercase tracking-wide text-muted mb-1";

/** Onglet « Décision » : comparabilité, CCTP, croisé des métrés, cinq lectures, décision proposée puis validée. */
function Decision({ c, reload }: { c: any; reload: () => void }) {
  const { toast, toastError, perms } = useApp();
  const r = c.result;
  const am = r.analyse_marche;
  const dec = r.decision;
  const S: any[] = r.summaries;
  const nom = (qid: string) => S.find((s) => s.quote_id === qid)?.company || "—";
  const [open, setOpen] = useState(false);
  const [reopen, setReopen] = useState(false);
  const [statut, setStatut] = useState<string>(am?.decision_proposee?.statut || "a_departager");
  const [qid, setQid] = useState<string>(am?.decision_proposee?.quote_id || am?.decision_proposee?.candidate?.quote_id || "");
  const [motif, setMotif] = useState("");
  const [motifFile, setMotifFile] = useState("");
  const [needFile, setNeedFile] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [motifReopen, setMotifReopen] = useState("");
  if (!am) return <Card><Notice tone="warn">Ce comparatif a été créé avant la comparaison économique et technique : relancez la comparaison depuis la liste des devis pour obtenir la vue de décision.</Notice></Card>;
  const prop = am.decision_proposee;
  const comp = am.comparabilite;
  const stale = (c.stale || []).length > 0;
  const validee = dec?.etat === "validee";
  const ecarte = statut !== prop.statut || (statut !== "a_departager" && qid !== (prop.quote_id || ""));
  const fileRule = needFile || prop.regles.some((x: any) => x.code === "file_a_valider");
  const canSubmit = confirm && (statut === "a_departager" || qid) && (!ecarte || motif.trim()) && (!fileRule || motifFile.trim());
  const submit = async () => {
    try {
      await api.call("POST", `/api/analysis/comparatifs/${c.id}/decision`, { statut, quote_id: statut === "a_departager" ? null : qid, motif, motif_file: motifFile, confirmer: confirm });
      toast("Décision validée : le comparatif est figé avec les versions des pièces utilisées.");
      setOpen(false); reload();
    } catch (e: any) {
      if (String(e?.message || e).includes("file « À valider »")) setNeedFile(true);
      toastError(e);
    }
  };
  const rouvrir = async () => {
    try { await api.call("POST", `/api/analysis/comparatifs/${c.id}/decision/rouvrir`, { motif: motifReopen }); toast("Décision rouverte : le motif est consigné dans l'historique."); setReopen(false); setMotifReopen(""); reload(); } catch (e) { toastError(e); }
  };
  const copier = async (txt: string) => { try { await navigator.clipboard.writeText(txt); toast("Courrier copié dans le presse-papiers."); } catch (e) { toastError(e); } };
  const b = am.budgets || {};
  const postesMotifs = comp.postes.filter((p: any) => p.motifs.length);
  const metres = am.metres.postes.filter((p: any) => !["ok", "forfait", "non_chiffre"].includes(p.diagnostic));
  return (
    <div className="space-y-6">
      {(c.apres_decision || []).length > 0 && <Notice tone="warn"><b>Nouvelle pièce reçue après la décision :</b> {c.apres_decision.join(" ")} La décision n'est pas modifiée ; rouvrez-la pour en tenir compte.</Notice>}
      <Notice tone={CONCLUSION_TONE[comp.conclusion] || "info"}><b>{comp.libelle}.</b> {comp.explication}</Notice>

      <div className="grid sm:grid-cols-2 xl:grid-cols-4 gap-3">
        <div className="card p-4"><div className={SECTION}>Budget plancher</div>
          <div className="text-2xl font-semibold tabular-nums">{b.plancher ? eur(b.plancher.montant_ht, 0) : "—"} <span className="text-xs font-normal text-muted">HT</span></div>
          <div className="text-xs text-muted">{b.plancher ? `${b.plancher.entreprise} · ${b.plancher.base}` : "Aucune offre chiffrée."}</div></div>
        <div className="card p-4"><div className={SECTION}>Budget probable</div>
          <div className="text-2xl font-semibold tabular-nums">{b.probable ? eur(b.probable.montant_ht, 0) : "—"} <span className="text-xs font-normal text-muted">HT</span></div>
          <div className="text-xs text-muted">{b.probable ? <>{b.probable.entreprise} · {b.probable.base}{b.probable.fourchette ? ` · fourchette ${eur(b.probable.fourchette[0], 0)} – ${eur(b.probable.fourchette[1], 0)}` : ""}</> : "—"}</div></div>
        <div className="card p-4"><div className={SECTION}>Postes</div>
          <div className="text-2xl font-semibold tabular-nums">{comp.compteurs.evalues}</div>
          <div className="flex flex-wrap gap-1 mt-1">
            <span className="chip bg-ok/15 text-ok">{comp.compteurs.comparables} comparable(s)</span>
            {comp.compteurs.sous_reserve > 0 && <span className="chip bg-warn/15 text-warn">{comp.compteurs.sous_reserve} sous réserve</span>}
            {comp.compteurs.non_comparables > 0 && <span className="chip bg-danger/15 text-danger">{comp.compteurs.non_comparables} non comparable(s)</span>}
          </div></div>
        <div className="card p-4"><div className={SECTION}>Décision proposée</div>
          <div className="mt-1"><span className={`chip ${STATUT_CLS[prop.statut]}`}>{prop.libelle}</span></div>
          <div className="text-sm font-medium mt-1">{prop.entreprise || (prop.candidate && comp.conclusion !== "non_comparables_en_l_etat" ? `Offre en tête : ${prop.candidate.entreprise}` : "Aucune offre désignée")}</div>
          <div className="text-xs text-muted">{validee ? `Validée par ${dec.par_nom} le ${dateFr(dec.le)}` : "Proposée par des règles, à valider par une personne."}</div></div>
      </div>

      <Card title="Comparabilité technique des postes" pad={false}>
        {!postesMotifs.length ? <div className="p-4 text-sm text-muted">Aucun écart de nature entre les offres sur les postes appariés, au vu de ce qui est écrit.</div> : (
          <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-xs">
            <thead><tr><th className="min-w-[220px]">Poste</th><th>Verdict</th><th className="min-w-[320px]">Motifs</th></tr></thead>
            <tbody>{postesMotifs.map((p: any) => (
              <tr key={p.key}>
                <td><div className="font-medium">{p.code ? `${p.code} · ` : ""}{p.designation}</div>
                  <div className="text-micro text-muted">{p.offres.map((o: any) => `${nom(o.quote_id)} : « ${o.designation} »${o.page ? ` (p. ${o.page})` : ""}${o.presume ? " — rattachement présumé" : ""}`).join(" · ")}</div></td>
                <td><span className={`chip ${VERDICT_CLS[p.verdict]}`}>{p.libelle}</span></td>
                <td><ul className="space-y-1">{p.motifs.map((m: any) => (
                  <li key={m.code}><span className={`chip mr-1 ${m.bloquant ? "bg-danger/15 text-danger" : "bg-warn/15 text-warn"}`}>{m.bloquant ? "Bloquant" : "Réserve"}</span>{m.libelle}
                    <span className="text-muted"> — {m.detail.map((d: any) => `${d.entreprise} : ${d.valeur ?? "non précisé"}`).join(" ; ")}</span></li>))}</ul>
                  {p.points_examen && <details className="mt-1.5"><summary className="text-sage cursor-pointer">Les 13 points d'examen</summary>
                    <table className="table text-micro mt-1"><thead><tr><th>Point</th>{Object.keys(p.points_examen).map((q) => <th key={q}>{nom(q)}</th>)}</tr></thead>
                      <tbody>{p.points_examen[Object.keys(p.points_examen)[0]].map((pt: any, i: number) => <tr key={pt.point}><td>{pt.libelle}</td>
                        {Object.keys(p.points_examen).map((q) => { const v = p.points_examen[q][i]; return <td key={q} className={v.renseigne ? "" : "text-muted"}>{v.renseigne ? v.valeur : "non renseigné"}</td>; })}</tr>)}</tbody></table></details>}</td>
              </tr>))}</tbody></table></div>)}
        {(am.appariements_presumes || []).length > 0 && <div className="px-5 py-3 border-t border-line text-xs text-muted">Rattachements présumés, à confirmer : {am.appariements_presumes.map((x: any) => `${nom(x.quote_id)} — « ${x.designation_offre} » rattachée à « ${x.designation_reference} »`).join(" ; ")}.</div>}
      </Card>

      <Card title="Confrontation au CCTP" pad={false}>
        {!am.cctp.length ? <Empty title="Aucun CCTP importé">Importez le CCTP du lot dans l'onglet « DPGF et CCTP » pour confronter les offres aux prescriptions.</Empty> : (
          <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-xs">
            <thead><tr><th className="min-w-[220px]">Prescription</th>{S.map((s) => <th key={s.quote_id} className="min-w-[200px]">{s.company}</th>)}</tr></thead>
            <tbody>{am.cctp.map((a: any) => (
              <tr key={a.article}>
                <td><div className="font-medium">Art. {a.article} {a.titre}{a.page ? <span className="text-muted font-normal"> · p. {a.page}</span> : null}</div><div className="text-micro text-muted">{a.texte}</div></td>
                {S.map((s) => { const v = a.offres[s.quote_id]; if (!v) return <td key={s.quote_id} />; return (
                  <td key={s.quote_id}><span className={`chip ${ETAT_CCTP_CLS[v.etat]}`}>{({ conforme_apparent: "Conforme en apparence", equivalence_possible: "Équivalence possible", a_clarifier: "À clarifier", non_renseigne: "Non renseigné", proposition_non_retrouvee: "Non retrouvée", non_conforme_presume: "Non-conformité présumée", non_evalue: "Non évalué" } as Record<string, string>)[v.etat]}</span>
                    {v.proposition && <div className="text-micro text-muted mt-0.5">« {v.proposition.designation} »{v.proposition.page ? ` · p. ${v.proposition.page}` : ""}</div>}
                    {v.controles.filter((k: any) => k.etat !== "conforme_apparent").map((k: any, i: number) => (
                      <div key={i} className="text-micro mt-0.5"><b>{k.libelle_etat}</b>{k.prescrit ? ` — prescrit : ${k.prescrit}` : ""}{k.propose ? ` · proposé : ${k.propose}` : ""}{k.ecart?.calcul ? ` · ${k.ecart.calcul}` : ""}</div>))}
                  </td>); })}
              </tr>))}</tbody></table></div>)}
        <div className="px-5 py-3 border-t border-line text-xs text-muted">Une non-conformité n'est que présumée, et seulement si une performance écrite est inférieure au minimum ou si la solution est expressément exclue. Quand une équivalence de performance reste possible, une justification est demandée. R = e / λ est calculé seulement si l'épaisseur et λ sont écrits ; il porte sur l'isolant seul, pas sur la paroi.</div>
      </Card>

      <Card title="Croisé des métrés" pad={false}>
        {!metres.length ? <div className="p-4 text-sm text-muted">Quantités concordantes à {Math.round(am.metres.tolerance * 100)} % près sur tous les postes chiffrés.</div> : (
          <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-xs">
            <thead><tr><th className="min-w-[220px]">Poste</th><th>Lecture</th><th className="text-right">Référence</th>{S.map((s) => <th key={s.quote_id} className="text-right">{s.company}</th>)}</tr></thead>
            <tbody>{metres.map((p: any) => (
              <tr key={p.key}><td>{p.code ? `${p.code} · ` : ""}{p.designation}</td>
                <td><span className={`chip ${METRE_CLS[p.diagnostic] || "bg-sunken text-muted"}`}>{p.libelle}</span></td>
                <td className="text-right tabular-nums">{p.quantite_reference != null ? `${num(p.quantite_reference)} ${p.unite || ""}` : "—"}<div className="text-micro text-muted">{p.base_reference}</div></td>
                {S.map((s) => { const o = p.offres.find((x: any) => x.quote_id === s.quote_id); return <td key={s.quote_id} className={`text-right tabular-nums ${(p.isolees || []).includes(s.quote_id) ? "text-danger font-semibold" : ""}`}>{o?.quantite != null ? num(o.quantite) : "—"}</td>; })}</tr>))}</tbody></table></div>)}
        <div className="px-5 py-3 border-t border-line text-xs text-muted">{am.metres.lecture} {am.metres.limite}</div>
      </Card>

      <Card title="Offres recalées sur le même périmètre" pad={false}>
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-xs">
          <thead><tr><th>Entreprise</th><th className="text-right">Montant présenté HT</th><th className="text-right">Postes valorisés</th><th className="text-right">Montant recalé HT</th><th className="text-right">Écart</th><th>Non valorisables</th></tr></thead>
          <tbody>{am.recalage.offres.map((o: any) => (
            <tr key={o.quote_id}><td className="font-medium"><Link className="hover:text-sage" to={`/devis/${o.quote_id}`}>{o.entreprise}</Link></td>
              <td className="text-right tabular-nums">{eur(o.montant_calcule_ht)}</td>
              <td className="text-right tabular-nums">{o.montant_ajoute_ht ? `+ ${eur(o.montant_ajoute_ht)}` : "—"}</td>
              <td className="text-right tabular-nums font-semibold">{eur(o.montant_recale_ht)}</td>
              <td className={`text-right tabular-nums ${o.ecart_recalage_ht ? "" : "text-muted"}`}>{o.ecart_recalage_ht ? `${o.ecart_recalage_ht > 0 ? "+" : ""}${eur(o.ecart_recalage_ht)}` : "—"}</td>
              <td>{o.postes_non_valorisables ? <span className="chip bg-warn/15 text-warn">{o.postes_non_valorisables}</span> : <span className="text-muted">—</span>}</td></tr>))}</tbody></table></div>
        <div className="px-5 py-3 border-t border-line text-xs text-muted">{am.recalage.methode}</div>
      </Card>

      <div>
        <div className={SECTION}>Cinq lectures distinctes</div>
        <div className="grid md:grid-cols-2 xl:grid-cols-5 gap-3">{am.lectures.map((l: any) => (
          <div key={l.code} className="card p-4">
            <div className="text-sm font-medium">{l.titre}</div>
            <div className="text-base font-semibold mt-1">{l.entreprise || (l.ex_aequo.length ? `Ex aequo : ${l.ex_aequo.join(", ")}` : "Non déterminable")}</div>
            <div className="mt-1"><span className={`chip ${CONF_CLS[l.confiance.niveau]}`}>Confiance {l.confiance.niveau}</span></div>
            <div className="text-xs mt-2">{l.explication}</div>
            <div className="text-micro text-muted mt-1">{[l.confiance.motif, ...(Array.isArray(l.limites) ? l.limites : [l.limites])].filter(Boolean).join(" ")}</div>
          </div>))}</div>
      </div>

      <Card title="Décision du lot" actions={perms.validate && (validee
          ? <button className="btn-secondary" onClick={() => setReopen(true)}>Rouvrir la décision</button>
          : <button className="btn-primary" disabled={stale} title={stale ? "Des pièces ont changé : relancez la comparaison" : ""} onClick={() => { setConfirm(false); setOpen(true); }}><CheckCircle2 size={15} /> Valider la décision</button>)}>
        {validee ? (
          <div className="text-sm space-y-1">
            <div><span className={`chip ${STATUT_CLS[dec.statut]}`}>{STATUT_LABEL[dec.statut]}</span> {dec.entreprise && <b className="ml-1">{dec.entreprise}</b>}</div>
            <div className="text-muted">Validée par {dec.par_nom} le {dateFr(dec.le)}{dec.budget_retenu_ht != null ? ` · budget retenu ${eur(dec.budget_retenu_ht)} HT` : ""}.</div>
            {dec.motif && <div><span className="text-muted">Motif :</span> {dec.motif}</div>}
            {dec.motif_file && <div><span className="text-muted">File « À valider » non vide, motif :</span> {dec.motif_file}</div>}
          </div>
        ) : <div className="text-sm text-muted mb-2">{prop.explication}</div>}
        <div className={`${SECTION} mt-3`}>Règles de la proposition</div>
        <ul className="text-sm space-y-1">{prop.regles.map((x: any, i: number) => <li key={i} className="flex gap-2"><span className={`chip shrink-0 ${STATUT_CLS[x.effet]}`}>{STATUT_LABEL[x.effet]}</span>{x.texte}</li>)}</ul>
        {prop.reserves.length > 0 && <><div className={`${SECTION} mt-3`}>Réserves à lever</div><ul className="list-disc pl-5 text-sm">{prop.reserves.map((x: string, i: number) => <li key={i}>{x}</li>)}</ul></>}
        {(dec?.historique || []).length > 1 && <><div className={`${SECTION} mt-3`}>Historique</div><ul className="text-xs text-muted space-y-0.5">{dec.historique.map((h: any, i: number) => <li key={i}>{dateFr(h.le)} · {h.par_nom} · {h.action === "rouverte" ? `rouverte — ${h.motif}` : `${STATUT_LABEL[h.statut] || h.statut}${h.entreprise ? ` : ${h.entreprise}` : ""}`}</li>)}</ul></>}
        <div className="text-xs text-muted mt-3">{am.avertissement}</div>
      </Card>

      <div>
        <div className={SECTION}>Demandes de précisions prêtes à envoyer ({am.demandes.length})</div>
        {!am.demandes.length ? <Card><Empty title="Aucune précision à demander" /></Card> : (
          <div className="grid lg:grid-cols-2 gap-6">{am.demandes.map((d: any) => (
            <Card key={d.quote_id} title={d.entreprise} actions={<button className="btn-secondary py-1 text-xs" onClick={() => copier(d.courrier)}>Copier le courrier</button>}>
              <ol className="list-decimal pl-5 text-sm space-y-1.5">{d.questions.map((q: any, i: number) => <li key={i}>{q.texte}<div className="text-micro text-muted">{q.objet}{q.source?.page ? ` · offre p. ${q.source.page}` : ""}</div></li>)}</ol>
            </Card>))}</div>)}
      </div>
      <ul className="text-xs text-muted list-disc pl-4 space-y-0.5">{am.limites.map((x: string, i: number) => <li key={i}>{x}</li>)}</ul>

      <Modal open={open} onClose={() => setOpen(false)} title="Valider la décision du lot" footer={<>
        <button className="btn-secondary" onClick={() => setOpen(false)}>Annuler</button>
        <AsyncButton disabled={!canSubmit} onClick={submit}>Valider la décision</AsyncButton></>}>
        <p className="text-sm mb-3">La décision fige le comparatif avec les versions des pièces utilisées, votre nom et la date. Une pièce reçue ensuite est signalée sans modifier la décision. Elle ne vaut pas attribution du marché.</p>
        <div className="space-y-3">
          <Field label="Décision"><Select autoFocus value={statut} onChange={setStatut} options={Object.entries(STATUT_LABEL).map(([value, label]) => ({ value, label }))} /></Field>
          {statut !== "a_departager" && <Field label="Offre retenue" required><Select value={qid} onChange={setQid} placeholder="Choisir une offre" options={S.map((s) => ({ value: s.quote_id, label: s.company }))} /></Field>}
          {ecarte && <Field label="Motif (la décision s'écarte de la proposition)" required><textarea className="input" value={motif} onChange={(e) => setMotif(e.target.value)} /></Field>}
          {fileRule && <Field label="Motif pour décider malgré la file « À valider » non vide" required hint="Des lignes du lot attendent encore la validation de leur lot."><textarea className="input" value={motifFile} onChange={(e) => setMotifFile(e.target.value)} /></Field>}
          <label className="text-sm flex items-start gap-2"><input type="checkbox" className="mt-1" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} /> Je confirme avoir relu l'analyse et je valide cette décision.</label>
        </div>
      </Modal>
      <Modal open={reopen} onClose={() => setReopen(false)} title="Rouvrir la décision" footer={<>
        <button className="btn-secondary" onClick={() => setReopen(false)}>Annuler</button>
        <AsyncButton disabled={!motifReopen.trim()} onClick={rouvrir}>Rouvrir</AsyncButton></>}>
        <Field label="Motif" required><textarea autoFocus className="input" value={motifReopen} onChange={(e) => setMotifReopen(e.target.value)} /></Field>
      </Modal>
    </div>
  );
}

function Recommendations({ recs }: { recs: any[] | undefined }) {
  const [theme, setTheme] = useState("");
  if (!recs) return <Card><Notice tone="warn">Comparatif antérieur aux recommandations argumentées : relancez la comparaison pour les obtenir.</Notice></Card>;
  const themes: Record<string, string> = { synthese: "Synthèse", calcul: "Calculs", tva: "TVA", perimetre: "Périmètre", quantites: "Quantités", prix: "Prix unitaires",
    reserves: "Réserves", delai: "Délais", validite: "Validité", correspondance: "Correspondance des postes", variantes: "Variantes" };
  const list = recs.filter((x) => !theme || x.theme === theme);
  return (
    <Card pad={false} title={`${list.length} point(s)`} actions={<Select className="py-1 w-56" value={theme} onChange={setTheme} placeholder="Tous les thèmes"
      options={[...new Set(recs.map((x) => x.theme))].map((t) => ({ value: t, label: themes[t] || t }))} />}>
      {!list.length ? <Empty title="Aucun point à éclaircir" /> : (
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-xs">
          <thead><tr><th>N°</th><th>Gravité</th><th className="min-w-[260px]">Constat</th><th>Source</th><th className="min-w-[180px]">Incidence possible</th><th className="min-w-[200px]">Action recommandée</th><th>Confiance</th></tr></thead>
          <tbody>{list.map((x) => (
            <tr key={x.id}>
              <td className="text-muted">{x.id}</td>
              <td><span className={`chip ${SEVERITY[x.gravite]?.cls || "bg-sunken"}`}>{SEVERITY[x.gravite]?.label || x.gravite}</span></td>
              <td>{x.constat}</td>
              <td className="text-muted">{[x.source?.entreprise, x.source?.poste].filter(Boolean).join(" · ")}{x.source?.page ? ` · p. ${x.source.page}` : ""}
                {x.source?.quote_id && <> · <Link className="text-sage" to={`/devis/${x.source.quote_id}`}>devis</Link></>}</td>
              <td>{x.risque}</td><td className="font-medium">{x.action}</td>
              <td className="whitespace-nowrap">{x.confiance}{x.nature === "interprétation" ? <div className="text-micro text-muted">interprétation</div> : null}</td>
            </tr>))}</tbody>
        </table></div>)}
      <div className="p-3 text-mini text-muted">Chaque point s'appuie sur les données extraites des devis (constat et source). Les recommandations éclairent la décision ; elles ne désignent aucune entreprise.</div>
    </Card>
  );
}

const SEVERITY: Record<string, { label: string; cls: string; dot: string }> = {
  haute: { label: "Haute", cls: "bg-danger/15 text-danger", dot: "bg-danger" },
  moyenne: { label: "Moyenne", cls: "bg-warn/15 text-warn", dot: "bg-warn" },
  info: { label: "Info", cls: "bg-info/15 text-info", dot: "bg-info" },
};
const THEME: Record<string, string> = { qualite: "Qualité", quantite: "Quantité", prix: "Prix", perimetre: "Périmètre", conditions: "Conditions", calcul: "Calcul" };

function Optimization({ opt }: { opt: any }) {
  const best = opt.offers.find((o: any) => o.quote_id === opt.recommended_quote_id);
  return (
    <div className="space-y-6">
      <Notice tone="info">Le <b>coût réel probable</b> ajoute au montant annoncé les postes absents ou exclus (valorisés à la médiane des autres offres ou à l'estimation DPGF)
        et les quantités sous-estimées. Les <b>économies négociables</b> visent la médiane des offres <b>conformes</b> : un prix anormalement bas ou une prestation
        de qualité inférieure ne sert jamais de cible.</Notice>
      <Card title="Coût réel probable par offre" pad={false}>
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-sm">
          <thead><tr><th>Entreprise</th><th className="text-right">Annoncé HT</th><th className="text-right">+ Coûts cachés</th><th className="text-right">= Coût réel probable</th>
            <th className="text-right">− Négociable</th><th className="text-right">Objectif HT</th><th>Qualité</th></tr></thead>
          <tbody>{opt.offers.map((o: any) => (
            <tr key={o.quote_id} className={o.quote_id === opt.recommended_quote_id ? "bg-ok/5" : ""}>
              <td className="font-medium">{o.company}{o.quote_id === opt.recommended_quote_id && <span className="chip bg-ok/15 text-ok ml-2">Meilleur coût réel / qualité</span>}</td>
              <td className="text-right tabular-nums">{eur(o.total_ht)}</td>
              <td className={`text-right tabular-nums ${o.hidden_costs_ht ? "text-danger" : "text-muted"}`}>{o.hidden_costs_ht ? `+ ${eur(o.hidden_costs_ht)}` : "—"}</td>
              <td className="text-right tabular-nums font-semibold">{eur(o.probable_cost_ht)}</td>
              <td className={`text-right tabular-nums ${o.negotiable_ht ? "text-ok" : "text-muted"}`}>{o.negotiable_ht ? `− ${eur(o.negotiable_ht)}` : "—"}</td>
              <td className="text-right tabular-nums font-semibold">{eur(o.target_cost_ht)}</td>
              <td>{o.quality_issues ? <span className="chip bg-danger/15 text-danger">{o.quality_issues} écart(s)</span> : <span className="chip bg-ok/15 text-ok">Conforme</span>}</td>
            </tr>))}</tbody>
        </table></div>
        <div className="px-5 py-3 border-t border-line text-xs text-muted">Plancher réaliste du lot (meilleur prix conforme poste par poste) : <b className="text-ink">{eur(opt.floor_ht)} HT</b>
          {!opt.floor_complete && " — indicatif, certains postes sans prix conforme"}.
          {opt.offers.filter((o: any) => o.probable_cost_ht < opt.floor_ht).map((o: any) => <span key={o.quote_id}> Le coût réel de {o.company} est inférieur à ce plancher : ses prix bas doivent être justifiés.</span>)}</div>
      </Card>
      <div className="grid lg:grid-cols-2 gap-6">
        {opt.offers.map((o: any) => (
          <Card key={o.quote_id} title={o.company}>
            <div className="text-xs font-medium uppercase tracking-wide text-muted mb-1">Leviers de négociation ({o.levers.length})</div>
            {!o.levers.length ? <div className="text-sm text-muted mb-3">Aucun prix nettement au-dessus de la médiane des offres conformes.</div> : (
              <ul className="space-y-1.5 mb-3">{o.levers.map((lv: any, i: number) => (
                <li key={i} className="text-sm flex gap-2"><span className="chip bg-ok/15 text-ok shrink-0 tabular-nums">− {eur(lv.saving_ht, 0)}</span>
                  <span><b>{lv.designation}</b> — {lv.text}</span></li>))}</ul>)}
            <div className="text-xs font-medium uppercase tracking-wide text-muted mb-1">Coûts cachés ({o.hidden.length})</div>
            {!o.hidden.length ? <div className="text-sm text-muted">Aucun poste manquant ni quantité sous-estimée.</div> : (
              <ul className="space-y-1.5">{o.hidden.map((h: any, i: number) => (
                <li key={i} className="text-sm flex gap-2"><span className="chip bg-danger/15 text-danger shrink-0 tabular-nums">+ {eur(h.amount_ht, 0)}</span>
                  <span><b>{h.designation}</b> — {h.text}</span></li>))}</ul>)}
            {o.options_ht > 0 && <div className="text-xs text-muted mt-3">Options proposées hors total : {eur(o.options_ht)} HT — à retenir seulement si elles répondent à un besoin.</div>}
          </Card>))}
      </div>
      {best && <div className="text-xs text-muted">Recommandation du moteur de règles : <b className="text-ink">{best.company}</b>, sous réserve de lever ses remarques de gravité haute (onglet « Remarques techniques »). Aide à la décision : l'architecte reste seul juge.</div>}
    </div>
  );
}

function Remarks({ remarks }: { remarks: any[] }) {
  const [sev, setSev] = useState("tous");
  const [theme, setTheme] = useState("tous");
  const [company, setCompany] = useState("tous");
  const companies = Array.from(new Set(remarks.map((r) => r.company).filter(Boolean))) as string[];
  const list = remarks.filter((r) => (sev === "tous" || r.severity === sev) && (theme === "tous" || r.category === theme)
    && (company === "tous" || r.company === company || (!r.company && company === "toutes")));
  return (
    <Card pad={false} title={`${list.length} remarque(s)`} actions={<div className="flex flex-wrap gap-2">
      <Select className="py-1 w-36" value={sev} onChange={setSev} options={[{ value: "tous", label: "Toutes gravités" }, ...Object.entries(SEVERITY).map(([v, s]) => ({ value: v, label: s.label }))]} />
      <Select className="py-1 w-36" value={theme} onChange={setTheme} options={[{ value: "tous", label: "Tous thèmes" }, ...Object.entries(THEME).map(([v, l]) => ({ value: v, label: l }))]} />
      <Select className="py-1 w-48" value={company} onChange={setCompany} options={[{ value: "tous", label: "Toutes entreprises" }, ...companies.map((c) => ({ value: c, label: c }))]} />
    </div>}>
      {!list.length ? <Empty title="Aucune remarque">Aucun point ne correspond à ces filtres.</Empty> : (
        <ul className="divide-y divide-line">{list.map((r, i) => (
          <li key={i} className="px-5 py-3 flex gap-3">
            <span className={`mt-1.5 h-2 w-2 rounded-full shrink-0 ${SEVERITY[r.severity].dot}`} />
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-1.5 text-xs">
                <span className={`chip ${SEVERITY[r.severity].cls}`}>{SEVERITY[r.severity].label}</span>
                <span className="chip bg-sunken text-muted">{THEME[r.category] || r.category}</span>
                <span className="font-medium">{r.company || "Toutes les offres"}</span>
                {r.designation && <span className="text-muted truncate">· {r.designation}</span>}
                {r.impact_ht !== null && r.impact_ht !== undefined && <span className={`chip tabular-nums ${r.impact_kind === "economie" ? "bg-ok/15 text-ok" : "bg-danger/15 text-danger"}`}>{r.impact_kind === "economie" ? "−" : "+"} {eur(r.impact_ht, 0)}</span>}
              </div>
              <div className="text-sm mt-1">{r.message}</div>
              <div className="text-xs text-muted mt-0.5">→ {r.action}</div>
            </div>
          </li>))}</ul>)}
    </Card>
  );
}
