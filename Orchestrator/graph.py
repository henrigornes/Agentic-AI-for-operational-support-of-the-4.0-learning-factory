"""Graphe d'orchestration LangGraph (hiérarchie Famille -> Postes)."""
from typing import Any, TypedDict
from langgraph.graph import END, START, StateGraph
from agents_stub import get_catalogue_decouverte, node_call_suivi
from nlu import node_nlu


class OrchestratorState(TypedDict):
    message: str
    nlu: dict[str, Any]
    donnees_suivi: dict[str, Any] | None
    reponse: str
    trace: list[str]


def route_after_nlu(state: OrchestratorState) -> str:
    nlu = state.get("nlu", {})
    if nlu.get("intention") == "SUIVI" and nlu.get("poste_ids"):
        return "call_suivi"
    return "redirect"


def node_consolidate(state: OrchestratorState) -> dict:
    suivi = state.get("donnees_suivi")
    nlu = state.get("nlu", {})
    trace = list(state.get("trace", []))

    if not suivi or not suivi.get("postes"):
        postes_dispos = ", ".join(get_catalogue_decouverte()["postes"].keys())
        cibles = ", ".join(nlu.get("poste_ids", []))
        return {
            "reponse": f"Poste inconnu : {cibles}. Postes disponibles : {postes_dispos}.",
            "trace": trace + ["consolidate:unknown_poste"],
        }

    blocs = [f"### {suivi['synthese_globale']}"]
    for p in suivi["postes"]:
        kpis_txt = ", ".join(f"{k}={v}" for k, v in p["kpis"].items())
        alertes = p.get("alertes", [])
        if alertes:
            alertes_txt = ", ".join(
                f"{a['kpi']} ({a['valeur']} vs seuil {a['condition']})" for a in alertes
            )
            blocs.append(
                f"**{p['poste_id']} ({p['nom']})** [{p['statut']}] : {kpis_txt}.\n"
                f"  - ⚠️ Écarts détectés : {alertes_txt}."
            )
        else:
            blocs.append(
                f"**{p['poste_id']} ({p['nom']})** [{p['statut']}] : {kpis_txt}. Aucun écart de seuil."
            )

    if suivi.get("postes_inconnus"):
        blocs.append(f"❓ Postes non reconnus : {', '.join(suivi['postes_inconnus'])}")

    return {
        "reponse": "\n\n".join(blocs),
        "trace": trace + [f"consolidate:ok({len(suivi['postes'])}_postes)"],
    }


def node_redirect(state: OrchestratorState) -> dict:
    nlu = state.get("nlu", {})
    intention = nlu.get("intention")
    cibles = ", ".join(nlu.get("poste_ids", [])) or "aucun poste précisé"
    catalogue = get_catalogue_decouverte()
    postes_dispos = ", ".join(catalogue["postes"].keys())
    familles_dispos = ", ".join(catalogue["familles"].keys())

    if intention == "HORS_PERIMETRE":
        msg = (
            f"Demande hors périmètre. Je peux suivre les KPIs ou diagnostiquer un poste "
            f"({postes_dispos}), une famille ({familles_dispos}), ou toute la ligne."
        )
    elif intention == "DIAGNOSTIC":
        msg = (
            f"Intention DIAGNOSTIC détectée pour {cibles} "
            f"(Agent Diagnostique Qdrant/RAG à brancher)."
        )
    else:
        msg = f"Précisez le poste ({postes_dispos}), la famille ({familles_dispos}) ou demandez l'état de l'atelier."

    return {
        "reponse": msg,
        "trace": list(state.get("trace", [])) + ["redirect"],
    }


builder = StateGraph(OrchestratorState)
builder.add_node("nlu", node_nlu)
builder.add_node("call_suivi", node_call_suivi)
builder.add_node("consolidate", node_consolidate)
builder.add_node("redirect", node_redirect)

builder.add_edge(START, "nlu")
builder.add_conditional_edges(
    "nlu",
    route_after_nlu,
    {"call_suivi": "call_suivi", "redirect": "redirect"},
)
builder.add_edge("call_suivi", "consolidate")
builder.add_edge("consolidate", END)
builder.add_edge("redirect", END)

orchestrator_graph = builder.compile()