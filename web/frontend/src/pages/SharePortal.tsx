/**
 * Portail externe (sans compte) : un intervenant reçoit un lien limité à un bordereau de transmission ou aux réserves
 * attribuées à son entreprise. Il consulte, accuse réception, répond, joint des documents ou déclare une correction.
 * Il ne voit jamais les commentaires internes ni aucune autre donnée de l'agence ; tout accès est journalisé côté serveur.
 * Aucune information de session de l'agence n'est envoyée par cette page.
 */
import { CheckCircle2, Download, FileText, ShieldAlert, Upload } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { apiBase } from "../lib/api";
import { dateFr, dateTimeFr } from "../lib/format";
import logo from "../logo.svg";

async function pub(method: string, path: string, body?: FormData) {
  const res = await fetch(apiBase + path, { method, body });
  const data = (res.headers.get("content-type") || "").includes("json") ? await res.json().catch(() => null) : null;
  if (!res.ok) throw new Error(typeof data?.detail === "string" ? data.detail : `Erreur ${res.status}`);
  return data;
}

async function saveBlob(path: string, name: string) {
  const res = await fetch(apiBase + path);
  if (!res.ok) { const d = await res.json().catch(() => null); throw new Error(d?.detail || "Téléchargement impossible."); }
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a"); a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

export default function SharePortal({ token }: { token: string }) {
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const base = `/api/share/${encodeURIComponent(token)}`;
  const load = useCallback(() => pub("GET", base).then(setData).catch((e) => setError(e.message)), [base]);
  useEffect(() => { load(); }, [load]);
  const act = async (fn: () => Promise<any>, ok: string) => {
    try { await fn(); setMsg({ ok: true, text: ok }); load(); } catch (e: any) { setMsg({ ok: false, text: e.message }); }
  };
  return (
    <div className="min-h-full bg-bg">
      <header className="border-b border-line bg-surface">
        <div className="max-w-4xl mx-auto px-4 py-3 flex items-center gap-3">
          <img src={logo} alt="" className="h-7 w-7" />
          <div className="min-w-0"><div className="font-semibold">{data?.agency || "Archipel41"}</div>
            <div className="text-xs text-muted">Espace d'échange sécurisé{data?.expires_at ? ` · lien valable jusqu'au ${dateFr(data.expires_at)}` : ""}</div></div>
        </div>
      </header>
      <main className="max-w-4xl mx-auto px-4 py-6">
        {error ? <div className="card p-6 text-center"><ShieldAlert className="mx-auto text-warn mb-2" /><p className="font-medium">{error}</p>
          <p className="text-sm text-muted mt-1">Ce lien n'est plus utilisable. Contactez l'agence pour en obtenir un nouveau.</p></div>
          : !data ? <p className="text-muted">Chargement…</p>
          : <>
            {data.project && <p className="text-sm text-muted mb-1">{data.project}</p>}
            {msg && <div role="status" className={`mb-4 rounded-md px-3 py-2 text-sm ${msg.ok ? "bg-ok/10 text-ok" : "bg-danger/10 text-danger"}`}>{msg.text}</div>}
            {data.kind === "transmission" ? <Transmission data={data} base={base} act={act} /> : <Reserves data={data} base={base} act={act} />}
            <p className="text-[11px] text-muted mt-8">Vos consultations et réponses sont enregistrées par l'agence. Cet espace ne donne accès à aucune autre donnée.</p>
          </>}
      </main>
    </div>
  );
}

type Act = (fn: () => Promise<any>, ok: string) => Promise<void>;

function Transmission({ data, base, act }: { data: any; base: string; act: Act }) {
  const t = data.transmittal, r = data.recipient, perm = data.permissions || {};
  const [state, setState] = useState("termine");
  const [message, setMessage] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const send = () => act(async () => {
    const fd = new FormData(); fd.append("state", state); fd.append("message", message); files.forEach((f) => fd.append("files", f));
    await pub("POST", `${base}/respond`, fd); setMessage(""); setFiles([]);
  }, "Votre réponse a été transmise à l'agence.");
  return (
    <div className="space-y-5">
      <div className="card p-5">
        <div className="text-xs text-muted font-mono">{t.number}</div>
        <h1 className="text-xl font-semibold">{t.subject}</h1>
        <p className="text-sm text-muted mt-1">Émis par {t.sender || "l'agence"} {t.issued_at ? `le ${dateFr(t.issued_at)}` : ""} · à l'attention de {r.name}
          {t.due_date && <> · <b>réponse attendue le {dateFr(t.due_date)}</b></>}</p>
        {t.message && <p className="mt-3 whitespace-pre-wrap text-sm">{t.message}</p>}
        <div className="mt-3 text-sm">État : <b>{r.state_label}</b>{r.ack_at && <span className="text-muted"> · réception accusée le {dateTimeFr(r.ack_at)}</span>}</div>
        {!r.ack_at && <button className="btn-primary mt-3" onClick={() => act(() => pub("POST", `${base}/ack`), "Accusé de réception enregistré.")}><CheckCircle2 size={15} /> Accuser réception</button>}
        <p className="text-[11px] text-muted mt-2">L'accusé de réception atteste que vous avez reçu les documents ; il ne vaut pas validation de leur contenu.</p>
      </div>
      <div className="card p-5"><h2 className="font-medium mb-2">Documents transmis</h2>
        <table className="table text-sm"><thead><tr><th>Document</th><th>Indice</th><th>Version</th><th>Motif</th><th /></tr></thead>
          <tbody>{t.items.map((i: any) => <tr key={i.id}><td><FileText size={13} className="inline mr-1" />{i.reference}{i.observation && <div className="text-xs text-muted">{i.observation}</div>}</td>
            <td>{i.revision || "—"}</td><td>v{i.version}</td><td>{i.purpose}</td>
            <td>{perm.download !== false && <button className="btn-ghost py-0.5" onClick={() => act(() => saveBlob(`${base}/documents/${i.id}`, i.reference), "Téléchargement lancé.")}><Download size={14} /> Télécharger</button>}</td></tr>)}</tbody></table>
      </div>
      {perm.respond !== false && <div className="card p-5"><h2 className="font-medium mb-2">Répondre</h2>
        <div className="grid gap-3">
          <label className="text-sm">Votre réponse
            <select className="input mt-1" value={state} onChange={(e) => setState(e.target.value)}>
              <option value="termine">Traitement terminé</option><option value="corrige">Version corrigée jointe</option>
              <option value="precision">Demande de précision</option><option value="refuse">Refus (motif obligatoire)</option></select></label>
          <label className="text-sm">Message
            <textarea className="input mt-1" rows={4} value={message} onChange={(e) => setMessage(e.target.value)} /></label>
          <label className="text-sm">Documents joints (versions corrigées, compléments)
            <input className="block mt-1" type="file" multiple onChange={(e) => setFiles(Array.from(e.target.files || []))} /></label>
          <div><button className="btn-primary" disabled={["precision", "refuse"].includes(state) && !message.trim()} onClick={send}><Upload size={15} /> Envoyer la réponse</button></div>
          <p className="text-[11px] text-muted">Les documents joints sont reçus « à vérifier » par l'agence : ils ne sont jamais validés automatiquement.</p>
        </div>
        {r.response && <p className="text-sm mt-3 text-muted">Dernière réponse : {r.response}</p>}
      </div>}
      {data.comments?.length > 0 && <div className="card p-5"><h2 className="font-medium mb-2">Messages de l'agence</h2>
        <ul className="space-y-2 text-sm">{data.comments.map((c: any, i: number) => <li key={i}><b>{c.author}</b> · <span className="text-muted">{dateTimeFr(c.at)}</span><div className="whitespace-pre-wrap">{c.body}</div></li>)}</ul></div>}
    </div>
  );
}

function Reserves({ data, base, act }: { data: any; base: string; act: Act }) {
  const [open, setOpen] = useState<string | null>(null);
  const [comment, setComment] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const declarable = new Set(["attribuee", "notifiee", "intervention_programmee", "correction_en_cours", "rouverte"]);
  return (
    <div className="space-y-4">
      <div className="card p-5"><h1 className="text-xl font-semibold">Réserves et observations — {data.label}</h1>
        <p className="text-sm text-muted mt-1">Consultez les points qui vous sont attribués et déclarez vos corrections. La levée est prononcée par la maîtrise d'œuvre après vérification.</p></div>
      {!data.observations.length && <div className="card p-6 text-center text-muted">Aucun point en attente pour votre entreprise.</div>}
      {data.observations.map((o: any) => <div key={o.id} className="card p-4">
        <div className="flex flex-wrap items-baseline gap-2"><span className="font-mono text-xs">{o.ref}</span><b>{o.title}</b><span className="chip bg-sunken text-xs">{o.kind}</span>
          <span className="chip bg-info/15 text-info text-xs">{o.status_label}</span>{o.due_date && <span className="text-xs text-muted">échéance {dateFr(o.due_date)}</span>}</div>
        {o.location && <div className="text-xs text-muted mt-1">{o.location}</div>}
        {o.description && <p className="text-sm mt-2 whitespace-pre-wrap">{o.description}</p>}
        {o.photos.length > 0 && <div className="flex gap-2 mt-2 flex-wrap">{o.photos.map((p: any) => <img key={p.id} src={`${apiBase}${base}/photos/${p.id}`} alt={p.caption || "photo"} className="h-24 w-24 object-cover rounded border border-line" />)}</div>}
        {o.comments.map((c: any, i: number) => <div key={i} className="text-xs mt-2"><b>{c.author}</b> · {dateTimeFr(c.at)} — {c.body}</div>)}
        {declarable.has(o.status) && (open === o.id ? <div className="mt-3 grid gap-2">
          <textarea className="input" rows={3} placeholder="Travaux réalisés, date d'intervention…" value={comment} onChange={(e) => setComment(e.target.value)} aria-label="Description de la correction" />
          <input type="file" multiple accept="image/*" onChange={(e) => setFiles(Array.from(e.target.files || []))} aria-label="Photos de la correction" />
          <div className="flex gap-2"><button className="btn-primary" onClick={() => act(async () => {
            const fd = new FormData(); fd.append("comment", comment); files.forEach((f) => fd.append("files", f));
            await pub("POST", `${base}/observations/${o.id}/declare`, fd); setOpen(null); setComment(""); setFiles([]);
          }, `Correction déclarée pour ${o.ref} : elle sera vérifiée par la maîtrise d'œuvre.`)}>Déclarer la correction réalisée</button>
            <button className="btn-secondary" onClick={() => setOpen(null)}>Annuler</button></div></div>
          : <button className="btn-secondary mt-3" onClick={() => { setOpen(o.id); setComment(""); setFiles([]); }}>Déclarer une correction</button>)}
        {o.status === "correction_declaree" && <p className="text-xs text-muted mt-2">Correction déclarée : en attente de vérification par la maîtrise d'œuvre.</p>}
      </div>)}
    </div>
  );
}
