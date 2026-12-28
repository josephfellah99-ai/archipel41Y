import { Files, Upload, Download, Eye, Search, Lock, Trash2, RefreshCw, Archive, Folder, FolderOpen, ChevronRight, ChevronDown, PenLine, ExternalLink, Link2, Info, Send, ListChecks, History, Copy } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { ActionForm, TransmitModal } from "./Coordination";
import { api, blobUrl, download, openNative } from "../lib/api";
import { useApi, useApp } from "../lib/app";
import { Comments } from "../components/Comments";
import { MenuPlus } from "../components/MenuPlus";
import { bytes, dateFr, dateTimeFr, DOC_CATEGORIES, DOC_KINDS, VALIDITY } from "../lib/format";
import { Card, Empty, ErrorBox, Field, Modal, Notice, PageHeader, Select, Spinner, Tabs, useDebounced, AsyncButton } from "../components/ui";
import { AnnotLayer, AnnotList, StructuredView, useAnnotations, type Annotation } from "../components/DocViewers";
import { RowLink } from "../components/ui";
import { confirmer, saisir } from "../lib/confirm";

const PREVIEWABLE = new Set(["pdf", "png", "jpg", "jpeg", "gif", "webp", "svg", "bmp", "txt", "md"]);
const STRUCTURED = new Set(["xlsx", "xlsm", "xls", "csv", "tsv", "docx", "dxf", "ifc"]);
const ANNOTATABLE = new Set(["pdf", "png", "jpg", "jpeg", "gif", "webp", "bmp"]);
export const DOC_STATUS: Record<string, string> = {
  travail: "Document de travail", brouillon: "Brouillon", en_preparation: "En préparation", a_verifier: "À vérifier", attente_validation: "En attente de validation",
  transmis: "Transmis", en_traitement: "En cours de traitement", a_corriger: "À corriger", corrige: "Corrigé", valide: "Validé", refuse: "Refusé", diffuse: "Diffusé", archive: "Archivé",
};
/** Statuts de décision : réservés aux personnes habilitées (contrôle refait par le serveur). */
const DOC_DECISION = new Set(["valide", "refuse", "diffuse", "archive"]);
const STATUS_CHIP: Record<string, string> = {
  travail: "bg-sunken text-muted", brouillon: "bg-sunken text-muted", en_preparation: "bg-sunken", a_verifier: "bg-warn/15 text-warn", attente_validation: "bg-warn/15 text-warn",
  transmis: "bg-info/15 text-info", en_traitement: "bg-info/15 text-info", a_corriger: "bg-danger/15 text-danger", corrige: "bg-info/15 text-info",
  valide: "bg-ok/15 text-ok", refuse: "bg-danger/15 text-danger", diffuse: "bg-ok/15 text-ok", archive: "bg-ink/10 text-ink",
};
const TEXT_STATUS: Record<string, string> = { ok: "Texte extrait", ocr: "Texte extrait par OCR", vide: "Aucun texte", non_supporte: "Format non analysé", erreur: "Erreur d'extraction", en_attente: "En attente" };

/** 1.10 — fiche d'un courriel déposé (.eml) ou d'une de ses pièces jointes : liens dans les deux sens, refus nommés,
 *  doublons (lien proposé, rien n'est copié), images de signature importables à la demande, erreur de lecture avec sa cause. */
function CourrielBlock({ d, onOpen, onChanged }: { d: any; onOpen: (x: any) => void; onChanged: () => void }) {
  const { perms, toast, toastError } = useApp();
  const c = d.linked?.courriel;
  if (d.linked?.courriel_id) {
    return <div className="text-sm mb-2 flex flex-wrap items-center gap-2" data-testid="piece-jointe-de">
      <span className="text-muted">Pièce jointe du courriel « {d.linked.courriel_objet || "sans objet"} »{d.linked.courriel_date ? ` du ${dateFr(d.linked.courriel_date)}` : ""}</span>
      <button className="btn-ghost !py-0.5 text-xs" onClick={() => onOpen({ id: d.linked.courriel_id, name: d.linked.courriel_objet || "Courriel" })}><ExternalLink size={13} /> Ouvrir le courriel</button>
    </div>;
  }
  if (!c) return null;
  if (c.format === "msg") return <div className="mb-2"><Notice>Courriel Outlook (.msg) conservé tel quel : l'extraction des pièces jointes n'est pas disponible dans cette version (aucune bibliothèque de lecture des .msg n'est installée). Le fichier original reste téléchargeable.</Notice></div>;
  if (c.erreur) return <div className="mb-2" data-testid="courriel-erreur"><Notice tone="warn">Courriel enregistré tel quel, mais sa lecture a échoué : {c.erreur}. Le fichier original reste téléchargeable.</Notice></div>;
  const post = async (url: string, body: any, ok: string) => {
    try { await api.post(url, body); toast(ok); onChanged(); } catch (e) { toastError(e); }
  };
  const noms: string[] = c.pieces_jointes_noms || [];
  return (
    <div className="mb-2 rounded-lg border border-line px-3 py-2 text-sm space-y-1.5" data-testid="courriel-bloc">
      <div className="font-medium">Courriel{c.date ? ` du ${dateTimeFr(c.date)}` : ""} · {(c.pieces_jointes || []).length} pièce(s) jointe(s) extraite(s)</div>
      {(c.pieces_jointes || []).length > 0 && <ul className="flex flex-wrap gap-1.5" data-testid="courriel-pieces">
        {c.pieces_jointes.map((id: string, i: number) => <li key={id}><button className="chip bg-sunken hover:bg-line" onClick={() => onOpen({ id, name: noms[i] || "Pièce jointe" })}><Files size={11} className="inline mr-1" />{noms[i] || "Pièce jointe"}</button></li>)}
      </ul>}
      {(c.refusees || []).length > 0 && <Notice tone="warn"><span className="font-medium">Pièce(s) refusée(s) :</span> {c.refusees.map((r: any) => `« ${r.nom} » (${r.motif})`).join(" ; ")}</Notice>}
      {(c.doublons || []).map((x: any) => <div key={x.nom} className="flex flex-wrap items-center gap-2" data-testid="courriel-doublon">
        <span>« {x.nom} » non copiée : contenu identique à « {x.document_nom} », déjà dans le projet.</span>
        {x.lie ? <span className="chip bg-ok/15 text-ok">Liée</span> : perms.write &&
          <button className="btn-ghost !py-0.5 text-xs" onClick={() => post(`/api/documents/${d.id}/courriel/lier`, { document_id: x.document_id }, "Pièce existante liée au courriel.")}><Link2 size={13} /> Lier la pièce existante</button>}
      </div>)}
      {(c.images_signature || []).length > 0 && <div className="flex flex-wrap items-center gap-2" data-testid="courriel-signatures">
        <span className="text-muted">{c.images_signature.length} image(s) de signature non importée(s) :</span>
        {c.images_signature.map((s: any) => <span key={s.index} className="inline-flex items-center gap-1">{s.nom} ({bytes(s.taille)})
          {perms.write && <button className="btn-ghost !py-0.5 text-xs" onClick={() => post(`/api/documents/${d.id}/courriel/signatures`, { indices: [s.index] }, "Image importée comme pièce jointe du courriel.")}>Importer</button>}</span>)}
      </div>}
      {(c.hors_profondeur || []).length > 0 && <Notice tone="warn">Courriel(s) imbriqué(s) au-delà de 3 niveaux, pièces non extraites : {c.hors_profondeur.map((s: string) => `« ${s} »`).join(", ")}.</Notice>}
    </div>
  );
}

/** File d'attente : les pages sont rendues l'une après l'autre (jamais en parallèle), ce qui ménage le
 *  moteur local et affiche la première page au plus vite. */
let pageQueue: Promise<unknown> = Promise.resolve();
function queued<T>(job: () => Promise<T>): Promise<T> {
  const run = pageQueue.then(job, job);
  pageQueue = run.catch(() => undefined);
  return run;
}

export function PageImage({ docId, n, version, overlay }: { docId: string; n: number; version?: number; overlay?: ReactNode }) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let u: string | null = null;
    let alive = true;
    setFailed(false);
    setLoaded(false);
    setUrl(null);  // l'adresse précédente est révoquée au nettoyage : ne jamais la réafficher (revue indépendante)
    queued(() => (alive ? blobUrl(`/api/documents/${docId}/page/${n}?scale=1.6${version ? `&version=${version}` : ""}`) : Promise.resolve(null)))
      .then((x) => { if (!x) return; if (alive) { u = x; setUrl(x); } else URL.revokeObjectURL(x); })
      .catch(() => alive && setFailed(true));
    return () => { alive = false; if (u) URL.revokeObjectURL(u); };
  }, [docId, n, version, attempt]);
  if (failed) return <div className="aspect-[1/1.41] w-full rounded-md bg-sunken flex flex-col items-center justify-center gap-2 text-sm text-muted">
    Aperçu de la page indisponible.<button className="btn-secondary py-1" onClick={() => setAttempt(attempt + 1)}>Réessayer</button></div>;
  // tant que l'image n'est pas chargée, elle n'a pas de hauteur : l'emplacement garde sa place et les annotations
  // (positionnées en fractions de la page) attendent la page chargée, sans saut de mise en page
  const placeholder = <div className="aspect-[1/1.41] w-full rounded-md bg-sunken animate-pulse" />;
  return url ? <div className="relative">{!loaded && placeholder}
    <img src={url} alt={`Page ${n}`} className={`w-full rounded-md border border-line bg-white select-none ${loaded ? "" : "absolute inset-0 h-full opacity-0"}`}
      draggable={false} loading="lazy" onLoad={() => setLoaded(true)} onError={() => setFailed(true)} />{loaded && overlay}</div>
    : placeholder;
}

