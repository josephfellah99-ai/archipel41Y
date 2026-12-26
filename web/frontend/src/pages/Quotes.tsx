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
import { RowLink, TableScroll } from "../components/ui";
import { AnnotLayer, type Annotation, type Outil } from "../components/DocViewers";
import { MenuPlus } from "../components/MenuPlus";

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
    // zone de dépôt (glisser-déposer) ; ce qui s'active est un vrai bouton, à côté de « Prendre une photo » :
    // aucun élément interactif n'est imbriqué dans un autre (axe « nested-interactive »)
    <div onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); onFiles(Array.from(e.dataTransfer.files)); }}
      className={`rounded-xl border-2 border-dashed text-center transition ${camera ? "pb-4" : ""} ${over ? "border-sage bg-sage/10" : "border-line hover:border-sage"}`}>
      <button type="button" className="block w-full p-6 cursor-pointer rounded-xl" onClick={() => { const el = ref.current; if (el) { reset(el); el.click(); } }}>
        <Upload className="mx-auto text-muted" size={22} />
        <span className="block text-sm font-medium mt-2">{label}</span>
        <span className="block text-xs text-muted mt-1">Glissez-déposez ou cliquez · PDF (natifs ou scannés), photos (JPG, PNG, HEIC), XLS, XLSX, ODS, CSV, DOC, DOCX, ODT, RTF, courriels .eml, ZIP</span>
      </button>
      <input ref={ref} type="file" multiple hidden accept={accept} onChange={(e) => { onFiles(Array.from(e.target.files || [])); e.target.value = ""; reset(e.target); }} />
      {camera && <button type="button" className="btn-secondary" onClick={photo}><Camera size={15} /> Prendre une photo</button>}
    </div>
  );
}

