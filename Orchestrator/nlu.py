"""Module de filtrage NLU : s'adapte dynamiquement au catalogue des postes."""
import re
import ollama
from agents_stub import get_catalogue_postes
from schemas import Intention, NluResult

POSTE_RE = re.compile(r"\bP(?:OSTE)?[\s_-]?(\d{1,2})\b", re.IGNORECASE)
ALL_KEYWORDS = ("tous les postes", "toute la ligne", "toute l'usine", "chaque poste", "global", "ensemble des postes")


def _normalize_poste_id(raw: str | None) -> str | None:
    if not raw:
        return None
    clean = raw.strip().upper()
    if clean == "ALL":
        return "ALL"
    m = re.search(r"(\d{1,2})", clean)
    return f"P{int(m.group(1)):02d}" if m else clean


def _detect_poste_deterministe(message: str, catalogue: dict[str, dict]) -> str | None:
    """Détecte 'ALL', un ID explicite ('P2', 'poste 1') ou un alias métier du catalogue."""
    low = message.lower()
    if any(k in low for k in ALL_KEYWORDS):
        return "ALL"

    m = POSTE_RE.search(message)
    if m:
        return f"P{int(m.group(1)):02d}"

    # Recherche par alias métier triés du plus long au plus court
    alias_pairs = []
    for pid, meta in catalogue.items():
        for alias in meta.get("alias", []):
            alias_pairs.append((alias.lower(), pid))
    alias_pairs.sort(key=lambda x: len(x[0]), reverse=True)

    for alias, pid in alias_pairs:
        if alias in low:
            return pid
    return None


def _build_system_prompt(catalogue: dict[str, dict]) -> str:
    lignes_postes = [
        f"- {pid} ({meta['nom']}) : alias = {', '.join(meta.get('alias', []))}"
        for pid, meta in catalogue.items()
    ]
    catalogue_str = "\n".join(lignes_postes)

    return f"""Tu es le module de routage NLU d'une usine-école 4.0.
Classe la demande dans exactement une intention :
- SUIVI : demande de KPIs, TRS, temps de cycle, taux de rebut, statut ou état d'un ou plusieurs postes.
- DIAGNOSTIC : signalement de panne, arrêt machine, anomalie, dérive, bruit anormal ou recherche de cause racine.
- HORS_PERIMETRE : question générale sans rapport avec la production.

Postes enregistrés dans l'usine :
{catalogue_str}

Règles strictes pour poste_id :
- Renvoie l'ID exact sur 2 chiffres (ex: "P01", "P02") si un poste ou un de ses alias est visé.
- Renvoie "ALL" si l'utilisateur demande l'état global de la ligne, de l'usine ou de tous les postes.
- Renvoie null si aucun poste n'est identifiable."""


def _fallback_regex(message: str, catalogue: dict[str, dict]) -> tuple[NluResult, str]:
    poste_id = _detect_poste_deterministe(message, catalogue)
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
    catalogue = get_catalogue_postes()
    poste_det = _detect_poste_deterministe(message, catalogue)

    try:
        response = ollama.chat(
            model=model_name,
            messages=[
                {"role": "system", "content": _build_system_prompt(catalogue)},
                {"role": "user", "content": message},
            ],
            format=NluResult.model_json_schema(),
            options={"temperature": 0.0, "num_predict": 100},
            think=False,
        )
        result = NluResult.model_validate_json(response["message"]["content"])
        result.poste_id = _normalize_poste_id(result.poste_id) or poste_det

        return result, f"nlu:llm({result.intention.value})"

    except Exception as exc:
        fallback_res, _ = _fallback_regex(message, catalogue)
        return fallback_res, f"nlu:fallback({type(exc).__name__})"