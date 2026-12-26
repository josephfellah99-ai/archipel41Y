/**
 * Accès à l'API Archipel41 – stratégie « local-first » côté navigateur :
 *  - chaque réponse GET est conservée dans IndexedDB (lecture hors connexion) ;
 *  - hors connexion, les créations/modifications/suppressions sont placées dans
 *    une file d'attente (outbox) persistante, puis rejouées au retour du réseau ;
 *  - une création hors ligne reçoit un identifiant client (X-Client-Id) : le rejeu
 *    est idempotent ;
 *  - un rejeu refusé pour conflit de version (HTTP 409) est conservé et présenté
 *    à l'utilisateur, jamais écrasé silencieusement.
 * 1.10, refonte étape 1 (sécurité des données locales) :
 *  - le cache est rattaché à la personne connectée : il n'est lisible que par elle, effacé à sa déconnexion et à la
 *    connexion d'une autre personne sur le même appareil (les modifications en attente, elles, ne sont jamais effacées) ;
 *  - chaque modification en attente porte son auteur et ne part que sous son nom ;
 *  - session expirée ou serveur indisponible : la modification reste en attente (jamais classée « refusée ») ;
 *  - un seul onglet envoie la file à la fois (verrou du navigateur) ;
 *  - une modification rejouée que le serveur a déjà appliquée (réponse perdue) est reconnue, pas présentée en conflit.
 */
import { openDB, type IDBPDatabase } from "idb";

export class ApiError extends Error {
  status: number;
  data: any;
  constructor(status: number, message: string, data?: any) {
    super(message);
    this.status = status;
    this.data = data;
  }
}

/** owner : identifiant de la personne qui a saisi la modification (absent pour les modifications antérieures à la 1.10). */
export type OutboxItem = { id: string; method: string; url: string; body: any; createdAt: string; label: string; clientId?: string;
  owner?: string | null; attempts?: number; lastError?: string; lastTryAt?: string;
  /** Valeurs affichées au moment de la saisie (étape 2) : permettent, en cas de conflit, de distinguer les champs modifiés
   *  par moi, par le serveur, ou par les deux (seuls ces derniers demandent une décision). */
  base?: any };
export type ConflictItem = OutboxItem & { error: string; status?: number; current?: any };

let dbPromise: Promise<IDBPDatabase> | null = null;
function db() {
  if (!dbPromise) {
    dbPromise = openDB("archipel41", 2, {
      upgrade(d, oldVersion, _newVersion, tx) {
        if (oldVersion < 1) {
          d.createObjectStore("cache");
          d.createObjectStore("outbox", { keyPath: "id" });
          d.createObjectStore("conflicts", { keyPath: "id" });
        }
        // v2 : le cache est désormais rattaché à une personne. L'ancien cache, commun à tous les comptes de l'appareil,
        // est effacé (simple copie de pages déjà lues). Les modifications en attente et les refus sont conservés.
        if (oldVersion >= 1 && oldVersion < 2) tx.objectStore("cache").clear();
      },
    });
  }
  return dbPromise;
}

const listeners = new Set<() => void>();
export function onSyncChange(fn: () => void) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}
const emit = () => listeners.forEach((f) => f());

export function getToken(): string | null {
  try {
    return localStorage.getItem("a41.token");
  } catch {
    return null;
  }
}
export function setToken(t: string | null) {
  try {
    if (t) localStorage.setItem("a41.token", t);
    else localStorage.removeItem("a41.token");
  } catch {
    /* stockage indisponible */
  }
  // une nouvelle personne se connecte sur cet appareil : le cache des autres comptes est effacé
  const me = t ? tokenSub(t) : null;
  if (me) purgeCache((k) => !k.startsWith(me + "|")).catch(() => {});
}

/** Identifiant de la personne connectée, lu dans le jeton (sans le vérifier : il ne sert qu'à ranger les données
 *  locales ; le serveur, lui, vérifie le jeton à chaque requête). */
