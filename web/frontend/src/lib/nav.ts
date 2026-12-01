/**
 * Organisation de la navigation (1.7) — source unique lue par la barre latérale, le fil d'Ariane, les onglets de rubrique
 * et la recherche de fonctions (Ctrl K). Validée sur maquette : 6 rubriques + Administration ; les sous-pages s'affichent
 * en onglets dans la page. Aucune adresse ne change : seules la place et l'intitulé des entrées changent.
 * Les droits affichés ici ne sont qu'un confort : le serveur applique ses propres contrôles sur chaque requête.
 */
import {
  Briefcase, FolderKanban, Home, Shield, Users, Files, CircleCheckBig, type LucideIcon,
} from "lucide-react";
import { canModule, type Perms } from "./app";

export type Sub = {
  label: string;
  to: string;                       // adresse (éventuellement avec ?onglet=)
  match?: string[];                 // préfixes d'adresse rattachés (fiches de détail, pages associées)
  module?: string;                  // module requis (droits fins)
  admin?: boolean;                  // réservé aux administrateurs
  notAdmin?: boolean;               // affiché seulement aux non-administrateurs (l'administrateur le trouve dans Administration)
  keywords?: string;                // mots supplémentaires pour Ctrl K
};
export type Section = { id: string; label: string; icon: LucideIcon; subs: Sub[]; bottom?: boolean };

export const SECTIONS: Section[] = [
  { id: "accueil", label: "Accueil", icon: Home, subs: [{ label: "Tableau de bord", to: "/", keywords: "indicateurs activité alertes" }] },
  { id: "projets", label: "Projets", icon: FolderKanban, subs: [
    { label: "Opérations", to: "/projets", match: ["/projets/"], module: "projets", keywords: "projet opération fiche phases intervenants" },
    { label: "Chantiers", to: "/chantiers", module: "projets", keywords: "chantier suivi" },
    { label: "Réserves", to: "/reserves", module: "projets", keywords: "observations réserves levée" },
    { label: "Réunions", to: "/reunions", module: "projets", keywords: "réunion compte rendu cr" },
    { label: "Planning", to: "/planning", module: "planning", keywords: "gantt météo planning" },
    { label: "Terrain et urbanisme", to: "/terrain", match: ["/urbanisme"], module: "terrain", keywords: "carte parcelle cadastre plu urbanisme" },
  ] },
  { id: "pilotage", label: "Pilotage", icon: CircleCheckBig, subs: [
    { label: "Tâches", to: "/taches", module: "planning", keywords: "tâche à faire suivi" },
    { label: "Coordination", to: "/pilotage", module: "planning", keywords: "coordination retards bloqué à valider" },
    { label: "Agenda", to: "/agenda", module: "agenda", keywords: "calendrier rendez-vous" },
    { label: "Activité", to: "/historique", notAdmin: true, keywords: "historique activité modifications" },
  ] },
  { id: "gestion", label: "Gestion", icon: Briefcase, subs: [
    { label: "Honoraires", to: "/honoraires", module: "honoraires", keywords: "facture avoir contrat avenant encaissement" },
    { label: "Commercial", to: "/commercial", module: "commercial", keywords: "prospect opportunité proposition" },
    { label: "Devis et marchés", to: "/devis", match: ["/devis/", "/comparatifs/"], module: "devis", keywords: "devis comparatif dpgf cctp" },
    { label: "Budget des travaux", to: "/finances", module: "finances", keywords: "budget marché situation travaux" },
    { label: "Rentabilité", to: "/pilotage-economique", keywords: "marge coûts rentabilité économie" },
    { label: "Contacts", to: "/annuaire", match: ["/annuaire/"], module: "annuaire", keywords: "clients entreprises annuaire" },
  ] },
  { id: "equipe", label: "Équipe", icon: Users, subs: [
    { label: "Collaborateurs", to: "/equipe", module: "equipe", keywords: "collaborateur rôle droits invités" },
    { label: "Temps", to: "/temps", module: "temps", keywords: "temps passés feuille de temps saisie" },
    { label: "Charge et absences", to: "/charge", module: "temps", keywords: "charge congés absences disponibilité" },
  ] },
  { id: "documents", label: "Documents", icon: Files, subs: [
    { label: "Bibliothèque", to: "/documents", module: "documents", keywords: "fichiers dossiers versions" },
    { label: "Transmissions", to: "/transmissions", module: "documents", keywords: "bordereau diffusion envoi" },
    { label: "Rapports", to: "/rapports", module: "rapports", keywords: "rapport export pdf" },
  ] },
  { id: "admin", label: "Administration", icon: Shield, bottom: true, subs: [
    { label: "Agence", to: "/parametres?onglet=agence", admin: true, keywords: "agence siret logo coordonnées" },
    { label: "Réglages des modules", to: "/parametres?onglet=modules", admin: true, keywords: "missions phases facturation météo urbanisme coordination coûts" },
    { label: "Intelligence artificielle", to: "/parametres?onglet=ia", admin: true, keywords: "ia assistant fournisseur" },
    { label: "Sauvegardes", to: "/parametres?onglet=sauvegardes", admin: true, keywords: "sauvegarde restauration" },
    { label: "Journal et intégrité", to: "/historique", admin: true, keywords: "journal connexions erreurs intégrité historique" },
    { label: "Système", to: "/parametres?onglet=systeme", admin: true, keywords: "version système diagnostic" },
  ] },
];

