"""Orchestrateur seul : API REST JSON (port 8000). Agents simulés, pas de BDD."""
from uuid import uuid4

from fastapi import FastAPI

from graph import orchestrator_graph as graph
from schemas import ChatRequest, ChatResponse

app = FastAPI(title="Orchestrateur (PoC)")


@app.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest) -> ChatResponse:
    thread_id = req.thread_id or str(uuid4())
    out = await graph.ainvoke(
        {"message": req.message, "trace": []},
        config={"configurable": {"thread_id": thread_id}},
    )
    return ChatResponse(
        thread_id=thread_id,
        intention=out["intention"],
        poste_id=out.get("poste_id"),
        reponse=out["reponse"],
        donnees_suivi=out.get("donnees_suivi"),
        trace=out.get("trace", []),
    )