export function tokenSub(t: string | null = getToken()): string | null {
  if (!t) return null;
  try {
    const part = t.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
    const p = JSON.parse(atob(part + "===".slice((part.length + 3) % 4)));
    return typeof p.sub === "string" && p.sub ? p.sub : null;
  } catch {
    return null;
  }
}

const cacheKey = (sub: string, path: string) => `${sub}|${path}`;

async function purgeCache(drop: (key: string) => boolean): Promise<number> {
  const d = await db();
  const tx = d.transaction("cache", "readwrite");
  let n = 0;
  for (const k of await tx.store.getAllKeys()) {
    if (drop(String(k))) {
      await tx.store.delete(k);
      n++;
    }
  }
  await tx.done;
  return n;
}

/** Déconnexion volontaire : efface le cache de la personne qui part. Ses modifications en attente restent sur
 *  l'appareil (elles partiront à sa prochaine connexion) : rien de ce qu'elle a saisi n'est perdu. */
export async function clearCacheOnLogout(): Promise<void> {
  const me = tokenSub();
  if (me) await purgeCache((k) => k.startsWith(me + "|")).catch(() => 0);
}

export const apiBase = (window as any).ARCHIPEL_API_BASE || "";
/** Jeton « média » court (15 min, lecture seule, lié à la session) pour les liens directs (<img>, aperçus).
 *  Le jeton de session n'apparaît jamais dans une adresse. */
let mediaToken: string | null = null;
let mediaTimer: ReturnType<typeof setInterval> | null = null;
export async function refreshMediaToken(): Promise<void> {
  if (!getToken()) { mediaToken = null; return; }
  try {
    const r = await raw("POST", "/api/auth/media-token");
    mediaToken = r?.token || null;
  } catch {
    mediaToken = null;
  }
}
export function startMediaTokens(): void {
  if (mediaTimer) clearInterval(mediaTimer);
  mediaTimer = setInterval(() => { refreshMediaToken(); }, 10 * 60 * 1000);
}
export function stopMediaTokens(): void {
  if (mediaTimer) clearInterval(mediaTimer);
  mediaTimer = null;
  mediaToken = null;
}
export function apiUrl(path: string, withToken = false) {
  const u = apiBase + path;
  if (!withToken || !mediaToken) return u;
  return u + (u.includes("?") ? "&" : "?") + "token=" + encodeURIComponent(mediaToken);
}

function uuid() {
  return (crypto as any).randomUUID ? crypto.randomUUID() : "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    return (c === "x" ? r : (r & 0x3) | 0x8).toString(16);
  });
}

function errorMessage(data: any, status: number): string {
  if (!data) return `Erreur ${status}`;
  if (typeof data.detail === "string") return data.detail;
  if (data.detail?.message) return data.detail.message;
  return `Erreur ${status}`;
}

async function raw(method: string, path: string, body?: any, extraHeaders: Record<string, string> = {}) {
  const headers: Record<string, string> = { ...extraHeaders };
  const token = getToken();
  if (token) headers["Authorization"] = `Bearer ${token}`;
  let payload: BodyInit | undefined;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  const res = await fetch(apiBase + path, { method, headers, body: payload });
  const ct = res.headers.get("content-type") || "";
  const data = ct.includes("application/json") ? await res.json().catch(() => null) : null;
  if (res.status === 401 && !path.startsWith("/api/auth/login")) {
    setToken(null);
    window.dispatchEvent(new Event("a41:logout"));
  }
  if (!res.ok) {
    if (res.status >= 500 && !data?.ref && !path.includes("/client-errors")) {
      // erreur serveur non consignée par le moteur (ex. proxy, moteur indisponible) : signalée depuis l'interface
      import("./errors").then((m) => m.reportClientError("api", errorMessage(data, res.status), { api: path, status: res.status })).catch(() => {});
    }
    throw new ApiError(res.status, errorMessage(data, res.status), data);
  }
  return data;
}

/** Modification refusée parce que l'élément a changé depuis qu'il a été lu (verrou optimiste du serveur, HTTP 409) :
 *  à distinguer des autres 409 (règle métier, ex. « la tâche n'est pas en attente de validation »). */
