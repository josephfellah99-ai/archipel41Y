"""Pilotage économique : vision consolidée d'une opération et de l'agence, indicateurs et alertes.

Accès :
- tableau économique d'une opération : personnes de l'équipe de l'opération, personnes ayant le module « Coûts et
  rentabilité », administrateurs (décision de l'agence) ; les coûts y sont AGRÉGÉS (aucun coût horaire individuel) ;
- vue agence : limitée aux opérations que la personne peut voir à ce titre.
Chaque indicateur indique ses sources (tables, pièces) ; l'IA n'intervient pas dans les calculs.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..crud import get_owned, scoped_query
from ..db import get_db
from ..models import CostRate, ExternalCost, MissionPhase, Project, TimeEntry, User
from ..security import module_level, require
from ..services import fees as fs
from ..services import settings_store
from ..services.collab import notify

router = APIRouter(prefix="/api", tags=["economie"])


def _eur(v) -> str:
    """Montant à la française : 12 345,67."""
    return f"{float(v):,.2f}".replace(",", "\u202f").replace(".", ",")


def can_see_economics(user: User, p: Project) -> bool:
    return user.role == "admin" or module_level(user, "couts") in ("read", "write", "full") or any(
        (m or {}).get("user_id") == user.id for m in (p.team or []))


def project_economics(db: Session, p: Project) -> dict:
    today = date.today()
    fees = fs.project_fee_summary(db, p)
    key = ("cost_rates", p.agency_id)  # chargés une fois par requête (synthèse d'agence : une lecture au lieu d'une par opération)
    rates_by_user = db.info.get(key)
    if rates_by_user is None:
        rates_by_user = defaultdict(list)
        for r in db.query(CostRate).filter(CostRate.agency_id == p.agency_id, CostRate.deleted.is_(False)):
            rates_by_user[r.user_id].append(r)
        db.info[key] = rates_by_user
    avg_rates = [fs.money(r.hourly_cost) for rs in rates_by_user.values() for r in rs if r.valid_from <= today]
    avg = (sum(avg_rates) / len(avg_rates)) if avg_rates else None
    phases = db.query(MissionPhase).filter(MissionPhase.project_id == p.id, MissionPhase.deleted.is_(False), MissionPhase.enabled.is_(True)).order_by(MissionPhase.sort_order).all()
    spent: dict = defaultdict(float)
    cost: dict = defaultdict(lambda: Decimal(0))
    unpriced = 0.0
    unpriced_by_phase: dict = defaultdict(float)
    for e in db.query(TimeEntry.minutes, TimeEntry.phase_code, TimeEntry.user_id, TimeEntry.work_date).filter(
            TimeEntry.project_id == p.id, TimeEntry.deleted.is_(False), TimeEntry.status != "refuse"):
        h = e.minutes / 60
        spent[e.phase_code or ""] += h
        rate = fs.rate_on(rates_by_user.get(e.user_id, []), e.work_date)
        if rate is None:
            unpriced += h
            unpriced_by_phase[e.phase_code or ""] += h
        else:
            cost[e.phase_code or ""] += rate * Decimal(str(h))
    ext = db.query(ExternalCost).filter(ExternalCost.project_id == p.id, ExternalCost.deleted.is_(False)).all()
    ext_by_phase: dict = defaultdict(lambda: Decimal(0))
    for x in ext:
        ext_by_phase[x.phase_code or ""] += fs.money(x.amount_ht)
    rows = []
    for ph in phases:
        planned = ph.planned_hours if ph.planned_hours is not None else (sum(float(m.get("planned_hours") or 0) for m in ph.members or []) or None)
        budget = fs.money(ph.budget_ht) if ph.budget_ht is not None else None
        planned_cost = fs.money(Decimal(str(planned)) * avg) if (planned and avg) else None
        # coût interne inconnu (et non nul) si des heures de la phase n'ont pas de coût horaire en vigueur
        known = unpriced_by_phase.get(ph.code, 0) == 0
        rows.append({"code": ph.code, "label": ph.label, "status": ph.status, "budget_ht": fs.f2(budget) if budget is not None else None,
                     "planned_hours": planned, "spent_hours": round(spent.get(ph.code, 0), 2), "internal_cost": fs.f2(cost.get(ph.code, 0)) if known else None,
                     "unpriced_hours": round(unpriced_by_phase.get(ph.code, 0), 2),
                     "external_cost": fs.f2(ext_by_phase.get(ph.code, 0)), "planned_cost": fs.f2(planned_cost) if planned_cost is not None else None,
                     "margin": fs.f2(budget - cost.get(ph.code, 0) - ext_by_phase.get(ph.code, 0)) if (budget is not None and known) else None,
                     "end_date": ph.end_date.isoformat() if ph.end_date else None, "progress": ph.progress})
    internal = sum(cost.values(), Decimal(0))
    external = sum(ext_by_phase.values(), Decimal(0))
    fees_agency = Decimal(str(fees["agence_ht"]))
    planned_hours = sum(r["planned_hours"] or 0 for r in rows)
    planned_cost_total = fs.money(Decimal(str(planned_hours)) * avg) if (planned_hours and avg) else None
    # Règle : une donnée manquante n'est jamais remplacée par zéro. Des heures sans coût horaire rendent le coût interne
    # (et donc les marges) inconnus ; la part valorisée reste fournie, explicitement qualifiée de partielle.
    internal_known = unpriced == 0
    forecast_cost = max(internal, planned_cost_total or Decimal(0)) + external
    margin_forecast = fees_agency - forecast_cost if (fees_agency and internal_known) else None
    margin_realized = Decimal(str(fees["facture_ht"])) - internal - external if internal_known else None
    # ---------------------------------------------------------------- alertes (règles explicites, sources citées)
    alerts = []
    for r in rows:
        if r["planned_hours"] and r["spent_hours"] > r["planned_hours"]:
            alerts.append({"rule": "depassement_temps", "level": "urgent", "message": f"Phase {r['code']} : {r['spent_hours']:g} h saisies pour {r['planned_hours']:g} h prévues.",
                           "source": "temps saisis / heures prévues de la phase"})
        elif r["planned_hours"] and r["spent_hours"] > 0.9 * r["planned_hours"] and r["status"] != "validee":
            alerts.append({"rule": "depassement_temps", "level": "action", "message": f"Phase {r['code']} : 90 % du temps prévu consommé ({r['spent_hours']:g} / {r['planned_hours']:g} h).",
                           "source": "temps saisis / heures prévues de la phase"})
        if r["end_date"] and r["status"] in ("a_venir", "en_cours") and r["end_date"] < (today + timedelta(days=14)).isoformat():
            late = r["end_date"] < today.isoformat()
            alerts.append({"rule": "echeance_contractuelle", "level": "urgent" if late else "action",
                           "message": f"Phase {r['code']} : échéance {'dépassée' if late else 'proche'} ({date.fromisoformat(r['end_date']):%d/%m/%Y}).",
                           "source": "dates de la phase de mission"})
    if fees_agency and internal + external > fees_agency:  # vrai même si une partie des heures n'est pas valorisée (minorant)
        alerts.append({"rule": "operation_deficitaire", "level": "urgent", "message": f"Coûts engagés ({_eur(fs.f2(internal + external))} €) supérieurs aux honoraires de l'agence ({_eur(fs.f2(fees_agency))} € HT).",
                       "source": "temps valorisés + coûts externes / contrat et avenants signés"})
    elif fees_agency and planned_cost_total is not None and planned_cost_total + external > fees_agency:
        alerts.append({"rule": "honoraires_insuffisants", "level": "action", "message": f"Coût prévisionnel ({_eur(fs.f2(planned_cost_total + external))} €) supérieur aux honoraires de l'agence ({_eur(fs.f2(fees_agency))} € HT).",
                       "source": "heures prévues × coût horaire moyen + coûts externes / contrat"})
    for i in fees["factures_en_retard"]:
        alerts.append({"rule": "facture_impayee", "level": "urgent", "message": f"Facture {i['number']} échue le {date.fromisoformat(i['due_date']):%d/%m/%Y} : reste {_eur(i['reste_ttc'])} € TTC.",
                       "source": f"facture {i['number']}"})
    for b in fees["facturation_en_retard"]:
        alerts.append({"rule": "retard_facturation", "level": "action", "message": f"Échéance « {b['label']} » prévue le {date.fromisoformat(b['planned_date']):%d/%m/%Y} non facturée ({_eur(b['amount_ht'])} € HT).",
                       "source": "échéancier de facturation"})
    return {"project_id": p.id, "project": f"{p.code} – {p.name}", "fees": fees, "phases": rows,
            "hours": {"planned": round(planned_hours, 2), "spent": round(sum(spent.values()), 2), "unpriced": round(unpriced, 2)},
            "costs": {"internal": fs.f2(internal) if internal_known else None, "internal_valued_part": fs.f2(internal), "internal_complete": internal_known,
                      "external": fs.f2(external), "planned_internal": fs.f2(planned_cost_total) if planned_cost_total is not None else None,
                      "average_rate_known": avg is not None},
            "margin": {"forecast": fs.f2(margin_forecast) if margin_forecast is not None else None, "realized_on_billed": fs.f2(margin_realized) if margin_realized is not None else None,
                       "rate_forecast_pct": round(float(margin_forecast / fees_agency * 100), 1) if (margin_forecast is not None and fees_agency) else None},
            "alerts": alerts,
            "notes": [n for n, cond in (("Aucun coût horaire renseigné : les coûts internes ne sont pas calculés (Paramètres › Coûts et rentabilité).", avg is None),
                                        (f"{round(unpriced, 1):g} h saisies sans coût horaire en vigueur à leur date : coût interne et marge non calculés "
                                         f"(part valorisée : {_eur(fs.f2(internal))} €).", unpriced > 0 and avg is not None),
                                        (f"{round(unpriced, 1):g} h saisies sans coût horaire : coût interne et marge non calculés.", unpriced > 0 and avg is None),
                                        ("Aucun contrat signé : honoraires de l'agence inconnus, marge non calculée.", not fees_agency)) if cond]}


@router.get("/projects/{pid}/economie")
def project_economie(pid: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    p = get_owned(db, Project, pid, user)
    if not can_see_economics(user, p):
        raise HTTPException(403, "Tableau économique réservé à l'équipe de l'opération et aux personnes habilitées (Coûts et rentabilité).")
    return project_economics(db, p)


@router.get("/economie/overview")
def agency_economie(user: User = Depends(require("read")), db: Session = Depends(get_db)):
    rows = []
    for p in scoped_query(db, Project, user).filter(Project.status != "archive").order_by(Project.code):
        if not can_see_economics(user, p):
            continue
        e = project_economics(db, p)
        rows.append({"project_id": p.id, "project": e["project"], "honoraires_agence_ht": e["fees"]["agence_ht"], "actuel_ht": e["fees"]["actuel_ht"],
                     "facture_ht": e["fees"]["facture_ht"], "encaisse_ttc": e["fees"]["encaisse_ttc"], "creances_ttc": e["fees"]["creances_ttc"],
                     "reste_a_facturer_ht": e["fees"]["reste_a_facturer_ht"], "heures_prevues": e["hours"]["planned"], "heures_saisies": e["hours"]["spent"],
                     "cout_interne": e["costs"]["internal"], "cout_externe": e["costs"]["external"], "marge_prev": e["margin"]["forecast"],
                     "marge_pct": e["margin"]["rate_forecast_pct"], "alertes": e["alerts"]})
    keys = ("honoraires_agence_ht", "facture_ht", "encaisse_ttc", "creances_ttc", "reste_a_facturer_ht", "heures_saisies", "cout_interne", "cout_externe")
    # un total dont une composante est inconnue est inconnu (jamais complété par des zéros) ; le nombre d'opérations
    # incomplètes est indiqué
    totals = {k: (None if any(r[k] is None for r in rows) else round(sum(r[k] for r in rows), 2)) for k in keys}
    totals["marge_prev"] = None if any(r["marge_prev"] is None for r in rows) else round(sum(r["marge_prev"] for r in rows), 2)
    totals["incomplets"] = {k: sum(1 for r in rows if r[k] is None) for k in ("cout_interne", "marge_prev")}
    team_alerts = []
    if user.role == "admin" or module_level(user, "temps") == "full":
        from .timesheets import workload

        for u in workload(None, None, user, db)["users"]:
            if u["overload"]:
                team_alerts.append({"rule": "surcharge_equipe", "level": "action", "project": None, "project_id": None,
                                    "message": f"{u['name']} : {u['planned_hours']:g} h prévues pour {u['capacity_hours']:g} h disponibles sur les 4 prochaines semaines ({u['load_pct']} %).",
                                    "source": "heures prévues des phases / capacité hebdomadaire et absences validées"})
    _daily_alerts(db, user, rows, len(team_alerts))
    return {"rows": rows, "totals": totals,
            "alerts": [a | {"project": r["project"], "project_id": r["project_id"]} for r in rows for a in r["alertes"]] + team_alerts}


def _daily_alerts(db: Session, user: User, rows: list, extra: int = 0) -> None:
    """Une notification regroupée par jour et par personne (comme les rappels de tâches)."""
    key = f"alertes_eco:{user.id}"
    today = date.today().isoformat()
    if (settings_store.get(db, user.agency_id, key) or {}).get("date") == today:
        return
    urgent = sum(1 for r in rows for a in r["alertes"] if a["level"] == "urgent")
    total = sum(len(r["alertes"]) for r in rows) + extra
    settings_store.put(db, user.agency_id, key, {"date": today})
    if total:
        notify(db, user.agency_id, {user.id}, kind="alertes_economiques", title=f"Pilotage : {total} alerte(s) économique(s), dont {urgent} urgente(s)",
               link="/pilotage-economique", level="urgent" if urgent else "action")
    db.commit()


@router.get("/projects/{pid}/economie/synthese")
def economic_synthesis(pid: str, user: User = Depends(require("read")), db: Session = Depends(get_db)):
    """Synthèse PROPOSÉE (règles, sans IA générative) : chaque phrase cite les données qui la fondent. À relire."""
    p = get_owned(db, Project, pid, user)
    if not can_see_economics(user, p):
        raise HTTPException(403, "Synthèse réservée à l'équipe de l'opération et aux personnes habilitées.")
    e = project_economics(db, p)
    f, h, c, m = e["fees"], e["hours"], e["costs"], e["margin"]
    lines = [f"# Synthèse économique – {e['project']}", "",
             f"- Honoraires contractuels actuels : {_eur(f['actuel_ht'])} € HT (initial {_eur(f['initial_ht'])} € + avenants {_eur(f['avenants_ht'])} €), "
             f"dont part de l'agence {_eur(f['agence_ht'])} € HT. *Source : contrat et avenants signés.*",
             f"- Facturé : {_eur(f['facture_ht'])} € HT ; encaissé : {_eur(f['encaisse_ttc'])} € TTC ; reste à facturer : {_eur(f['reste_a_facturer_ht'])} € HT ; "
             f"créances : {_eur(f['creances_ttc'])} € TTC. *Source : factures et encaissements.*",
             f"- Temps : {h['spent']:g} h saisies pour {h['planned']:g} h prévues. *Source : temps saisis, heures prévues des phases.*",
             (f"- Coûts : interne {_eur(c['internal'])} €" if c["internal"] is not None else f"- Coûts : interne non calculé (part valorisée {_eur(c['internal_valued_part'])} €)") +
             f", externe {_eur(c['external'])} €" +
             (f" ; marge prévisionnelle {_eur(m['forecast'])} € ({m['rate_forecast_pct']:g} %)." if m["forecast"] is not None and m["rate_forecast_pct"] is not None else "."),
             ""]
    if e["alerts"]:
        lines += ["## Points d'attention", ""] + [f"- {a['message']} *Source : {a['source']}.*" for a in e["alerts"]] + [""]
    lines += e["notes"] and ["## Limites", ""] + [f"- {n}" for n in e["notes"]] + [""] or []
    lines.append("_Synthèse proposée à partir des données de l'application : à relire avant toute diffusion._")
    return {"text": "\n".join(lines), "alerts": e["alerts"]}
