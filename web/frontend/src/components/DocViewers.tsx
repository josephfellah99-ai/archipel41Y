import { CheckCircle2, Circle, Layers, Minus, Plus, RotateCcw, Trash2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useApp } from "../lib/app";
import { dateTimeFr, num } from "../lib/format";
import { Empty, ErrorBox, Notice, Spinner, Tabs } from "./ui";
import { confirmer } from "../lib/confirm";

/* ------------------------------------------------------------------------------------------ visionneuses */

function SheetView({ v }: { v: any }) {
  const [i, setI] = useState("0");
  const s = v.sheets[Number(i)] || v.sheets[0];
  if (!s) return <Empty title="Classeur vide" />;
  return (
    <div>
      {v.sheets.length > 1 && <Tabs value={i} onChange={setI} tabs={v.sheets.map((x: any, k: number) => ({ id: String(k), label: x.name }))} />}
      <div className="overflow-auto max-h-[62vh] scrollbar-thin border border-line rounded-lg">
        <table className="text-xs border-collapse min-w-full" aria-label={`Feuille ${s.name}`}>
          <tbody>{s.rows.map((r: string[], k: number) => (
            <tr key={k} className={k === 0 ? "bg-sunken font-semibold sticky top-0" : "odd:bg-sunken/30"}>
              <td className="px-2 py-1 text-muted text-right border-r border-line select-none">{k + 1}</td>
              {r.map((c, j) => <td key={j} className={`px-2 py-1 border-r border-line/60 whitespace-pre-wrap ${/^-?[\d \s]+(,\d+)?\s?(€|%)?$/.test(c) ? "text-right tabular-nums" : ""}`}>{c}</td>)}
            </tr>))}</tbody>
        </table>
      </div>
      <div className="text-mini text-muted mt-1">{num(s.n_rows, 0)} ligne(s){s.truncated ? " — aperçu limité aux 300 premières lignes et 40 colonnes : téléchargez le fichier pour le voir en entier" : ""}
        {v.more_sheets > 0 && ` · ${v.more_sheets} autre(s) feuille(s) non affichée(s)`}</div>
    </div>
  );
}

function SvgView({ v }: { v: any }) {
  const [z, setZ] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const drag = useRef<{ x: number; y: number } | null>(null);
  const src = useMemo(() => URL.createObjectURL(new Blob([v.svg], { type: "image/svg+xml" })), [v.svg]);
  useEffect(() => () => URL.revokeObjectURL(src), [src]);
  return (
    <div>
      <div className="flex items-center gap-1.5 mb-2">
        <button className="btn-secondary py-1 px-2" onClick={() => setZ(Math.min(z * 1.5, 40))} aria-label="Zoom avant"><Plus size={14} /></button>
        <button className="btn-secondary py-1 px-2" onClick={() => setZ(Math.max(z / 1.5, 0.2))} aria-label="Zoom arrière"><Minus size={14} /></button>
        <button className="btn-secondary py-1 px-2" onClick={() => { setZ(1); setPan({ x: 0, y: 0 }); }} aria-label="Vue d'ensemble"><RotateCcw size={14} /></button>
        <span className="text-xs text-muted ml-2">{num(v.entities, 0)} entité(s){v.units ? ` · unités : ${v.units}` : ""} · faites glisser pour vous déplacer</span>
      </div>
      <div className="relative h-[58vh] overflow-hidden rounded-lg border border-line bg-white cursor-grab active:cursor-grabbing"
        onWheel={(e) => { e.preventDefault(); setZ((x) => Math.min(40, Math.max(0.2, x * (e.deltaY < 0 ? 1.15 : 1 / 1.15)))); }}
        onMouseDown={(e) => { drag.current = { x: e.clientX - pan.x, y: e.clientY - pan.y }; }}
        onMouseMove={(e) => { if (drag.current) setPan({ x: e.clientX - drag.current.x, y: e.clientY - drag.current.y }); }}
        onMouseUp={() => { drag.current = null; }} onMouseLeave={() => { drag.current = null; }}>
        <img src={src} alt="Plan DXF" draggable={false} className="absolute inset-0 w-full h-full object-contain select-none"
          style={{ transform: `translate(${pan.x}px, ${pan.y}px) scale(${z})`, transformOrigin: "center" }} />
      </div>
      <div className="flex flex-wrap gap-1.5 mt-2 text-xs"><Layers size={13} className="text-muted" />{v.layers.map((l: any) => <span key={l.name} className="chip bg-sunken">{l.name} · {l.count}</span>)}</div>
      {Object.keys(v.unsupported || {}).length > 0 && <div className="text-mini text-muted mt-1">Non dessinés : {Object.entries(v.unsupported).map(([k, n]) => `${k} (${n})`).join(", ")}</div>}
      <Notice>{v.notice}</Notice>
    </div>
  );
}

