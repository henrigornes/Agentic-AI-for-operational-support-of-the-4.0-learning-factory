"""Module de filtrage NLU : transforme le langage naturel en intention typée (Pydantic)."""
import re
import ollama
from schemas import Intention, NluResult

POSTE_RE = re.compile(r"\bP(?:OSTE)?[\s_-]?(\d{1,2})\b", re.IGNORECASE)

SYSTEM_PROMPT_NLU = """Tu es le module de routage NLU d'une usine-école 4.0.
Analyse la demande de l'utilisateur et classe-la dans exactement une intention :
- SUIVI : demande de KPIs, TRS, temps de cycle, taux de rebut, statut ou état général d'un poste.
- DIAGNOSTIC : signalement de panne, arrêt machine, anomalie, dérive, bruit anormal, blocage ou recherche de cause racine.
- HORS_PERIMETRE : question générale sans rapport avec le suivi ou le diagnostic d'un poste de production.

Règles strictes pour poste_id :
- Normalise toujours sur 2 chiffres précédés de P (ex: "poste 1" -> "P01", "P2" -> "P02").
- Si aucun poste n'est identifiable dans la phrase, renvoie null.
"""

def _normalize_poste_id(raw: str | None) -> str | None:
    """Force systématiquement le format P01, P02... même si le LLM renvoie 'P2' ou 'poste 2'."""
    if not raw:
        return None
    m = re.search(r"(\d{1,2})", raw)
    return f"P{int(m.group(1)):02d}" if m else raw.strip().upper()


def _fallback_regex(message: str) -> tuple[NluResult, str]:
    """Repli déterministe si Ollama est indisponible ou trop lent."""
    m = POSTE_RE.search(message)
    poste_id = f"P{int(m.group(1)):02d}" if m else None
    low = message.lower()

    if any(k in low for k in ("diagnostic", "cause", "panne", "bloqué", "bloque", "arrêt", "anomalie", "pourquoi")):
        intention = Intention.DIAGNOSTIC
    elif poste_id or any(k in low for k in ("état", "etat", "kpi", "statut", "bilan", "suivi", "trs")):
        intention = Intention.SUIVI
    else:
        intention = Intention.HORS_PERIMETRE

    return (
        NluResult(intention=intention, poste_id=poste_id, reformulation=message[:60]),
        "nlu:fallback_regex",
    )


def analyze_intent(message: str, model_name: str = "qwen3:1.7b") -> tuple[NluResult, str]:
    """Filtre le langage naturel en NluResult validé par Pydantic."""
    # Extraction regex en filet de sécurité si le petit LLM rate un format évident
    m = POSTE_RE.search(message)
    poste_regex = f"P{int(m.group(1)):02d}" if m else None

    try:
        response = ollama.chat(
            model=model_name,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT_NLU},
                {"role": "user", "content": message},
            ],
            format=NluResult.model_json_schema(),
            options={"temperature": 0.0, "num_predict": 100},
            think=False,  # Désactive le raisonnement interne sur Qwen3 pour garder < 2s sur CPU
        )

        result = NluResult.model_validate_json(response["message"]["content"])
        result.poste_id = _normalize_poste_id(result.poste_id) or poste_regex

        return result, f"nlu:llm({result.intention.value})"

    except Exception as exc:
        fallback_res, _ = _fallback_regex(message)
        return fallback_res, f"nlu:fallback({type(exc).__name__})"