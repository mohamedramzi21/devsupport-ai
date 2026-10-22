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
| 0 | Audit, plan, squelette, config | terminé |
| 1 | Schémas de données, flux, critères d'acceptation | à faire |
| 2 | RAG minimal testé | génération structurée Ollama ajoutée ; calibration du seuil encore requise |
| 3 | API, persistance, Streamlit, incidents | API, SQLite incidents et interface Streamlit MVP implémentés et lancés localement |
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

## 9. Avancement Phase 2 (2026-10-20)

### Réalisé dans ce dépôt

- Extraction Markdown, TXT et logs avec encodage tolérant, PDF avec numéro de page ; formats inconnus rejetés.
- Trois stratégies de chunking (`fixed`, `recursive`, `section`), taille/chevauchement configurables,
  titres Markdown et pages conservés ; déduplication sur le hash SHA-256 du contenu.
- Index vectoriel Qdrant local ou serveur, embedding lexical déterministe pour les tests hors ligne,
  adaptateur Sentence Transformers optionnel.
- Recherche BM25Plus (codes exacts) + recherche vectorielle et fusion RRF pondérée configurable.
- Façade d'ingestion qui contrôle les extensions et la taille maximale ; réponse structurée avec
  citations provenant uniquement des résultats récupérés et abstention si aucun résultat pertinent.
- Client Ollama configurable (modèle, URL, délai) ; le prompt traite les passages comme des données
  non fiables. Le schéma de sortie est validé, les identifiants de citation inconnus sont rejetés et
  les sources/pages sont résolues depuis les passages retrouvés, jamais depuis le texte du modèle.
- En cas d'erreur ou de délai dépassé, le pipeline conserve les éléments récupérés, omet les
  hypothèses du modèle et signale une incertitude élevée.
- Tests portant sur extraction PDF/texte, formats rejetés, chunking, pages/titres, déduplication,
  recherche du code SQLSTATE exact, citations, abstention vide et limites d'upload.

### Résultats effectivement vérifiés

- `python -m pytest -q` : 24 tests passés, appels LLM simulés et routes API/incidents exercées hors réseau.
- `python -m mypy app` : sans erreur.
- `python -m ruff format --check app tests` : sans changement requis.
- `python -m ruff check app tests` : sans erreur.

### Limites restantes avant validation complète de la phase

- `relevance_threshold` sert de seuil de similarité vectorielle ; il doit être calibré sur un corpus
  et la politique d'abstention doit être évaluée avant une validation de production.
- Ollama n'est pas installé dans l'environnement d'audit ; le client est couvert par des tests
  simulés, mais son appel à un modèle réel et la qualité de génération restent à valider localement.
- Le chunker fixe respecte le chevauchement de caractères ; le chunker récursif/section s'appuie sur
  `RecursiveCharacterTextSplitter`.
- La fusion RRF combine maintenant indépendamment les candidats lexicaux et vectoriels; un test de
  non-régression couvre les classements qui ne retournent pas les mêmes chunks.
- Les résultats de recherche éliminent les chunks de contenu identique avant de construire le contexte;
  l'upload retourne le document existant lorsqu'un fichier de même contenu est envoyé à nouveau.
- Sans génération LLM, la réponse indique explicitement que les extraits ne constituent pas une
  synthèse et s'abstient au lieu de présenter des passages bruts comme réponse générée.
- L'index BM25 et les métadonnées documentaires sont en mémoire dans cette phase ; persistance et API
  relèvent de la phase 3.
- Seul un fichier PDF synthétique d'une page a été testé ; les tableaux et mises en page complexes
  peuvent être imparfaitement extraits par PyMuPDF.

### Commandes de vérification

```powershell
python -m pytest -q
python -m ruff check app tests
python -m ruff format --check app tests
python -m mypy app
```

## 10. Démarrage de la Phase 3 : API REST

- Application FastAPI exposée sous `/api/v1`, documentation OpenAPI sous `/docs`.
- `GET /health`, `GET/POST/DELETE /documents` et `POST /search`.
- Import et suppression protégés par `X-Admin-API-Key`, extensions et taille contrôlées,
  identifiants générés côté serveur, et suppression limitée au répertoire d'upload.
- Les fichiers importés persistent sous `data/raw`; l'API les réindexe au démarrage. L'index Qdrant
  reste en mémoire et est reconstruit depuis les fichiers; les incidents et métadonnées relationnelles
  sont enregistrés dans SQLite (`DATABASE_URL`). Le schéma est créé au démarrage via SQLAlchemy;
  les migrations Alembic et PostgreSQL restent à raccorder.
- Routes incidents : création, historique, consultation, analyse RAG, statut confirmé/rejeté/non
  résolu et retour de pertinence de 1 à 5.
- Interface Streamlit en français : accueil, gestion documentaire, recherche, création d'incident et
  historique avec citations et retour utilisateur. Streamlit 1.66.0 a été installé dans `.venv` et
  son serveur a démarré sur le port 8501. `.streamlit/config.toml` limite l'écoute à `127.0.0.1`.
- Installation UI : `python -m pip install -e ".[ui]"`; lancement :
  `python -m streamlit run frontend/streamlit_app.py`.
- Le serveur de développement doit rester lié à `127.0.0.1`. Lancer avec
  `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`.
- Routes API testées : état, réponse structurée avec source, refus sans jeton et cycle d'import,
  liste et suppression avec jeton.
- Pages d'évaluation et de monitoring, récupération d'incidents similaires, migrations Alembic et
  vérification visuelle dans un navigateur restent à réaliser.