function IfcView({ v }: { v: any }) {
  const s = v.summary;
  return (
    <div className="space-y-4">
      <div className="grid sm:grid-cols-3 gap-3 text-sm">
        <div className="rounded-lg border border-line p-3"><div className="text-mini uppercase tracking-wider text-muted">Projet</div><div className="font-medium">{s.project || "—"}</div></div>
        <div className="rounded-lg border border-line p-3"><div className="text-mini uppercase tracking-wider text-muted">Schéma</div><div className="font-medium">{s.schema}</div></div>
        <div className="rounded-lg border border-line p-3"><div className="text-mini uppercase tracking-wider text-muted">Logiciel d'origine</div><div className="font-medium">{s.authoring || "—"}</div></div>
      </div>
      <div className="grid md:grid-cols-2 gap-4">
        <div><h4 className="text-sm font-semibold mb-1">Structure spatiale</h4>
          <ul className="text-sm space-y-0.5">
            {s.sites.map((x: string, i: number) => <li key={"s" + i}>Site : {x || "(sans nom)"}</li>)}
            {s.buildings.map((x: string, i: number) => <li key={"b" + i}>Bâtiment : {x || "(sans nom)"}</li>)}
            {s.storeys.map((x: any, i: number) => <li key={"n" + i} className="pl-4">Niveau {x.name}{x.elevation !== null ? ` — altitude ${num(x.elevation, 2)} m` : ""}</li>)}
          </ul></div>
        <div><h4 className="text-sm font-semibold mb-1">Objets par type</h4>
          {!s.elements.length ? <div className="text-sm text-muted">Aucun objet de construction reconnu.</div> :
            <table className="table text-sm"><tbody>{s.elements.map((e: any) => <tr key={e.label}><td>{e.label}</td><td className="text-right tabular-nums">{num(e.count, 0)}</td></tr>)}</tbody></table>}
        </div>
      </div>
      {s.spaces.length > 0 && <div><h4 className="text-sm font-semibold mb-1">Locaux ({s.spaces.length})</h4><div className="flex flex-wrap gap-1">{s.spaces.map((x: string, i: number) => <span key={i} className="chip bg-sunken">{x || "—"}</span>)}</div></div>}
      <div className="text-mini text-muted">{num(s.entities, 0)} entités STEP · {num(s.property_sets, 0)} jeu(x) de propriétés</div>
      <Notice>{v.notice}</Notice>
    </div>
  );
}

export function StructuredView({ docId, version }: { docId: string; version?: number }) {
  const [v, setV] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    setV(null); setErr(null);
    api.get(`/api/documents/${docId}/view${version ? `?version=${version}` : ""}`).then(setV).catch((e) => setErr(e.message));
  }, [docId, version]);
  if (err) return <ErrorBox error={err} />;
  if (!v) return <Spinner label="Préparation de l'aperçu…" />;
  if (v.kind === "sheet") return <SheetView v={v} />;
  if (v.kind === "html") return <article className="doc-html max-h-[65vh] overflow-y-auto scrollbar-thin rounded-lg border border-line bg-white p-6" dangerouslySetInnerHTML={{ __html: v.html }} />;
  if (v.kind === "svg") return <SvgView v={v} />;
  if (v.kind === "ifc") return <IfcView v={v} />;
  return <ErrorBox error="Aperçu non disponible." />;
}

/* ------------------------------------------------------------------------------------------ annotations */

