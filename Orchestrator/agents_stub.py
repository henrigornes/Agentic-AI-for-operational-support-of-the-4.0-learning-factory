from schemas import AlerteSeuil, EtatPoste, ReponseSuivi

# 1. Règles métier factorisées au niveau de chaque FAMILLE
_REGLES_FAMILLES = {
    "EMBOUTISSAGE": {
        "label": "Presses hydrauliques d'emboutissage",
        "alias": ["presse", "presses", "emboutissage", "hydraulique"],
        "seuils": {
            "trs_pct": ("<", 85.0, "WARNING"),
            "pression_bar": (">", 240.0, "CRITICAL"),
            "temps_cycle_s": (">", 14.0, "WARNING"),
        },
    },
    "SERTISSAGE": {
        "label": "Cellules de sertissage robotisées",
        "alias": ["sertissage", "sertisseuse", "robot"],
        "seuils": {
            "trs_pct": ("<", 88.0, "WARNING"),
            "taux_rebut_pct": (">", 2.0, "CRITICAL"),
        },
    },
}

# 2. Instances des postes (demain remplacé par l'appel TULIP / Shizen)
_USINE_DB = {
    "P01": {
        "nom": "Presse hydraulique d'emboutissage #1",
        "famille": "EMBOUTISSAGE",
        "statut": "EN_MARCHE",
        "kpis": {"trs_pct": 91.2, "pression_bar": 215.0, "temps_cycle_s": 12.1},
    },
    "P02": {
        "nom": "Cellule de sertissage robotisée #1",
        "famille": "SERTISSAGE",
        "statut": "EN_MARCHE",
        "kpis": {"trs_pct": 89.5, "taux_rebut_pct": 0.8},
    },
    "P03": {
        "nom": "Presse hydraulique d'emboutissage #2",
        "famille": "EMBOUTISSAGE",
        "statut": "ALERTE",
        "kpis": {"trs_pct": 76.4, "pression_bar": 252.0, "temps_cycle_s": 15.3},
    },
    "P04": {
        "nom": "Presse hydraulique d'emboutissage #3",
        "famille": "EMBOUTISSAGE",
        "statut": "EN_MARCHE",
        "kpis": {"trs_pct": 88.0, "pression_bar": 220.0, "temps_cycle_s": 12.8},
    },
}


def get_catalogue_decouverte() -> dict:
    """Expose la structure Familles + Postes au NLU pour la découverte automatique."""
    return {
        "familles": {
            fam: {"label": cfg["label"], "alias": cfg["alias"]}
            for fam, cfg in _REGLES_FAMILLES.items()
        },
        "postes": {
            pid: {"nom": data["nom"], "famille": data["famille"]}
            for pid, data in _USINE_DB.items()
        },
    }


def _evaluer_alertes(famille: str, kpis: dict) -> list[AlerteSeuil]:
    seuils = _REGLES_FAMILLES.get(famille, {}).get("seuils", {})
    alertes = []
    for kpi, (op, limite, gravite) in seuils.items():
        if kpi not in kpis:
            continue
        val = kpis[kpi]
        if (op == "<" and val < limite) or (op == ">" and val > limite):
            alertes.append(
                AlerteSeuil(
                    kpi=kpi,
                    valeur=val,
                    seuil=limite,
                    condition=f"{op} {limite}",
                    gravite=gravite,
                )
            )
    return alertes


def node_call_suivi(state: dict) -> dict:
    nlu = state["nlu"]
    poste_ids = nlu.get("poste_ids", ["ALL"])
    famille = nlu.get("famille")

    # Résolution des cibles : ALL -> Famille -> Liste d'IDs
    if poste_ids == ["ALL"] and not famille:
        cibles = list(_USINE_DB.keys())
        cible_label = f"Atelier complet ({len(cibles)} postes)"
    elif famille and famille in _REGLES_FAMILLES:
        cibles = [pid for pid, d in _USINE_DB.items() if d["famille"] == famille]
        cible_label = f"{_REGLES_FAMILLES[famille]['label']} ({len(cibles)} postes)"
    else:
        cibles = poste_ids
        cible_label = f"Sélection ({', '.join(cibles)})"

    etats: list[EtatPoste] = []
    inconnus: list[str] = []

    for pid in cibles:
        if pid not in _USINE_DB:
            inconnus.append(pid)
            continue
        raw = _USINE_DB[pid]
        alertes = _evaluer_alertes(raw["famille"], raw["kpis"])
        etats.append(
            EtatPoste(
                poste_id=pid,
                nom=raw["nom"],
                famille=raw["famille"],
                statut="ALERTE" if alertes else raw["statut"],
                kpis=raw["kpis"],
                alertes=alertes,
            )
        )

    nb_alertes = sum(len(p.alertes) for p in etats)
    synthese = f"{cible_label} : {len(etats)} poste(s) analysé(s), {nb_alertes} alerte(s) active(s)."

    reponse = ReponseSuivi(
        cible_label=cible_label,
        postes=etats,
        postes_inconnus=inconnus,
        synthese_globale=synthese,
    )
    return {"donnees_suivi": reponse.model_dump()}