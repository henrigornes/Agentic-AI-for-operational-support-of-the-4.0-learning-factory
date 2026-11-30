# Récapitulatif d'avancement détaillé — Orchestrateur IA Industriel (PJE 17)

## 1. Contexte et Objectif du PoC

Dans le cadre du projet **PJE 17 (Support opérationnel de l'usine-école 4.0)**, ce Proof of Concept (PoC) met en œuvre une architecture **agentique orchestrée** permettant aux opérateurs et responsables de production d'interroger l'état de l'atelier en langage naturel.

Le travail réalisé aujourd'hui a permis de faire évoluer l'orchestrateur d'un prototype statique (mono-poste codé en dur, sans détection de famille ni évaluation automatique des dérives) vers une architecture **modulaire, multi-postes, pilotée par un référentiel de seuils métiers et entièrement traçable**.

---

## 2. Architecture technique et Topologie réseau

Le système s'articule autour de trois briques découplées communiquant en local :

* **Frontend (`ui/ui/uiPoC1.py`) :** Interface conversationnelle développée avec **Streamlit**, exposée sur le port **`8502`**, qui transmet les requêtes utilisateur en JSON vers l'endpoint `http://127.0.0.1:8001/chat` et affiche la réponse consolidée ainsi que les traces d'exécution.
* **Backend API (`Orchestrator/main.py`) :** Serveur **FastAPI** piloté par **Uvicorn** sur le port **`8001`**, exposant l'endpoint `POST /chat` et validant strictement les entrées/sorties via Pydantic.
* **Moteur d'orchestration (`Orchestrator/graph.py`) :** Graphe d'états **LangGraph** (`StateGraph`) assurant le séquencement déterministe entre la compréhension du langage naturel (`nlu.py`), l'interrogation des agents métiers (`agents_stub.py`) et la consolidation des résultats.

```text
[Interface Streamlit :8502] (uiPoC1.py)
       │
       │  HTTP POST /chat  {"message": "...", "thread_id": "..."}
       ▼
[API FastAPI :8001] (main.py)
       │
       ▼
[Graphe LangGraph] (graph.py — OrchestratorState)
  │
  ├──► 1. Nœud `nlu` (nlu.py)
  │         ├── resoudre_cibles(message, catalogue) ──► poste_ids, famille
  │         └── classifier_intention(message) ────────► intention ("SUIVI" | "DIAGNOSTIC" | "HORS_PERIMETRE")
  │
  ├──► 2. Routage conditionnel `route_after_nlu(state)`
  │         ├── intention == "SUIVI" ───────────────► 3a. Nœud `call_suivi` (agents_stub.py)
  │         └── intention in {"DIAGNOSTIC", ...} ───► 3b. Nœud `redirect`
  │
  └──► 4. Nœud `consolidate` (node_consolidate)
            └── Agrégation des EtatPoste, synthèse globale et génération de ChatResponse
```

---

## 3. Détail précis des améliorations par fichier

### A. Contrats de données et Schémas Pydantic (`Orchestrator/schemas.py`)

Refonte des modèles de données pour supporter le retour d'une **liste variable de postes** et le détail granulaire des alertes :

1. **`ChatRequest` :**
   * `message: str` (requête brute de l'opérateur).
   * `thread_id: Optional[str] = "default"` (identifiant de session préparé pour la persistance multi-tours).
2. **`AlerteSeuil` :**
   * `kpi: str` — Identifiant technique du KPI en défaut (ex. : `"trs_pct"`, `"pression_bar"`, `"temps_cycle_s"`).
   * `valeur: float` — Valeur courante relevée sur l'équipement.
   * `seuil: float` — Seuil nominal défini dans le référentiel métier.
   * `operateur: Literal["<", ">"]` — Sens de violation du seuil (`<` pour un plancher minimal comme le TRS, `>` pour un plafond maximal comme la pression).
   * `gravite: Literal["WARNING", "CRITICAL"]` — Niveau de criticité calculé selon l'écart relatif au seuil.
3. **`EtatPoste` :**
   * `poste_id: str` (ex. : `"P01"`, `"P03"`, `"P04"`).
   * `nom: str` (libellé métier complet, ex. : `"Presse hydraulique d'emboutissage #2"`).
   * `famille: str` (famille technologique, ex. : `"EMBOUTISSAGE"`, `"SERTISSAGE"`).
   * `statut: Literal["EN_MARCHE", "ALERTE", "ARRET"]` — Calculé dynamiquement en fonction de la présence d'alertes actives.
   * `kpis: Dict[str, float]` — Dictionnaire clé/valeur des indicateurs mesurés.
   * `alertes: List[AlerteSeuil]` — Liste des violations de seuils détectées sur ce poste.
4. **`ReponseSuivi` :**
   * `postes: List[EtatPoste]` — Collection des états individuels des postes interrogés.
   * `nb_postes: int` — Nombre total de postes traités dans la requête.
   * `nb_alertes: int` — Cumul des alertes actives sur l'ensemble des postes retournés.
   * `synthese: str` — Résumé textuel consolidé prêt à être restitué.
5. **`ChatResponse` :**
   * `reponse: str` — Réponse finale formatée pour l'interface utilisateur.
   * `intention: str` — Intention détectée (`SUIVI`, `DIAGNOSTIC`, `HORS_PERIMETRE`).
   * `famille: Optional[str]` — Famille résolue si la requête ciblait un groupe de machines.
   * `poste_ids: Optional[List[str]]` — Liste exacte des identifiants de postes interrogés.
   * `donnees_suivi: Optional[ReponseSuivi]` — Charge utile structurée permettant à l'UI d'exploiter les données brutes.
   * `trace: List[str]` — Journal chronologique des étapes traversées dans le graphe LangGraph.

---

### B. Compréhension du Langage Naturel Hybride (`Orchestrator/nlu.py`)

Mise en place d'une extraction en deux temps séparant la **résolution d'entités industrielles** (déterministe, 100 % fiable) de la **classification d'intention** (LLM local avec fallback) :

1. **Normalisation et Résolution des cibles (`resoudre_cibles(message, catalogue)`) :**
   * **Nettoyage lexical :** Mise en minuscules, suppression des accents et normalisation des séparateurs (`#`, `-`, `_`) pour gérer les variations de saisie opérateur.
   * **Détection explicite de postes :** Expressions régulières capturant les motifs `p01`, `p1`, `poste 1`, `poste #03`, et normalisation systématique au format canonique `PXX` (`P01`, `P02`, `P03`, `P04`).
   * **Détection par famille d'équipements :** Table de correspondance sémantique associant les termes métiers aux familles du catalogue :
     * Mots-clés `{"emboutissage", "presse hydraulique", "presses hydrauliques", "presse d'emboutissage"}` $\rightarrow$ `famille = "EMBOUTISSAGE"` $\rightarrow$ résolution automatique vers `["P01", "P03", "P04"]`.
     * Mots-clés `{"sertissage", "presse a sertir", "sertisseuse"}` $\rightarrow$ `famille = "SERTISSAGE"` $\rightarrow$ résolution automatique vers `["P02"]`.
   * **Détection globale atelier :** Mots-clés `{"tout l'atelier", "tous les postes", "toutes les machines", "ligne complete", "global"}` $\rightarrow$ résolution sur l'intégralité des postes du catalogue (`["P01", "P02", "P03", "P04"]`).
2. **Classification d'intention (`classifier_intention(message)`) :**
   * Appel à l'API locale **Ollama** avec le modèle **`qwen3:1.7b`** (température `0.0` pour un comportement déterministe) afin de classer l'intention parmi `SUIVI`, `DIAGNOSTIC` ou `HORS_PERIMETRE`.
   * **Fallback lexical automatique :** En cas d'indisponibilité d'Ollama ou d'erreur de parsing JSON, bascule immédiate sur un moteur de règles par mots-clés (ex. : *"kpi"*, *"trs"*, *"etat"*, *"pression"* $\rightarrow$ `SUIVI` ; *"panne"*, *"pourquoi"*, *"cause"*, *"reparer"* $\rightarrow$ `DIAGNOSTIC`).

---

### C. Référentiel Atelier & Moteur d'Évaluation des Seuils (`Orchestrator/agents_stub.py`)

Transformation du bouchon de données statique en un service d'interrogation multi-postes doté d'une logique métier complète :

1. **Topologie de l'atelier modélisée :**
   * **`P01`** — *Presse hydraulique d'emboutissage #1* (`EMBOUTISSAGE`) — Fonctionnement nominal (`trs_pct: 91.2`, `pression_bar: 215.0`, `temps_cycle_s: 12.1`).
   * **`P02`** — *Presse de sertissage #1* (`SERTISSAGE`) — Fonctionnement nominal (`trs_pct: 89.5`, `force_sertissage_kn: 45.0`, `temps_cycle_s: 8.4`).
   * **`P03`** — *Presse hydraulique d'emboutissage #2* (`EMBOUTISSAGE`) — Dérive multi-paramètres simulée (`trs_pct: 76.4`, `pression_bar: 252.0`, `temps_cycle_s: 15.3`).
   * **`P04`** — *Presse hydraulique d'emboutissage #3* (`EMBOUTISSAGE`) — Fonctionnement nominal (`trs_pct: 88.0`, `pression_bar: 220.0`, `temps_cycle_s: 12.8`).
2. **Découverte dynamique (`get_catalogue_decouverte()`) :**
   * Fournit au module NLU la cartographie à jour des postes et de leurs familles sans dupliquer la configuration dans `nlu.py`.
3. **Moteur d'évaluation des règles métiers (`_evaluer_alertes(famille, kpis)`) :**
   * Compare chaque KPI mesuré aux seuils définis pour sa famille :
     * $\text{trs\_pct} < 85.0\,\%$ (alerte sous-performance).
     * $\text{pression\_bar} > 240.0\,\text{bar}$ (alerte surpression hydraulique).
     * $\text{temps\_cycle\_s} > 14.0\,\text{s}$ (alerte dérive cadence).
   * Calcule automatiquement la criticité (`CRITICAL` si l'écart dépasse $10\,\%$ du seuil, `WARNING` sinon) et force le `statut` du poste à **`ALERTE`** dès qu'au moins une anomalie est relevée.
4. **Point d'entrée unifié (`interroger_agent_suivi(poste_ids)`) :**
   * Accepte une liste d'identifiants de postes, exécute l'évaluation sur chacun d'eux et retourne un objet `ReponseSuivi` complet avec comptage des alertes actives.

---

### D. Orchestration LangGraph & Consolidation (`Orchestrator/graph.py` & `main.py`)

1. **État partagé typé (`OrchestratorState`) :**
   * Transporte `message`, `intention`, `poste_ids`, `famille`, `donnees_suivi`, `reponse` et `trace` d'un nœud à l'autre.
2. **Nœud `node_nlu` :**
   * Interroge le catalogue de découverte, résout les cibles (`poste_ids`, `famille`), classe l'intention et enregistre une trace explicite du type : `nlu:llm(SUIVI)|famille=EMBOUTISSAGE|postes=['P01', 'P03', 'P04']`.
3. **Nœud `node_call_suivi` :**
   * Appelle `interroger_agent_suivi(state["poste_ids"])` (avec repli sur tous les postes si aucun filtre explicite n'a été formulé) et journalise `agent:suivi(3_postes,1_alerte)`.
4. **Nœud `node_consolidate` :**
   * Génère une réponse structurée et directement exploitable par un opérateur :
     * En-tête de synthèse globale (nombre de postes contrôlés, nombre total d'alertes).
     * Bloc détaillé par poste avec badge de statut (`[EN_MARCHE]` / `[ALERTE]`), liste des KPIs et détail explicite des écarts constatés (`valeur vs seuil`).
5. **Configuration de développement stabilisée :**
   * Séparation stricte entre l'exécution source en mode `--reload` (ports `8001` pour FastAPI et `8502` pour Streamlit) et les artefacts compilés (`dist/`), accompagnée d'un guide de démarrage dédié (`DEV_SETUP.md`).

---

## 4. Validation fonctionnelle (Scénario de référence validé)

* **Entrée utilisateur :** `"donne moi les KPIs de Presse hydraulique d'emboutissage"`
* **Exécution interne :**
  * `intention` : `"SUIVI"`
  * `famille` : `"EMBOUTISSAGE"`
  * `poste_ids` : `["P01", "P03", "P04"]`
  * `trace` : `["nlu:llm(SUIVI)", "cibles:EMBOUTISSAGE->['P01', 'P03', 'P04']", "agent:suivi(3_postes)", "consolidate:ok(3_postes)"]`
* **Sortie restituée dans Streamlit :**
  ```text
  P01 (Presse hydraulique d'emboutissage #1) [EN_MARCHE] : trs_pct=91.2, pression_bar=215.0, temps_cycle_s=12.1. Aucun écart de seuil.
  P03 (Presse hydraulique d'emboutissage #2) [ALERTE] : trs_pct=76.4, pression_bar=252.0, temps_cycle_s=15.3.
  - ⚠️ Écarts détectés : trs_pct (76.4 vs seuil < 85.0), pression_bar (252.0 vs seuil > 240.0), temps_cycle_s (15.3 vs seuil > 14.0).
  P04 (Presse hydraulique d'emboutissage #3) [EN_MARCHE] : trs_pct=88.0, pression_bar=220.0, temps_cycle_s=12.8. Aucun écart de seuil.
  ```

---

## 5. Feuille de route technique (Prochaines étapes)

| Priorité | Brique technique | Détail d'implémentation prévu |
| :--- | :--- | :--- |
| **1** | **Agent Diagnostic (RAG / Qdrant)** | Remplacer le nœud `redirect` pour `intention == "DIAGNOSTIC"` par un agent interrogeant une base vectorielle **Qdrant** indexant les gammes de maintenance et arbres de défaillance (ex. : diagnostic des causes de surpression hydraulique $> 240\,\text{bar}$ sur `P03`). |
| **2** | **Connecteurs données temps réel** | Remplacer les valeurs simulées dans `agents_stub.py` par des requêtes vers les flux réels de l'usine-école (**Node-RED**, API **TULIP** ou base **InfluxDB/TimescaleDB**). |
| **3** | **Mémoire conversationnelle (`thread_id`)** | Brancher un `MemorySaver` (ou `SqliteSaver`) sur le `StateGraph` LangGraph afin de conserver `poste_ids` et `famille` d'un tour à l'autre pour les questions de suivi implicites (*"Pourquoi ce poste est-il en alerte ?"*). |
| **4** | **Rendu visuel structuré dans Streamlit** | Exploiter l'objet `donnees_suivi` retourné par `/chat` dans `uiPoC1.py` pour afficher des composants natifs (`st.metric`, badges d'alerte, tableaux comparatifs) en plus du texte consolidé. |