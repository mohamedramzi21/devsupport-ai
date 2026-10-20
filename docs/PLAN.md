# DevSupport AI — Plan de réalisation (Phase 0)

Date de l'audit : 2026-10-20

## 1. Audit de l'environnement (résultats réels)

| Élément | Constat |
|---|---|
| Dépôt existant | Aucun fichier, pas de dépôt Git (dossier vide) |
| Python | 3.13.16, pip 24.0 |
| Git | 2.43.0 |
| Node | v22.22.0 |
| Docker | CLI 29.9.1 présent, **daemon injoignable** (pas de `/var/run/docker.sock`) |
| Ollama | **non installé** |
| Hugging Face (modèles d'embeddings) | **inaccessible** depuis cet environnement (HTTP 000) |
| Docker Hub | **inaccessible** depuis cet environnement |
| PyPI | accessible |
| Ressources | 2 CPU, 7,8 Go RAM |

### Conséquences sur la méthode

1. **Docker ne peut pas être exécuté ici.** Les fichiers Docker/Compose seront écrits mais leur
   exécution devra être vérifiée sur votre machine (commandes fournies à la Phase 7).
2. **Aucun modèle d'embeddings ni LLM réel n'est téléchargeable ici.** Les tests utilisent
   donc un `FakeEmbedder` déterministe et un `FakeLLM`. Les évaluations réelles avec
   `paraphrase-multilingual-MiniLM` / Ollama devront être lancées chez vous ; le script
   d'évaluation écrira les résultats réels avec configuration et date.
   Aucune métrique ne sera inventée.
3. **Qdrant** : `qdrant-client` offre un mode local (`:memory:` / fichier) qui permet de
   tester réellement la couche vectorielle sans serveur. Le serveur Qdrant reste utilisé en Compose.
4. **PostgreSQL** : tests unitaires sur SQLite via SQLAlchemy ; tests d'intégration
   PostgreSQL marqués `integration`, exécutés quand `DATABASE_URL` pointe vers un serveur.

## 2. Architecture retenue

Couches (dépendances dirigées vers le bas uniquement) :

```
Streamlit (frontend/)  ──HTTP──►  API FastAPI (app/api)
                                     │
                              Services (app/services)
                 ┌───────────────────┼────────────────────┐
         Ingestion (app/ingestion)  RAG (app/retrieval + app/generation)   Agents LangGraph (app/agents, Phase 5)
                 │                   │                    │
        Repositories (app/repositories)    Protocoles : Embedder, VectorStore, LLM
                 │                   │
          PostgreSQL / SQLite      Qdrant (serveur ou mode local)
```

Décisions clés :

- **Interfaces par `Protocol`** (`Embedder`, `VectorStore`, `LLMClient`, `Reranker`) : le code
  métier ne dépend d'aucun fournisseur ; les tests injectent des doubles.
- **Pipeline RAG déterministe d'abord** ; LangGraph uniquement en Phase 5.
- **Le contenu des documents est une donnée non fiable** : encadré dans le prompt par des
  délimiteurs, jamais interprété comme instruction ; aucune exécution de commande issue du LLM.
- **Citations vérifiées par code** : une citation n'est acceptée que si son `chunk_id` figure
  dans les chunks réellement récupérés (fonction Python, pas un agent).
- **Observabilité optionnelle** : OpenTelemetry avec no-op si Phoenix est absent.

## 3. Dépendances

**Indispensables (MVP)** : fastapi, uvicorn, pydantic, pydantic-settings, sqlalchemy, alembic,
pymupdf, langchain-text-splitters, qdrant-client, rank-bm25, httpx.

**Optionnelles (extras `pyproject.toml`)** :

| Extra | Contenu | Phase |
|---|---|---|
| `ml` | sentence-transformers | 2 (réel), tests avec fake |
| `ui` | streamlit | 3 |
| `agents` | langgraph | 5 |
| `eval` | ragas | 4 |
| `obs` | opentelemetry-sdk, arize-phoenix-otel | 6 |
| `dev` | pytest, pytest-cov, ruff, mypy | toutes |

Versions de référence disponibles sur PyPI le 2026-10-20 : fastapi 0.155, pydantic 2.14,
sqlalchemy 2.1, alembic 1.20, pymupdf 2.0, langchain-text-splitters 1.1, sentence-transformers 6.1,
qdrant-client 1.19, langgraph 1.2, streamlit 1.66, ragas 0.4, pytest 9.1, ruff 0.17, mypy 2.4.
Les bornes exactes seront figées après installation et tests réussis.

## 4. Arborescence

```
devsupport-ai/
├── app/
│   ├── api/            routes FastAPI (documents, search, incidents, health)
│   ├── core/           config, logging, sécurité, erreurs
│   ├── models/         modèles SQLAlchemy
│   ├── schemas/        schémas Pydantic (Chunk, Document, Answer…)
│   ├── repositories/   accès aux données
│   ├── services/       logique métier
│   ├── ingestion/      extracteurs, chunkers, déduplication
│   ├── retrieval/      embedder, vector store, BM25, fusion, reranker
│   ├── generation/     prompts, client LLM, validation des citations
│   ├── agents/         LangGraph (Phase 5)
│   ├── evaluation/     métriques, jeux de données, runner
│   ├── observability/  OpenTelemetry, masquage
│   └── main.py
├── frontend/           Streamlit
├── data/{raw,processed,synthetic}/
├── scripts/            ingest, compare_chunking, run_eval
├── tests/{unit,integration,retrieval,evaluation,e2e}/
├── alembic/  docker/  docs/  .github/workflows/
├── .env.example  .gitignore  Dockerfile  compose.yaml  pyproject.toml  README.md
```

Aucun écart par rapport à la structure proposée.

## 5. Critères de réussite du MVP (Phase 2)

Le MVP est atteint lorsque, **vérifié par des tests exécutés** :

1. Ingestion d'un fichier Markdown, TXT, log et PDF avec extraction du texte (et des pages pour le PDF).
2. Trois stratégies de chunking disponibles, métadonnées (`page_number`, `section_title`) conservées.
3. Déduplication par `content_hash`.
4. Recherche BM25 retrouvant un code d'erreur exact (ex. `SQLSTATE 53300`, `502`).
5. Recherche vectorielle via Qdrant (mode local) et fusion hybride configurable (RRF).
6. Réponse structurée (faits / hypothèses / vérifications / sources / informations manquantes /
   incertitude) avec citations toutes présentes dans les chunks récupérés.
7. Abstention explicite quand rien ne dépasse le seuil de pertinence.
8. Suite `pytest` verte sans réseau ; `ruff` sans erreur.

## 6. Hypothèses (modifiables)

- Langue des documents : français et anglais.
- LLM par défaut : Ollama (`OLLAMA_BASE_URL=http://localhost:11434`), modèle configurable.
- Embeddings par défaut : `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`.
- Authentification : jeton d'administration unique via variable d'environnement (`ADMIN_API_KEY`).
- Application liée à `127.0.0.1` par défaut.

## 7. Plan par phases

| Phase | Contenu | État |
|---|---|---|
| 0 | Audit, plan, squelette, config | en cours |
| 1 | Schémas de données, flux, critères d'acceptation | à faire |
| 2 | RAG minimal testé | à faire |
| 3 | API, persistance, Streamlit, incidents | à faire |
| 4 | Jeu de 50 incidents, métriques, comparaisons réelles | à faire |
| 5 | LangGraph | à faire |
| 6 | OpenTelemetry/Phoenix, sécurité | à faire |
| 7 | Docker, CI, README | à faire |

## 8. Constats techniques de la Phase 0 (vérifiés par exécution)

- `pytest` : 4 tests passés ; `ruff check`, `ruff format --check` et `mypy app` sans erreur.
- Qdrant en mode local (`:memory:`) : insertion et recherche cosinus fonctionnelles.
- **Piège BM25** : `BM25Okapi` de `rank-bm25` renvoie un score **0,0** pour un code exact (`"502"`)
  sur un corpus de 2 documents (IDF nul quand le terme apparaît dans la moitié du corpus).
  Pour retrouver les codes d'erreur de façon fiable, la Phase 2 utilisera `BM25Plus`
  ou une implémentation propre avec IDF borné, et un test de non-régression dédié.
- Importer PyMuPDF avec `import pymupdf` (l'alias `fitz` est déprécié).