export type Annotation = { id: string; page: number; kind: string; geometry: { x: number; y: number; w: number; h: number }; text: string;
  color: string; author?: string; author_id?: string; resolved: boolean; created_at?: string; version: number;
  // phase 5 : annotation d'analyse (type métier, flèche, état proposé/validé, observations liées)
  status?: string; origin?: string; arrow?: { x1: number; y1: number; x2: number; y2: number } | null; annotation_type?: string | null;
  type_label?: string; mark?: string; observation_ids?: string[] | null; observations?: { id: string; reference: string; title: string; status: string }[] };
export type Outil = "zone" | "repere" | "fleche" | null;
type Geo = { x: number; y: number; w: number; h: number };

export function useAnnotations(docId: string, version: number | undefined, enabled: boolean) {
  const { toastError } = useApp();
  const [items, setItems] = useState<Annotation[]>([]);
  const reload = useCallback(() => {
    if (!enabled) return;
    api.get(`/api/documents/${docId}/annotations${version ? `?version=${version}` : ""}`).then((r: any) => setItems(r)).catch(toastError);
  }, [docId, version, enabled, toastError]);
  useEffect(() => { reload(); }, [reload]);
  return { items, reload };
}

/** Calque d'annotation posé sur une page (image). Sans `tool` : en mode dessin, cliquer = repère, glisser = zone.
 *  Avec `tool` (phase 5) : l'outil choisi (zone, repère ou flèche) sert une fois. Pointeur : souris, stylet et doigt.
 *  `cible` : zone de la ligne citée par l'observation ouverte (surlignée 2 s, puis entourée). `onPick` : clic sur une
 *  annotation (pour ouvrir ses observations). Une annotation proposée par l'analyse est en pointillés. */

/** Cadre de la ligne citée : surligné 2 s à partir de son apparition (la page est alors chargée), puis entouré.
 *  Démarrer le surlignage au clic le faisait expirer avant l'affichage d'une page lente (revue indépendante). */
function Cible({ g, flashKey }: { g: Geo; flashKey: string | number }) {
  const [flash, setFlash] = useState(true);
  useEffect(() => { setFlash(true); const t = window.setTimeout(() => setFlash(false), 2000); return () => window.clearTimeout(t); }, [flashKey]);
  return <div data-testid="cible" data-flash={flash ? "1" : "0"} aria-hidden
    className={`absolute rounded-sm border-2 border-info transition-colors duration-700 ${flash ? "bg-info/30 animate-pulse" : "bg-transparent"}`}
    style={{ left: `${g.x * 100}%`, top: `${g.y * 100}%`, width: `${g.w * 100}%`, height: `${g.h * 100}%` }} />;
}

