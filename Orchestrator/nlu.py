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
    """
    Retourne (poste_ids, famille) selon 3 niveaux de granularité :
    1. Postes explicites (ex: 'P03', 'poste 1 et 4')
    2. Famille de machines (ex: 'presse hydraulique d'emboutissage')
    3. Vue globale (['ALL'], None)
    """
    texte_norm = texte.lower()
    catalogue = get_catalogue_decouverte()
    postes = catalogue["postes"]
    familles = catalogue["familles"]

    # Niveau 1 : Détection d'identifiants explicites (P01, P1, poste 1, P99...)
    matches_ids = []
    for match in re.finditer(r"\b(?:poste\s*|p)0*(\d+)\b", texte_norm):
        pid = f"P{int(match.group(1)):02d}"
        if pid not in matches_ids:
            matches_ids.append(pid)

    if matches_ids:
        return matches_ids, None

    # Niveau 2 : Détection d'une famille de machines
    for fam_code, fam_info in familles.items():
        mots_cles = [fam_code.lower(), fam_info["label"].lower()] + [
            a.lower() for a in fam_info["alias"]
        ]
        if any(mot in texte_norm for mot in mots_cles):
            ids_famille = [pid for pid, p in postes.items() if p["famille"] == fam_code]
            return ids_famille, fam_code

    # Niveau 3 : Aucun filtre précis -> vue globale de l'atelier
    return ["ALL"], None


def _classifier_intention_llm(texte: str) -> str:
    """Appelle qwen3:1.7b via Ollama pour classifier l'intention en JSON strict."""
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
        content = data["message"]["content"]
        parsed = json.loads(content)
        intention = parsed.get("intention", "SUIVI")
        if intention in ("SUIVI", "DIAGNOSTIC", "HORS_PERIMETRE"):
            return intention
        return "SUIVI"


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

    # 1. Extraction déterministe des cibles (Postes / Famille / ALL)
    poste_ids, famille = resoudre_cibles(user_message)

    # 2. Classification de l'intention via Ollama (avec fallback instantané)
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