export function isVersionConflict(e: unknown): boolean {
  return e instanceof ApiError && e.status === 409 && /entre-temps/.test(e.message);
}
export const VERSION_CONFLICT_TEXT = "Conflit : cet élément a été modifié entre-temps par une autre personne. Il vient d'être rechargé : vérifiez-le avant de recommencer.";

export function isNetworkError(e: unknown) {
  return e instanceof TypeError || (e instanceof ApiError && e.status === 0);
}

/** État de l'envoi, pour l'indicateur (étape 2, M7). `confirmedAt` : dernière réponse du serveur reçue, jamais supposée. */
const sync = { sending: false, lastStop: undefined as FlushResult["stopped"], confirmedAt: null as string | null };
export const offline = { value: typeof navigator !== "undefined" ? !navigator.onLine : false, cachedAt: null as string | null };

export async function get<T = any>(path: string): Promise<T & { __cached?: string }> {
  const me = tokenSub();
  try {
    const data = await raw("GET", path);
    offline.value = false;
    if (me) db().then((d) => d.put("cache", { data, at: new Date().toISOString() }, cacheKey(me, path))).catch(() => {});
    return data;
  } catch (e) {
    if (isNetworkError(e)) {
      offline.value = true;
      emit();
      const hit = me ? await db().then((d) => d.get("cache", cacheKey(me, path))).catch(() => null) : null;
      if (hit) {
        offline.cachedAt = hit.at;
        if (Array.isArray(hit.data)) return Object.assign([...hit.data], { __cached: hit.at }) as any;
        return { ...hit.data, __cached: hit.at };
      }
      throw new ApiError(0, "Hors connexion : cette page n'a pas encore été consultée sur cet appareil.");
    }
    throw e;
  }
}

/** Mutation JSON pouvant être mise en file d'attente hors connexion. `base` : valeurs affichées avant la saisie
 *  (modification d'un objet existant), conservées pour la fusion en cas de conflit. */
export async function mutate<T = any>(method: "POST" | "PUT" | "DELETE", path: string, body?: any, label = "Modification",
  opts: { base?: any } = {}): Promise<T & { __queued?: boolean }> {
  const clientId = method === "POST" ? uuid() : undefined;
  try {
    const data = await raw(method, path, body, clientId ? { "X-Client-Id": clientId } : {});
    offline.value = false;
    sync.confirmedAt = new Date().toISOString();
    emit();
    return data;
  } catch (e) {
    if (isNetworkError(e) && !(body instanceof FormData)) {
      offline.value = true;
      const base = opts.base && typeof opts.base === "object" && body && typeof body === "object"
        ? Object.fromEntries(Object.keys(body).filter((k) => k in opts.base).map((k) => [k, opts.base[k]])) : undefined;
      const item: OutboxItem = { id: uuid(), method, url: path, body, createdAt: new Date().toISOString(), label, clientId, owner: tokenSub(), base };
      await (await db()).put("outbox", item);
      emit();
      return { ...(body || {}), id: clientId, __queued: true } as any;
    }
    throw e;
  }
}

export const api = {
  get,
  post: <T = any>(p: string, b?: any, label?: string) => mutate<T>("POST", p, b, label),
  put: <T = any>(p: string, b?: any, label?: string, base?: any) => mutate<T>("PUT", p, b, label, { base }),
  del: <T = any>(p: string, label?: string) => mutate<T>("DELETE", p, undefined, label),
  /** Appel direct, sans mise en file (uploads, actions serveur). */
  call: <T = any>(method: string, p: string, b?: any) => raw(method, p, b) as Promise<T>,
  upload: <T = any>(p: string, form: FormData) => raw("POST", p, form) as Promise<T>,
};

/** Modifications en attente de la personne connectée (les autres comptes de l'appareil n'y voient que leur nombre). */
export async function outboxItems(): Promise<OutboxItem[]> {
  const me = tokenSub();
  return (await (await db()).getAll("outbox")).filter((it: OutboxItem) => !!me && it.owner === me);
}
/** Vue d'ensemble de la file de l'appareil : les miennes, celles d'autres comptes (nombre seulement), et celles
 *  saisies avant la 1.10, dont l'auteur n'est pas connu (envoyées uniquement sur décision explicite). */