/** Aperçu PDF rendu par le serveur, page par page (indépendant de la visionneuse du navigateur). */
export function PdfPages({ docId, version, className = "", overlay }: { docId: string; version?: number; className?: string; overlay?: (n: number) => ReactNode }) {
  const [count, setCount] = useState<number | null>(null);
  const [shown, setShown] = useState(4);
  useEffect(() => { api.get(`/api/documents/${docId}/pages${version ? `?version=${version}` : ""}`).then((r: any) => setCount(r.pages)).catch(() => setCount(0)); }, [docId, version]);
  if (count === null) return <Spinner />;
  return (
    <div className={`space-y-3 ${className}`}>
      {Array.from({ length: Math.min(count, shown) }, (_, i) => <div key={i}><div className="text-micro text-muted mb-1">Page {i + 1} / {count}</div><PageImage docId={docId} n={i + 1} version={version} overlay={overlay?.(i + 1)} /></div>)}
      {count > shown && <button className="btn-secondary w-full" onClick={() => setShown(shown + 6)}>Afficher les pages suivantes ({count - shown})</button>}
    </div>
  );
}

type AnnotCtl = { items: Annotation[]; drawing: boolean; highlight: string | null; onCreate: (page: number, g: any) => void };

export function DocPreview({ doc, version, annot }: { doc: any; version?: number; annot?: AnnotCtl }) {
  const [url, setUrl] = useState<string | null>(null);
  const [text, setText] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const ext = (doc.extension || "").toLowerCase();
  useEffect(() => {
    let u: string | null = null;
    setUrl(null); setText(null); setErr(null);
    const v = version ? `&version=${version}` : "";
    if (ext === "pdf" || STRUCTURED.has(ext)) return;
    if (PREVIEWABLE.has(ext) && !["txt", "md"].includes(ext)) {
      blobUrl(`/api/documents/${doc.id}/download?inline=true${v}`).then((x) => { u = x; setUrl(x); }).catch((e) => setErr(e.message));
    } else {
      api.get(`/api/documents/${doc.id}/text${version ? `?version=${version}` : ""}`).then((r: any) => setText(r.text || "")).catch((e) => setErr(e.message));
    }
    return () => { if (u) URL.revokeObjectURL(u); };
  }, [doc.id, version, ext]);
  const layer = (n: number) => annot && <AnnotLayer page={n} items={annot.items} drawing={annot.drawing} highlight={annot.highlight} onCreate={annot.onCreate} />;
  if (ext === "pdf") return <div className="max-h-[70vh] overflow-y-auto scrollbar-thin pr-1 focus-visible:ring-2 focus-visible:ring-forest rounded-lg" tabIndex={0} role="region" aria-label="Aperçu du document (défilement au clavier)"><PdfPages docId={doc.id} version={version} overlay={annot ? layer : undefined} /></div>;
  if (STRUCTURED.has(ext)) return <StructuredView docId={doc.id} version={version} />;
  if (err) return <ErrorBox error={err} />;
  if (url) return <div className="relative inline-block max-w-full mx-auto"><img src={url} alt={doc.name} className="max-h-[70vh] mx-auto rounded-lg select-none" draggable={false} />{layer(1)}</div>;
  if (text !== null) return (
    <div>
      {["dwg", "ifc", "pln", "pla", "rvt", "skp"].includes(ext) &&
        <Notice>Fichier de CAO/BIM ({ext.toUpperCase()}) : conservé, versionné et téléchargeable. Ouvrez-le avec votre logiciel métier (ArchiCAD, AutoCAD, Revit, visionneuse IFC…).</Notice>}
      <pre className="whitespace-pre-wrap text-xs bg-sunken rounded-lg p-4 max-h-[65vh] overflow-auto scrollbar-thin mt-2">{text || "Aucun texte extrait pour ce document."}</pre>
    </div>
  );
  return <Spinner />;
}

