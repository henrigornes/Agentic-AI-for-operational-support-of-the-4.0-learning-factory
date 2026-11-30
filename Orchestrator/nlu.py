import json
import os
import re
import urllib.request
from agents_stub import get_catalogue_decouverte
from schemas import NluResult

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434/api/chat")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3:1.7b")

SYSTEM_PROMPT = """Tu es le module NLU d'un assistant industriel (usine-école 4.0).
Classe l'intention de l'opérateur parmi exactement ces 3 valeurs :
- "SUIVI" : demande de KPIs, TRS, état des machines, alertes, cadence, pression, rebuts, statut d'un poste ou d'une famille.
- "DIAGNOSTIC" : demande d'explication d'une panne, cause d'un arrêt, aide au dépannage, procédure de résolution.
- "HORS_PERIMETRE" : sujet sans rapport avec l'atelier ou la production.

Réponds UNIQUEMENT en JSON valide :
{"intention": "SUIVI" | "DIAGNOSTIC" | "HORS_PERIMETRE"}
"""


def resoudre_cibles(texte: str) -> tuple[list[str], str | None]:
    texte_norm = texte.lower()
    catalogue = get_catalogue_decouverte()
    postes = catalogue["postes"]
    familles = catalogue["familles"]

    matches_ids = []
    for match in re.finditer(r"\b(?:poste\s*|p)0*(\d+)\b", texte_norm):
        pid = f"P{int(match.group(1)):02d}"
        if pid not in matches_ids:
            matches_ids.append(pid)

    if matches_ids:
        return matches_ids, None

    for fam_code, fam_info in familles.items():
        mots_cles = [fam_code.lower(), fam_info["label"].lower()] + [
            a.lower() for a in fam_info["alias"]
        ]
        if any(mot in texte_norm for mot in mots_cles):
            ids_famille = [pid for pid, p in postes.items() if p["famille"] == fam_code]
            return ids_famille, fam_code

    return ["ALL"], None


def _classifier_intention_llm(texte: str) -> str:
    payload = {
        "model": OLLAMA_MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": texte},
        ],
        "format": "json",
        "think": False,
        "stream": False,
        "options": {"temperature": 0.0, "num_predict": 40},
    }
    req = urllib.request.Request(
        OLLAMA_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30.0) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        parsed = json.loads(data["message"]["content"])
        intention = parsed.get("intention", "SUIVI")
        return intention if intention in ("SUIVI", "DIAGNOSTIC", "HORS_PERIMETRE") else "SUIVI"


def _fallback_intention(texte: str) -> str:
    t = texte.lower()
    if any(m in t for m in ["panne", "arrêt", "arret", "bloque", "pourquoi", "diagnostic", "défaut", "defaut", "cause"]):
        return "DIAGNOSTIC"
    if any(m in t for m in ["kpi", "trs", "état", "etat", "statut", "pression", "cycle", "rebut", "poste", "presse", "sertissage", "usine", "atelier", "alerte"]):
        return "SUIVI"
    return "HORS_PERIMETRE"


def node_nlu(state: dict) -> dict:
    user_message = state.get("message", "") or state.get("input", "")
    trace = list(state.get("trace", []))

    poste_ids, famille = resoudre_cibles(user_message)

    try:
        intention = _classifier_intention_llm(user_message)
        confiance = 0.95
        trace.append(f"nlu:llm_ok({intention})")
    except Exception as e:
        intention = _fallback_intention(user_message)
        confiance = 0.65
        trace.append(f"nlu:fallback({type(e).__name__}->{intention})")

    nlu_result = NluResult(
        intention=intention,
        poste_ids=poste_ids,
        famille=famille,
        confiance=confiance,
    )

    return {
        "nlu": nlu_result.model_dump(),
        "trace": trace,
    }
