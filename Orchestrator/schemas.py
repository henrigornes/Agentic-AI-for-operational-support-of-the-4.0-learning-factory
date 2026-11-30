from typing import Any, Literal
from pydantic import BaseModel, Field


class NluResult(BaseModel):
    intention: Literal["SUIVI", "DIAGNOSTIC", "HORS_PERIMETRE"]
    poste_ids: list[str] = Field(default_factory=lambda: ["ALL"])
    famille: str | None = None
    confiance: float = 1.0


class AlerteSeuil(BaseModel):
    kpi: str
    valeur: float
    seuil: float
    condition: str
    gravite: Literal["WARNING", "CRITICAL"] = "WARNING"


class EtatPoste(BaseModel):
    poste_id: str
    nom: str
    famille: str
    statut: Literal["EN_MARCHE", "ARRET", "ALERTE", "MAINTENANCE"]
    kpis: dict[str, Any]
    alertes: list[AlerteSeuil] = Field(default_factory=list)


class ReponseSuivi(BaseModel):
    cible_label: str
    postes: list[EtatPoste]
    postes_inconnus: list[str] = Field(default_factory=list)
    synthese_globale: str


class ChatRequest(BaseModel):
    message: str
    thread_id: str | None = None


class ChatResponse(BaseModel):
    thread_id: str
    intention: str | None = None
    poste_ids: list[str] = Field(default_factory=list)
    famille: str | None = None
    reponse: str
    donnees_suivi: ReponseSuivi | None = None
    trace: list[str] = Field(default_factory=list)
