/**
 * 1.10, refonte étape 2 (M6) : modification refusée par le serveur parce que l'élément a changé entre-temps.
 * Comparaison champ par champ de « ma version » et de la version actuelle du serveur :
 *  - champ identique des deux côtés : rien à décider ;
 *  - champ changé d'un seul côté (connu grâce aux valeurs affichées au moment de la saisie) : fusion automatique ;
 *  - champ changé des deux côtés, ou valeur de départ inconnue : la personne choisit. Rien n'est envoyé sans son choix.
 * La version fusionnée est envoyée sur la version actuelle du serveur : rien n'est écrasé sans avoir été vu.
 */
import { AlertTriangle } from "lucide-react";
import { useMemo, useState } from "react";
import { dropConflict, resolveConflict, type ConflictItem } from "../lib/api";
import { useApi, useApp } from "../lib/app";
import { dateTimeFr } from "../lib/format";
import { AsyncButton } from "./ui";
import { confirmer } from "../lib/confirm";

const FIELD_LABELS: Record<string, string> = {
  title: "Titre", name: "Nom", description: "Description", expected_result: "Résultat attendu", due_date: "Échéance",
  start_date: "Début", priority: "Priorité", responsible_id: "Responsable", validator_id: "Validateur", assignees: "Collaborateurs associés",
  project_id: "Opération", lot_id: "Lot", company_id: "Entreprise", recipient: "Destinataire", phase_code: "Phase", status: "Statut",
  body: "Texte", comment: "Commentaire", reason: "Motif", location: "Lieu", start: "Début", end: "Fin", notes: "Notes", email: "Courriel",
  phone: "Téléphone", address: "Adresse", amount: "Montant", document_ids: "Documents", depends_on: "Dépendances", parent_id: "Tâche parente",
};
const SKIP = new Set(["version", "reason", "updated_at", "updated_by"]);

const same = (a: any, b: any) => {
  if (a === b) return true;
  if ((a ?? null) === null || (b ?? null) === null) return (a ?? null) === (b ?? null) || (a === "" && b == null) || (b === "" && a == null);
  if (!isNaN(Number(a)) && !isNaN(Number(b)) && a !== "" && b !== "" && typeof a !== "object" && typeof b !== "object") return Number(a) === Number(b);
  return JSON.stringify(a) === JSON.stringify(b);
};

type Row = { key: string; mine: any; server: any; base?: any; kind: "identique" | "moi" | "serveur" | "conflit" };

export function conflictRows(c: ConflictItem): Row[] {
  const body = c.body || {};
  const cur = c.current || {};
  const hasBase = !!c.base && typeof c.base === "object";
  return Object.keys(body).filter((k) => !SKIP.has(k)).map((k) => {
    const mine = body[k];
    const server = cur[k];
    const base = hasBase ? c.base[k] : undefined;
    let kind: Row["kind"];
    if (!(k in cur) || same(mine, server)) kind = "identique";
    else if (hasBase && k in c.base && same(mine, base)) kind = "serveur"; // je n'ai pas touché ce champ : on garde le serveur
    else if (hasBase && k in c.base && same(server, base)) kind = "moi"; // seul moi l'ai changé : on garde ma saisie
    else kind = "conflit";
    return { key: k, mine, server, base, kind };
  });
}