export async function outboxSummary(): Promise<{ mine: OutboxItem[]; others: number; unknown: OutboxItem[] }> {
  const me = tokenSub();
  const all: OutboxItem[] = await (await db()).getAll("outbox");
  return {
    mine: all.filter((it) => !!me && it.owner === me),
    others: all.filter((it) => it.owner && it.owner !== me).length,
    unknown: all.filter((it) => !it.owner),
  };
}
/** Modification d'auteur inconnu (antérieure à la 1.10) que la personne connectée déclare avoir saisie : elle partira à son nom. */
export async function adoptOutboxItem(id: string): Promise<void> {
  const me = tokenSub();
  if (!me) return;
  const d = await db();
  const it: OutboxItem | undefined = await d.get("outbox", id);
  if (it && !it.owner) await d.put("outbox", { ...it, owner: me });
  emit();
}
export async function conflictItems(): Promise<ConflictItem[]> {
  const me = tokenSub();
  return (await (await db()).getAll("conflicts")).filter((c: ConflictItem) => !c.owner || (!!me && c.owner === me));
}
export async function dropConflict(id: string) {
  await (await db()).delete("conflicts", id);
  emit();
}

/** Une modification rejouée a-t-elle DÉJÀ été appliquée ? (la première tentative a abouti mais sa réponse s'est perdue,
 *  la version a donc avancé). Vrai seulement si chaque champ envoyé a exactement la valeur actuelle du serveur. */
export function alreadyApplied(body: any, current: any): boolean {
  if (!body || !current || typeof body !== "object") return false;
  const keys = Object.keys(body).filter((k) => k !== "version");
  if (!keys.length) return false;
  const same = (a: any, b: any) => {
    if (a === b) return true;
    if (a == null || b == null) return (a ?? null) === (b ?? null);
    if ((typeof a === "number" || typeof b === "number") && a !== "" && b !== "" && !isNaN(Number(a)) && !isNaN(Number(b))) return Number(a) === Number(b);
    return JSON.stringify(a) === JSON.stringify(b);
  };
  return keys.every((k) => k in current && same(body[k], current[k]));
}

export type FlushResult = { sent: number; conflicts: number; waiting: number; stopped?: "reseau" | "session" | "serveur" | "occupe" };
/** Compte rendu d'un envoi, en français, sans jamais présenter comme confirmé ce que le serveur n'a pas accepté. */
export function syncMessage(r: FlushResult): string {
  const parts: string[] = [];
  if (r.sent) parts.push(`${r.sent} modification(s) confirmée(s) par le serveur`);
  if (r.conflicts) parts.push(`${r.conflicts} refusée(s) : voir Mon compte › Synchronisation du poste`);
  if (r.stopped === "session") parts.push(`session expirée : reconnectez-vous, ${r.waiting} modification(s) restent sur cet appareil`);
  else if (r.stopped === "serveur") parts.push(`serveur momentanément indisponible : ${r.waiting} modification(s) en attente, nouvel essai automatique`);
  else if (r.stopped === "reseau") parts.push(`hors connexion : ${r.waiting} modification(s) enregistrée(s) sur cet appareil`);
  else if (r.stopped === "occupe") parts.push("envoi déjà en cours dans un autre onglet");
  else if (!r.sent && !r.conflicts) parts.push(r.waiting ? `${r.waiting} modification(s) en attente` : "Toutes les modifications sont synchronisées");
  const t = parts.join(" ; ");
  return t.charAt(0).toUpperCase() + t.slice(1) + ".";
}

let flushing = false;
/** Un seul envoi à la fois, tous onglets confondus (verrou du navigateur ; à défaut, verrou de l'onglet). */
async function exclusive(fn: () => Promise<FlushResult>): Promise<FlushResult> {
  const busy: FlushResult = { sent: 0, conflicts: 0, waiting: 0, stopped: "occupe" };
  if (flushing) return busy;
  flushing = true;
  try {
    const locks = (navigator as any).locks;
    if (locks?.request) return await locks.request("a41-outbox", { ifAvailable: true }, async (lock: any) => (lock ? fn() : busy));
    return await fn();
  } finally {
    flushing = false;
  }
}

