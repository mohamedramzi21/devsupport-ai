# DevSupport AI

Assistant local d'aide au diagnostic technique, limité au corpus documentaire que vous importez.
Les réponses distinguent les passages observés des hypothèses et conservent leurs références.

## Démarrage local

Depuis la racine du dépôt, dans PowerShell :

```powershell
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

L'API et sa documentation interactive sont disponibles sur `http://127.0.0.1:8000/docs`.
L'adresse d'écoute est limitée à la machine locale par défaut. Les fichiers importés sont conservés
dans `data/raw` et réindexés au démarrage. Qdrant fonctionne en mémoire dans ce MVP : l'index est
reconstruit à partir des fichiers conservés.

Ollama est optionnel pour démarrer. Pour activer la génération locale, installer Ollama, télécharger
le modèle configuré dans `.env` (par défaut `llama3.1:8b`, avec `ollama pull llama3.1:8b`), puis
lancer le serveur Ollama. En cas
d'indisponibilité, l'API retourne les passages trouvés sans inventer d'hypothèse et signale une
incertitude élevée. Aucune clé fournisseur n'est nécessaire pour Ollama.

Pour installer et démarrer l'interface Streamlit dans un second terminal :

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[ui]"
.\.venv\Scripts\python.exe -m streamlit run frontend/streamlit_app.py
```

Remplacer `ADMIN_API_KEY` dans `.env` par une valeur aléatoire avant d'utiliser les routes protégées.
Cette valeur est un jeton d'administration de l'application, pas une clé Ollama.

## Routes MVP

- `GET /api/v1/health` : état du service.
- `GET /api/v1/documents` : liste des fichiers importés.
- `POST /api/v1/documents` : importer un PDF, Markdown, TXT ou log (en-tête `X-Admin-API-Key`).
- `DELETE /api/v1/documents/{document_id}` : supprimer le document et ses vecteurs (même en-tête).
- `POST /api/v1/search` : rechercher des passages et obtenir une réponse diagnostique structurée.
- `POST /api/v1/incidents`, `GET /api/v1/incidents` : créer et consulter l'historique des incidents.
- `POST /api/v1/incidents/{id}/analyze` : lancer l'analyse; `PATCH /api/v1/incidents/{id}` : saisir le statut et un retour de pertinence.
- `GET /docs` : documentation OpenAPI interactive.

Exemple PowerShell pour importer un fichier :

```powershell
curl.exe -H "X-Admin-API-Key: change-me" -F "file=@runbook.md" http://127.0.0.1:8000/api/v1/documents
```

Exemple de recherche :

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/search `
  -ContentType 'application/json' -Body '{"query":"SQLSTATE 53300"}'
```

## Vérifications

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check app tests
.\.venv\Scripts\python.exe -m ruff format --check app tests
.\.venv\Scripts\python.exe -m mypy app
```

Les tests sont hors réseau et simulent le client LLM. Pour l'architecture, les hypothèses et les
limites connues, voir [docs/PLAN.md](docs/PLAN.md).
