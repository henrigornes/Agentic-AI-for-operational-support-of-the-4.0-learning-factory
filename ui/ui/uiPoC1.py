import uuid
import streamlit as st
import urllib.request
import urllib.error
import json


# ==========================================
# 0. DEFINITION DES IDENTIFIANTS UNIQUE PAR CONVERSATION
# ==========================================

def create_new_conversations(title = None):
    conv_id = str(uuid.uuid4())[:8]
    index = len(st.session_state.get("conversations", {})) + 1
    st.session_state.conversations[conv_id] = {"title": title or f"Conversation {index}", "messages": []}
    return conv_id

if "conversations" not in st.session_state:
    st.session_state.conversations = {}
    st.session_state.active_conversation_id = create_new_conversations("Conversation 1")

if st.session_state.active_conversation_id not in st.session_state.conversations:
    st.session_state.active_conversation_id = next(iter(st.session_state.conversations.keys()))

# ==========================================
# 1. CONFIGURATION DE LA PAGE & DESIGN
# ==========================================
st.set_page_config(
    page_title="PJE 17 - Usine-Ecole 4.0",
    layout="wide"
)

# ==========================================
# 2. MODULE CONNEXION LLM (Isole pour modularite)
# ==========================================
ORCHESTRATOR_URL = "http://127.0.0.1:8001/chat"

def query_orchestrator(prompt: str, thread_id: str) -> dict:
    """Appelle l'API REST de l'Orchestrateur LangGraph."""
    payload = json.dumps({"thread_id": thread_id, "message": prompt}).encode("utf-8")
    req = urllib.request.Request(
        ORCHESTRATOR_URL,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError:
        return {
            "reponse": "Impossible de joindre l'Orchestrateur sur le port 8000. Vérifie qu'uvicorn tourne.",
            "trace": ["error:connection_refused"],
        }
    except Exception as e:
        return {
            "reponse": f"Erreur Orchestrateur : {e}",
            "trace": [f"error:{type(e).__name__}"],
        }

# ==========================================
# 3. INTERFACE UTILISATEUR (UI) - STREAMLIT
# ==========================================
active_conv = st.session_state.conversations[st.session_state.active_conversation_id]

st.title("PJE 17 — Plateforme IA Agentique (Proof of Concept V0.1)")
st.markdown("*Assistant d'aide au pilotage pour l'usine-école 4.0 (Point d'entrée unique)*")

# Barre latérale pour la configuration modulaire du PoC
with st.sidebar:
    st.header("Conversations")
    if st.button("Nouvelle Conversation", use_container_width=True):
        new_conv_id = create_new_conversations()
        st.session_state.active_conversation_id = new_conv_id
        st.rerun()
    for conv_id, conv_data in list(st.session_state.conversations.items()):
        is_active = conv_id == st.session_state.active_conversation_id
        icon = "🟢" if is_active else "⚪"
        label = f"{icon} {conv_data['title']}"
        col1, col2 = st.columns([0.8, 0.2], vertical_alignment="center")
        with col1:
            if st.button(label, key=f"conv_{conv_id}", use_container_width=True, type="primary" if is_active else "secondary"):
                st.session_state.active_conversation_id = conv_id
                st.rerun()
        with col2:
            if st.button("❌", key=f"del_{conv_id}", use_container_width=True):
                del st.session_state.conversations[conv_id]
                if not st.session_state.conversations:
                    new_conv_id = create_new_conversations("Conversation 1")
                    st.session_state.active_conversation_id = new_conv_id
                elif st.session_state.active_conversation_id == conv_id:
                    st.session_state.active_conversation_id = next(iter(st.session_state.conversations.keys()))
                st.rerun()
    st.divider()
    st.header("Paramètres du PoC")
    
    # Choix du modèle local
    selected_model = st.selectbox("Modèle Ollama (Open Weights)", ["llama3.2:3b", "qwen3:1.7b"], index=0)
    
    st.divider()
    
    # Zone pour tester des prompts système prédéfinis
    st.subheader("Scénarios de Test / Prompts")
    prompt_mode = st.radio("Mode d'interaction :",["Libre (Chat direct)"])
    

    if prompt_mode == "Libre (Chat direct)":
        system_prompt = "Tu es l'assistant général de l'usine-école 4.0."
        st.info("Mode Chat standard.")

    if st.button("Réinitialiser la conversation"):
        st.session_state.messages = []
        st.rerun()
active_conv = st.session_state.conversations[st.session_state.active_conversation_id]



for message in active_conv["messages"]:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])


# Entrée utilisateur (Point d'entrée unique conversationnel)
if user_input := st.chat_input("Posez votre question sur l'état d'un poste ou une anomalie..."):


    active_conv["messages"].append({"role": "user", "content": user_input})
    if active_conv["title"] == f"Conversation {len(st.session_state.conversations)}":
        
        active_conv["title"] = user_input[:30] + ("..." if len(user_input) > 30 else "")
    ###avancer 
    with st.chat_message("assistant"):
        with st.spinner("L'orchestrateur analyse votre demande..."):
            result = query_orchestrator(
                prompt=user_input,
                thread_id=st.session_state.active_conversation_id,
            )
            bot_response = result["reponse"]
            st.markdown(bot_response)

            # Affiche la trace de routage pour vérifier le NLU en direct
            if result.get("trace"):
                with st.expander("Trace Orchestrateur (NLU & Routage)"):
                    st.json({
                        "intention": result.get("intention"),
                        "famille": result.get("famille"),
                        "poste_ids": result.get("poste_ids"),
                        "trace": result.get("trace"),
                    })

    active_conv["messages"].append({"role": "assistant", "content": bot_response})