/** Rejoue dans l'ordre chronologique les modifications en attente de la personne connectée, et seulement les siennes. */
export async function flushOutbox(): Promise<FlushResult> {
  const r = await exclusive(async () => {
    sync.sending = true;
    emit();
    let sent = 0;
    let conflicts = 0;
    let stopped: FlushResult["stopped"];
    const me = tokenSub();
    const d = await db();
    if (!me) return { sent, conflicts, waiting: (await d.getAll("outbox")).length, stopped: "session" as const };
    const items = ((await d.getAll("outbox")) as OutboxItem[]).filter((it) => it.owner === me).sort((a, b) => a.createdAt.localeCompare(b.createdAt));
    for (const it of items) {
      if (!(await d.get("outbox", it.id))) continue; // déjà traitée ailleurs
      try {
        await raw(it.method, it.url, it.body, it.clientId ? { "X-Client-Id": it.clientId } : {});
        await d.delete("outbox", it.id);
        sent++;
      } catch (e) {
        if (isNetworkError(e)) { stopped = "reseau"; break; }
        const err = e as ApiError;
        const at = new Date().toISOString();
        if (err.status === 401) {
          // session expirée : la modification attend la reconnexion de son auteur, elle n'est pas « refusée »
          await d.put("outbox", { ...it, attempts: (it.attempts || 0) + 1, lastError: "Session expirée : reconnectez-vous pour l'envoyer.", lastTryAt: at });
          stopped = "session";
          break;
        }
        if (err.status >= 500 || err.status === 408 || err.status === 429) {
          // serveur momentanément indisponible : nouvelle tentative plus tard, dans le même ordre
          await d.put("outbox", { ...it, attempts: (it.attempts || 0) + 1, lastError: err.message, lastTryAt: at });
          stopped = "serveur";
          break;
        }
        if (err.status === 409 && it.method === "PUT" && alreadyApplied(it.body, err.data?.detail?.current)) {
          await d.delete("outbox", it.id); // déjà enregistrée par le serveur lors d'une tentative précédente
          sent++;
          continue;
        }
        await d.put("conflicts", { ...it, status: err.status, error: err.message, current: err.data?.detail?.current });
        await d.delete("outbox", it.id);
        conflicts++;
      }
    }
    if (sent) offline.value = false;
    const waiting = ((await d.getAll("outbox")) as OutboxItem[]).filter((it) => it.owner === me).length;
    sync.sending = false;
    sync.lastStop = stopped;
    if (sent && !stopped && !waiting) sync.confirmedAt = new Date().toISOString(); // confirmation effective, jamais supposée
    return { sent, conflicts, waiting, stopped };
  }).finally(() => { sync.sending = false; });
  emit();
  return r;
}

/** Les six états d'enregistrement (plus « hors ligne » sans rien en attente). « synchronise » n'est affiché que si le
 *  serveur a répondu et qu'aucune modification de la personne n'attend ni n'est refusée : jamais par supposition. */