/** Onglets de Paramètres qui relèvent du compte personnel (menu personnel) ou d'un module (icône ⚙ de la page). */
export const ACCOUNT_TABS = ["compte", "agendas", "sync"];
export const MODULE_SETTINGS: Record<string, { label: string; tab: string; module?: string; admin?: boolean }[]> = {
  projets: [{ label: "Météo", tab: "meteo", admin: true }, { label: "Urbanisme", tab: "urbanisme", admin: true }],
  pilotage: [{ label: "Coordination", tab: "coordination", admin: true }],
  gestion: [{ label: "Missions et phases", tab: "missions", admin: true }, { label: "Facturation", tab: "facturation", admin: true }],
  equipe: [{ label: "Coûts horaires", tab: "couts", module: "couts" }],
};

export const subVisible = (s: Sub, p: Perms) =>
  (!s.module || canModule(p, s.module)) && (!s.admin || p.admin) && (!s.notAdmin || !p.admin);

export const visibleSections = (p: Perms) =>
  SECTIONS.map((s) => ({ ...s, subs: s.subs.filter((x) => subVisible(x, p)) })).filter((s) => s.subs.length);

const pathOf = (to: string) => to.split("?")[0];

/** Rubrique et sous-page correspondant à une adresse (la plus spécifique l'emporte). */
export function locate(pathname: string, search: string, p: Perms): { section?: Section; sub?: Sub; detail: boolean } {
  // sans onglet, Paramètres ouvre « Agence » pour un administrateur et « Mon compte » sinon (comme la page elle-même)
  const onglet = new URLSearchParams(search).get("onglet") || (pathname === "/parametres" ? (p.admin ? "agence" : "compte") : "");
  let best: { section: Section; sub: Sub; detail: boolean; score: number } | undefined;
  for (const s of visibleSections(p)) {
    for (const x of s.subs) {
      const base = pathOf(x.to);
      const q = new URLSearchParams(x.to.split("?")[1] || "").get("onglet");
      let score = 0, detail = false;
      if (pathname === base && (!q || q === onglet)) score = q ? 3 : 2;
      else if (pathname === base && q && !onglet && base !== "/parametres") score = 1;
      else if ((x.match || []).some((m) => pathname.startsWith(m))) { score = 1.5; detail = pathname !== base; }
      if (score && (!best || score > best.score)) best = { section: s, sub: x, detail, score };
    }
  }
  if (pathname === "/parametres") {
    if (ACCOUNT_TABS.includes(onglet) || (!onglet && !p.admin)) return { detail: false };
    const modSection = Object.entries(MODULE_SETTINGS).find(([, l]) => l.some((m) => m.tab === onglet))?.[0];
    if (modSection) {
      const admin = visibleSections(p).find((s) => s.id === "admin");
      if (admin) return { section: admin, sub: admin.subs.find((x) => x.to.endsWith("onglet=modules")), detail: false };
      return { section: visibleSections(p).find((s) => s.id === modSection), detail: true };
    }
  }
  return best ? { section: best.section, sub: best.sub, detail: best.detail } : { detail: false };
}