/** Aperçu + annotations + ouverture dans le logiciel (bureau). */
function ViewerTab({ doc, version }: { doc: any; version?: number }) {
  const { perms, toast, toastError } = useApp();
  const ext = (doc.extension || "").toLowerCase();
  const annotatable = ANNOTATABLE.has(ext);
  const { items, reload } = useAnnotations(doc.id, version, annotatable);
  const [drawing, setDrawing] = useState(false);
  const [highlight, setHighlight] = useState<string | null>(null);
  const desktop = !!(window as any).archipelDesktop?.openFile;
  const create = async (page: number, g: any) => {
    const text = await saisir(g.w || g.h ? "Observation sur la zone sélectionnée :" : "Observation au repère :", { title: "Nouvelle annotation", action: "Enregistrer", long: true });
    if (!text || !text.trim()) return;
    try {
      await api.call("POST", `/api/documents/${doc.id}/annotations`, { page, geometry: g, kind: g.w || g.h ? "zone" : "repere", text, version_number: version });
      toast("Annotation enregistrée (le fichier original n'est pas modifié)."); reload();
    } catch (e) { toastError(e); }
  };
  return (
    <div>
      <div className="flex flex-wrap items-center gap-2 mb-2">
        {annotatable && perms.write && <button className={`btn-secondary py-1 ${drawing ? "!bg-forest !text-white" : ""}`} aria-pressed={drawing} onClick={() => setDrawing(!drawing)}>
          <PenLine size={14} /> {drawing ? "Annotation en cours — cliquez ou faites glisser sur la page" : "Annoter"}</button>}
        {desktop && <button className="btn-secondary py-1" onClick={async () => {
          try { const r = await openNative(`/api/documents/${doc.id}/download${version ? `?version=${version}` : ""}`, doc.name); if (!r.ok) toast(r.error || "Ouverture impossible.", "info"); } catch (e) { toastError(e); }
        }}><ExternalLink size={14} /> Ouvrir avec l'application</button>}
      </div>
      {annotatable ? (
        <div className="grid lg:grid-cols-[1fr_280px] gap-4">
          <DocPreview doc={doc} version={version} annot={{ items, drawing, highlight, onCreate: create }} />
          <div><h4 className="text-xs uppercase tracking-wider text-muted mb-2">Annotations ({items.length})</h4>
            <AnnotList items={items} onChanged={reload} onFocus={setHighlight} projectId={doc.project_id} /></div>
        </div>
      ) : <DocPreview doc={doc} version={version} />}
    </div>
  );
}

function useTree(projectId?: string | null) {
  return useApi<any>(projectId ? `/api/documents/tree?project_id=${projectId}` : null);
}
const depthOf = (p: string) => p.split("/").length - 1;

function ClassementTab({ doc, full, onSaved }: { doc: any; full: any; onSaved: () => void }) {
  const { perms, toast, toastError, projects } = useApp();
  const tree = useTree(doc.project_id);
  const advice = useApi<any>(`/api/documents/${doc.id}/advice`);
  const siblings = useApi<any[]>(doc.project_id ? `/api/documents?project_id=${doc.project_id}` : null);
  const [meta, setMeta] = useState<any>({ name: doc.name, category: doc.category, tags: (doc.tags || []).join(", "), project_id: doc.project_id || "",
    confidential: doc.confidential, description: doc.description || "", folder: doc.folder || "", status: doc.status || "travail", related_ids: doc.related_ids || [], revision: doc.revision || "" });
  const save = async (extra: any = {}) => {
    let reason: string | undefined;
    if (meta.status === "refuse" && doc.status !== "refuse") {
      reason = (await saisir("Motif du refus (communiqué et conservé dans l'historique) :", { title: "Refuser ce document", action: "Refuser", long: true })) || "";
      if (!reason.trim()) { toast("Un refus doit être motivé.", "error"); return; }
    }
    try {
      await api.call("PUT", `/api/documents/${doc.id}`, { ...meta, ...extra, ...(reason ? { reason } : {}), revision: meta.revision || null, project_id: meta.project_id || null, folder: (extra.folder ?? meta.folder) || null,
        tags: meta.tags.split(",").map((t: string) => t.trim()).filter(Boolean), version: full?.version });
      toast("Classement enregistré."); onSaved(); advice.reload();
    } catch (e) { toastError(e); }
  };
  const folderOpts = useMemo(() => {
    const f = (tree.data?.folders || []).map((x: any) => ({ value: x.path, label: `${"  ".repeat(depthOf(x.path))}${x.label}${x.custom ? " (dossier du projet)" : ""}` }));
    if (meta.folder && !f.some((x: any) => x.value === meta.folder)) f.push({ value: meta.folder, label: meta.folder });
    return f;
  }, [tree.data, meta.folder]);
  const sug = advice.data?.suggestion;
  const nm = advice.data?.nommage;
  const canValidate = perms.delete;
  return (
    <div className="space-y-4">
      {perms.write && sug && <div className="rounded-lg border border-sage/40 bg-sage/5 p-3 text-sm" role="status">
        <div className="font-medium flex items-center gap-1.5"><FolderOpen size={15} /> Classement suggéré : {sug.folder || "racine du dossier projet"}</div>
        <div className="text-xs text-muted mt-0.5">{sug.reason} · {sug.source} · certitude : {sug.certitude}. Rien n'est déplacé sans votre accord.</div>
        <div className="flex gap-2 mt-2"><AsyncButton className="btn-primary py-1" onClick={async () => { setMeta({ ...meta, folder: sug.folder }); await save({ folder: sug.folder }); }}>Classer ici</AsyncButton>
          <AsyncButton className="btn-secondary py-1" onClick={async () => { try { await api.call("PUT", `/api/documents/${doc.id}`, { linked: { ...(full?.linked || {}), suggestion_refusee: sug.folder }, version: full?.version }); onSaved(); advice.reload(); } catch (e) { toastError(e); } }}>Ignorer</AsyncButton></div>
      </div>}
      <KindBlock doc={full || doc} onSaved={onSaved} />
      {perms.write && nm && !nm.conforme && <Notice tone="warn">
        <div><b>Nom hors convention de l'agence :</b> {nm.issues.join(" ")}</div>
        <div className="mt-1">Proposition : <code className="text-xs">{nm.proposition}</code> <button className="underline ml-1" onClick={() => setMeta({ ...meta, name: nm.proposition })}>Utiliser ce nom</button></div>
        <div className="text-mini mt-1">{nm.note}</div></Notice>}
      <div className="grid sm:grid-cols-2 gap-3">
        <Field label="Nom" className="sm:col-span-2"><input className="input" disabled={!perms.write} value={meta.name} onChange={(e) => setMeta({ ...meta, name: e.target.value })} /></Field>
        <Field label="Dossier (arborescence du projet)" className="sm:col-span-2" hint={doc.project_id ? "Arborescence ARCHIPEL 41 ; un dossier propre au projet peut être saisi ci-dessous." : "Rattachez d'abord le document à un projet."}>
          <Select disabled={!perms.write || !doc.project_id} value={meta.folder} onChange={(v) => setMeta({ ...meta, folder: v })} placeholder="— Non classé —" options={folderOpts} /></Field>
        {perms.write && doc.project_id && <Field label="… ou dossier propre au projet" className="sm:col-span-2" hint="Ex. 5-Réalisation/06_EXE entreprises/71_Lots/Lot 03 - Charpente">
          <input className="input" value={meta.folder} onChange={(e) => setMeta({ ...meta, folder: e.target.value })} /></Field>}
        <Field label="Catégorie"><Select disabled={!perms.write} value={meta.category} onChange={(v) => setMeta({ ...meta, category: v })} options={Object.entries(DOC_CATEGORIES).map(([v, l]) => ({ value: v, label: l }))} /></Field>
        <Field label="Statut" hint={canValidate ? "Un refus demande un motif (champ Description ou échange)." : "Valider, refuser, diffuser ou archiver : personnes habilitées."}>
          <Select disabled={!perms.write} value={meta.status} onChange={(v) => setMeta({ ...meta, status: v })}
            options={Object.entries(DOC_STATUS).map(([v, l]) => ({ value: v, label: l, disabled: !canValidate && DOC_DECISION.has(v) && v !== doc.status }))} /></Field>
        <Field label="Indice (révision)" hint="A, B, C… ou 01, 02… — incrémenté automatiquement à chaque nouvelle version si vous ne le précisez pas."><input className="input" disabled={!perms.write} value={meta.revision} maxLength={20} onChange={(e) => setMeta({ ...meta, revision: e.target.value })} /></Field>
        <Field label="Projet"><Select disabled={!perms.write} value={meta.project_id} onChange={(v) => setMeta({ ...meta, project_id: v })} placeholder="— Documents de l'agence —" options={projects.map((p) => ({ value: p.id, label: `${p.code} – ${p.name}` }))} /></Field>
        <Field label="Mots-clés (séparés par des virgules)"><input className="input" disabled={!perms.write} value={meta.tags} onChange={(e) => setMeta({ ...meta, tags: e.target.value })} /></Field>
        <Field label="Description" className="sm:col-span-2"><textarea className="input" disabled={!perms.write} value={meta.description} onChange={(e) => setMeta({ ...meta, description: e.target.value })} /></Field>
        <Field label="Documents liés" className="sm:col-span-2" group>
          {!doc.project_id ? <div className="text-xs text-muted">Disponible pour les documents d'un projet.</div> :
            <div className="max-h-40 overflow-y-auto scrollbar-thin rounded-md border border-line p-2 space-y-1">{(siblings.data || []).filter((x) => x.id !== doc.id).map((x) => (
              <label key={x.id} className="flex items-center gap-2 text-sm"><input type="checkbox" disabled={!perms.write} checked={meta.related_ids.includes(x.id)}
                onChange={(e) => setMeta({ ...meta, related_ids: e.target.checked ? [...meta.related_ids, x.id] : meta.related_ids.filter((y: string) => y !== x.id) })} />
                <span className="truncate">{x.name}</span></label>))}
              {siblings.data && siblings.data.length <= 1 && <div className="text-xs text-muted">Aucun autre document dans ce projet.</div>}</div>}
        </Field>
        <label className="text-sm flex items-center gap-2 sm:col-span-2"><input type="checkbox" disabled={!perms.write} checked={meta.confidential} onChange={(e) => setMeta({ ...meta, confidential: e.target.checked })} /> Document confidentiel (jamais transmis à un fournisseur d'IA externe sans autorisation de l'administrateur)</label>
        <div className="text-xs text-muted sm:col-span-2">Analyse du contenu : {TEXT_STATUS[doc.text_status] || doc.text_status} {doc.page_count ? `· ${doc.page_count} page(s)` : ""}
          {perms.write && <button className="text-sage ml-2" onClick={async () => { try { await api.call("POST", `/api/documents/${doc.id}/reindex`); toast("Document réindexé."); } catch (e) { toastError(e); } }}><RefreshCw size={11} className="inline" /> Réindexer</button>}</div>
        {perms.write && <div className="sm:col-span-2"><AsyncButton onClick={() => save()}>Enregistrer le classement</AsyncButton></div>}
      </div>
    </div>
  );
}

function SimilarTab({ doc, onOpen }: { doc: any; onOpen: (d: any) => void }) {
  const sim = useApi<any[]>(`/api/documents/${doc.id}/similar`);
  if (sim.loading && !sim.data) return <Spinner label="Recherche des documents proches…" />;
  if (!sim.data?.length) return <Empty title="Aucun document au contenu proche" icon={<Link2 size={18} />}>La comparaison porte sur le texte extrait des documents accessibles.</Empty>;
  return (
    <ul className="space-y-2">{sim.data.map((s) => (
      <li key={s.id} className="rounded-lg border border-line p-3 hover:bg-sunken/40 cursor-pointer" onClick={() => onOpen(s)}>
        <div className="text-sm font-medium"><RowLink>{s.name}</RowLink><span className="text-xs text-muted float-right">proximité {Math.round(s.score * 100)} %</span></div>
        {s.excerpt && <div className="text-xs text-muted mt-1 line-clamp-2">{s.excerpt}</div>}</li>))}</ul>
  );
}

/** Nature de la pièce (devis, facture, avoir…) : proposée par l'analyse avec ses indices, confirmée par un utilisateur. */
function KindBlock({ doc, onSaved }: { doc: any; onSaved: () => void }) {
  const { perms, toast, toastError } = useApp();
  const [kind, setKind] = useState(doc.doc_kind || "");
  useEffect(() => { setKind(doc.doc_kind || ""); }, [doc.doc_kind]);
  const c = doc.classification || {};
  const st = doc.doc_kind_status;
  if (!doc.doc_kind && !(c.reasons || []).length && !perms.write) return null;
  return (
    <div className={`rounded-lg border p-3 text-sm ${st === "a_valider" ? "border-warn/40 bg-warn/5" : "border-line"}`}>
      <div className="font-medium">Nature de la pièce : {doc.doc_kind ? DOC_KINDS[doc.doc_kind] || doc.doc_kind : "non déterminée"}
        {st === "valide" ? <span className="chip bg-ok/15 text-ok ml-2">confirmée</span> : st === "a_valider" ? <span className="chip bg-warn/15 text-warn ml-2">à confirmer</span> : doc.doc_kind ? <span className="chip bg-sunken ml-2">proposée par l'analyse</span> : null}</div>
      {(c.reasons || []).length > 0 && st !== "valide" && <ul className="text-xs text-muted list-disc pl-4 mt-1">{c.reasons.slice(0, 4).map((r: any, i: number) => (
        <li key={i}>{DOC_KINDS[r.kind] || r.kind} : {r.motif} ({r.zone}{r.page ? `, p. ${r.page}` : ""})</li>))}</ul>}
      {(c.notes || []).length > 0 && st !== "valide" && <div className="text-xs text-warn mt-1">{c.notes.join(" ")}</div>}
      {perms.write && <div className="flex flex-wrap gap-2 mt-2 items-center">
        <Select className="w-56 py-1" value={kind} onChange={setKind} placeholder="— Choisir —" options={Object.entries(DOC_KINDS).filter(([k]) => k !== "a_classer").map(([value, label]) => ({ value, label }))} aria-label="Nature de la pièce" />
        <button className="btn-secondary py-1" disabled={!kind || (kind === doc.doc_kind && st === "valide")} onClick={async () => {
          try { await api.call("PUT", `/api/documents/${doc.id}`, { doc_kind: kind, version: doc.version }); toast("Nature confirmée."); onSaved(); } catch (e) { toastError(e); }
        }}>Confirmer la nature</button>
      </div>}
    </div>
  );
}

const PURGE_CONFIRM = "SUPPRIMER DÉFINITIVEMENT";

/** Corbeille : documents supprimés et restaurables ; suppression définitive réservée aux administrateurs, motivée et tracée. */
function Trash({ projectId }: { projectId?: string | null }) {
  const { perms, toast, toastError } = useApp();
  const { data, loading, reload } = useApi<any[]>(`/api/documents/trash${projectId ? `?project_id=${projectId}` : ""}`);
  const [purge, setPurge] = useState<any>(null);
  const [form, setForm] = useState({ reason: "", confirm: "", retention_checked: false });
  const protectedKind = (d: any) => ["facture", "avoir", "situation", "decompte", "marche", "avenant", "bon_commande", "ordre_service", "devis_signe"].includes(d.doc_kind) || ["facture", "contrat"].includes(d.category);
  return (
    <Card pad={false} title={`Corbeille (${data?.length ?? 0})`}>
      <div className="px-5 pb-2 text-xs text-muted">Un document supprimé reste restaurable, avec toutes ses versions et son historique. La suppression définitive efface le contenu des fichiers ; la fiche et son historique restent dans le journal.</div>
      {loading && !data ? <Spinner /> : !data?.length ? <Empty title="La corbeille est vide" /> : (
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table">
          <thead><tr><th>Nom</th><th>Nature</th><th>Supprimé par</th><th>Le</th><th /></tr></thead>
          <tbody>{data.map((d) => <tr key={d.id}>
            <td><span className="chip bg-sunken text-muted uppercase mr-2">{d.extension}</span>{d.name}</td>
            <td>{d.doc_kind ? DOC_KINDS[d.doc_kind] || d.doc_kind : DOC_CATEGORIES[d.category] || d.category}</td>
            <td>{d.deleted_by}</td><td className="text-muted">{dateTimeFr(d.deleted_at)}</td>
            <td className="whitespace-nowrap text-right">
              {perms.write && <AsyncButton className="btn-secondary py-1" onClick={async () => { try { await api.call("POST", `/api/documents/${d.id}/restore`); toast("Document restauré."); reload(); } catch (e) { toastError(e); } }}><RefreshCw size={14} /> Restaurer</AsyncButton>}
              {perms.admin && <button className="btn-delete py-1 ml-1" onClick={() => { setForm({ reason: "", confirm: "", retention_checked: false }); setPurge(d); }}>Supprimer définitivement</button>}
            </td></tr>)}</tbody></table></div>)}
      {purge && <Modal open onClose={() => setPurge(null)} title="Suppression définitive" footer={<>
        <button className="btn-secondary" onClick={() => setPurge(null)}>Annuler</button>
        <AsyncButton className="btn-danger" disabled={form.confirm.trim().toUpperCase() !== PURGE_CONFIRM || form.reason.trim().length < 10 || (protectedKind(purge) && !form.retention_checked)}
          onClick={async () => { try { await api.call("POST", `/api/documents/${purge.id}/purge`, form); toast("Contenu effacé ; la fiche et son historique sont conservés."); setPurge(null); reload(); } catch (e) { toastError(e); } }}>Supprimer définitivement</AsyncButton></>}>
        <div className="space-y-3 text-sm">
          <Notice tone="danger">Le contenu de « {purge.name} » (toutes ses versions) sera effacé et <b>ne pourra plus être restauré</b>. Les sauvegardes déjà réalisées ne sont pas modifiées.</Notice>
          {protectedKind(purge) && <label className="flex items-start gap-2"><input type="checkbox" className="mt-1" checked={form.retention_checked} onChange={(e) => setForm({ ...form, retention_checked: e.target.checked })} />
            <span>Pièce contractuelle ou financière : je confirme que la durée de conservation applicable, définie par l'agence, est échue.</span></label>}
          <Field label="Motif (obligatoire, tracé dans l'historique)"><textarea className="input" value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} /></Field>
          <Field label={`Tapez « ${PURGE_CONFIRM} » pour confirmer`}><input className="input" value={form.confirm} onChange={(e) => setForm({ ...form, confirm: e.target.value })} /></Field>
        </div>
      </Modal>}
    </Card>
  );
}

/** Circulation : versions (en vigueur / remplacées), transmissions (versions transmises, obsolètes), tâches et réserves liées, comparaison. */
function CirculationTab({ docId }: { docId: string }) {
  const { data, error } = useApi<any>(`/api/documents/${docId}/circulation`);
  const labels = useApi<any>("/api/coordination/labels").data;
  const [cmp, setCmp] = useState<{ a: number; b: number } | null>(null);
  const diff = useApi<any>(cmp ? `/api/documents/${docId}/compare?a=${cmp.a}&b=${cmp.b}` : null);
  if (error) return <ErrorBox error={error} />;
  if (!data) return <Spinner />;
  const vs = data.versions;
  return (
    <div className="space-y-4 text-sm">
      <div><h3 className="font-medium mb-1">Versions</h3>
        <table className="table"><thead><tr><th>Version</th><th>Indice</th><th>Auteur</th><th>Date</th><th>Modification</th><th>État</th><th /></tr></thead>
          <tbody>{vs.map((v: any, i: number) => <tr key={v.number}><td>v{v.number}</td><td>{v.revision || "—"}</td><td>{v.author || "—"}</td><td>{dateTimeFr(v.at)}</td>
            <td className="text-xs text-muted max-w-[260px]">{v.comment || ""}{v.change_summary && <div>{v.change_summary}</div>}</td>
            <td><span className={`chip ${v.validity === "en_vigueur" ? "bg-ok/15 text-ok" : "bg-sunken text-muted"}`}>{v.validity === "en_vigueur" ? "En vigueur" : "Remplacée"}</span></td>
            <td>{i > 0 && <button className="btn-ghost py-0.5 text-xs" onClick={() => setCmp({ a: vs[i - 1].number, b: v.number })}>Comparer à v{vs[i - 1].number}</button>}</td></tr>)}</tbody></table>
        {cmp && <div className="mt-2 card p-3">{!diff.data ? <Spinner /> : !diff.data.comparable ? <Notice tone="info">{diff.data.message}</Notice> : <>
          <div className="text-xs mb-1">v{cmp.a} → v{cmp.b} : {diff.data.added} ligne(s) ajoutée(s), {diff.data.removed} supprimée(s){diff.data.truncated ? " (extrait)" : ""}. Comparaison du texte extrait : à confirmer sur le document.</div>
          <pre className="text-mini max-h-64 overflow-auto whitespace-pre-wrap">{diff.data.diff.map((l: string, i: number) => <div key={i} className={l.startsWith("+") ? "text-ok" : l.startsWith("-") ? "text-danger" : "text-muted"}>{l}</div>)}</pre></>}</div>}
      </div>
      <div><h3 className="font-medium mb-1">Transmissions ({data.transmittals.length})</h3>
        {!data.transmittals.length ? <div className="text-muted">Jamais transmis.</div> : <ul className="space-y-1">{data.transmittals.map((t: any) => <li key={t.id}>
          <Link className="text-sage" to={`/transmissions?bordereau=${t.id}`}>{t.number}</Link> {t.subject} · v{t.version_number} · {dateFr(t.issued_at)}
          {t.obsolete && <span className="chip bg-warn/15 text-warn ml-1">version remplacée depuis</span>}</li>)}</ul>}</div>
      <div><h3 className="font-medium mb-1">Tâches ({data.actions.length})</h3>
        {!data.actions.length ? <div className="text-muted">Aucune tâche liée.</div> : <ul>{data.actions.map((a: any) => <li key={a.id}><Link className="text-sage" to={`/taches?tache=${a.id}`}>{a.title}</Link> · {labels?.task_statuses?.[a.status] || a.status}</li>)}</ul>}</div>
      <div><h3 className="font-medium mb-1">Observations et réserves repérées sur ce plan ({data.observations.length})</h3>
        {!data.observations.length ? <div className="text-muted">Aucune.</div> : <ul>{data.observations.map((o: any) => <li key={o.id}><Link className="text-sage" to={`/reserves?obs=${o.id}`}>{o.ref} {o.title}</Link> · {labels?.obs_statuses?.[o.status] || o.status} · plan v{o.version}
          {o.version && o.version < data.document.current_version && <span className="chip bg-warn/15 text-warn ml-1">repère sur une version antérieure</span>}</li>)}</ul>}</div>
    </div>
  );
}

function DocModal({ doc, onClose, onChanged, onOpen }: { doc: any; onClose: () => void; onChanged: () => void; onOpen: (d: any) => void }) {
  const { perms, toast, toastError } = useApp();
  const full = useApi<any>(`/api/documents/${doc.id}`);
  const hist = useApi<any[]>(`/api/documents/${doc.id}/history`);
  const [tab, setTab] = useState("apercu");
  const [ver, setVer] = useState<number | undefined>();
  const fileRef = useRef<HTMLInputElement>(null);
  const [transmit, setTransmit] = useState(false);
  const [task, setTask] = useState(false);
  const newVersion = async (f: File) => {
    const rev = await saisir("Indice de la nouvelle version (laisser vide pour l'indice suivant automatique) :", { title: "Nouvelle version", action: "Continuer" });
    if (rev === null) return;
    const comment = (await saisir("Nature de la modification (facultatif) :", { title: "Nouvelle version", action: "Ajouter la version", long: true })) || "";
    const fd = new FormData(); fd.append("file", f);
    if (rev.trim()) fd.append("revision", rev.trim());
    if (comment.trim()) fd.append("comment", comment.trim());
    try { await api.upload(`/api/documents/${doc.id}/versions`, fd); toast("Nouvelle version ajoutée ; la précédente reste consultable. Les destinataires des transmissions précédentes sont prévenus."); full.reload(); hist.reload(); onChanged(); } catch (e) { toastError(e); }
  };
  const d = full.data || doc;
  return (
    <Modal open onClose={onClose} title={d.name} wide footer={<>
      {/* 1.10, lot 3 : 3 actions visibles ; les autres dans « Plus » (aucune retirée) */}
      <MenuPlus className="mr-auto" testId="doc-plus" items={[
        perms.write && { label: "Créer une tâche", icon: <ListChecks size={15} />, onSelect: () => setTask(true) },
        { label: "Historique des modifications", icon: <History size={15} />, onSelect: () => setTab("historique") },
        { label: "Documents similaires", icon: <Copy size={15} />, onSelect: () => setTab("similaires") },
        perms.delete && { label: "Supprimer (mettre à la corbeille)", icon: <Trash2 size={15} />, danger: true, onSelect: async () => {
          if (!(await confirmer("Il restera restaurable avec toutes ses versions.", { title: "Placer ce document dans la corbeille ?", action: "Mettre à la corbeille" }))) return;
          try { await api.del(`/api/documents/${doc.id}`); toast("Document placé dans la corbeille."); onChanged(); onClose(); } catch (e) { toastError(e); }
        } },
      ]} />
      <button className="btn-secondary" onClick={() => download(`/api/documents/${doc.id}/download${ver ? `?version=${ver}` : ""}`).catch(toastError)}><Download size={15} /> Télécharger</button>
      {perms.write && <button className="btn-secondary" onClick={() => setTransmit(true)}><Send size={15} /> Transmettre</button>}
      {perms.write && <><input ref={fileRef} type="file" hidden onChange={(e) => e.target.files?.[0] && newVersion(e.target.files[0])} />
        <button className="btn-primary" onClick={() => fileRef.current?.click()}><Upload size={15} /> Nouvelle version</button></>}</>}>
      <div className="flex flex-wrap gap-1.5 mb-2 text-xs">
        <span className={`chip ${STATUS_CHIP[d.status] || "bg-sunken"}`}>{DOC_STATUS[d.status] || d.status}</span>
        {d.revision && <span className="chip bg-sunken">Indice {d.revision}</span>}
        {d.validity && d.validity !== "en_vigueur" && <span className={`chip ${VALIDITY[d.validity]?.cls || "bg-sunken"}`}>{VALIDITY[d.validity]?.label || d.validity}</span>}
        {d.doc_kind && <span className={`chip ${d.doc_kind_status === "a_valider" ? "bg-warn/15 text-warn" : "bg-info/15 text-info"}`}>{DOC_KINDS[d.doc_kind] || d.doc_kind}{d.doc_kind_status === "a_valider" ? " ?" : ""}</span>}
        {d.folder ? <span className="chip bg-sunken"><Folder size={11} className="inline mr-1" />{d.folder}</span> : d.project_id && <span className="chip bg-warn/15 text-warn">Non classé</span>}
        {ver && <span className="chip bg-sage/10 text-sage">Version {ver} affichée</span>}
      </div>
      <CourrielBlock d={d} onOpen={onOpen} onChanged={() => { full.reload(); hist.reload(); onChanged(); }} />
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "apercu", label: "Aperçu" }, { id: "infos", label: "Classement" }, { id: "versions", label: `Versions (${full.data?.versions?.length || doc.current_version})` },
        { id: "circulation", label: "Circulation" }, { id: "echanges", label: "Échanges" },
        // vues consultées plus rarement : ouvertes depuis « Plus », affichées ici tant qu'elles sont ouvertes
        ...(tab === "similaires" ? [{ id: "similaires", label: "Similaires" }] : []), ...(tab === "historique" ? [{ id: "historique", label: "Historique" }] : [])]} />
      {tab === "apercu" && <ViewerTab doc={d} version={ver} />}
      {tab === "infos" && (full.data ? <ClassementTab doc={full.data} full={full.data} onSaved={() => { full.reload(); hist.reload(); onChanged(); }} /> : <Spinner />)}
      {tab === "versions" && (full.data ? (<>
        <div className="text-sm mb-2" data-testid="last-validated">{full.data.last_validated
          ? <>Dernière version validée : <b>v{full.data.last_validated.number}{full.data.last_validated.revision ? ` (indice ${full.data.last_validated.revision})` : ""}</b>, le {dateTimeFr(full.data.last_validated.at)}{full.data.last_validated.by ? ` par ${full.data.last_validated.by}` : ""}
            {!full.data.last_validated.is_current && <span className="chip bg-warn/15 text-warn ml-1">une version plus récente reste à vérifier</span>}</>
          : <span className="text-muted">Aucune version n'a encore été validée.</span>}</div>
        <table className="table"><thead><tr><th>Version</th><th>Fichier</th><th>Taille</th><th>Date</th><th>Commentaire</th><th /></tr></thead>
          <tbody>{full.data.versions.map((v: any) => (
            <tr key={v.id}><td className="whitespace-nowrap">v{v.number}{v.number === full.data.current_version && <span className="chip bg-ok/15 text-ok ml-1">actuelle</span>}
              {v.validated_at && <span className="chip bg-sage/15 text-sage ml-1" title={`Validée le ${dateTimeFr(v.validated_at)}${v.validated_by_name ? ` par ${v.validated_by_name}` : ""}`}>validée</span>}</td><td>{v.filename}</td><td>{bytes(v.size)}</td><td>{dateTimeFr(v.created_at)}</td><td className="text-muted">{v.comment || ""}</td>
              <td className="whitespace-nowrap">{v.has_file ? <><button className="btn-ghost p-1" onClick={() => { setVer(v.number); setTab("apercu"); }} title="Aperçu"><Eye size={14} /></button>
                <button className="btn-ghost p-1" onClick={() => download(`/api/documents/${doc.id}/download?version=${v.number}`).catch(toastError)} title="Télécharger"><Download size={14} /></button></> : <span className="text-xs text-warn">non synchronisé</span>}</td></tr>))}</tbody></table></>) : <Spinner />)}
      {tab === "circulation" && <CirculationTab docId={doc.id} />}
      {tab === "similaires" && <SimilarTab doc={doc} onOpen={onOpen} />}
      {tab === "echanges" && <Comments entity="documents" entityId={doc.id} allowExternal externes="invités du portail" />}
      {tab === "historique" && <ul className="space-y-2">{(hist.data || []).map((h, i) => <li key={i} className="text-sm"><span className="font-medium">{h.user}</span> · {h.op} · <span className="text-muted">{dateTimeFr(h.at)}</span>
        {h.changes && <span className="text-xs text-muted"> — {Object.keys(h.changes).join(", ")}</span>}</li>)}</ul>}
      {transmit && <TransmitModal initial={{ project_id: d.project_id || "", document_ids: [d.id] }} onClose={() => setTransmit(false)} onDone={() => { full.reload(); hist.reload(); onChanged(); }} />}
      {task && <ActionForm initial={{ project_id: d.project_id || "", title: `Traiter « ${d.name} »`, document_ids: [d.id], source_kind: "document", source_id: d.id, source_label: `Document ${d.name}` }}
        onClose={() => setTask(false)} onSaved={() => toast("Tâche créée et rattachée au document.")} />}
    </Modal>
  );
}

