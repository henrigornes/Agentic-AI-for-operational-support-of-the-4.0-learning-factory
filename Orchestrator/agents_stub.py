"""Agent Suivi SIMULÉ (aucun service, aucune BDD).

Point de remplacement unique : quand le vrai Agent Suivi existe, réécrire uniquement
`get_etat_poste` (appel httpx POST /suivi/etat) en gardant la même signature.
"""
from datetime import datetime, timezone

from schemas import Ecart, SuiviResponse

_KPIS = {
    "P01": {"trs_pct": 82.5, "temps_cycle_s": 48.0, "taux_rebut_pct": 1.2},
    "P02": {"trs_pct": 91.0, "temps_cycle_s": 55.0, "taux_rebut_pct": 0.8},
}
_SEUILS = {
    "P01": {"trs_pct": ("min", 85.0), "temps_cycle_s": ("max", 45.0), "taux_rebut_pct": ("max", 2.0)},
    "P02": {"trs_pct": ("min", 85.0), "temps_cycle_s": ("max", 60.0), "taux_rebut_pct": ("max", 2.0)},
}


async def get_etat_poste(poste_id: str) -> SuiviResponse | None:
    """Retourne None si le poste est inconnu."""
    kpis = _KPIS.get(poste_id)
    if kpis is None:
        return None
    ecarts = [
        Ecart(kpi=k, valeur=kpis[k], seuil=seuil, sens=sens)
        for k, (sens, seuil) in _SEUILS[poste_id].items()
        if (sens == "min" and kpis[k] < seuil) or (sens == "max" and kpis[k] > seuil)
    ]
    return SuiviResponse(
        poste_id=poste_id,
        horodatage=datetime.now(timezone.utc),
        kpis=kpis,
        ecarts=ecarts,
        alerte=bool(ecarts),
    )
