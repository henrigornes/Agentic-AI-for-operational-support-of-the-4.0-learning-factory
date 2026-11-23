"""Graphe LangGraph déterministe : classify -> (call_suivi -> consolidate | redirect)."""
import operator
import re
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from agents_stub import get_etat_poste
from schemas import Intention

POSTE_RE = re.compile(r"\bP(?:OSTE)?[\s_-]?(\d{1,2})\b", re.IGNORECASE)
MOTS_DIAG = ("diagnostic", "cause", "panne", "pourquoi")
MOTS_SUIVI = ("état", "etat", "kpi", "statut", "bilan", "suivi", "trs")


class OrchState(TypedDict, total=False):
    message: str
    intention: str
    poste_id: str | None
    suivi: dict | None
    reponse: str
    trace: Annotated[list[str], operator.add]


def classify(state: OrchState) -> dict:
    """NLU déterministe. Évolution : appel Ollama + sortie JSON contrainte par un schéma Pydantic."""
    msg = state["message"]
    m = POSTE_RE.search(msg)
    poste_id = f"P{int(m.group(1)):02d}" if m else None
    low = msg.lower()
    if any(k in low for k in MOTS_DIAG):
        intention = Intention.DIAGNOSTIC
    elif poste_id or any(k in low for k in MOTS_SUIVI):
        intention = Intention.SUIVI
    else:
        intention = Intention.HORS_PERIMETRE
    return {"intention": intention.value, "poste_id": poste_id, "trace": [f"classify:{intention.value}"]}


def route(state: OrchState) -> str:
    if state["intention"] == Intention.SUIVI.value and state.get("poste_id"):
        return "call_suivi"
    return "redirect"


async def call_suivi(state: OrchState) -> dict:
    suivi = await get_etat_poste(state["poste_id"])
    if suivi is None:
        return {"reponse": f"Poste inconnu : {state['poste_id']}.", "trace": ["call_suivi:poste_inconnu"]}
    return {"suivi": suivi.model_dump(mode="json"), "trace": ["call_suivi:ok"]}


def consolidate(state: OrchState) -> dict:
    s = state.get("suivi")
    if not s:
        return {"trace": ["consolidate:erreur"]}
    kpis = ", ".join(f"{k}={v}" for k, v in s["kpis"].items())
    if s["alerte"]:
        ecarts = "; ".join(
            f"{e['kpi']}={e['valeur']} {'<' if e['sens'] == 'min' else '>'} seuil {e['seuil']}" for e in s["ecarts"]
        )
        texte = f"Poste {s['poste_id']} : {kpis}. Alerte, écarts : {ecarts}."
    else:
        texte = f"Poste {s['poste_id']} : {kpis}. Aucun écart de seuil."
    return {"reponse": texte, "trace": ["consolidate:ok"]}


def redirect(state: OrchState) -> dict:
    if state["intention"] == Intention.DIAGNOSTIC.value:
        texte = "Le diagnostic n'est pas encore branché (Agent Diagnostique à venir)."
    elif state["intention"] == Intention.SUIVI.value:
        texte = "Précisez le poste concerné (ex. : « état du poste P01 »)."
    else:
        texte = "Hors périmètre : je peux donner l'état d'un poste (ex. : « état du poste P01 »)."
    return {"reponse": texte, "trace": ["redirect"]}


builder = StateGraph(OrchState)
builder.add_node("classify", classify)
builder.add_node("call_suivi", call_suivi)
builder.add_node("consolidate", consolidate)
builder.add_node("redirect", redirect)
builder.add_edge(START, "classify")
builder.add_conditional_edges("classify", route, {"call_suivi": "call_suivi", "redirect": "redirect"})
builder.add_edge("call_suivi", "consolidate")
builder.add_edge("consolidate", END)
builder.add_edge("redirect", END)

graph = builder.compile()
