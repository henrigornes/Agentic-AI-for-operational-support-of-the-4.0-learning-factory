"""Graphe d'orchestration LangGraph (adaptatif N postes / N métriques)."""
from typing import TypedDict
from langgraph.graph import END, START, StateGraph
from agents_stub import get_catalogue_postes, get_etat_postes
from nlu import analyze_intent
from schemas import Intention, ReponseSuivi


class OrchestratorState(TypedDict):
    message: str
    intention: Intention
    poste_id: str | None
    donnees_suivi: ReponseSuivi | None
    reponse: str
    trace: list[str]


def node_nlu(state: OrchestratorState) -> dict:
    nlu_res, trace_nlu = analyze_intent(state["message"])
    return {
        "intention": nlu_res.intention,
        "poste_id": nlu_res.poste_id,
        "trace": state.get("trace", []) + [trace_nlu],
    }


def route_after_nlu(state: OrchestratorState) -> str:
    if state["intention"] == Intention.SUIVI and state["poste_id"]:
        return "call_suivi"
    return "redirect"


def node_call_suivi(state: OrchestratorState) -> dict:
    suivi = get_etat_postes(state["poste_id"])
    return {
        "donnees_suivi": suivi,
        "trace": state["trace"] + [f"agent:suivi({state['poste_id']})"],
    }


def node_consolidate(state: OrchestratorState) -> dict:
    suivi = state.get("donnees_suivi")
    if not suivi or not suivi.postes:
        postes_dispos = ", ".join(get_catalogue_postes().keys())
        return {
            "reponse": f"Poste inconnu : {state['poste_id']}. Postes disponibles : {postes_dispos}.",
            "trace": state["trace"] + ["consolidate:unknown_poste"],
        }

    blocs = []
    for p in suivi.postes:
        mesures_txt = ", ".join(f"{m.code}={m.valeur}{m.unite}" for m in p.mesures)
        alertes = [
            f"{m.code} ({m.valeur}{m.unite} vs seuil {'min ' + str(m.seuil_min) if m.seuil_min is not None and m.valeur < m.seuil_min else 'max ' + str(m.seuil_max)}{m.unite})"
            for m in p.mesures
            if m.en_alerte
        ]
        if alertes:
            blocs.append(f"**{p.poste_id} ({p.nom})** [{p.statut_global}] : {mesures_txt}.\n  - Écarts détectés : {', '.join(alertes)}.")
        else:
            blocs.append(f"**{p.poste_id} ({p.nom})** [{p.statut_global}] : {mesures_txt}. Aucun écart de seuil.")

    return {
        "reponse": "\n\n".join(blocs),
        "trace": state["trace"] + [f"consolidate:ok({len(suivi.postes)}_postes)"],
    }


def node_redirect(state: OrchestratorState) -> dict:
    postes_dispos = ", ".join(get_catalogue_postes().keys())
    if state["intention"] == Intention.HORS_PERIMETRE:
        msg = f"Demande hors périmètre. Je peux suivre les KPIs ou diagnostiquer un poste ({postes_dispos}, ou toute la ligne)."
    elif state["intention"] == Intention.DIAGNOSTIC:
        msg = f"Intention DIAGNOSTIC détectée pour {state['poste_id'] or 'un poste non précisé'} (Agent Diagnostique à brancher)."
    else:
        msg = f"Précisez le poste concerné ({postes_dispos}) ou demandez l'état de toute la ligne."

    return {
        "reponse": msg,
        "trace": state["trace"] + ["redirect"],
    }


builder = StateGraph(OrchestratorState)
builder.add_node("nlu", node_nlu)
builder.add_node("call_suivi", node_call_suivi)
builder.add_node("consolidate", node_consolidate)
builder.add_node("redirect", node_redirect)

builder.add_edge(START, "nlu")
builder.add_conditional_edges("nlu", route_after_nlu, {"call_suivi": "call_suivi", "redirect": "redirect"})
builder.add_edge("call_suivi", "consolidate")
builder.add_edge("consolidate", END)
builder.add_edge("redirect", END)

orchestrator_graph = builder.compile()