"""Simulateur d'agents métier respectant le contrat schemas.py (remplaçable par tulip_adapter.py)."""
from schemas import EtatPoste, MesureKPI, ReponseSuivi

# Source de vérité simulée (demain : récupérée dynamiquement depuis l'API TULIP Tables)
_USINE_DB = {
    "P01": {
        "nom": "Presse hydraulique d'emboutissage",
        "alias": ["presse 1", "presse hydraulique", "emboutissage"],
        "mesures": [
            {"code": "trs_pct", "valeur": 82.5, "unite": "%", "seuil_min": 85.0},
            {"code": "temps_cycle_s", "valeur": 48.0, "unite": "s", "seuil_max": 45.0},
            {"code": "taux_rebut_pct", "valeur": 1.2, "unite": "%", "seuil_max": 1.0},
        ],
    },
    "P02": {
        "nom": "Cellule d'assemblage robotisée",
        "alias": ["cellule 2", "robot", "assemblage"],
        "mesures": [
            {"code": "trs_pct", "valeur": 91.0, "unite": "%", "seuil_min": 85.0},
            {"code": "temps_cycle_s", "valeur": 55.0, "unite": "s", "seuil_max": 60.0},
            {"code": "taux_rebut_pct", "valeur": 0.8, "unite": "%", "seuil_max": 2.0},
        ],
    },
}


def get_catalogue_postes() -> dict[str, dict]:
    """Expose dynamiquement les postes connus et leurs alias pour le NLU."""
    return {
        pid: {"nom": data["nom"], "alias": data.get("alias", [])}
        for pid, data in _USINE_DB.items()
    }


def _build_etat_poste(poste_id: str) -> EtatPoste:
    raw = _USINE_DB[poste_id]
    mesures_validees: list[MesureKPI] = []
    en_alerte_globale = False

    for m in raw["mesures"]:
        val = m["valeur"]
        s_min = m.get("seuil_min")
        s_max = m.get("seuil_max")
        alerte = (s_min is not None and val < s_min) or (s_max is not None and val > s_max)
        if alerte:
            en_alerte_globale = True

        mesures_validees.append(
            MesureKPI(
                code=m["code"],
                valeur=val,
                unite=m.get("unite", ""),
                seuil_min=s_min,
                seuil_max=s_max,
                en_alerte=alerte,
            )
        )

    return EtatPoste(
        poste_id=poste_id,
        nom=raw["nom"],
        statut_global="ALERTE" if en_alerte_globale else "OK",
        mesures=mesures_validees,
    )


def get_etat_postes(poste_id: str) -> ReponseSuivi | None:
    """Retourne un contrat ReponseSuivi pour un poste précis ('P01') ou toute la ligne ('ALL')."""
    if poste_id == "ALL":
        etats = [_build_etat_poste(pid) for pid in _USINE_DB]
        return ReponseSuivi(source="STUB", postes=etats)

    if poste_id not in _USINE_DB:
        return None

    return ReponseSuivi(source="STUB", postes=[_build_etat_poste(poste_id)])