function Totals({ q }: { q: any }) {
  const c = q.computed || {};
  const rows = [["Total HT", c.total_ht, q.declared_ht], ["TVA", c.total_tva, q.declared_tva], ["Total TTC", c.total_ttc, q.declared_ttc]];
  return (
    <TableScroll><table className="table">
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
    </table></TableScroll>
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
  commune: "bg-info/10 text-info", sans_lot: "bg-sunken text-muted", non_reconnue: "bg-sunken text-muted",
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
    {prop?.code && <div className="text-xs text-muted mt-0.5">proposé : lot {prop.code}</div>}</span>;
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
              <div className="flex flex-wrap items-center gap-1 mt-0.5 text-xs text-muted"><span className={`chip ${MOTIF_TONE[it.classement.motif_file] || "bg-sunken text-muted"}`}>{it.classement.motif_libelle}</span>
                <span>{it.company || "Entreprise non identifiée"}</span>{it.classement.proposition?.code && <span>· proposé : lot {it.classement.proposition.code} ({pct(it.classement.confiance)})</span>}</div>
            </button></li>))}</ul>
          <div className="p-3 text-mini text-muted flex flex-wrap gap-x-3 gap-y-1"><span><Key k="J" /> <Key k="K" /> suivante / précédente</span><span><Key k="A" /> accepter</span>
            <span><Key k="C" /> corriger</span><span><Key k="R" /> aucun lot</span><span><Key k="S" /> passer</span></div>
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
      <Card title="Classement des lignes par lot" actions={perms.write && <div className="flex flex-wrap gap-2">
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
  // onglet et lot dans l'adresse (« ?onglet=niveaux&lot=… ») : revenir d'une ligne de devis retrouve le même contexte
  const [params, setParams] = useSearchParams();
  const setParam = (k: string, v: string | null) => setParams((p) => { const n = new URLSearchParams(p); v ? n.set(k, v) : n.delete(k); return n; }, { replace: true });
  // lus dans l'adresse à chaque rendu : un lien interne vers « #/devis?onglet=…&lot=… » change bien l'onglet et le lot
  const lotId = params.get("lot") || "";
  const setLotId = (v: string) => setParam("lot", v || null);
  const tab = params.get("onglet") || "devis";
  const setTab = (t: string) => setParam("onglet", t === "devis" ? null : t);
  const lots = useApi<any[]>(projectId ? `/api/lots?project_id=${projectId}` : null);
  // changement de projet : le lot de l'ancien projet est retiré de l'adresse (sinon « Lot introuvable dans ce projet »)
  const projetPrec = useRef(projectId);
  useEffect(() => {
    if (projetPrec.current && projetPrec.current !== projectId && lotId) setLotId("");
    projetPrec.current = projectId;
  }, [projectId]);
  useEffect(() => {
    const d = lots.data;
    if (!lotId || lots.loading || !d || d.some((l) => l.project_id && l.project_id !== projectId)) return;
    if (!d.some((l) => l.id === lotId)) setLotId("");
  }, [lots.data, lots.loading, lotId, projectId]);
  const quotes = useApi<any[]>(projectId ? `/api/quotes?project_id=${projectId}${lotId ? `&lot_id=${lotId}` : ""}` : null);
  const cmps = useApi<any[]>(projectId ? `/api/comparisons?project_id=${projectId}` : null);
  const cnt = useApi<any>(projectId ? `/api/analysis/a-valider/compteurs?project_id=${projectId}` : null);
  const obs = useApi<any[]>(projectId ? `/api/analysis/observations?project_id=${projectId}` : null);
  const initialObs = params.get("obs");
  // lien d'un rapport (« #/devis?obs=…&projet=… ») : le projet de l'observation devient le projet actif (Layout, useProjetDuLien)
  useEffect(() => { if (initialObs) setTab("observations"); }, [initialObs]);
  const nObs = (obs.data || []).filter((o) => (!lotId || o.lot_id === lotId) && (o.status === "proposee" || o.status === "a_revoir")).length;
  const ai = useApi<any>("/api/assistant/status");
  const [importLot, setImportLot] = useState("");
  const [method, setMethod] = useState("regles");
  const [busy, setBusy] = useState<string | null>(null);
  const [report, setReport] = useState<any[] | null>(null);
  const [sel0, setSel] = useState<Set<string>>(new Set());
  const [useAi, setUseAi] = useState(false);
  const nav = useNavigate();
  useEffect(() => { setImportLot(lotId); }, [lotId]);
  // la sélection appartient au projet et au lot affichés : vidée quand l'un d'eux change, et réduite aux devis
  // réellement listés (jamais d'offre d'un autre projet envoyée dans un comparatif)
  useEffect(() => { setSel(new Set()); }, [projectId, lotId]);
  const sel = new Set([...sel0].filter((qid) => (quotes.data || []).some((q) => q.id === qid)));
  const comparing = useRef(false);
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
    if (comparing.current || sel.size < 2) return; // double clic : un seul comparatif
    comparing.current = true;
    setBusy("Comparaison des offres…");
    try {
      const r = await api.call("POST", "/api/comparisons", { project_id: projectId, lot_id: lotId || null, quote_ids: [...sel], use_ai: useAi });
      nav(`/comparatifs/${r.id}`);
    } catch (e) { toastError(e); } finally { comparing.current = false; setBusy(null); }
  };
  const toggle = (id: string) => setSel((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });
  return (
    <div>
      <PageHeader title="Devis et marchés" icon={<FileSpreadsheet size={22} />}
        subtitle="Importez les offres, corrigez les données extraites, comparez-les à la DPGF et au CCTP."
        actions={tab === "scenarios"
          ? <span className="chip bg-sunken text-muted" title="Un scénario porte sur tous les lots du projet">Portée : tout le projet</span>
          : <Select className="w-64 lg:w-80" value={lotId} onChange={setLotId} placeholder="Tous les lots" options={(lots.data || []).map((l) => ({ value: l.id, label: `Lot ${l.code} – ${l.name}` }))} />} />
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "devis", label: `Devis (${quotes.data?.length || 0})` }, { id: "valider", label: `À valider (${(lotId ? cnt.data?.par_lot?.[lotId] : cnt.data?.total) || 0})` }, { id: "observations", label: `Observations (${nObs})` }, { id: "lots", label: "Référentiel des lots" }, { id: "ref", label: "DPGF et CCTP" }, { id: "cmp", label: `Comparatifs (${cmps.data?.length || 0})` }, { id: "niveaux", label: "Trois niveaux" }, { id: "scenarios", label: "Scénarios" }]} />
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
              <button className="btn-primary" onClick={compareNow} disabled={!!busy}><Scale size={15} /> Comparer {sel.size} offres</button>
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
                      <td><label className="inline-flex h-6 w-6 items-center justify-center"><input type="checkbox" checked={sel.has(q.id)} disabled={pending} onChange={() => toggle(q.id)} aria-label="Sélectionner pour comparaison"
                        title={pending ? "Confirmez d'abord la nature de la pièce" : ""} /></label></td>
                      <td><Link className="py-1 font-medium hover:text-sage" to={`/devis/${q.id}`}>{q.company_name || <span className="text-warn">Entreprise non identifiée</span>}</Link>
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
      {tab === "niveaux" && <TroisNiveaux projectId={projectId} lotId={lotId} setLotId={setLotId} lots={lots.data || []} />}
      {tab === "scenarios" && <Scenarios projectId={projectId} />}
      {tab === "cmp" && (
        <Card title="Comparatifs enregistrés" pad={false}>
          {!cmps.data?.length ? <Empty title="Aucun comparatif">Sélectionnez au moins deux devis dans l'onglet « Devis » puis cliquez sur « Comparer ».</Empty> : (
            <TableScroll><table className="table"><thead><tr><th>Titre</th><th>Entreprises</th><th>Date</th><th>Statut</th><th>Conclusion</th></tr></thead>
              <tbody>{cmps.data.map((c) => <tr key={c.id} className="hover:bg-sunken/50 cursor-pointer" onClick={() => nav(`/comparatifs/${c.id}`)}>
                <td className="font-medium"><RowLink to={`/comparatifs/${c.id}`}>{c.title}</RowLink></td><td className="text-muted">{c.companies.join(", ")}</td><td>{dateFr(c.created_at)}</td>
                <td>{c.status === "valide" ? <span className="chip bg-ok/15 text-ok">Validée</span> : <span className="chip bg-warn/15 text-warn">Provisoire</span>}</td>
                <td>{c.conclusion_source === "moteur_regles" ? "Moteur de règles" : "IA + moteur de règles"}</td></tr>)}</tbody></table></TableScroll>)}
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
  // ligne citée par une analyse (« #/devis/:id?ligne=… ») : mise en évidence et amenée à l'écran
  const [qp] = useSearchParams();
  const ligneCitee = qp.get("ligne");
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
  // la ligne citée est amenée à l'écran une fois la fiche mise en page (clauses, aperçu du document chargés au-dessus)
  useEffect(() => {
    if (!ligneCitee || !lines.length) return;
    const t = window.setTimeout(() => document.querySelector(`[data-ligne="${CSS.escape(ligneCitee)}"]`)?.scrollIntoView({ block: "center" }), 400);
    return () => window.clearTimeout(t);
  }, [ligneCitee, lines.length]);
  const [newer, setNewer] = useState(false);
  const loadedVersion = useRef<number | null>(null);
  useEffect(() => {
    if (!q) return;
    // une saisie non enregistrée n'est jamais écrasée par un rechargement (même version : rien à signaler, saisie gardée)
    if (dirtyRef.current && loadedVersion.current !== null) { if (q.version !== loadedVersion.current) setNewer(true); return; }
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
  // ouverte depuis une analyse, la fiche est d'abord en lecture : on vient vérifier une ligne, pas la modifier
  const [lecture, setLecture] = useState(!!ligneCitee);
  useEffect(() => { setLecture(!!ligneCitee); }, [ligneCitee]);
  const [flash, setFlash] = useState(true);
  useEffect(() => { if (!ligneCitee) return; setFlash(true); const t = window.setTimeout(() => setFlash(false), 2000); return () => window.clearTimeout(t); }, [ligneCitee]);
  const canEdit = perms.write && !lecture;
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
      // deux requêtes : l'en-tête (avec version), puis les lignes. Si la seconde échoue, l'en-tête est déjà enregistré :
      // sa nouvelle version est retenue, pour qu'un nouvel essai ne tombe pas en faux conflit et ne recharge pas la fiche
      // (ce qui perdrait les lignes saisies).
      let r = await api.call("PUT", `/api/quotes/${id}`, { ...h, version: newer ? q.version : (loadedVersion.current ?? q.version) });
      if (r?.version != null) { loadedVersion.current = r.version; setNewer(false); }
      r = await api.call("PUT", `/api/quotes/${id}/lines`, { lines: clean, version: loadedVersion.current });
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
  const citee = ligneCitee ? lines.find((l) => l.id === ligneCitee) : null;
  const zone = citee?.location?.bbox && citee.location.page ? (() => { const [x0, y0, x1, y1] = citee.location.bbox; return { page: Number(citee.location.page), x: x0, y: y0, w: x1 - x0, h: y1 - y0 }; })() : null;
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
          {perms.validate && !lecture && <button className="btn-primary" disabled={busy || dirty || q.doc_kind === "a_classer" || (q.classification?.pending && !q.classification?.validated_by)}
            title={dirty ? "Enregistrez d'abord vos corrections" : q.doc_kind === "a_classer" ? "Confirmez d'abord la nature de la pièce" : ""} onClick={() => action(`/api/quotes/${id}/validate`, "Devis validé.")}><CheckCircle2 size={15} /> Valider</button>}
        </>} />
      {ligneCitee && <div className="mb-4"><Notice tone="info"><div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <div className="font-medium">Ligne citée par l'analyse Trois niveaux{lecture ? " — fiche ouverte en lecture" : ""}</div>
          {citee ? <div className="text-xs mt-0.5 tabular-nums">Ligne {citee.code || lines.indexOf(citee) + 1} : {citee.designation}
            {citee.quantity !== null && citee.quantity !== "" && citee.unit_price !== null && citee.unit_price !== "" ? ` — ${num(Number(citee.quantity))} ${citee.unit || ""} × ${eur(Number(citee.unit_price))}` : ""}
            {citee.total_ht !== null && citee.total_ht !== "" ? ` = ${eur(Number(citee.total_ht))} HT` : ""}{citee.page ? ` · page ${citee.page}` : ""}</div>
            : <div className="text-xs mt-0.5">Cette ligne n'existe plus dans le devis (supprimée ou ré-extraite depuis l'analyse).</div>}
        </div>
        <div className="flex gap-2 shrink-0">
          <button className="btn-secondary py-1" onClick={() => (window.history.length > 1 ? nav(-1) : nav("/devis?onglet=niveaux"))}>← Revenir à l'analyse</button>
          {perms.write && lecture && <button className="btn-ghost py-1" onClick={() => setLecture(false)}>Modifier le devis</button>}
        </div></div></Notice></div>}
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
              <Field label="Délai (jours calendaires)"><NumberInput integer min={0} suffix="j" disabled={!canEdit} value={head.delay_days} onChange={(v) => { setHead({ ...head, delay_days: v }); setDirty(true); }} /></Field>
              <Field label="Validité (jours)"><NumberInput integer min={0} suffix="j" disabled={!canEdit} value={head.validity_days} onChange={(v) => { setHead({ ...head, validity_days: v }); setDirty(true); }} /></Field>
              <Field label="Total HT déclaré"><NumberInput suffix="€" disabled={!canEdit} value={head.declared_ht} onChange={(v) => { setHead({ ...head, declared_ht: v }); setDirty(true); }} /></Field>
              <Field label="TVA déclarée"><NumberInput suffix="€" disabled={!canEdit} value={head.declared_tva} onChange={(v) => { setHead({ ...head, declared_tva: v }); setDirty(true); }} /></Field>
              <Field label="Total TTC déclaré"><NumberInput suffix="€" disabled={!canEdit} value={head.declared_ttc} onChange={(v) => { setHead({ ...head, declared_ttc: v }); setDirty(true); }} /></Field>
              <Field label="Statut"><Select disabled={!perms.validate || lecture} value={head.status} onChange={(v) => { setHead({ ...head, status: v }); setDirty(true); }} options={Object.entries(QUOTE_STATUS).map(([v, l]) => ({ value: v, label: l }))} /></Field>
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
                  <tr key={l.id || `n${i}`} data-ligne={l.id} aria-current={ligneCitee && l.id === ligneCitee ? true : undefined}
                    className={ligneCitee && l.id === ligneCitee ? "bg-info/10 outline outline-2 outline-info" : l.confidence !== undefined && l.confidence < 0.7 && !l.corrected ? "bg-warn/5" : ""} title={l.raw || ""}>
                    <td><input className="input py-1 w-14" disabled={!canEdit} value={l.code || ""} onChange={(e) => upd(i, "code", e.target.value)} /></td>
                    <td><textarea rows={1} className="input py-1 min-h-[30px]" disabled={!canEdit} value={l.designation} onChange={(e) => upd(i, "designation", e.target.value)} />
                      {l.section && <div className="text-micro text-muted mt-0.5">{l.section}</div>}</td>
                    <td><input className="input py-1 w-16 text-right" disabled={!canEdit} value={l.quantity ?? ""} onChange={(e) => upd(i, "quantity", e.target.value)} /></td>
                    <td><input className="input py-1 w-12" disabled={!canEdit} value={l.unit || ""} onChange={(e) => upd(i, "unit", e.target.value)} /></td>
                    <td><input className="input py-1 w-20 text-right" disabled={!canEdit} value={l.unit_price ?? ""} onChange={(e) => upd(i, "unit_price", e.target.value)} /></td>
                    <td><input className={`input py-1 w-24 text-right ${mismatch ? "border-danger text-danger" : ""}`} disabled={!canEdit} value={l.total_ht ?? ""} onChange={(e) => upd(i, "total_ht", e.target.value)} />
                      {mismatch && <div className="text-xs text-danger">calcul : {num(calc)}</div>}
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
            {docExt.toLowerCase() === "pdf" ? <div className="h-full overflow-y-auto scrollbar-thin p-3"><PdfPages docId={q.document_id}
              overlay={zone ? (n) => n === zone.page ? <AnnotLayer page={n} items={[]} drawing={false} onCreate={() => {}} cible={{ x: zone.x, y: zone.y, w: zone.w, h: zone.h, flash }} /> : null : undefined} /></div>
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
          {/* U08 : exports regroupés ; « Valider l'analyse » reste la seule action principale */}
          <MenuPlus label="Exporter" testId="exporter-comparatif" items={[
            { label: "Excel", icon: <Download size={15} />, onSelect: () => exp("xlsx") },
            { label: "CSV", onSelect: () => exp("csv") },
            { label: "Word", onSelect: () => exp("docx") },
            perms.write && { label: "Rapport PDF", icon: <FileText size={15} />, onSelect: report },
          ]} />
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
          <TableScroll><table className="table"><thead><tr><th>Entreprise</th><th>Référence</th><th>Document</th><th>Version du document</th><th>Version du devis</th><th>Nature</th><th>Statut</th><th className="text-right">HT annoncé</th><th className="text-right">HT recalculé</th></tr></thead>
            <tbody>{r.sources.map((x: any) => <tr key={x.quote_id}>
              <td><Link className="py-1 hover:text-sage" to={`/devis/${x.quote_id}`}>{x.company}</Link></td><td className="text-muted">{x.reference || "—"}</td>
              <td>{x.document_id ? <Link className="py-1 hover:text-sage" to={`/documents?doc=${x.document_id}`}>{x.document_name}</Link> : "—"}</td>
              <td>v{x.document_version ?? "—"}</td><td>{x.quote_version}</td><td>{DOC_KINDS[x.doc_kind] || x.doc_kind}</td><td>{QUOTE_STATUS[x.status] || x.status}</td>
              <td className="text-right tabular-nums">{eur(x.declared_ht)}</td><td className="text-right tabular-nums">{eur(x.computed_ht)}</td></tr>)}</tbody></table></TableScroll>)}
      </Card>}
      {tab === "optim" && r.optimization && <Optimization opt={r.optimization} />}
      {tab === "remarques" && r.optimization && <Remarks remarks={r.optimization.remarks} />}
      {tab === "tableau" && (
        <Card pad={false} title={<span className="flex items-center gap-2"><Filter size={14} /> {rows.length} prestation(s)</span>}
          actions={<div className="flex flex-wrap items-center gap-3">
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
                    <table className="table text-xs mt-1"><thead><tr><th>Point</th>{Object.keys(p.points_examen).map((q) => <th key={q}>{nom(q)}</th>)}</tr></thead>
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
                <td><div className="font-medium">Art. {a.article} {a.titre}{a.page ? <span className="text-muted font-normal"> · p. {a.page}</span> : null}</div><div className="text-xs text-muted">{a.texte}</div></td>
                {S.map((s) => { const v = a.offres[s.quote_id]; if (!v) return <td key={s.quote_id} />; return (
                  <td key={s.quote_id}><span className={`chip ${ETAT_CCTP_CLS[v.etat]}`}>{({ conforme_apparent: "Conforme en apparence", equivalence_possible: "Équivalence possible", a_clarifier: "À clarifier", non_renseigne: "Non renseigné", proposition_non_retrouvee: "Non retrouvée", non_conforme_presume: "Non-conformité présumée", non_evalue: "Non évalué" } as Record<string, string>)[v.etat]}</span>
                    {v.proposition && <div className="text-xs text-muted mt-0.5">« {v.proposition.designation} »{v.proposition.page ? ` · p. ${v.proposition.page}` : ""}</div>}
                    {v.controles.filter((k: any) => k.etat !== "conforme_apparent").map((k: any, i: number) => (
                      <div key={i} className="text-xs mt-0.5"><b>{k.libelle_etat}</b>{k.prescrit ? ` — prescrit : ${k.prescrit}` : ""}{k.propose ? ` · proposé : ${k.propose}` : ""}{k.ecart?.calcul ? ` · ${k.ecart.calcul}` : ""}</div>))}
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
            <tr key={o.quote_id}><td className="font-medium"><Link className="py-1.5 hover:text-sage" to={`/devis/${o.quote_id}`}>{o.entreprise}</Link></td>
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

/* ---------------------------------------------------------------- phase 7 : trois niveaux et scénarios */
const TYPE_CLS: Record<string, string> = {
  fait: "bg-ok/15 text-ok", calcul: "bg-info/10 text-info", interpretation: "bg-sunken text-muted", hypothese: "bg-warn/15 text-warn",
  estimation: "bg-warn/15 text-warn", recommandation: "bg-forest/15 text-forest", validation: "border border-dashed border-line text-ink",
};
const VUES = [{ id: "1", label: "1 · Analyse documentaire" }, { id: "2", label: "2 · Analyse technique" },
  { id: "3", label: "3 · Analyse stratégique" }, { id: "4", label: "4 · Synthèse croisée" }];
const RUBRIQUES: Record<string, string> = {
  montants: "Montants", prestation: "Prestations", quantite: "Quantités", unite: "Unités", descriptions: "Descriptions", materiaux: "Matériaux",
  inclus_exclus: "Inclus et exclus", epaisseurs: "Épaisseurs", performances: "Performances thermiques", acoustique: "Acoustique",
  fixation: "Pose et fixation", compatibilites: "Compatibilités", cctp: "Confrontation au CCTP", implicites: "Prestations implicites",
  interfaces: "Interfaces entre lots", economie: "Économie", comparabilite: "Comparabilité", complements: "Compléments",
  risques: "Risques", planning: "Planning", conformite: "Conformité", hypotheses: "Hypothèses", recommandation: "Recommandation",
  synthese: "Synthèse",
};
const IMPL_CLS: Record<string, string> = { inclus: "bg-ok/15 text-ok", exclu: "bg-danger/15 text-danger", a_confirmer: "bg-warn/15 text-warn",
  non_identifie: "bg-sunken text-muted", sans_objet: "border border-dashed border-line text-muted" };
const IMPL_LABEL: Record<string, string> = { inclus: "Inclus", exclu: "Exclu", a_confirmer: "À confirmer", non_identifie: "Non identifié", sans_objet: "Sans objet" };

const CRITERES = ["epaisseurs", "performances", "acoustique", "fixation", "compatibilites"];

/** Vue 2 en tableau : pour chaque poste, un critère par ligne et une entreprise par colonne. Chaque case ouvre son
 *  élément (source, calcul) ; un constat qui porte sur toutes les offres est écrit sous le critère, sur toute la largeur. */
function MatriceTechnique({ v2, offres, byId, sel, onSel }: { v2: any; offres: any[]; byId: Record<string, any>; sel: any; onSel: (id: string) => void }) {
  const sansNom = (e: any, nom: string) => { const t = e.texte.startsWith(`${nom} : `) ? e.texte.slice(nom.length + 3) : e.texte; return t.charAt(0).toUpperCase() + t.slice(1); };
  const cellule = (e: any, texte: string) => (
    <button key={e.id} className={`w-full text-left rounded-md px-2 py-1.5 hover:bg-sunken/50 ${sel?.id === e.id ? "bg-sunken ring-1 ring-forest" : ""}`}
      aria-current={sel?.id === e.id} onClick={() => onSel(e.id)}>
      <div className="mb-1 [&>.chip]:whitespace-normal"><TypeChip e={e} /></div><div className="text-xs">{texte}</div></button>);
  return (
    <div className="divide-y divide-line">{(v2.postes || []).map((p: any) => {
      const lignes = CRITERES.map((c) => [c, (p[c] || []).map((id: string) => byId[id]).filter(Boolean)] as [string, any[]]).filter(([, xs]) => xs.length);
      if (!lignes.length) return null;
      return (
        <div key={p.key} className="pb-2">
          <div className="px-4 pt-3 pb-1"><div className="text-sm font-medium">{p.designation}</div>
            {p.ouvrage && <div className="text-xs text-muted">{p.ouvrage.libelle}</div>}</div>
          <div className="overflow-x-auto scrollbar-thin" tabIndex={0} role="region" aria-label={`Critères techniques par entreprise : ${p.designation}`}>
            <table className="table text-xs table-fixed">
              <colgroup><col className="w-44" />{offres.map((o) => <col key={o.quote_id} />)}</colgroup>
              <thead><tr><th scope="col">Critère</th>{offres.map((o) => <th key={o.quote_id} scope="col" className="!whitespace-normal">{o.entreprise}</th>)}</tr></thead>
              <tbody>{lignes.map(([c, xs]) => {
                const communs = xs.filter((e) => !e.quote_id);
                return [
                  <tr key={c} className="align-top"><th scope="row" className="text-xs font-medium text-ink !normal-case !tracking-normal !whitespace-normal">{RUBRIQUES[c] || c}</th>
                    {offres.map((o) => { const mine = xs.filter((e) => e.quote_id === o.quote_id);
                      return <td key={o.quote_id} className="p-1">{mine.length ? mine.map((e) => cellule(e, sansNom(e, o.entreprise))) : <span className="px-2 text-muted">—</span>}</td>; })}</tr>,
                  ...communs.map((e) => <tr key={e.id} className="align-top"><td /><td colSpan={offres.length} className="p-1">{cellule(e, e.texte)}</td></tr>),
                ];
              })}</tbody>
            </table></div>
        </div>);
    })}</div>);
}

function TypeChip({ e }: { e: any }) {
  // un fait qui constate une absence ne prend pas la pastille verte des valeurs trouvées
  if (e.type === "fait" && e.manque) return <span className="chip bg-warn/15 text-warn" title={`Absent de la pièce : ${e.manque}`}>Absent de la pièce</span>;
  return <span className={`chip ${TYPE_CLS[e.type] || "bg-sunken text-muted"}`}>{e.libelle_type || e.type}</span>;
}

/** Sources d'un élément : ligne d'offre (lien vers la ligne dans la fiche du devis), article du CCTP, base, calcul. */
function ElementSources({ sources }: { sources: any[] }) {
  if (!sources?.length) return <div className="text-xs text-muted">Aucune source : élément déduit des autres éléments cités.</div>;
  return (
    <ul className="space-y-1 text-xs">
      {sources.map((s, i) => (
        <li key={i}>
          {s.type === "ligne" && s.quote_id ? (
            <Link className="text-sage" to={`/devis/${s.quote_id}${s.line_id ? `?ligne=${s.line_id}` : ""}`}>
              Offre {s.entreprise}{s.page ? `, p. ${s.page}` : ""}
            </Link>
          ) : s.type === "cctp" ? <span className="font-medium">CCTP, art. {s.article}{s.page ? `, p. ${s.page}` : ""}</span>
            : s.type === "base" ? <span className="font-medium">Base de connaissances</span>
              : s.type === "analyse" ? <span className="font-medium">Calcul d'Archipel41</span>
                : <span className="font-medium">{s.entreprise || s.type}</span>}
          {s.texte && <span className="text-muted"> — « {s.texte} »</span>}
        </li>
      ))}
    </ul>
  );
}

const NIVEAU_NOM: Record<number, string> = { 1: "analyse documentaire", 2: "analyse technique", 3: "analyse stratégique", 4: "synthèse croisée" };

function ElementDetail({ e, byId, onPick }: { e: any; byId: Record<string, any>; onPick: (id: string) => void }) {
  const fonde = (e.fondements || []).map((i: string) => byId[i]).filter(Boolean);
  return (
    <div className="space-y-4 text-sm">
      <div className="flex items-center gap-2 flex-wrap"><TypeChip e={e} /><span className="text-xs text-muted" title={e.id}>{NIVEAU_NOM[e.niveau] ? NIVEAU_NOM[e.niveau][0].toUpperCase() + NIVEAU_NOM[e.niveau].slice(1) : `Niveau ${e.niveau}`} · {RUBRIQUES[e.rubrique] || e.rubrique}</span></div>
      <p>{e.texte}</p>
      {e.calcul && <div><div className={SECTION}>Calcul</div>
        <div className="text-xs bg-sunken rounded-md p-3 tabular-nums">{e.calcul.formule}{e.calcul.resultat !== undefined && e.calcul.resultat !== null ? ` = ${typeof e.calcul.resultat === "number" ? num(e.calcul.resultat) : e.calcul.resultat}` : ""}</div></div>}
      <div><div className={SECTION}>Sources</div><ElementSources sources={e.sources} /></div>
      {e.manque && <div><div className={SECTION}>Information manquante</div><div className="text-xs">{e.manque}</div></div>}
      {fonde.length > 0 && <div><div className={SECTION}>Fondé sur</div>
        <ul className="space-y-1">{fonde.map((f: any) => (
          <li key={f.id}><button className="text-left text-xs text-sage hover:underline" title={f.id} onClick={() => onPick(f.id)}>{NIVEAU_NOM[f.niveau] || `niveau ${f.niveau}`} — {f.texte}</button></li>))}</ul></div>}
      <div className="text-xs text-muted">Confiance : {e.confiance || "non précisée"}.</div>
    </div>
  );
}

function ImplicitesTable({ v2 }: { v2: any }) {
  const rows = v2.implicites || [];
  if (!rows.length) return null;
  const ids: { id: string; libelle: string }[] = [];
  rows.forEach((r: any) => r.prestations.forEach((p: any) => { if (!ids.some((x) => x.id === p.id)) ids.push({ id: p.id, libelle: p.libelle }); }));
  return (
    <Card title="Prestations implicites" pad={false}>
      <div className="overflow-x-auto scrollbar-thin" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-xs">
        <thead><tr><th className="min-w-[220px]">Prestation</th>{rows.map((r: any) => <th key={r.quote_id}>{r.entreprise}</th>)}</tr></thead>
        <tbody>{ids.map((p) => (
          <tr key={p.id}><td>{p.libelle}</td>{rows.map((r: any) => {
            const x = r.prestations.find((y: any) => y.id === p.id);
            return <td key={r.quote_id} title={x?.motif || ""}>{x ? <span className={`chip ${IMPL_CLS[x.statut] || ""}`}>{IMPL_LABEL[x.statut] || x.statut}</span> : "—"}</td>;
          })}</tr>))}</tbody>
      </table></div>
      <div className="px-5 py-3 border-t border-line text-xs text-muted">Inclus : écrit dans l'offre. Exclu : exclu par écrit. À confirmer : prescrit par le CCTP mais absent de l'offre. Non identifié : ni l'offre ni le CCTP n'en parlent. Survolez une case pour lire le motif.</div>
    </Card>
  );
}

function InterfacesTable({ v2 }: { v2: any }) {
  const rows = (v2.interfaces || []).flatMap((itf: any) => itf.points.map((p: any) => ({ itf, p })));
  if (!rows.length) return null;
  const qui = (c: any) => [...(c.portent || []).map((x: any) => x.entreprise), ...(c.excluent || []).map((x: any) => `${x.entreprise} (exclu)`)].join(", ") || "—";
  return (
    <Card title="Matrice des interfaces et des responsabilités" pad={false}>
      <div className="overflow-x-auto scrollbar-thin" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-xs">
        <thead><tr><th>Interface</th><th className="min-w-[200px]">Point</th><th>Statut</th><th className="min-w-[220px]">Qui le mentionne</th><th className="min-w-[220px]">Question</th></tr></thead>
        <tbody>{rows.map(({ itf, p }: any) => (
          <tr key={`${itf.id}-${p.id}`}><td>{itf.libelle}</td><td>{p.libelle}</td>
            <td><span className={`chip ${p.statut === "attribue" ? "bg-ok/15 text-ok" : p.statut === "doublon" ? "bg-warn/15 text-warn" : p.statut === "non_attribue" || p.statut === "exclu" ? "bg-danger/15 text-danger" : "bg-sunken text-muted"}`}>{p.libelle_statut}</span></td>
            <td>{(p.cotes || []).map((c: any) => <div key={c.lot_id}><span className="text-muted">{c.lot} :</span> {qui(c)}</div>)}</td>
            <td className="text-muted">{p.question}</td></tr>))}</tbody>
      </table></div>
      <div className="px-5 py-3 border-t border-line text-xs text-muted">Lecture des offres des lots concernés, sans attribution automatique : la répartition des responsabilités se décide entre la maîtrise d'œuvre et les entreprises.</div>
    </Card>
  );
}

function MontantsTable({ v3 }: { v3: any }) {
  return (
    <Card title="Prix annoncé, coût estimé, coût potentiel" pad={false}>
      <div className="overflow-x-auto scrollbar-thin" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-xs">
        <thead><tr><th>Entreprise</th><th className="text-right">Prix annoncé HT</th><th className="text-right">Coût estimé HT</th><th className="text-right">Compléments chiffrés</th><th className="text-right">Coût potentiel HT</th><th className="min-w-[220px]">Non chiffrable en l'état</th></tr></thead>
        <tbody>{(v3.montants || []).map((x: any) => (
          <tr key={x.quote_id}><td>{x.entreprise}</td><td className="text-right tabular-nums">{eur(x.prix_annonce_ht)}</td><td className="text-right tabular-nums">{eur(x.cout_estime_ht)}</td>
            <td className="text-right tabular-nums">{eur(x.complements_chiffres_ht)}</td><td className="text-right tabular-nums">{(x.non_chiffrables || []).length ? "≥ " : ""}{eur(x.cout_potentiel_ht)}</td>
            <td className="text-muted">{(x.non_chiffrables || []).join(" ; ") || "—"}</td></tr>))}</tbody>
      </table></div>
      <div className="px-5 py-3 border-t border-line text-xs text-muted">Coût estimé : offres ramenées au même périmètre (quantités de référence, omissions valorisées). Coût potentiel : coût estimé + compléments chiffrés à partir d'une autre offre. Aucun prix de marché n'est supposé.</div>
    </Card>
  );
}

function RisquesTable({ v3 }: { v3: any }) {
  if (!v3.risques?.length) return null;
  return (
    <Card title="Registre des risques" pad={false}>
      <div className="overflow-x-auto scrollbar-thin" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-xs">
        <thead><tr><th>Catégorie</th><th className="min-w-[220px]">Risque</th><th>Entreprise</th><th>Probabilité</th><th>Gravité</th><th className="min-w-[240px]">Prévention</th></tr></thead>
        <tbody>{v3.risques.map((r: any) => (
          <tr key={r.element}><td>{r.libelle_categorie}</td><td>{r.libelle}<div className="text-muted">{r.objet}</div></td><td>{r.entreprise || "Lots concernés"}</td>
            <td>{r.probabilite}</td><td><span className={`chip ${r.gravite === "forte" ? "bg-danger/15 text-danger" : r.gravite === "moyenne" ? "bg-warn/15 text-warn" : "bg-sunken text-muted"}`}>{r.gravite}</span></td>
            <td className="text-muted">{r.prevention}</td></tr>))}</tbody>
      </table></div>
    </Card>
  );
}

function TroisNiveaux({ projectId, lotId, setLotId, lots }: { projectId: string; lotId: string; setLotId: (v: string) => void; lots: any[] }) {
  const [params, setParams] = useSearchParams();
  const vue = params.get("vue") || "4";
  const selId = params.get("element");
  const phrase = params.get("phrase") === "aucune" ? null : Number(params.get("phrase") || 0);
  const majParams = (m: Record<string, string | null>) => setParams((p) => {
    const x = new URLSearchParams(p); Object.entries(m).forEach(([k, v]) => (v === null ? x.delete(k) : x.set(k, v))); return x;
  }, { replace: true });
  const setSelId = (id: string | null) => majParams({ element: id });
  const setPhrase = (i: number | null) => majParams({ phrase: i === null ? "aucune" : String(i) });
  const n = useApi<any>(lotId ? `/api/analysis/niveaux?project_id=${projectId}&lot_id=${lotId}` : null);
  const lotPrec = useRef(lotId);
  useEffect(() => { if (lotPrec.current !== lotId) { lotPrec.current = lotId; majParams({ element: null, phrase: null }); } }, [lotId]);
  if (!lotId) return (
    <Card><Empty title="Choisissez un lot" icon={<Scale size={20} />}>Les trois niveaux d'analyse se lisent lot par lot, à partir du dernier comparatif du lot.
      <div className="max-w-sm mx-auto mt-4"><Select value="" onChange={setLotId} placeholder="— Choisir un lot —" options={lots.map((l) => ({ value: l.id, label: `Lot ${l.code} – ${l.name}` }))} /></div></Empty></Card>);
  if (n.loading && !n.data) return <Spinner />;
  if (n.error) return <ErrorBox error={n.error} />;
  const d = n.data;
  if (!d) return null;
  if (!d.disponible) return <Card><Notice tone="warn">{d.motif}</Notice></Card>;
  const byId: Record<string, any> = Object.fromEntries(d.elements.map((e: any) => [e.id, e]));
  // remonter de la conclusion à la ligne : un élément cité ouvre son niveau, sans perdre le lot ni la sélection
  const pick = (id: string) => { const e = byId[id]; if (!e) return; majParams(e.niveau !== 4 ? { element: id, vue: String(e.niveau), phrase: "aucune" } : { element: id }); };
  const els = d.elements.filter((e: any) => e.niveau === Number(vue));
  const groupes: [string, any[]][] = [];
  els.forEach((e: any) => { const g = groupes.find(([r]) => r === e.rubrique); g ? g[1].push(e) : groupes.push([e.rubrique, [e]]); });
  const sel = selId && byId[selId]?.niveau === Number(vue) ? byId[selId] : els[0];
  const v4 = d.vues["4"];
  const ph = phrase !== null ? v4.phrases[phrase] : null;
  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <Tabs variant="discret" label="Niveau d'analyse" value={vue} onChange={(v) => majParams(v === "4" && phrase === null ? { vue: v, phrase: "0" } : { vue: v })} tabs={VUES} />
        <div className="text-xs text-muted" title={d.comparison_title}>{d.lot.libelle} · comparatif du {dateFr(d.comparison_date)}{n.loading ? " · actualisation…" : ""}</div>
      </div>
      {vue === "4" ? (
        <div className="grid lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] gap-6">
          <div className="space-y-6">
            <Card title="Synthèse croisée" pad={false}>
              <ul className="divide-y divide-line">{v4.phrases.map((p: any, i: number) => (
                <li key={i}><button className={`w-full text-left px-4 py-2 text-sm hover:bg-sunken/50 ${phrase === i ? "bg-sunken" : ""}`} aria-current={phrase === i} onClick={() => setPhrase(i)}>
                  <span className={`chip mr-2 ${TYPE_CLS[p.type] || ""}`}>{d.types[p.type] || p.type}</span>{p.texte}</button></li>))}</ul>
              <div className="px-5 py-3 border-t border-line text-xs text-muted">Chaque phrase s'appuie sur des éléments des niveaux 1 à 3 : choisissez-la pour remonter à ses fondements, puis à la ligne de l'offre ou à l'article du CCTP.</div>
            </Card>
            {v4.manquants?.length > 0 && <Card title="Informations à obtenir, par entreprise">
              <div className="space-y-4">{v4.manquants.map((m: any) => (
                <div key={m.quote_id || m.entreprise}><div className={SECTION}>{m.entreprise}</div>
                  <ul className="list-disc pl-4 text-sm space-y-0.5">{m.informations.map((x: string, i: number) => <li key={i}>{x}</li>)}</ul></div>))}</div>
            </Card>}
            <Notice>Cette synthèse est une aide à la décision, établie sur les seules pièces du lot : elle doit être validée par une personne habilitée.</Notice>
          </div>
          <Card title={ph ? "Fondements de la phrase" : "Élément"}>
            {ph ? <div className="space-y-4">
              <p className="text-sm">{ph.texte}</p>
              {(ph.fondements || []).length === 0 && <div className="text-xs text-muted">Phrase de cadrage : elle ne s'appuie sur aucun élément chiffré.</div>}
              <ul className="space-y-3">{(ph.fondements || []).map((id: string) => byId[id] && (
                <li key={id} className="border border-line rounded-md p-3 space-y-2">
                  <div className="flex items-center gap-2 flex-wrap"><TypeChip e={byId[id]} /><button className="py-1 -my-1 text-xs text-sage hover:underline" title={id} onClick={() => pick(id)}>Ouvrir dans l'{NIVEAU_NOM[byId[id].niveau]}</button></div>
                  <div className="text-sm">{byId[id].texte}</div>
                  <ElementSources sources={byId[id].sources} />
                </li>))}</ul>
            </div> : sel ? <ElementDetail e={sel} byId={byId} onPick={pick} /> : <div className="text-sm text-muted">Choisissez une phrase.</div>}
          </Card>
        </div>
      ) : (
        <>
          {vue === "3" && <MontantsTable v3={d.vues["3"]} />}
          <div className="grid lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] gap-6">
            {vue === "2" && (d.vues["2"].postes || []).length > 0 ? (() => {
              const dansMatrice = new Set((d.vues["2"].postes || []).flatMap((p: any) => CRITERES.flatMap((c) => p[c] || [])));
              const autres = els.filter((e: any) => !dansMatrice.has(e.id) && !["implicites", "interfaces"].includes(e.rubrique));
              return <Card title={`Critères techniques par entreprise (${els.length} éléments)`} pad={false}>
                <MatriceTechnique v2={d.vues["2"]} offres={d.vues["1"].offres || []} byId={byId} sel={sel} onSel={setSelId} />
                {autres.length > 0 && <div className="border-t border-line"><div className={`${SECTION} px-4 pt-3`}>Autres éléments du niveau 2</div>
                  <ul className="divide-y divide-line">{autres.map((e: any) => (
                    <li key={e.id}><button className={`w-full text-left px-4 py-2 text-sm hover:bg-sunken/50 ${sel?.id === e.id ? "bg-sunken" : ""}`} aria-current={sel?.id === e.id} onClick={() => setSelId(e.id)}>
                      <span className="mr-2"><TypeChip e={e} /></span>{RUBRIQUES[e.rubrique] ? <span className="text-muted">{RUBRIQUES[e.rubrique]} · </span> : null}{e.texte}</button></li>))}</ul></div>}
                <div className="px-5 py-3 border-t border-line text-xs text-muted">« — » : rien d'écrit pour ce critère dans l'offre. Les prestations implicites et les interfaces sont détaillées plus bas.</div>
              </Card>; })() :
            <Card title={`Éléments du niveau ${vue} (${els.length})`} pad={false}>
              {els.length === 0 ? <Empty title="Aucun élément à ce niveau" /> : (
                <div className="max-h-[36rem] overflow-y-auto scrollbar-thin">{groupes.map(([r, xs]) => (
                  <div key={r}><div className={`${SECTION} px-4 pt-3`}>{RUBRIQUES[r] || r}</div>
                    <ul className="divide-y divide-line">{xs.map((e: any) => (
                      <li key={e.id}><button className={`w-full text-left px-4 py-2 text-sm hover:bg-sunken/50 ${sel?.id === e.id ? "bg-sunken" : ""}`} aria-current={sel?.id === e.id} onClick={() => setSelId(e.id)}>
                        <span className="mr-2"><TypeChip e={e} /></span>{e.texte}</button></li>))}</ul>
                  </div>))}</div>)}
            </Card>}
            <Card title="Élément">{sel ? <ElementDetail e={sel} byId={byId} onPick={pick} /> : <div className="text-sm text-muted">Choisissez un élément.</div>}</Card>
          </div>
          {vue === "2" && <ImplicitesTable v2={d.vues["2"]} />}
          {vue === "2" && <InterfacesTable v2={d.vues["2"]} />}
          {vue === "3" && <RisquesTable v3={d.vues["3"]} />}
        </>
      )}
      <div className="text-xs text-muted space-y-0.5">{d.limites.map((l: string, i: number) => <div key={i}>{l}</div>)}
        <div>Base de connaissances : {d.bases.map((b: any) => `${b.titre} (version ${b.version}, ${b.statut})`).join(" ; ")}.</div></div>
    </div>
  );
}

const OP_DEFAULT: Record<string, any> = { choisir: {}, regrouper: { lot_ids: [] }, retirer: {}, ajouter: {}, quantite: {}, hausse: { taux_pct: "" }, delai: {} };

/** Une opération lisible : ce qu'elle fait, avec les noms (jamais un identifiant). */
function opTexte(o: any, cat: any[]) {
  const lot = cat.find((l) => l.lot_id === o.lot_id);
  const poste = lot?.postes.find((p: any) => p.key === o.poste_key);
  const ent = lot?.offres.find((x: any) => x.quote_id === o.quote_id)?.entreprise;
  switch (o.op) {
    case "choisir": return `Lot ${lot?.code} : simuler avec ${ent}`;
    case "regrouper": return `Regrouper ${o.lot_ids.map((id: string) => `lot ${cat.find((l) => l.lot_id === id)?.code}`).join(", ")} auprès de ${o.entreprise}`;
    case "retirer": return `Lot ${lot?.code} : retirer « ${poste?.designation} »`;
    case "ajouter": return `Lot ${lot?.code} : ajouter « ${poste?.designation || o.designation} »${o.montant !== undefined && o.montant !== null ? ` pour ${eur(o.montant)} HT (saisi)` : " (prix tiré d'une autre offre)"}`;
    case "quantite": return `Lot ${lot?.code} : « ${poste?.designation} » à ${num(o.quantite)} ${poste?.unite || ""}`;
    case "hausse": return `${o.taux >= 0 ? "Hausse" : "Baisse"} des prix de ${num(Math.abs(o.taux * 100))} %${o.lot_ids?.length ? ` (lots ${o.lot_ids.map((id: string) => cat.find((l) => l.lot_id === id)?.code).join(", ")})` : " (tous les lots)"}`;
    case "delai": return `Lot ${lot?.code} : délai d'intervention de ${o.jours} jours (hypothèse)`;
  }
  return o.op;
}

function ScenarioEditor({ projectId, data, initial, onClose, onSaved }: { projectId: string; data: any; initial: any | null; onClose: () => void; onSaved: () => void }) {
  const { toast, toastError } = useApp();
  const cat = (data.catalogue || []).filter((l: any) => l.compare);
  const [name, setName] = useState(initial?.name || "");
  const [base, setBase] = useState(initial?.base || "equilibre");
  // par défaut, comparer à un autre scénario que le point de départ (comparer un scénario à sa propre base n'apprend rien)
  const [reference, setReference] = useState(initial?.reference || ((initial?.base || "equilibre") === "economique" ? "equilibre" : "economique"));
  const [ops, setOps] = useState<any[]>(initial?.operations || []);
  const [kind, setKind] = useState("choisir");
  const [draft, setDraft] = useState<any>({});
  const [apercu, setApercu] = useState<any>(null);
  const lot = cat.find((l: any) => l.lot_id === draft.lot_id);
  const set = (k: string, v: any) => setDraft((d: any) => ({ ...d, [k]: v }));
  const lotSel = <Field label="Lot"><Select value={draft.lot_id || ""} onChange={(v) => set("lot_id", v)} placeholder="— Lot —" options={cat.map((l: any) => ({ value: l.lot_id, label: l.libelle }))} /></Field>;
  const posteSel = (opt = false) => <Field label={opt ? "Poste d'une autre offre (facultatif)" : "Poste"}><Select value={draft.poste_key || ""} onChange={(v) => set("poste_key", v)} placeholder="— Poste —" disabled={!lot}
    options={(lot?.postes || []).map((p: any) => ({ value: p.key, label: p.designation.slice(0, 90) }))} /></Field>;
  const lotsCoches = <fieldset><legend className="label">Lots{kind === "hausse" ? " (aucun coché : tous les lots)" : ""}</legend>
    <div className="flex flex-wrap gap-x-4 gap-y-1">{cat.map((l: any) => (
      <label key={l.lot_id} className="text-sm flex items-center gap-2"><input type="checkbox" checked={(draft.lot_ids || []).includes(l.lot_id)}
        onChange={(e) => set("lot_ids", e.target.checked ? [...(draft.lot_ids || []), l.lot_id] : (draft.lot_ids || []).filter((x: string) => x !== l.lot_id))} /> Lot {l.code}</label>))}</div></fieldset>;
  const add = () => {
    try {
      const o: any = { op: kind };
      if (["choisir", "retirer", "ajouter", "quantite", "delai"].includes(kind)) { if (!draft.lot_id) throw new Error("Choisissez le lot."); o.lot_id = draft.lot_id; }
      if (kind === "choisir") { if (!draft.quote_id) throw new Error("Choisissez l'offre."); o.quote_id = draft.quote_id; }
      if (kind === "regrouper") { if (!draft.entreprise || !(draft.lot_ids || []).length) throw new Error("Choisissez l'entreprise et au moins un lot."); o.entreprise = draft.entreprise; o.lot_ids = draft.lot_ids; }
      if (kind === "retirer" || kind === "quantite") { if (!draft.poste_key) throw new Error("Choisissez le poste."); o.poste_key = draft.poste_key; }
      if (kind === "quantite") { const q = toNum(draft.quantite, "Quantité"); if (q === null) throw new Error("Indiquez la quantité."); o.quantite = q; }
      if (kind === "ajouter") {
        const m = toNum(draft.montant, "Montant");
        if (draft.poste_key) o.poste_key = draft.poste_key; else { if (!(draft.designation || "").trim() || m === null) throw new Error("Choisissez un poste d'une autre offre, ou indiquez une désignation et un montant."); o.designation = draft.designation.trim(); }
        if (m !== null) o.montant = m;
      }
      if (kind === "hausse") { const t = toNum(draft.taux_pct, "Taux"); if (t === null) throw new Error("Indiquez le taux."); o.taux = t / 100; if ((draft.lot_ids || []).length) o.lot_ids = draft.lot_ids; }
      if (kind === "delai") { const j = toNum(draft.jours, "Délai"); if (j === null) throw new Error("Indiquez le délai en jours."); o.jours = Math.round(j); }
      setOps([...ops, o]); setDraft({ ...OP_DEFAULT[kind] }); setApercu(null);
    } catch (e) { toastError(e); }
  };
  const calculer = async () => { try { setApercu(await api.call("POST", "/api/analysis/scenarios/calculer", { project_id: projectId, base, operations: ops, reference })); } catch (e) { toastError(e); } };
  const save = async () => {
    try {
      const body = { project_id: projectId, name, base, operations: ops, reference };
      if (initial) await api.call("PUT", `/api/analysis/scenarios/${initial.id}`, { ...body, version: initial.version });
      else await api.call("POST", "/api/analysis/scenarios", body);
      toast(initial ? "Scénario mis à jour." : "Scénario enregistré : les offres et les comparatifs d'origine ne sont pas modifiés.");
      onSaved();
    } catch (e) { toastError(e); }
  };
  const refs = [...Object.entries(data.bases).map(([k, v]: any) => ({ value: k, label: v.nom })),
    ...(data.scenarios || []).filter((s: any) => s.id !== initial?.id).map((s: any) => ({ value: s.id, label: s.name }))];
  return (
    <Modal open onClose={onClose} title={initial ? `Modifier « ${initial.name} »` : "Nouveau scénario"} wide
      footer={<><button className="btn-secondary" onClick={onClose}>Annuler</button><AsyncButton className="btn-secondary" onClick={calculer}>Calculer</AsyncButton><AsyncButton disabled={!name.trim()} onClick={save}>Enregistrer</AsyncButton></>}>
      <div className="space-y-4">
        <div className="grid sm:grid-cols-3 gap-3">
          <Field label="Nom du scénario"><input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="Ex. Lot 05 avec Alpha et calfeutrement" /></Field>
          <Field label="Point de départ"><Select value={base} onChange={(v) => { setBase(v); if (reference === v) setReference(v === "economique" ? "equilibre" : "economique"); setApercu(null); }} options={Object.entries(data.bases).map(([k, v]: any) => ({ value: k, label: v.nom }))} /></Field>
          <Field label="Comparer à"><Select value={reference} onChange={(v) => { setReference(v); setApercu(null); }} options={refs} /></Field>
        </div>
        <div className="text-xs text-muted">{data.bases[base]?.principe}</div>
        <div><div className={SECTION}>Opérations ({ops.length})</div>
          {ops.length === 0 ? <div className="text-sm text-muted">Aucune opération : le scénario reprend son point de départ.</div> : (
            <ol className="list-decimal pl-5 space-y-1 text-sm">{ops.map((o, i) => (
              <li key={i}><span>{opTexte(o, cat)}</span> <button className="btn-delete p-1 align-middle" aria-label="Retirer l'opération" onClick={() => { setOps(ops.filter((_, j) => j !== i)); setApercu(null); }}><Trash2 size={13} /></button></li>))}</ol>)}
        </div>
        <div className="border border-line rounded-md p-3 space-y-3">
          <Field label="Ajouter une opération"><Select value={kind} onChange={(v) => { setKind(v); setDraft({ ...OP_DEFAULT[v] }); }} options={Object.entries(data.operations).map(([value, label]: any) => ({ value, label }))} /></Field>
          <div className="grid sm:grid-cols-2 gap-3">
            {["choisir", "retirer", "ajouter", "quantite", "delai"].includes(kind) && lotSel}
            {kind === "choisir" && <Field label="Offre"><Select value={draft.quote_id || ""} onChange={(v) => set("quote_id", v)} placeholder="— Offre —" disabled={!lot}
              options={(lot?.offres || []).map((x: any) => ({ value: x.quote_id, label: `${x.entreprise} – ${eur(x.prix_annonce_ht)} HT` }))} /></Field>}
            {(kind === "retirer" || kind === "quantite") && posteSel()}
            {kind === "ajouter" && posteSel(true)}
            {kind === "ajouter" && !draft.poste_key && <Field label="Désignation"><input className="input" value={draft.designation || ""} onChange={(e) => set("designation", e.target.value)} placeholder="Ex. calfeutrement des menuiseries" /></Field>}
            {kind === "ajouter" && <Field label="Montant HT saisi (facultatif avec un poste)"><NumberInput value={draft.montant ?? ""} onChange={(v) => set("montant", v)} suffix="€" /></Field>}
            {kind === "quantite" && <Field label="Nouvelle quantité"><NumberInput value={draft.quantite ?? ""} onChange={(v) => set("quantite", v)} /></Field>}
            {kind === "hausse" && <Field label="Variation des prix" hint="Négatif pour une baisse."><NumberInput value={draft.taux_pct ?? ""} onChange={(v) => set("taux_pct", v)} suffix="%" /></Field>}
            {kind === "delai" && <Field label="Délai d'intervention (jours)"><NumberInput integer value={draft.jours ?? ""} onChange={(v) => set("jours", v)} /></Field>}
            {kind === "regrouper" && <Field label="Entreprise"><Select value={draft.entreprise || ""} onChange={(v) => set("entreprise", v)} placeholder="— Entreprise —" options={(data.entreprises || []).map((x: string) => ({ value: x, label: x }))} /></Field>}
          </div>
          {(kind === "regrouper" || kind === "hausse") && lotsCoches}
          <button className="btn-secondary" onClick={add}><Plus size={15} /> Ajouter l'opération</button>
        </div>
        {apercu && <Notice tone="info">Aperçu, rien n'est enregistré : prix annoncé {eur(apercu.totaux.prix_annonce_ht)} HT · coût estimé {eur(apercu.totaux.cout_estime_ht)} HT · coût potentiel {eur(apercu.totaux.cout_potentiel_ht)} HT
          {apercu.totaux.economie_ht !== null && ` · ${apercu.totaux.economie_ht >= 0 ? "économie" : "surcoût"} de ${eur(Math.abs(apercu.totaux.economie_ht))} par rapport à « ${apercu.reference_nom} »`}.
          {apercu.lots.flatMap((l: any) => l.alertes.map((a: string) => `Lot ${l.code} : ${a}`)).map((a: string, i: number) => <div key={i} className="text-warn text-xs mt-1">{a}</div>)}</Notice>}
      </div>
    </Modal>
  );
}

function ScenarioDetail({ s, cat }: { s: any; cat: any[] }) {
  const r = s.resultat;
  if (r.erreur) return <Notice tone="warn">Ce scénario ne se calcule plus avec les données actuelles : {r.erreur}</Notice>;
  const changes = (r.interfaces || []).filter((i: any) => i.meme_entreprise || i.points.some((p: any) => p.change));
  return (
    <div className="space-y-6">
      {s.operations?.length > 0 && <Card title="Hypothèses du scénario"><ol className="list-decimal pl-5 text-sm space-y-0.5">{s.operations.map((o: any, i: number) => <li key={i}>{opTexte(o, cat)}</li>)}</ol></Card>}
      <Card title="Incidence par lot" pad={false}>
        <div className="overflow-x-auto scrollbar-thin" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-xs">
          <thead><tr><th>Lot</th><th>Entreprise</th><th className="text-right">Prix annoncé HT</th><th className="text-right">Coût estimé HT</th><th className="text-right">Coût potentiel HT</th><th className="text-right">Budget HT</th><th className="text-right">Écart au budget</th><th className="text-right">Incidence</th></tr></thead>
          <tbody>{r.lots.map((l: any) => (
            <tr key={l.lot_id}><td>{l.libelle}</td><td>{l.entreprise}<div className="text-muted">{l.motif}</div>
              {l.ajustements.map((a: any, i: number) => <div key={i} className="text-muted">{a.op === "retirer" ? "−" : "+"} {a.designation.slice(0, 60)} : {eur(a.annonce)} ({a.origine === "saisi" ? "montant saisi" : a.base})</div>)}
              {l.taux !== 0 && <div className="text-muted">Variation des prix : {num(l.taux * 100)} % ({eur(l.variation_prix_ht)})</div>}
              {l.alertes.map((a: string, i: number) => <div key={i} className="text-warn">{a}</div>)}</td>
              <td className="text-right tabular-nums">{eur(l.prix_annonce_ht)}</td><td className="text-right tabular-nums">{eur(l.cout_estime_ht)}</td><td className="text-right tabular-nums">{(l.non_chiffrables || []).length ? "≥ " : ""}{eur(l.cout_potentiel_ht)}{(l.non_chiffrables || []).length ? <div className="text-warn font-normal">hors {l.non_chiffrables.length} prestation(s) non chiffrée(s)</div> : null}</td>
              <td className="text-right tabular-nums">{l.budget_ht !== null ? eur(l.budget_ht) : "—"}</td>
              <td className={`text-right tabular-nums ${l.ecart_budget_ht > 0 ? "text-danger" : ""}`}>{l.ecart_budget_ht !== null ? eur(l.ecart_budget_ht) : "—"}</td>
              <td className="text-right tabular-nums">{l.incidence_ht !== null ? eur(l.incidence_ht) : "—"}</td></tr>))}
            <tr className="font-medium"><td colSpan={2}>Total</td><td className="text-right tabular-nums">{eur(r.totaux.prix_annonce_ht)}</td><td className="text-right tabular-nums">{eur(r.totaux.cout_estime_ht)}</td><td className="text-right tabular-nums">{r.totaux.non_chiffrables ? "≥ " : ""}{eur(r.totaux.cout_potentiel_ht)}</td>
              <td className="text-right tabular-nums">{r.totaux.budget_ht !== null ? eur(r.totaux.budget_ht) : "—"}</td><td className="text-right tabular-nums">{r.totaux.ecart_budget_ht !== null ? eur(r.totaux.ecart_budget_ht) : "—"}</td>
              <td className="text-right tabular-nums">{r.totaux.economie_ht !== null ? eur(-r.totaux.economie_ht) : "—"}</td></tr></tbody>
        </table></div>
        <div className="px-5 py-3 border-t border-line text-xs text-muted">Incidence : coût estimé du lot moins celui du scénario de comparaison{r.reference_nom ? ` (« ${r.reference_nom} »)` : ""}. {r.totaux.lots_sans_comparatif.length > 0 && `Lots sans comparatif, non comptés : ${r.totaux.lots_sans_comparatif.join(", ")}. `}{!r.totaux.budget_complet && r.totaux.budget_ht !== null && "Le budget n'est pas renseigné pour tous les lots. "}{r.avertissement}</div>
      </Card>
      {changes.length > 0 && <Card title="Incidence sur les interfaces">
        <ul className="space-y-2 text-sm">{changes.map((i: any) => (
          <li key={i.id}><span className="font-medium">{i.libelle}</span>{i.note && <span className="text-muted"> — {i.note}</span>}
            <ul className="list-disc pl-4 text-xs">{i.points.filter((p: any) => p.change).map((p: any) => <li key={p.id}>{p.libelle} : {p.libelle_statut}</li>)}</ul></li>))}</ul></Card>}
      {r.risques_supplementaires?.length > 0 && <Card title="Risques supplémentaires par rapport au scénario de comparaison">
        <ul className="list-disc pl-4 text-sm space-y-0.5">{r.risques_supplementaires.map((x: any, i: number) => <li key={i}>Lot {x.lot} — {x.libelle}{x.entreprise ? ` (${x.entreprise})` : ""} : {x.prevention}</li>)}</ul></Card>}
    </div>
  );
}

function Scenarios({ projectId }: { projectId: string }) {
  const { perms, toast, toastError } = useApp();
  const sc = useApi<any>(`/api/analysis/scenarios?project_id=${projectId}`);
  const [selId, setSelId] = useState("equilibre");
  const [edit, setEdit] = useState<any | null | undefined>(undefined);
  const [cmpA, setCmpA] = useState("economique");
  const [cmpB, setCmpB] = useState("qualitatif");
  const cmp = useApi<any>(cmpA && cmpB && cmpA !== cmpB ? `/api/analysis/scenarios/comparer?project_id=${projectId}&a=${cmpA}&b=${cmpB}` : null, [sc.data]);
  if (sc.loading && !sc.data) return <Spinner />;
  if (sc.error) return <ErrorBox error={sc.error} />;
  const d = sc.data;
  if (!d) return null;
  const tous = [...d.predefinis.map((p: any) => ({ ...p, name: p.nom })), ...d.scenarios];
  const cat = d.catalogue || [];
  if (!cat.some((l: any) => l.compare)) return <Card><Empty title="Aucun lot comparé" icon={<Scale size={20} />}>Les scénarios partent des comparatifs des lots : lancez la comparaison des offres d'au moins un lot.</Empty></Card>;
  const sel = tous.find((s: any) => s.id === selId) || tous[0];
  const options = tous.map((s: any) => ({ value: s.id, label: s.name }));
  return (
    <div className="space-y-6">
      <Notice>Un scénario rejoue des hypothèses sur les offres reçues : changer d'entreprise, regrouper des lots, retirer ou ajouter une prestation, modifier une quantité, simuler une hausse des prix. Les offres, comparatifs et décisions d'origine ne sont jamais modifiés, et aucun scénario ne retient une entreprise.</Notice>
      <div className="grid sm:grid-cols-2 xl:grid-cols-4 gap-3">
        {tous.map((s: any) => {
          const t = s.resultat?.totaux;
          return (
            <button key={s.id} className={`card p-4 text-left flex flex-col h-full hover:bg-sunken/50 ${sel?.id === s.id ? "ring-2 ring-forest" : ""}`} aria-pressed={sel?.id === s.id} onClick={() => setSelId(s.id)}>
              <div className="flex items-start justify-between gap-2"><div className="font-medium text-sm">{s.name}</div><span className={`chip ${s.predefini ? "bg-sunken text-muted" : "bg-forest/15 text-forest"}`}>{s.predefini ? "Livré" : "Personnalisé"}</span></div>
              {t ? <>
                <div className="text-xs text-muted mt-3">Coût estimé HT</div>
                <div className="text-2xl font-semibold tracking-tight tabular-nums">{Number.isInteger(t.cout_estime_ht) ? "" : "≈ "}{eur(t.cout_estime_ht, 0)}</div>
                <dl className="mt-3 text-xs grid grid-cols-[auto_1fr] gap-x-3 gap-y-1.5 tabular-nums">
                  <dt className="text-muted">Prix annoncé</dt><dd className="text-right">{eur(t.prix_annonce_ht, 0)}</dd>
                  <dt className="text-muted">Coût potentiel</dt><dd className="text-right">{t.non_chiffrables ? "≥ " : ""}{eur(t.cout_potentiel_ht, 0)}</dd>
                  {t.ecart_budget_ht !== null && <><dt className="text-muted">Écart au budget</dt><dd className="text-right">{t.ecart_budget_ht > 0 ? "+" : "−"}{eur(Math.abs(t.ecart_budget_ht), 0)}</dd></>}
                </dl>
                <div className={`mt-auto pt-3 text-xs ${t.non_chiffrables || t.risques ? "text-warn" : "text-muted"}`}>
                  <div className="border-t border-line pt-2">{[t.non_chiffrables ? `${t.non_chiffrables} prestation(s) non chiffrée(s)` : "", t.risques ? `${t.risques} risque(s) à lever` : ""].filter(Boolean).join(" · ") || "Aucun point ouvert relevé"}</div></div>
              </> : <div className="text-xs text-warn mt-2">{s.resultat?.erreur}</div>}
            </button>);
        })}
      </div>
      {sel && <div className="space-y-3">
        <div className="flex items-center justify-between gap-3 flex-wrap">
          <div><h2 className="font-medium">{sel.name}</h2><div className="text-xs text-muted">{sel.predefini ? sel.principe : `${d.bases[sel.base]?.nom} modifié · créé le ${dateFr(sel.created_at)}`}</div></div>
          <div className="flex gap-2">
            {perms.write && !sel.predefini && <button className="btn-secondary" onClick={() => setEdit(sel)}>Modifier</button>}
            {perms.write && !sel.predefini && <AsyncButton className="btn-delete" onClick={async () => {
              try { await api.call("DELETE", `/api/analysis/scenarios/${sel.id}`); toast("Scénario supprimé (les données d'origine ne sont pas touchées)."); setSelId("equilibre"); sc.reload(); } catch (e) { toastError(e); }
            }}><Trash2 size={15} /> Supprimer</AsyncButton>}
            {perms.write && <button className="btn-primary" onClick={() => setEdit(null)}><Plus size={15} /> Nouveau scénario</button>}
          </div>
        </div>
        <ScenarioDetail s={sel} cat={cat} />
      </div>}
      <Card title="Comparer deux scénarios" pad={false}>
        <div className="px-5 pb-3 grid sm:grid-cols-2 gap-3">
          <Field label="Scénario A"><Select value={cmpA} onChange={setCmpA} options={options} /></Field>
          <Field label="Scénario B"><Select value={cmpB} onChange={setCmpB} options={options} /></Field>
        </div>
        {cmpA === cmpB ? <div className="px-5 pb-4 text-sm text-muted">Choisissez deux scénarios différents.</div> : cmp.data && <>
          <div className="overflow-x-auto scrollbar-thin" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table text-xs">
            <thead><tr><th>Lot</th><th>A : entreprise</th><th className="text-right">A : coût estimé HT</th><th>B : entreprise</th><th className="text-right">B : coût estimé HT</th><th className="text-right">Écart B − A</th></tr></thead>
            <tbody>{cmp.data.lots.map((l: any) => (
              <tr key={l.lot_id}><td>{l.libelle}</td><td>{l.a.entreprise}</td><td className="text-right tabular-nums">{eur(l.a.cout_estime_ht)}</td><td>{l.b?.entreprise}</td><td className="text-right tabular-nums">{l.b ? eur(l.b.cout_estime_ht) : "—"}</td>
                <td className={`text-right tabular-nums ${l.ecart_ht > 0 ? "text-danger" : l.ecart_ht < 0 ? "text-ok" : ""}`}>{eur(l.ecart_ht)}</td></tr>))}
              <tr className="font-medium"><td>Total</td><td></td><td className="text-right tabular-nums">{eur(cmp.data.a.totaux.cout_estime_ht)}</td><td></td><td className="text-right tabular-nums">{eur(cmp.data.b.totaux.cout_estime_ht)}</td><td className="text-right tabular-nums">{eur(cmp.data.ecart_ht)}</td></tr></tbody>
          </table></div>
          <div className="px-5 py-3 border-t border-line text-xs text-muted">{cmp.data.lecture}</div></>}
      </Card>
      {edit !== undefined && <ScenarioEditor projectId={projectId} data={d} initial={edit} onClose={() => setEdit(undefined)} onSaved={() => { setEdit(undefined); sc.reload(); }} />}
    </div>
  );
}
