# PJE 17 — Plateforme IA Agentique (Usine-École 4.0)

## Méthodologie de filtrage et d'interprétation du langage naturel (NLU de l'Orchestrateur)

> **Objectif du document :** Formaliser le passage d'une requête utilisateur en langage naturel libre vers un objet JSON structuré, typé et déterministe exploitable par l'Agent Orchestrateur (LangGraph) et les sous-agents métiers.

## 1. Problématique technique

Dans une architecture d'orchestration centralisée et déterministe (**FC3**), l'Agent Orchestrateur agit comme un **routeur logiciel**, non comme un résolveur. Sa fiabilité repose entièrement sur sa capacité à traduire une requête ambiguë d'atelier en une commande machine non ambiguë **avant** tout déclenchement d'agent.

Cette traduction couvre deux opérations distinctes :

1. **La classification d'intention (*Routing*) :** affecter la requête à une classe fermée :

   * `SUIVI` $\rightarrow$ consultation des KPIs et de l'état à l'instant $T$ (**FP1**).

   * `DIAGNOSTIC` $\rightarrow$ analyse d'anomalie, cause racine et enchaînement automatique vers les actions correctives (**FP2** $\rightarrow$ **FP3**).

   * `HORS_PERIMETRE` $\rightarrow$ rejet poli et redirection sans solliciter les agents métiers.

2. **L'extraction et normalisation d'entités (*Slot Filling*) :** identifier et standardiser l'identifiant du poste cible (`"presse 1"`, `"ligne 01"`, `"p1"` $\rightarrow$ `"P01"`), ou détecter son absence (`null`) afin de demander une clarification avant exécution.

### Limites des approches pures sur matériel contraint (CPU / 8 Go RAM)

* **Approche 100 % Regex / Mots-clés :** latence nulle ($< 1\text{ ms}$) et déterminisme total, mais fragile face aux formulations naturelles, aux fautes de frappe et aux négations (ex. *"Y a-t-il une panne sur P01 ?"* relève du `SUIVI`, alors que *"P01 est en panne"* relève du `DIAGNOSTIC`).

* **Approche 100 % LLM libre :** bonne compréhension sémantique, mais risque d'hallucination du format de sortie (JSON invalide ou intention inventée) et latence élevée sur processeur local (notamment si le mode de raisonnement interne *thinking* reste actif).

## 2. Architecture retenue : Pipeline NLU Hybride en Cascade

Pour concilier **déterminisme (FC3)**, **souveraineté 100 % locale (FC6)** et **latence maîtrisée** $\le 10\text{ s}$ **(FC7)**, le module NLU de l'Orchestrateur s'articule en un **entonnoir séquentiel à 3 étages**. Chaque étage ne sollicite le suivant qu'en cas d'ambiguïté résiduelle.

```
flowchart TD
    REQ["Requête utilisateur (texte libre)"] --> E0["Étape 0 : Normalisation déterministe<br/>(Table d'alias config.yaml : 'presse 1' -> 'P01')"]
    E0 --> E1{"Étape 1 : Fast-Path Regex<br/>Pattern explicite sans ambiguïté ?"}
    
    E1 -- "Oui (ex: 'état P01')" --> OUT["Sortie JSON Pydantic<br/>{intention, poste_id, trace}"]
    E1 -- "Non" --> E2{"Étape 2 : Filtre Sémantique<br/>(Embeddings nomic-embed-text + Cosinus)"}
    
    E2 -- "Score < 0.45 (Hors sujet)" --> OUT_HP["Intention = HORS_PERIMETRE<br/>(Rejet en ~30 ms)"]
    E2 -- "Score > 0.78 + poste_id connu" --> OUT
    E2 -- "Ambiguïté ou poste_id manquant" --> E3["Étape 3 : Arbitrage LLM Contraint<br/>(Ollama + Grammaire JSON Pydantic + think=False)"]
    
    E3 --> OUT

```

## 3. Détail des étapes de filtrage

### Étape 0 — Normalisation et résolution d'alias (`~0 ms`)

Avant toute analyse sémantique, un pré-traitement Python applique une table de correspondance issue du fichier `config.yaml` :

* Harmonisation de la casse et de la ponctuation.

* Substitution des désignations terrain vers les identifiants normalisés du système :

  * `"poste 1"`, `"presse n°1"`, `"cellule 01"`, `"p1"` $\rightarrow$ `P01`

  * `"poste 2"`, `"assemblage 2"`, `"p2"` $\rightarrow$ `P02`

### Étape 1 — Fast-Path Déterministe (`< 1 ms`)

Des expressions régulières strictes interceptent les requêtes directes et récurrentes des opérateurs (ex. `"état du poste P01"`, `"KPI P02"`, `"statut P01"`).

* **Avantage :** zéro appel au moteur d'inférence LLM pour les consultations de routine ; traçabilité immédiate (`trace: ["classify:fast_path"]`).

### Étape 2 — Routeur Sémantique par Embeddings (`~15 à 40 ms`)

Cette étape réutilise le modèle d'embedding local déjà déployé pour le module RAG (`nomic-embed-text` via Ollama), sans surcoût mémoire :