export function AnnotLayer({ page, items, drawing, onCreate, highlight, tool, onPick, cible, label }: {
  page: number; items: Annotation[]; drawing: boolean; highlight?: string | null;
  onCreate: (page: number, g: Geo, arrow?: { x1: number; y1: number; x2: number; y2: number }) => void;
  tool?: Outil; onPick?: (a: Annotation) => void; cible?: (Geo & { flashKey: string | number }) | null; label?: (a: Annotation, n: number) => string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [tmp, setTmp] = useState<{ x0: number; y0: number; x: number; y: number } | null>(null);
  const active = tool !== undefined ? !!tool : drawing;
  const rel = (e: React.PointerEvent) => {
    const r = ref.current!.getBoundingClientRect();
    return { x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) };
  };
  useEffect(() => { if (!active) setTmp(null); }, [active]);
  const mine = items.filter((a) => a.page === page);
  const pct = (v: number) => `${v * 100}%`;
  const finish = () => {
    if (!tmp) return;
    const g = { x: Math.min(tmp.x0, tmp.x), y: Math.min(tmp.y0, tmp.y), w: Math.abs(tmp.x - tmp.x0), h: Math.abs(tmp.y - tmp.y0) };
    const small = g.w < 0.01 && g.h < 0.01;
    setTmp(null);
    if (tool === "fleche") { if (!small) onCreate(page, g, { x1: tmp.x0, y1: tmp.y0, x2: tmp.x, y2: tmp.y }); return; }
    if (tool === "zone") { if (!small) onCreate(page, g); return; }
    onCreate(page, small || tool === "repere" ? { x: tmp.x0, y: tmp.y0, w: 0, h: 0 } : g);
  };
  const arrows = mine.filter((a) => a.kind === "fleche" && a.arrow);
  return (
    <div ref={ref} className={`absolute inset-0 touch-none ${active ? "cursor-crosshair" : "pointer-events-none"}`} data-testid={`annot-layer-${page}`}
      onPointerDown={(e) => { if (!active) return; e.preventDefault(); ref.current?.setPointerCapture?.(e.pointerId); const p = rel(e); setTmp({ x0: p.x, y0: p.y, x: p.x, y: p.y }); }}
      onPointerMove={(e) => { if (tmp) { const p = rel(e); setTmp({ ...tmp, x: p.x, y: p.y }); } }}
      onPointerUp={finish}>
      {cible && <Cible g={cible} flashKey={cible.flashKey} />}
      {arrows.length > 0 && <svg className="absolute inset-0 w-full h-full overflow-visible pointer-events-none" aria-hidden>
        <defs>{arrows.map((a) => <marker key={a.id} id={`fl-${a.id}`} markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto" markerUnits="userSpaceOnUse">
          <path d="M0,0 L8,4 L0,8 z" fill={a.color} /></marker>)}</defs>
        {arrows.map((a) => <line key={a.id} x1={pct(a.arrow!.x1)} y1={pct(a.arrow!.y1)} x2={pct(a.arrow!.x2)} y2={pct(a.arrow!.y2)} stroke={a.color}
          strokeWidth={2.5} strokeDasharray={a.status === "proposee" ? "6 4" : undefined} markerEnd={`url(#fl-${a.id})`} opacity={a.resolved ? 0.4 : 1} />)}
      </svg>}
      {mine.map((a) => {
        const n = items.indexOf(a) + 1;
        const on = highlight === a.id;
        const prop = a.status === "proposee";
        const lab = label ? label(a, n) : `${n}`;
        const tip = `${a.type_label ? a.type_label + " – " : ""}${a.text}${prop ? " (proposée par l'analyse, à valider)" : ""}`;
        const Tag: any = onPick ? "button" : "div";
        const pick = onPick ? { type: "button", onClick: (e: React.MouseEvent) => { e.stopPropagation(); onPick(a); }, "aria-label": `Annotation ${lab} : ${tip}` } : {};
        const badge = <span className="absolute -top-2.5 -left-2.5 h-5 min-w-5 px-1 rounded-full text-micro font-bold text-white flex items-center justify-center gap-0.5 whitespace-nowrap" style={{ background: a.color }}>{lab}{a.mark ? <span aria-hidden>{a.mark}</span> : null}</span>;
        if (a.kind === "fleche" && a.arrow) {
          return <Tag key={a.id} {...pick} title={tip} data-annot-id={a.id} data-status={a.status || "validee"}
            className={`absolute ${onPick && !active ? "pointer-events-auto" : ""}`}
            style={{ left: pct(a.arrow.x1), top: pct(a.arrow.y1), width: 0, height: 0 }}>{badge}</Tag>;
        }
        return a.geometry.w > 0 || a.geometry.h > 0 ? (
          <Tag key={a.id} {...pick} title={tip} data-annot-id={a.id} data-status={a.status || "validee"}
            className={`absolute border-2 rounded-md text-left ${prop ? "border-dashed" : ""} ${a.kind === "surlignage" ? "border-transparent" : ""} ${a.resolved ? "opacity-40" : ""} ${on ? "ring-4 ring-offset-1" : ""} ${onPick && !active ? "pointer-events-auto cursor-pointer focus-visible:ring-2 focus-visible:ring-forest" : ""}`}
            style={{ left: pct(a.geometry.x), top: pct(a.geometry.y), width: pct(a.geometry.w), height: pct(a.geometry.h), borderColor: a.kind === "surlignage" ? "transparent" : a.color, background: a.color + (a.kind === "surlignage" ? "40" : "1f") }}>
            {badge}
          </Tag>
        ) : (
          <Tag key={a.id} {...pick} title={tip} data-annot-id={a.id} data-status={a.status || "validee"}
            className={`absolute -translate-x-1/2 -translate-y-1/2 h-5 min-w-5 px-1 rounded-full text-micro font-bold text-white flex items-center justify-center gap-0.5 ${prop ? "outline-dashed outline-2 outline-offset-1" : ""} ${a.resolved ? "opacity-40" : ""} ${on ? "ring-4" : ""} ${onPick && !active ? "pointer-events-auto cursor-pointer" : ""}`}
            style={{ left: pct(a.geometry.x), top: pct(a.geometry.y), background: a.color, outlineColor: a.color }}>{lab}{a.mark ? <span aria-hidden>{a.mark}</span> : null}</Tag>
        );
      })}
      {tmp && (tool === "fleche"
        ? <svg className="absolute inset-0 w-full h-full overflow-visible pointer-events-none" aria-hidden><line x1={pct(tmp.x0)} y1={pct(tmp.y0)} x2={pct(tmp.x)} y2={pct(tmp.y)} stroke="currentColor" className="text-danger" strokeWidth={2.5} strokeDasharray="6 4" /></svg>
        : <div className="absolute border-2 border-dashed border-danger bg-danger/10" style={{ left: pct(Math.min(tmp.x0, tmp.x)), top: pct(Math.min(tmp.y0, tmp.y)), width: pct(Math.abs(tmp.x - tmp.x0)), height: pct(Math.abs(tmp.y - tmp.y0)) }} />)}
    </div>
  );
}