export function ConflictResolver({ c, onDone }: { c: ConflictItem; onDone: () => void }) {
  const { toast, toastError } = useApp();
  const users = useApi<any[]>("/api/users");
  const names = useMemo(() => new Map((users.data || []).map((u) => [u.id, u.full_name])), [users.data]);
  const show = (v: any) => {
    if (v === null || v === undefined || v === "") return "—";
    if (Array.isArray(v)) return v.length ? v.map((x) => names.get(x) || x).join(", ") : "—";
    if (typeof v === "string" && names.has(v)) return names.get(v);
    if (typeof v === "object") return JSON.stringify(v);
    return String(v);
  };
  const mergeable = c.status === 409 && c.method === "PUT" && !!c.current;
  const rows = mergeable ? conflictRows(c) : [];
  const [choice, setChoice] = useState<Record<string, "moi" | "serveur">>({});
  const open = rows.filter((r) => r.kind === "conflit" && !choice[r.key]);
  const merged = () => {
    const out: any = {};
    for (const r of rows) {
      const pick = r.kind === "conflit" ? choice[r.key] : r.kind === "identique" ? "serveur" : r.kind;
      out[r.key] = pick === "moi" ? r.mine : r.server;
    }
    if (c.body?.reason) out.reason = c.body.reason;
    out.version = c.current?.version;
    return out;
  };
  const send = async () => {
    try {
      const r = await resolveConflict(c.id, merged());
      toast(r === "envoye" ? "Version fusionnée enregistrée par le serveur." : r === "en_attente" ? "Hors connexion : la version fusionnée est gardée sur cet appareil et partira au retour du réseau."
        : "Le serveur refuse encore : l'élément a de nouveau changé. Comparez la nouvelle version.", r === "refuse" ? "error" : r === "envoye" ? "ok" : "info");
      onDone();
    } catch (e) { toastError(e); }
  };
  const abandon = async () => {
    if (!(await confirmer("La version du serveur est conservée telle quelle.", { title: "Abandonner votre modification ?", action: "Abandonner" }))) return;
    await dropConflict(c.id);
    onDone();
  };
  return (
    <div className="rounded-lg border border-danger/30 bg-danger/5 p-3" data-testid="conflict">
      <div className="text-sm font-medium flex items-center gap-2"><AlertTriangle size={15} className="text-danger" aria-hidden /> {c.label}</div>
      <p className="text-xs text-muted mt-0.5">Saisie le {dateTimeFr(c.createdAt)} · {c.error}</p>
      {mergeable ? <>
        <div className="overflow-x-auto mt-2" tabIndex={0} role="region" aria-label="Comparaison des versions">
          <table className="table text-xs"><thead><tr><th>Champ</th><th>Ma version</th><th>Version du serveur</th><th>Retenu</th></tr></thead>
            <tbody>{rows.filter((r) => r.kind !== "identique").map((r) => <tr key={r.key} data-field={r.key} data-kind={r.kind}>
              <td className="font-medium">{FIELD_LABELS[r.key] || r.key}</td>
              <td>{show(r.mine)}</td><td>{show(r.server)}</td>
              <td>{r.kind === "conflit" ? <div className="flex flex-col gap-1">
                <label className="flex items-center gap-1"><input type="radio" name={`${c.id}-${r.key}`} checked={choice[r.key] === "moi"} onChange={() => setChoice({ ...choice, [r.key]: "moi" })} /> Ma version</label>
                <label className="flex items-center gap-1"><input type="radio" name={`${c.id}-${r.key}`} checked={choice[r.key] === "serveur"} onChange={() => setChoice({ ...choice, [r.key]: "serveur" })} /> Celle du serveur</label></div>
                : <span className="text-muted">{r.kind === "moi" ? "Ma version (seul changement)" : "Celle du serveur (je n'ai pas modifié ce champ)"}</span>}</td></tr>)}
              {!rows.some((r) => r.kind !== "identique") && <tr><td colSpan={4} className="text-muted">Les deux versions sont identiques sur les champs saisis.</td></tr>}</tbody></table></div>
        <p className="text-xs text-muted mt-2">{open.length ? `${open.length} champ(s) modifié(s) des deux côtés : choisissez la valeur à garder.` : "Tous les champs sont décidés : la version fusionnée peut être envoyée."}</p>
        <div className="flex flex-wrap gap-2 mt-2">
          <AsyncButton className="btn-primary py-1" disabled={open.length > 0} onClick={send}>Envoyer la version fusionnée</AsyncButton>
          <button className="btn-secondary py-1" onClick={abandon}>Garder la version du serveur</button></div>
      </> : <>
        {c.body && typeof c.body === "object" && <ul className="text-xs mt-2 space-y-0.5">{Object.entries(c.body).filter(([k]) => !SKIP.has(k)).map(([k, v]) =>
          <li key={k}><span className="text-muted">{FIELD_LABELS[k] || k} :</span> {show(v)}</li>)}</ul>}
        <p className="text-xs text-muted mt-2">Le serveur n'a pas accepté cette modification ; elle n'a rien changé. Vous pouvez la refaire depuis l'écran concerné, puis l'abandonner ici.</p>
        <button className="btn-secondary py-1 mt-2" onClick={abandon}>Abandonner ma modification</button>
      </>}
    </div>
  );
}
