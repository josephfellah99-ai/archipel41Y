export const eur = (v: number | null | undefined, digits = 2) =>
  v === null || v === undefined || Number.isNaN(v)
    ? "—"
    : new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR", minimumFractionDigits: digits, maximumFractionDigits: digits }).format(v);

export const num = (v: number | null | undefined, digits = 2) =>
  v === null || v === undefined ? "—" : new Intl.NumberFormat("fr-FR", { maximumFractionDigits: digits }).format(v);

export const pct = (v: number | null | undefined, digits = 0) =>
  v === null || v === undefined ? "—" : `${v > 0 ? "+" : ""}${new Intl.NumberFormat("fr-FR", { maximumFractionDigits: digits }).format(v)} %`;

export const dateFr = (v?: string | null) => (v ? new Date(v.length === 10 ? v + "T12:00:00" : v).toLocaleDateString("fr-FR") : "—");
export const dateLong = (v?: string | Date | null) =>
  v ? new Date(typeof v === "string" && v.length === 10 ? v + "T12:00:00" : v).toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long", year: "numeric" }) : "—";
export const timeFr = (v?: string | null) => (v ? new Date(v).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" }) : "");
export const dateTimeFr = (v?: string | null) => (v ? `${dateFr(v)} ${timeFr(v)}` : "—");

export const isoDate = (d: Date) => {
  const z = new Date(d.getTime() - d.getTimezoneOffset() * 60000);
  return z.toISOString().slice(0, 10);
};
export const addDays = (d: Date, n: number) => {
  const x = new Date(d);
  x.setDate(x.getDate() + n);
  return x;
};
export const startOfWeek = (d: Date) => {
  const x = new Date(d);
  x.setHours(0, 0, 0, 0);
  x.setDate(x.getDate() - ((x.getDay() + 6) % 7));
  return x;
};
/**
 * Lecture d'un nombre saisi « à la française » : « 1 234,56 », « 1.234,56 », « 1234.56 »,
 * « 12,5 % », « 3 402,00 € ». Retourne null si la saisie est vide ou invalide (jamais NaN).
 */
export const parseNum = (v: unknown): number | null => {
  if (v === null || v === undefined) return null;
  if (typeof v === "number") return Number.isFinite(v) ? v : null;
  let s = String(v).trim().replace(/[\s\u00a0\u202f]/g, "").replace(/€|%|eur/gi, "");
  if (!s || s === "-" || s === "—") return null;
  if (!/^-?[\d.,]+$/.test(s)) return null;
  const lc = s.lastIndexOf(","), ld = s.lastIndexOf(".");
  if (lc >= 0 && ld >= 0) s = lc > ld ? s.replace(/\./g, "").replace(",", ".") : s.replace(/,/g, "");
  else if (lc >= 0) s = (s.match(/,/g) || []).length > 1 ? s.replace(/,/g, "") : s.replace(",", ".");
  else if ((s.match(/\./g) || []).length > 1) s = s.replace(/\./g, "");
  const n = Number(s);
  return Number.isFinite(n) ? n : null;
};
/** Vrai si la saisie est vide ou un nombre valide. */
export const isNumOrEmpty = (v: unknown) => v === null || v === undefined || String(v).trim() === "" || parseNum(v) !== null;
/** Convertit une saisie numérique pour l'API : "" → null ; invalide → lève une erreur explicite. */
export const toNum = (v: unknown, label = "Valeur"): number | null => {
  if (v === null || v === undefined || String(v).trim() === "") return null;
  const n = parseNum(v);
  if (n === null) throw new Error(`${label} : « ${v} » n'est pas un nombre valide (exemples acceptés : 1 250,50 ou 1250.50).`);
  return n;
};
export const bytes = (n: number) => (n < 1024 ? `${n} o` : n < 1048576 ? `${(n / 1024).toFixed(0)} Ko` : `${(n / 1048576).toFixed(1)} Mo`);

export const STATUS_PROJECT: Record<string, string> = { etude: "Études", consultation: "Consultation", chantier: "Chantier", reception: "Réception", archive: "Archivé",
  suspendu: "Suspendu", abandonne: "Abandonné" };
/** Teinte sobre du statut d'une opération (1.8) : les situations à surveiller (suspendue, abandonnée) ressortent. */
export const STATUS_PROJECT_TONE: Record<string, string> = { etude: "bg-sunken text-ink", consultation: "bg-sunken text-ink", chantier: "bg-ok/15 text-ok",
  reception: "bg-ok/15 text-ok", archive: "bg-sunken text-muted", suspendu: "bg-warn/15 text-warn", abandonne: "bg-danger/10 text-danger" };
export const LOT_STATUS: Record<string, string> = { a_consulter: "À consulter", consultation: "En consultation", attribue: "Attribué", en_cours: "En cours", receptionne: "Réceptionné" };
export const EVENT_KINDS: Record<string, string> = { rdv_client: "Rendez-vous client", reunion_chantier: "Réunion de chantier", visite_chantier: "Visite de site",
  reunion_entreprise: "Réunion entreprise", echeance_admin: "Échéance administrative", livrable: "Remise de livrable", interne: "Interne", autre: "Autre" };
export const EVENT_COLORS: Record<string, string> = { rdv_client: "#253A33", reunion_chantier: "#8C5A2B", visite_chantier: "#A07D52", reunion_entreprise: "#46678C",
  echeance_admin: "#9C3B29", livrable: "#5E4B8B", echeance_tache: "#B07A26", interne: "#58675D", autre: "#8A8F8C" };
export const QUOTE_STATUS: Record<string, string> = { a_verifier: "À vérifier", valide: "Validé", retenu: "Retenu", rejete: "Rejeté" };
export const LINE_STATUS: Record<string, string> = { inclus: "Inclus", compris_ailleurs: "Compris dans un autre poste", exclu: "Exclu", optionnel: "Optionnel", variante: "Variante", a_verifier: "À vérifier" };
export const CMP_STATUS: Record<string, { label: string; cls: string }> = {
  inclus: { label: "Inclus", cls: "bg-ok/15 text-ok" },
  non_inclus: { label: "Non inclus", cls: "bg-danger/15 text-danger" },
  non_renseigne: { label: "Non renseigné", cls: "bg-warn/15 text-warn" },
  compris_ailleurs: { label: "Compris dans un autre poste", cls: "bg-ok/10 text-ok" },
  optionnel: { label: "Optionnel", cls: "bg-info/15 text-info" },
  variante: { label: "Variante", cls: "bg-[#7C5FA8]/15 text-[#7C5FA8] dark:text-[#B9A3DD]" },
  non_comparable: { label: "Non comparable", cls: "bg-muted/15 text-muted" },
  a_verifier: { label: "À vérifier", cls: "bg-warn/20 text-warn" },
};
export const FINANCE_KINDS: Record<string, string> = {
  marche: "Marché", bon_commande: "Bon de commande", avenant: "Avenant", travaux_supp: "Travaux supplémentaires",
  situation: "Situation de travaux", facture: "Facture", acompte: "Acompte", avoir: "Avoir", decompte: "Décompte",
  retenue: "Retenue / régularisation", paiement: "Paiement", depense: "Dépense", honoraires: "Honoraires",
};
/** Pièces qui se rattachent à un marché ou à un bon de commande. */
export const FIN_ATTACHABLE = ["avenant", "travaux_supp", "situation", "facture", "acompte", "avoir", "decompte", "retenue", "paiement"];
/** Nature d'une pièce : devis, facture, avoir… (proposée par l'analyse, confirmée par un utilisateur). */
export const DOC_KINDS: Record<string, string> = {
  devis: "Devis", devis_rectificatif: "Devis rectificatif", devis_signe: "Devis signé / accepté", facture: "Facture", avoir: "Avoir",
  situation: "Situation de travaux", decompte: "Décompte", bon_commande: "Bon de commande", marche: "Marché de travaux",
  avenant: "Avenant", ordre_service: "Ordre de service", a_classer: "À classer",
};
export const OFFER_KINDS = ["devis", "devis_rectificatif", "devis_signe"];
export const FIN_STATUS: Record<string, string> = { prevu: "Prévu", emis: "Émis", valide: "Validé", paye: "Payé", annule: "Annulé" };
export const ROLE_LABELS: Record<string, string> = { admin: "Administrateur", manager: "Gestionnaire", member: "Collaborateur", viewer: "Lecteur" };
export const ACTIVITY_LABELS: Record<string, string> = {
  terrassement: "Terrassement", fondations: "Fondations", beton: "Béton / coulage", maconnerie: "Maçonnerie", charpente: "Charpente",
  couverture: "Couverture", etancheite: "Étanchéité", facade: "Façade / enduits", peinture_ext: "Peinture extérieure",
  menuiseries_ext: "Menuiseries extérieures", vrd: "VRD", grue: "Levage / grue", interieur: "Travaux intérieurs", second_oeuvre: "Second œuvre", autre: "Autre",
};
export const DOC_CATEGORIES: Record<string, string> = {
  plan: "Plan", devis: "Devis", cctp: "CCTP", dpgf: "DPGF", contrat: "Contrat / marché", facture: "Facture", compte_rendu: "Compte rendu",
  photo: "Photo", administratif: "Administratif", urbanisme: "Urbanisme", maquette: "Maquette BIM", rapport: "Rapport", courrier: "Courrier", autre: "Autre",
};

/** Coordination : libellés par défaut (l'agence peut les personnaliser : /api/coordination/labels). */
export const TASK_STATUS_TONE: Record<string, string> = {
  a_faire: "bg-sunken", a_prendre: "bg-warn/15 text-warn", en_cours: "bg-info/15 text-info", attente_info: "bg-warn/15 text-warn",
  attente_tiers: "bg-warn/15 text-warn", bloquee: "bg-danger/15 text-danger", a_verifier: "bg-info/15 text-info", a_valider: "bg-sage/15 text-sage",
  terminee: "bg-ok/15 text-ok", annulee: "bg-sunken text-muted",
};
export const PRIORITY_TONE: Record<string, string> = { basse: "text-muted", normale: "", haute: "text-warn", urgente: "text-danger font-semibold" };
export const OBS_STATUS_TONE: Record<string, string> = {
  constatee: "bg-sunken", enregistree: "bg-sunken", qualifiee: "bg-info/15 text-info", attribuee: "bg-info/15 text-info", notifiee: "bg-info/15 text-info",
  intervention_programmee: "bg-warn/15 text-warn", correction_en_cours: "bg-warn/15 text-warn", correction_declaree: "bg-sage/15 text-sage",
  rouverte: "bg-danger/15 text-danger", levee: "bg-ok/15 text-ok", close: "bg-ok/15 text-ok", archivee: "bg-sunken text-muted",
};
export const VALIDITY: Record<string, { label: string; cls: string }> = {
  en_vigueur: { label: "En vigueur", cls: "bg-ok/15 text-ok" }, remplacee: { label: "Remplacée", cls: "bg-sunken text-muted" },
  a_mettre_a_jour: { label: "En attente de mise à jour", cls: "bg-warn/15 text-warn" }, obsolete: { label: "Obsolète", cls: "bg-danger/15 text-danger" },
  valide: { label: "Validé", cls: "bg-ok/15 text-ok" }, supprime: { label: "Supprimé", cls: "bg-danger/15 text-danger" },
};