1. Au démarrage de l'Orchestrateur, un jeu d'ancres (10 à 15 formulations types par intention) est vectorisé en mémoire.

2. À réception d'une requête, son vecteur est comparé par **similarité cosinus** aux centroïdes ou exemples de chaque intention :

   * **Rejet rapide (`score_max < 0.45`) :** les requêtes hors sujet sont écartées immédiatement vers la branche `redirect` sans mobiliser le LLM.

   * **Routage confiant (`score_max > 0.78` et marge** $> 0.15$ **avec la 2e intention) :** si un `poste_id` a déjà été extrait à l'étape 0, le routage est validé directement.

### Étape 3 — Arbitrage LLM avec Grammaire Contrainte (`~1,5 à 3 s`)

Ce niveau n'est déclenché que pour les requêtes complexes, implicites ou multi-clauses (ex. *"La cadence chute depuis ce matin sur la ligne d'assemblage, qu'est-ce qui se passe ?"*).

Pour garantir un comportement déterministe sur un modèle compact local (`qwen3:1.7b` ou `phi4-mini`), trois mécanismes sont imposés :

1. **Décodage contraint par schéma JSON (`Structured Outputs`) :** Ollama reçoit le schéma JSON généré par Pydantic (`format=NluExtraction.model_json_schema()`). Au niveau des logits, tout token violant la syntaxe JSON ou l'énumération `Intention` est masqué.

2. **Température nulle (`temperature=0.0`) :** élimine l'aléa d'échantillonnage.

3. **Désactivation du raisonnement interne (`think=False`) :** empêche les modèles de type Qwen3 de générer des tokens de réflexion interne invisibles avant le JSON, divisant la latence CPU par 4 à 6.

## 4. Contrat d'interface JSON (Schéma Pydantic)

La sortie de l'étape de filtrage est systématiquement validée par le modèle Pydantic suivant avant d'alimenter l'état du graphe LangGraph (`OrchState`) :

```
from enum import Enum
from pydantic import BaseModel, Field


class Intention(str, Enum):
    SUIVI = "SUIVI"
    DIAGNOSTIC = "DIAGNOSTIC"
    HORS_PERIMETRE = "HORS_PERIMETRE"


class NluExtraction(BaseModel):
    intention: Intention = Field(
        description="Classe d'intention déterministe de la requête."
    )
    poste_id: str | None = Field(
        default=None,
        description="Identifiant normalisé du poste (ex: P01, P02), ou null si non précisé.",
    )
    resume_besoin: str = Field(
        description="Reformulation technique concise (10 mots max) transmise aux sous-agents."
    )

```

### Gestion déterministe des cas limites dans LangGraph

* **`intention in {SUIVI, DIAGNOSTIC}` et `poste_id is None` :** l'Orchestrateur oriente vers le nœud `redirect` pour demander à l'utilisateur de préciser le poste concerné, évitant tout appel agent dans le vide.

* **Indisponibilité du LLM :** un bloc `try/except` bascule automatiquement sur un repli heuristique minimal afin de ne jamais bloquer l'interface conversationnelle.

## 5. Stratégie d'implémentation incrémentale (PoC $\rightarrow$ V1)

Afin de maîtriser la complexité de développement et valider rapidement la chaîne complète sur le matériel cible :

| Phase | Périmètre implémenté | Objectif de validation | 
| ----- | ----- | ----- | 
| **V0.1 (Actuelle)** | Regex + mots-clés (`graph.py`) | Valid`oste` | ation du squelette LangGraph et des contrats FastAPI/Pydantic. | 
| **V0.2 (MVP NLU)** | **Étape 0 (alias) + Étape 3 (Ollama Structured Outputs + `think=False`)** | Compréhension du langage naturel libre et extraction fiable de `p_id`. | 
| **V1.0 (Optimisée)** | Ajout de l'**Étape 1 (Fast-Path)** et de l'**Étape 2 (Semantic Router `nomic-embed-text`)** | Réduction de la latence moyenne sur CPU et traçabilité fine dans `agentops_log`. | 

## 6. Jeu de tests de recette NLU (Critères d'acceptation)

| Requête utilisateur | Intention attendue | `poste_id` attendu | Branche LangGraph | 
| ----- | ----- | ----- | ----- | 
| *"Donne-moi l'état du poste P01"* | `SUIVI` | `"P01"` | `call_suivi` $\rightarrow$ `consolidate` | 
| *"Est-ce qu'il y a une panne sur la presse 2 ?"* | `SUIVI` | `"P02"` | `call_suivi` $\rightarrow$ `consolidate` | 
| *"La presse 1 bloque encore et le temps de cycle explose"* | `DIAGNOSTIC` | `"P01"` | `call_diag` $\rightarrow$ `call_aac` $\rightarrow$ `consolidate` | 
| *"Pourquoi la machine s'est arrêtée ?"* | `DIAGNOSTIC` | `None` | `redirect` (demande précision poste) | 
| *"Quel temps fait-il aujourd'hui ?"* | `HORS_PERIMETRE` | `None` | `redirect` (hors périmètre) | 
