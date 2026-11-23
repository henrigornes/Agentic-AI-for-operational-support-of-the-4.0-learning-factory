# Orchestrateur seul (agents simulés, sans BDD)

```bash
pip install -r requirements.txt
uvicorn main:app --port 8000

curl -s localhost:8000/chat -H 'Content-Type: application/json' \
  -d '{"message": "Donne-moi l état du poste P01"}'
```

Pour brancher le vrai Agent Suivi : réécrire `get_etat_poste` dans `agents_stub.py` (même signature).