/** Arborescence ARCHIPEL 41 du projet : dossiers, nombre de documents, notes « Classer ici ». */
function FolderTree({ projectId, value, onChange }: { projectId: string; value: string; onChange: (f: string) => void }) {
  const tree = useTree(projectId);
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [info, setInfo] = useState<any>(null);
  const folders: any[] = tree.data?.folders || [];
  const children = useMemo(() => {
    const m: Record<string, any[]> = {};
    for (const f of folders) { const parent = f.path.includes("/") ? f.path.slice(0, f.path.lastIndexOf("/")) : ""; (m[parent] ||= []).push(f); }
    return m;
  }, [folders]);
  useEffect(() => { if (value) setOpen((o) => { const n = new Set(o); value.split("/").forEach((_, i, a) => n.add(a.slice(0, i + 1).join("/"))); return n; }); }, [value]);
  const node = (f: any): ReactNode => {
    const kids = children[f.path] || [];
    const isOpen = open.has(f.path);
    return (
      <li key={f.path}>
        <div className={`flex items-center gap-1 rounded-md pr-1 ${value === f.path ? "bg-forest text-white" : "hover:bg-sunken"}`}>
          <button className="h-6 w-6 shrink-0 inline-flex items-center justify-center rounded-md opacity-70" aria-label={isOpen ? "Replier" : "Déplier"} disabled={!kids.length} onClick={() => setOpen((o) => { const n = new Set(o); n.has(f.path) ? n.delete(f.path) : n.add(f.path); return n; })}>
            {kids.length ? (isOpen ? <ChevronDown size={13} /> : <ChevronRight size={13} />) : <span className="inline-block w-[13px]" />}</button>
          <button className="flex-1 text-left truncate text-[13px] py-0.5" title={f.fonction} onClick={() => { onChange(value === f.path ? "" : f.path); setInfo(f); }}>
            {isOpen ? <FolderOpen size={13} className="inline mr-1" /> : <Folder size={13} className="inline mr-1" />}{f.label}{f.custom && <span className="text-micro opacity-70"> · projet</span>}</button>
          {f.total > 0 && <span className={`text-micro tabular-nums ${value === f.path ? "" : "text-muted"}`}>{f.total}</span>}
        </div>
        {isOpen && kids.length > 0 && <ul className="pl-3 border-l border-line ml-2">{kids.map(node)}</ul>}
      </li>
    );
  };
  if (tree.loading && !tree.data) return <Spinner />;
  return (
    <Card title="Arborescence du projet" pad={false}>
      <div className="px-3 pb-3">
        <div className="text-mini text-muted mb-2">{tree.data?.name} · {tree.data?.version}</div>
        <button className={`w-full text-left text-[13px] rounded-md px-2 py-0.5 mb-1 ${value === "" ? "bg-forest text-white" : "hover:bg-sunken"}`} onClick={() => { onChange(""); setInfo(null); }}>Tous les documents ({tree.data?.total ?? 0})</button>
        <button className={`w-full text-left text-[13px] rounded-md px-2 py-0.5 mb-2 ${value === "__none__" ? "bg-forest text-white" : "hover:bg-sunken"}`} onClick={() => { onChange("__none__"); setInfo(null); }}>Non classés ({tree.data?.unfiled ?? 0})</button>
        <ul className="max-h-[56vh] overflow-y-auto scrollbar-thin" aria-label="Dossiers">{(children[""] || []).map(node)}</ul>
        {info && value === info.path && <div className="mt-3 rounded-md bg-sunken p-2 text-xs space-y-1"><div className="font-medium flex items-center gap-1"><Info size={12} /> {info.label}</div>
          <div>{info.fonction}</div>{info.note && <div className="whitespace-pre-line text-muted">{info.note}</div>}
          {info.gabarit_sous_dossier && <div className="text-muted">Sous-dossier type : {info.gabarit_sous_dossier}</div>}</div>}
      </div>
    </Card>
  );
}

