from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.ingestion.chunking import chunk_document
from app.main import create_app
from app.retrieval.embeddings import HashEmbedder
from app.retrieval.search import HybridRetriever
from app.retrieval.store import QdrantVectorStore
from app.schemas.rag import Document, ExtractedPage
from app.services.rag_pipeline import RagPipeline


def _app():
    settings = Settings(_env_file=None, llm_provider="disabled", database_url="sqlite:///:memory:")
    embedder = HashEmbedder(128)
    retriever = HybridRetriever(embedder, QdrantVectorStore("api_test_chunks", 128))
    document = Document("doc", "postgres.log", "hash", (ExtractedPage("SQLSTATE 53300"),))
    retriever.index(chunk_document(document, size=100, overlap=10))
    return create_app(settings, RagPipeline(settings, retriever=retriever))


def test_health_route():
    with TestClient(_app()) as client:
        response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "upload_limit_mb": 20}


def test_search_route_returns_structured_answer_with_source():
    with TestClient(_app()) as client:
        response = client.post("/api/v1/search", json={"query": "SQLSTATE 53300"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["citations"][0]["source"] == "postgres.log"
    assert payload["abstained"] is True
    assert "aucun modèle de génération" in payload["summary"]


def test_document_write_routes_require_admin_key():
    with TestClient(_app()) as client:
        response = client.post(
            "/api/v1/documents", files={"file": ("runbook.md", b"# API", "text/markdown")}
        )
    assert response.status_code == 401


def test_admin_can_upload_list_and_delete_document():
    settings = Settings(
        _env_file=None,
        llm_provider="disabled",
        database_url="sqlite:///:memory:",
        upload_dir="data/api-test-uploads",
    )
    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    (upload_dir / ".gitkeep").write_text("", encoding="utf-8")
    app = create_app(settings, RagPipeline(settings, retriever=_app().state.pipeline.retriever))
    try:
        with TestClient(app) as client:
            uploaded = client.post(
                "/api/v1/documents",
                headers={"X-Admin-API-Key": settings.admin_api_key},
                files={"file": ("runbook.md", b"# Pool\nSQLSTATE 53300", "text/markdown")},
            )
            assert uploaded.status_code == 201
            document = uploaded.json()
            repeated = client.post(
                "/api/v1/documents",
                headers={"X-Admin-API-Key": settings.admin_api_key},
                files={"file": ("runbook.md", b"# Pool\nSQLSTATE 53300", "text/markdown")},
            )
            assert repeated.status_code == 200
            assert repeated.json()["document_id"] == document["document_id"]
            listed = client.get("/api/v1/documents").json()
            assert len(listed) == 1
            assert listed[0]["document_id"] == document["document_id"]
            deleted = client.delete(
                f"/api/v1/documents/{document['document_id']}",
                headers={"X-Admin-API-Key": settings.admin_api_key},
            )
            assert deleted.status_code == 204
            assert client.get("/api/v1/documents").json() == []
    finally:
        for uploaded_file in upload_dir.iterdir():
            uploaded_file.unlink()
        upload_dir.rmdir()


def test_incident_lifecycle_persists_analysis_status_and_feedback():
    with TestClient(_app()) as client:
        created = client.post(
            "/api/v1/incidents",
            json={
                "title": "Connexions PostgreSQL refusées",
                "description": "Le service API reçoit SQLSTATE 53300 depuis 10 minutes.",
                "service": "api",
                "severity": "high",
            },
        )
        assert created.status_code == 201
        incident_id = created.json()["id"]

        analyzed = client.post(f"/api/v1/incidents/{incident_id}/analyze")
        assert analyzed.status_code == 200
        assert analyzed.json()["analysis"]["abstained"] is True

        updated = client.patch(
            f"/api/v1/incidents/{incident_id}",
            json={"status": "confirmed", "feedback": 4},
        )
        assert updated.status_code == 200
        assert updated.json()["status"] == "confirmed"
        assert updated.json()["feedback"] == 4

        history = client.get("/api/v1/incidents")
        assert history.status_code == 200
        assert history.json()[0]["id"] == incident_id