export function AnnotList({ items, onChanged, onFocus, projectId }: { items: Annotation[]; onChanged: () => void; onFocus: (id: string) => void; projectId?: string | null }) {
  const { user, perms, toastError } = useApp();
  if (!items.length) return <div className="text-sm text-muted">Aucune annotation sur cette version. {perms.write && "Activez « Annoter », puis cliquez (repère) ou faites glisser (zone) sur la page."}</div>;
  const canEdit = (a: Annotation) => perms.write && (a.author_id === user?.id || perms.delete);
  return (
    <ol className="space-y-2" aria-label="Annotations">
      {items.map((a, i) => (
        <li key={a.id} className={`rounded-lg border border-line p-2.5 text-sm ${a.resolved ? "opacity-60" : ""}`} onMouseEnter={() => onFocus(a.id)}>
          <div className="flex items-start gap-2">
            <span className="h-5 min-w-5 px-1 rounded-full text-micro font-bold text-white flex items-center justify-center mt-0.5" style={{ background: a.color }}>{i + 1}</span>
            <div className="flex-1 min-w-0"><div className={a.resolved ? "line-through" : ""}>{a.type_label && <span className="font-medium">{a.type_label} : </span>}{a.text}</div>
              <div className="text-mini text-muted">Page {a.page} · {a.author} · {dateTimeFr(a.created_at || "")}{a.resolved ? " · traitée" : ""}{a.status === "proposee" ? " · proposée par l'analyse, à valider" : ""}</div>
              {(a.observation_ids || []).length > 0 && <Link className="text-xs text-sage" to={`/devis?obs=${a.observation_ids![0]}${projectId ? `&projet=${projectId}` : ""}`}>
                {a.observation_ids!.length > 1 ? `Voir les ${a.observation_ids!.length} observations liées →` : "Voir l'observation liée →"}</Link>}</div>
            {canEdit(a) && <>
              <button className="btn-ghost p-1" title={a.resolved ? "Rouvrir" : "Marquer comme traitée"} aria-label={a.resolved ? "Rouvrir" : "Marquer comme traitée"}
                onClick={async () => { try { await api.call("PUT", `/api/documents/annotations/${a.id}`, { resolved: !a.resolved, version: a.version }); onChanged(); } catch (e) { toastError(e); } }}>
                {a.resolved ? <Circle size={14} /> : <CheckCircle2 size={14} />}</button>
              <button className="btn-delete p-1" title="Supprimer l'annotation" aria-label="Supprimer l'annotation"
                onClick={async () => { if (!(await confirmer("L'annotation sera retirée du document.", { title: "Supprimer cette annotation ?", action: "Supprimer" }))) return; try { await api.del(`/api/documents/annotations/${a.id}`); onChanged(); } catch (e) { toastError(e); } }}><Trash2 size={14} /></button></>}
          </div>
        </li>))}
    </ol>
  );
}