const CERT_CHIP: Record<string, string> = { "Probable": "bg-ok/15 text-ok", "À confirmer": "bg-warn/15 text-warn" };
const LOT_ECHEC: Record<string, string> = { conflit: "modifiée entre-temps par une autre personne", droit_refuse: "droit refusé",
  introuvable: "introuvable", invalide: "refusée", erreur: "erreur" };

/** Résumé lisible des échecs d'un classement en lot (chaque pièce nommée, avec sa raison). */
export function lotEchecs(out: any): string {
  return (out?.resultats || []).filter((x: any) => x.statut !== "classe")
    .map((x: any) => `« ${x.name || x.id} » : ${LOT_ECHEC[x.statut] || x.statut}${x.message ? ` (${x.message})` : ""}`).join(" ; ");
}

/** 1.10 — pièces sans dossier du projet : proposition, certitude, nom conforme ; classement de la sélection en une fois.
 *  Seules les propositions « Probable » sont cochées d'office ; une pièce sans dossier choisi ne peut pas être cochée. */
function ToFile({ projectId, onDone }: { projectId: string; onDone?: () => void }) {
  const { perms, toastError } = useApp();
  const list = useApi<any>(`/api/documents/a-classer?project_id=${projectId}`, [projectId]);
  const tree = useTree(projectId);
  const [choice, setChoice] = useState<Record<string, string>>({});
  const [checked, setChecked] = useState<Set<string>>(new Set());
  const touched = useRef<Set<string>>(new Set());
  const [rename, setRename] = useState(false);
  const [report, setReport] = useState<any>(null);
  const items: any[] = list.data?.items || [];
  useEffect(() => {
    if (!list.data) return;
    setChoice((c) => Object.fromEntries(items.map((it) => [it.id, c[it.id] ?? it.suggestion?.folder ?? ""])));
    setChecked((s) => new Set(items.filter((it) => touched.current.has(it.id) ? s.has(it.id) : it.preselection).map((it) => it.id)));
  }, [list.data]);
  const folderOpts = useMemo(() => (tree.data?.folders || []).map((x: any) => ({ value: x.path, label: `${"  ".repeat(depthOf(x.path))}${x.label}` })), [tree.data]);
  const toggle = (id: string) => { touched.current.add(id); setChecked((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; }); };
  const selected = items.filter((it) => checked.has(it.id) && choice[it.id]);
  const submit = async () => {
    try {
      const out = await api.call("POST", "/api/documents/classer", { items: selected.map((it) => ({ id: it.id, folder: choice[it.id], version: it.version,
        ...(rename && it.nommage?.proposition ? { name: it.nommage.proposition } : {}) })) });
      setReport(out);
      list.reload(); tree.reload(); onDone?.();
    } catch (e) { toastError(e); }
  };
  if (list.error) return <ErrorBox error={list.error} />;
  if (!list.data) return <Spinner />;
  return (
    <Card pad={false} title={`${list.data.total} pièce(s) à classer`} actions={perms.write && items.length > 0 && <div className="flex flex-wrap gap-3 items-center">
      <label className="text-xs flex items-center gap-1.5"><input type="checkbox" checked={rename} onChange={(e) => setRename(e.target.checked)} /> Appliquer aussi le nom proposé</label>
      <AsyncButton disabled={!selected.length} onClick={submit} data-testid="classer-selection">Classer la sélection ({selected.length})</AsyncButton></div>}>
      <div className="px-5 pb-3 space-y-2">
        {report && <div role="status" data-testid="classer-compte-rendu"><Notice tone={report.echecs ? "warn" : "ok"}>
          <b>{report.classes} pièce(s) classée(s).</b>{report.echecs > 0 && <> {report.echecs} non classée(s), elles restent dans la liste : {lotEchecs(report)}.</>}</Notice></div>}
        <p className="text-xs text-muted">Rien n'est déplacé sans votre accord : seules les propositions « Probable » sont cochées d'office ; une proposition « À confirmer » ou une pièce sans proposition se coche à la main, après avoir vérifié le dossier.</p>
        {list.data.total > list.data.affiches && <Notice>{list.data.affiches} pièces affichées sur {list.data.total} ; les suivantes apparaîtront une fois celles-ci classées.</Notice>}
      </div>
      {!items.length ? <Empty title="Aucune pièce à classer" icon={<FolderOpen size={18} />}>Toutes les pièces de ce projet sont rangées dans un dossier.</Empty> : (
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Pièces à classer (défilement horizontal)"><table className="table">
          <thead><tr><th className="w-8" /><th>Pièce</th><th>Dossier</th><th>Certitude</th><th>Nom conforme proposé</th></tr></thead>
          <tbody>{items.map((it) => {
            const sug = it.suggestion;
            return (
              <tr key={it.id} data-testid="a-classer-ligne">
                <td><label className="inline-flex h-6 w-6 items-center justify-center"><input type="checkbox" disabled={!perms.write || !choice[it.id]} checked={checked.has(it.id) && !!choice[it.id]} onChange={() => toggle(it.id)}
                  aria-label={`Classer « ${it.name} »`} title={choice[it.id] ? "" : "Choisissez d'abord un dossier"} /></label></td>
                <td><span className="chip bg-sunken text-muted uppercase mr-2">{it.extension}</span><span className="font-medium">{it.name}</span>
                  <div className="text-mini text-muted">Déposé le {dateTimeFr(it.created_at)}</div></td>
                <td className="min-w-[260px]"><Select className="w-full" disabled={!perms.write} value={choice[it.id] || ""} placeholder="— Choisir un dossier —" options={folderOpts}
                  aria-label={`Dossier pour « ${it.name} »`} onChange={(v) => setChoice({ ...choice, [it.id]: v })} />
                  {choice[it.id] && <div className="text-mini mt-1" data-testid="chemin-dossier">{choice[it.id].split("/").join(" › ")}</div>}
                  {sug && <div className="text-mini text-muted mt-0.5">{choice[it.id] !== sug.folder ? <>Proposition : {sug.folder.split("/").join(" › ")} · </> : null}{sug.reason} · {sug.source}</div>}</td>
                <td>{sug ? <span className={`chip ${CERT_CHIP[sug.certitude] || "bg-sunken"}`}>{sug.certitude}</span> : <span className="text-xs text-muted">Aucune proposition</span>}</td>
                <td className="text-xs">{it.nommage && !it.nommage.conforme ? <code title={it.nommage.issues.join(" ")}>{it.nommage.proposition}</code> : <span className="text-muted">Nom conforme</span>}</td>
              </tr>);
          })}</tbody></table></div>)}
    </Card>
  );
}

