"""Contrats JSON (Pydantic) : UI <-> Orchestrateur, et Orchestrateur <-> Agent Suivi."""
from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class Intention(str, Enum):
    SUIVI = "SUIVI"
    DIAGNOSTIC = "DIAGNOSTIC"          # stub : agent non branché
    HORS_PERIMETRE = "HORS_PERIMETRE"


# ---- Contrat Orchestrateur <-> Agent Suivi ----
class Ecart(BaseModel):
    kpi: str
    valeur: float
    seuil: float
    sens: Literal["min", "max"]


class SuiviResponse(BaseModel):
    poste_id: str
    horodatage: datetime
    kpis: dict[str, float]
    ecarts: list[Ecart]
    alerte: bool


# ---- Contrat UI <-> Orchestrateur ----
class ChatRequest(BaseModel):
    thread_id: str | None = None
    message: str = Field(min_length=1)


class ChatResponse(BaseModel):
    thread_id: str
    intention: Intention
    poste_id: str | None = None
    reponse: str
    suivi: SuiviResponse | None = None
    trace: list[str] = []

class NluResult(BaseModel):
    intention: Intention
    poste_id: str | None = Field(
        default=None,
        description="Identifiant normalisé au format P01, P02... ou null si aucun poste n'est mentionné.",
    )
    reformulation: str = Field(
        description="Résumé technique très court de la demande (10 mots maximum)."
    )

