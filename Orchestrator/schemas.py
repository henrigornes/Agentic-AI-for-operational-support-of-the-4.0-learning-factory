"""Contrats JSON centraux (Pydantic) de l'Orchestrateur PJE 17."""
from enum import Enum
from pydantic import BaseModel, Field


class Intention(str, Enum):
    SUIVI = "SUIVI"
    DIAGNOSTIC = "DIAGNOSTIC"
    HORS_PERIMETRE = "HORS_PERIMETRE"


class NluResult(BaseModel):
    intention: Intention
    poste_id: str | None = Field(
        default=None,
        description="Identifiant normalisé sur 2 chiffres (ex: P01, P02), 'ALL' pour toute la ligne/usine, ou null si absent.",
    )
    reformulation: str = Field(
        default="",
        description="Reformulation courte de la demande technique.",
    )


class MesureKPI(BaseModel):
    code: str
    valeur: float
    unite: str = ""
    seuil_min: float | None = None
    seuil_max: float | None = None
    en_alerte: bool = False


class EtatPoste(BaseModel):
    poste_id: str
    nom: str = ""
    statut_global: str  # "OK" | "ALERTE"
    mesures: list[MesureKPI] = Field(default_factory=list)


class ReponseSuivi(BaseModel):
    use_case: str = "SUIVI"
    source: str = "STUB"  # Deviendra "TULIP" / "SHIZEN" lors du branchement BDD
    postes: list[EtatPoste] = Field(default_factory=list)


class ChatRequest(BaseModel):
    thread_id: str = "default"
    message: str


class ChatResponse(BaseModel):
    thread_id: str
    intention: Intention
    poste_id: str | None
    reponse: str
    donnees_suivi: ReponseSuivi | None = None
    trace: list[str]