export function DocumentsTable({ projectId, folder = "" }: { projectId?: string | null; folder?: string }) {
  const { perms, toast, toastError } = useApp();
  const [params] = useSearchParams();
  const [cat, setCat] = useState("");
  const [status, setStatus] = useState("");
  const [kind, setKind] = useState("");
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const [conf, setConf] = useState(false);
  const [open, setOpen] = useState<any>(null);
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const qs = new URLSearchParams({ ...(projectId ? { project_id: projectId } : {}), ...(cat ? { category: cat } : {}), ...(dq ? { q: dq } : {}),
    ...(folder && projectId ? { folder } : {}), ...(status ? { status } : {}), ...(kind === "__pending__" ? { kind_pending: "true" } : kind ? { doc_kind: kind } : {}) });
  const { data, loading, error, reload } = useApi<any[]>(`/api/documents?${qs}`);
  // « ?doc=… » (notification, recherche, lien d'un autre écran) : le document s'ouvre une fois, même s'il n'est pas dans
  // la liste affichée (autre projet, autre filtre) — il est alors lu directement.
  // (une fois par navigation : le même lien suivi de nouveau rouvre le document)
  const loc = useLocation();
  const docOuvert = useRef<string | null>(null);
  useEffect(() => {
    const d = params.get("doc");
    const cle = `${loc.key}|${d}`;
    if (!d || !data || docOuvert.current === cle) return;
    docOuvert.current = cle;
    const x = data.find((y) => y.id === d);
    if (x) { setOpen(x); return; }
    api.get<any>(`/api/documents/${d}`).then((doc) => { if (docOuvert.current === cle) setOpen(doc); }).catch((e) => toastError(e));
  }, [params, data, loc.key]);
  const upload = async (files: File[]) => {
    if (!files.length) return;
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    if (projectId) fd.append("project_id", projectId);
    if (cat) fd.append("category", cat);
    fd.append("confidential", String(conf));
    setBusy(true);
    try {
      const r = await api.upload("/api/documents/upload", fd);
      const warn = r.extraction.filter((x: any) => x.warnings.length);
      const sug = r.extraction.filter((x: any) => x.suggestion).length;
      const inFolder = !!(folder && folder !== "__none__" && projectId);
      toast(`${r.documents.length} document(s) importé(s)${warn.length ? ` – ${warn.length} avec avertissement(s)` : ""}${!inFolder && sug ? ` – ${sug} suggestion(s) de classement à examiner (onglet « À classer »)` : ""}.`);
      // 1.10 : courriels — refus, doublons, lecture impossible ou .msg non lu : nommés dès le dépôt (détail dans la fiche du courriel)
      const mailWarn = r.extraction.filter((x: any) => /\.(eml|msg)$/i.test(x.name || "")).flatMap((x: any) => x.warnings)
        .filter((w: string) => /refusée|non copiée|a échoué|pas disponible|au-delà/.test(w));
      if (mailWarn.length) toast(mailWarn.join(" "), "error");
      reload();
      if (inFolder) {   // import dans le dossier sélectionné : classement explicite
        // 1.10 : un échec de classement n'est plus ignoré (auparavant silencieux) : les pièces concernées sont nommées
        // et restent dans « À classer »
        try {
          const out = await api.call("POST", "/api/documents/classer", { items: r.documents.filter((d: any) => !d.linked?.courriel_id).map((d: any) => ({ id: d.id, folder, version: d.version })) });
          if (out.echecs) toast(`${out.echecs} pièce(s) importée(s) mais non rangée(s) dans ce dossier, à retrouver dans « À classer » : ${lotEchecs(out)}.`, "error");
        } catch (e) { toastError(e); }
        reload();
      }
    } catch (e) { toastError(e); } finally { setBusy(false); }
  };
  return (
    <Card pad={false} title={`${data?.length ?? 0} document(s)${folder && folder !== "__none__" ? ` · ${folder.split("/").pop()}` : folder === "__none__" ? " · non classés" : ""}`} actions={<div className="flex flex-wrap gap-2 items-center">
      {sel.size > 0 && <button className="btn-secondary" onClick={() => download("/api/documents/export", "documents_archipel41.zip", { ids: [...sel] }).catch(toastError)}><Archive size={15} /> Exporter ({sel.size})</button>}
      {perms.write && <><label className="text-xs flex items-center gap-1.5"><input type="checkbox" checked={conf} onChange={(e) => setConf(e.target.checked)} /> Confidentiel</label>
        <input ref={fileRef} type="file" multiple hidden onChange={(e) => { upload(Array.from(e.target.files || [])); e.target.value = ""; }} aria-label="Fichiers à importer" />
        <button className="btn-primary" disabled={busy} onClick={() => fileRef.current?.click()}><Upload size={15} /> {busy ? "Import…" : folder && folder !== "__none__" ? "Importer dans ce dossier" : "Importer"}</button></>}
    </div>}>
      <div className="px-5 pb-3 flex flex-wrap gap-2">
        <div className="relative"><Search size={14} className="absolute left-3 top-2.5 text-muted" /><input className="input pl-8 w-72" placeholder="Nom, description ou contenu…" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <Select className="w-48" value={cat} onChange={setCat} placeholder="Toutes catégories" options={Object.entries(DOC_CATEGORIES).map(([v, l]) => ({ value: v, label: l }))} />
        <Select className="w-48" value={status} onChange={setStatus} placeholder="Tous statuts" options={Object.entries(DOC_STATUS).map(([v, l]) => ({ value: v, label: l }))} aria-label="Statut" />
        <Select className="w-52" value={kind} onChange={setKind} placeholder="Toutes natures" aria-label="Nature de la pièce"
          options={[{ value: "__pending__", label: "Nature à confirmer" }, ...Object.entries(DOC_KINDS).filter(([k]) => k !== "a_classer").map(([value, label]) => ({ value, label }))]} />
      </div>
      <div onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); perms.write && upload(Array.from(e.dataTransfer.files)); }}>
        <ErrorBox error={error} />
        {loading && !data ? <Spinner /> : !data?.length ? <Empty title="Aucun document" icon={<Files size={18} />}>Glissez-déposez des fichiers ici : PDF, Word, Excel, images, DWG, DXF, IFC, PLN, PLA…</Empty> : (
          <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau (défilement horizontal)"><table className="table">
            <thead><tr><th className="w-8" /><th>Nom</th>{projectId && <th>Dossier</th>}<th>Statut</th><th>Catégorie</th><th>Version</th><th>Modifié</th><th /></tr></thead>
            <tbody>{data.map((d) => (
              <tr key={d.id} className="hover:bg-sunken/50">
                <td><label className="inline-flex h-6 w-6 items-center justify-center"><input type="checkbox" checked={sel.has(d.id)} onChange={() => setSel((s) => { const n = new Set(s); n.has(d.id) ? n.delete(d.id) : n.add(d.id); return n; })} aria-label="Sélectionner" /></label></td>
                <td><span className="chip bg-sunken text-muted uppercase mr-2">{d.extension}</span>
                  {/* 1.10, lot 3 : le nom ouvre la fiche (bouton atteignable au clavier) ; remplace l'icône « Ouvrir » qui doublait ce geste */}
                  <button type="button" data-action="ouvrir" className="py-0.5 -my-0.5 font-medium text-left hover:text-sage focus-visible:underline" onClick={() => setOpen(d)}>{d.name}</button>{d.confidential && <Lock size={12} className="inline ml-1 text-muted" aria-label="Confidentiel" />}
                  {(d.tags || []).length > 0 && <div className="flex gap-1 mt-1">{d.tags.map((t: string) => <span key={t} className="chip bg-sage/10 text-sage">{t}</span>)}</div>}</td>
                {projectId && <td className="text-xs text-muted max-w-[220px] truncate" title={d.folder || ""}>{d.folder ? d.folder.split("/").pop() : <span className="text-warn">non classé</span>}</td>}
                <td><span className={`chip ${STATUS_CHIP[d.status] || "bg-sunken"}`}>{DOC_STATUS[d.status] || d.status}</span></td>
                <td>{DOC_CATEGORIES[d.category] || d.category}{d.doc_kind && <div className={`text-mini ${d.doc_kind_status === "a_valider" ? "text-warn" : "text-muted"}`}>{DOC_KINDS[d.doc_kind] || d.doc_kind}{d.doc_kind_status === "a_valider" ? " · à confirmer" : ""}</div>}</td><td className="whitespace-nowrap">v{d.current_version}<div className="text-mini text-muted">{bytes(d.size)}</div></td><td className="text-muted whitespace-nowrap">{dateFr(d.updated_at)}</td>
                <td className="whitespace-nowrap"><button className="btn-ghost p-1" onClick={() => download(`/api/documents/${d.id}/download`).catch(toastError)} title="Télécharger" aria-label={`Télécharger ${d.name}`}><Download size={15} /></button></td>
              </tr>))}</tbody>
          </table></div>)}
      </div>
      {open && <DocModal key={open.id} doc={open} onClose={() => setOpen(null)} onChanged={reload} onOpen={(x) => setOpen(x)} />}
    </Card>
  );
}