export type SyncState = "local" | "attente" | "envoi" | "synchronise" | "echec" | "conflit" | "hors_ligne";
export type SyncStatus = { state: SyncState; pending: number; conflicts: number; confirmedAt: string | null; reason?: string };
export const SYNC_LABELS: Record<SyncState, string> = {
  local: "Enregistré sur cet appareil", attente: "En attente d'envoi", envoi: "Envoi en cours", synchronise: "Synchronisé",
  echec: "Échec de l'envoi", conflit: "Conflit à résoudre", hors_ligne: "Hors ligne",
};
export async function syncStatus(): Promise<SyncStatus> {
  const pending = (await outboxItems()).length;
  const conflicts = (await conflictItems()).length;
  const off = offline.value || (typeof navigator !== "undefined" && !navigator.onLine);
  const base = { pending, conflicts, confirmedAt: sync.confirmedAt };
  if (conflicts) return { ...base, state: "conflit", reason: `${conflicts} modification(s) refusée(s) par le serveur : décision nécessaire.` };
  if (sync.sending) return { ...base, state: "envoi" };
  if (pending && off) return { ...base, state: "local", reason: `${pending} modification(s) conservée(s) sur cet appareil, envoi au retour du réseau.` };
  if (pending && sync.lastStop === "session") return { ...base, state: "echec", reason: "Session expirée : reconnectez-vous pour envoyer vos modifications." };
  if (pending && sync.lastStop === "serveur") return { ...base, state: "echec", reason: "Serveur momentanément indisponible : nouvel essai automatique." };
  if (pending) return { ...base, state: "attente", reason: `${pending} modification(s) pas encore confirmée(s) par le serveur.` };
  if (off) return { ...base, state: "hors_ligne", reason: "Aucune modification en attente." };
  return { ...base, state: "synchronise" };
}

/** Conflit résolu par la personne : renvoie la version fusionnée sur la version actuelle du serveur. Hors connexion,
 *  la version fusionnée repart dans la file (rien n'est perdu) ; un nouveau refus remplace le conflit par le nouveau. */
export async function resolveConflict(id: string, body: any): Promise<"envoye" | "en_attente" | "refuse"> {
  const d = await db();
  const c: ConflictItem | undefined = await d.get("conflicts", id);
  if (!c) return "envoye";
  try {
    await raw(c.method, c.url, body);
    await d.delete("conflicts", id);
    emit();
    return "envoye";
  } catch (e) {
    if (isNetworkError(e)) {
      await d.put("outbox", { id: uuid(), method: c.method, url: c.url, body, createdAt: new Date().toISOString(), label: c.label,
        owner: c.owner || tokenSub(), base: c.current } as OutboxItem);
      await d.delete("conflicts", id);
      emit();
      return "en_attente";
    }
    const err = e as ApiError;
    await d.put("conflicts", { ...c, body, base: c.current, status: err.status, error: err.message, current: err.data?.detail?.current ?? c.current });
    emit();
    return "refuse";
  }
}

if (typeof window !== "undefined") {
  window.addEventListener("online", () => {
    offline.value = false;
    flushOutbox();
  });
  window.addEventListener("offline", () => {
    offline.value = true;
    emit();
  });
  setInterval(() => {
    if (navigator.onLine) flushOutbox();
  }, 30000);
}

export async function download(path: string, filename?: string, body?: any) {
  const token = getToken();
  const headers: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(apiBase + path, body !== undefined ? { method: "POST", headers, body: JSON.stringify(body) } : { headers });
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    throw new ApiError(res.status, errorMessage(data, res.status), data);
  }
  const blob = await res.blob();
  const cd = res.headers.get("content-disposition") || "";
  const m = /filename\*=UTF-8''([^;]+)/.exec(cd) || /filename="([^"]+)"/.exec(cd);
  const name = filename || (m ? decodeURIComponent(m[1]) : "export");
  const desktop = (window as any).archipelDesktop;
  if (desktop?.saveFile) {
    await desktop.saveFile(name, new Uint8Array(await blob.arrayBuffer()));
    return;
  }
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

/** Bureau (Windows) : ouvre une copie du document dans le logiciel associé à son format. */
export async function openNative(path: string, filename: string): Promise<{ ok: boolean; error?: string }> {
  const desktop = (window as any).archipelDesktop;
  if (!desktop?.openFile) return { ok: false, error: "Disponible dans l'application Windows uniquement." };
  const token = getToken();
  const res = await fetch(apiBase + path, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (!res.ok) throw new ApiError(res.status, "Fichier indisponible");
  return desktop.openFile(filename, new Uint8Array(await (await res.blob()).arrayBuffer()));
}

export async function blobUrl(path: string): Promise<string> {
  const token = getToken();
  const res = await fetch(apiBase + path, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (!res.ok) throw new ApiError(res.status, "Prévisualisation indisponible");
  return URL.createObjectURL(await res.blob());
}
