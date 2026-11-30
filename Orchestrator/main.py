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
    nlu = out.get("nlu", {})
    return ChatResponse(
        thread_id=thread_id,
        intention=nlu.get("intention"),
        poste_ids=nlu.get("poste_ids", []),
        famille=nlu.get("famille"),
        reponse=out["reponse"],
        donnees_suivi=out.get("donnees_suivi"),
        trace=out.get("trace", []),
    )