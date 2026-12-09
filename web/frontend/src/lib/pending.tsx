/**
 * 1.10, refonte étape 2 (M5) : ce qui a été saisi hors connexion reste visible là où on l'attend.
 * Les modifications en attente d'envoi de la personne connectée sont superposées aux listes lues sur le serveur (ou dans
 * le cache), marquées « en attente d'envoi », sans jamais être présentées comme enregistrées par le serveur.
 */
import { CloudOff } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { onSyncChange, outboxItems, type OutboxItem } from "./api";

/** Modifications en attente de la personne connectée, tenues à jour. */
export function usePending(): OutboxItem[] {
  const [items, setItems] = useState<OutboxItem[]>([]);
  useEffect(() => {
    let alive = true;
    const load = () => outboxItems().then((x) => { if (alive) setItems(x); }).catch(() => {});
    load();
    const un = onSyncChange(load);
    return () => { alive = false; un(); };
  }, []);
  return items;
}

/** Recharge une vue quand des modifications en attente viennent d'être reçues par le serveur. */
export function useReloadWhenSent(pending: OutboxItem[], reload: () => void) {
  const prev = useRef<number | null>(null);
  useEffect(() => {
    if (prev.current !== null && pending.length < prev.current) reload();
    prev.current = pending.length;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pending.length]);
}

export type PendingKind = "creation" | "modification" | "statut" | "suppression";
export const PENDING_LABEL: Record<PendingKind, string> = {
  creation: "Créée sur cet appareil, en attente d'envoi",
  modification: "Modification en attente d'envoi",
  statut: "Changement de statut en attente d'envoi",
  suppression: "Suppression en attente d'envoi",
};

const path = (u: string) => u.split("?")[0];

/** Statut qu'une transition demandée donnera, pour l'affichage seulement (le serveur reste seul juge). */
function targetStatus(to: string): string {
  if (to === "accepter") return "terminee";
  if (to === "refuser") return "en_cours";
  return to;
}

/**
 * Superpose aux tâches lues les créations, modifications et changements de statut en attente.
 * Une création en attente reçoit l'identifiant client qui deviendra son identifiant sur le serveur.
 */
export function overlayTasks(rows: any[], items: OutboxItem[], opts: { projectId?: string } = {}): any[] {
  const out = rows.map((r) => ({ ...r }));
  const byId = new Map(out.map((r) => [r.id, r]));
  for (const it of items) {
    const u = path(it.url);
    if (it.method === "POST" && u === "/api/actions" && it.clientId && !byId.has(it.clientId)) {
      const b = it.body || {};
      if (opts.projectId && b.project_id && b.project_id !== opts.projectId) continue;
      const row = { ...b, id: it.clientId, status: b.responsible_id ? "a_faire" : "a_prendre", priority: b.priority || "normale",
        __pending: "creation" as PendingKind, __pendingAt: it.createdAt };
      out.unshift(row);
      byId.set(it.clientId, row);
      continue;
    }
    const m = /^\/api\/actions\/([^/]+)(\/transition)?$/.exec(u);
    if (!m) continue;
    const row = byId.get(m[1]);
    if (!row) continue;
    if (m[2] && it.method === "POST") {
      row.status = targetStatus(it.body?.to);
      row.__pending = row.__pending || "statut";
    } else if (it.method === "PUT") {
      const { version: _v, reason: _r, ...fields } = it.body || {};
      Object.assign(row, fields);
      row.__pending = row.__pending || "modification";
    } else if (it.method === "DELETE") {
      row.__pending = "suppression";
    }
  }
  return out;
}

/** Commentaires en attente d'envoi sur un élément. */
export function pendingComments(items: OutboxItem[], entity: string, entityId: string) {
  return items.filter((it) => it.method === "POST" && path(it.url) === "/api/comments" && it.body?.entity === entity && it.body?.entity_id === entityId)
    .map((it) => ({ id: it.clientId || it.id, body: it.body.body, created_at: it.createdAt, visibility: it.body.visibility, __pending: "creation" as PendingKind }));
}

export function PendingChip({ kind, className = "" }: { kind?: PendingKind | null; className?: string }) {
  if (!kind) return null;
  return (
    <span className={`chip bg-warn/15 text-warn ${className}`} data-testid="pending-chip" title={PENDING_LABEL[kind]}>
      <CloudOff size={11} aria-hidden /> {PENDING_LABEL[kind]}
    </span>
  );
}