function SemanticSearch() {
  const { projectId, toastError } = useApp();
  const [q, setQ] = useState("");
  const [res, setRes] = useState<any[] | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!q.trim()) return;
    setBusy(true);
    try { setRes(await api.get(`/api/documents/search?q=${encodeURIComponent(q)}${projectId ? `&project_id=${projectId}` : ""}`)); } catch (e) { toastError(e); } finally { setBusy(false); }
  };
  return (
    <Card title="Recherche dans le contenu des documents">
      <form onSubmit={run} className="flex gap-2 mb-3"><input className="input" placeholder="ex. classe d'exposition du béton, hauteur maximale en zone UB…" value={q} onChange={(e) => setQ(e.target.value)} /><button className="btn-primary" disabled={busy}><Search size={15} /> Rechercher</button></form>
      <p className="text-xs text-muted mb-3">Recherche hybride (sémantique + mots-clés) dans le texte extrait de tous les documents accessibles, y compris les documents scannés passés à l'OCR.</p>
      {busy ? <Spinner /> : res && (res.length === 0 ? <Empty title="Aucun passage pertinent" /> : (
        <ul className="space-y-3">{res.map((r, i) => (
          <li key={i} className="rounded-lg border border-line p-3"><div className="text-sm font-medium">{r.document} {r.page && <span className="text-muted font-normal">· page {r.page}</span>}<span className="text-xs text-muted float-right">pertinence {Math.round(r.score * 100)} %</span></div>
            <div className="text-sm text-ink/80 mt-1 whitespace-pre-wrap line-clamp-5">{r.text}</div></li>))}</ul>))}
    </Card>
  );
}

export default function Documents() {
  const { projectId, projects, perms } = useApp();
  const [scope, setScope] = useState<"projet" | "tous">(projectId ? "projet" : "tous");
  const [folder, setFolder] = useState("");
  useEffect(() => { setScope(projectId ? "projet" : "tous"); setFolder(""); }, [projectId]);
  const p = projects.find((x) => x.id === projectId);
  const inProject = scope === "projet" && !!projectId;
  const [view, setView] = useState("bibliotheque");
  const filing = inProject && perms.write;
  useEffect(() => { if (!filing && view === "a_classer") setView("bibliotheque"); }, [filing, view]);
  return (
    <div>
      <PageHeader title="Bibliothèque" icon={<Files size={22} />} subtitle="Classement, versions, aperçus et recherche dans les documents."
        actions={projectId && <Select className="w-64" aria-label="Périmètre des documents" value={scope} onChange={(v) => setScope(v as any)} options={[{ value: "projet", label: `Projet ${p?.code || ""}` }, { value: "tous", label: "Toute l'agence" }]} />} />
      <Tabs value={view} onChange={setView} tabs={[{ id: "bibliotheque", label: "Documents" }, ...(filing ? [{ id: "a_classer", label: "À classer" }] : []),
        { id: "corbeille", label: "Corbeille" }]} />
      {view === "corbeille" ? <Trash projectId={inProject ? projectId : null} /> : view === "a_classer" && filing ? <ToFile projectId={projectId!} /> : <div className="space-y-6">
        {inProject ? <div className="grid lg:grid-cols-[300px_1fr] gap-6 items-start">
          <FolderTree projectId={projectId!} value={folder} onChange={setFolder} />
          <DocumentsTable projectId={projectId} folder={folder} /></div>
          : <DocumentsTable projectId={null} />}
        <SemanticSearch />
      </div>}
    </div>
  );
}
