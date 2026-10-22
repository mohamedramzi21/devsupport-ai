"""Routes REST du MVP."""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from collections.abc import Iterator
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    File,
    Header,
    HTTPException,
    Request,
    Response,
    UploadFile,
    status,
)
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.incident import Incident
from app.schemas.incidents import IncidentCreate, IncidentResponse, IncidentUpdate
from app.schemas.rag import DiagnosticAnswer
from app.services.rag_pipeline import RagPipeline

router = APIRouter()


class SearchRequest(BaseModel):
    query: str = Field(min_length=3, max_length=4000)


class DocumentInfo(BaseModel):
    document_id: str
    filename: str
    size_bytes: int


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def _pipeline(request: Request) -> RagPipeline:
    return request.app.state.pipeline


def _database(request: Request) -> Iterator[Session]:
    session = request.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


def _require_admin(
    settings: Annotated[Settings, Depends(_settings)],
    supplied_key: Annotated[str | None, Header(alias="X-Admin-API-Key")] = None,
) -> None:
    if not supplied_key or not hmac.compare_digest(supplied_key, settings.admin_api_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Clé d'administration invalide",
        )


@router.get("/health")
def health(settings: Annotated[Settings, Depends(_settings)]) -> dict[str, str | int]:
    return {"status": "ok", "upload_limit_mb": settings.max_upload_mb}


@router.get("/documents", response_model=list[DocumentInfo])
def list_documents(settings: Annotated[Settings, Depends(_settings)]) -> list[DocumentInfo]:
    upload_dir = Path(settings.upload_dir)
    if not upload_dir.exists():
        return []
    files = sorted(
        path
        for path in upload_dir.iterdir()
        if path.is_file() and path.suffix.lower().lstrip(".") in settings.allowed_extension_set
    )
    return [
        DocumentInfo(document_id=path.stem, filename=path.name, size_bytes=path.stat().st_size)
        for path in files
    ]


@router.post(
    "/documents",
    response_model=DocumentInfo,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(_require_admin)],
)
async def upload_document(
    file: Annotated[UploadFile, File()],
    settings: Annotated[Settings, Depends(_settings)],
    pipeline: Annotated[RagPipeline, Depends(_pipeline)],
    response: Response,
) -> DocumentInfo:
    original_name = Path(file.filename or "").name
    extension = Path(original_name).suffix.lower().lstrip(".")
    if extension not in settings.allowed_extension_set:
        raise HTTPException(status_code=415, detail="Format de fichier non pris en charge")
    content = await file.read(settings.max_upload_bytes + 1)
    if len(content) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="Fichier supérieur à la taille maximale")
    upload_dir = Path(settings.upload_dir).resolve()
    upload_dir.mkdir(parents=True, exist_ok=True)
    content_hash = hashlib.sha256(content).digest()
    for existing in upload_dir.iterdir():
        if existing.is_file() and existing.suffix.lower() == f".{extension}":
            if hashlib.sha256(existing.read_bytes()).digest() == content_hash:
                response.status_code = status.HTTP_200_OK
                return DocumentInfo(
                    document_id=existing.stem,
                    filename=existing.name,
                    size_bytes=existing.stat().st_size,
                )
    document_id = uuid.uuid4().hex
    destination = (upload_dir / f"{document_id}.{extension}").resolve()
    if destination.parent != upload_dir:
        raise HTTPException(status_code=400, detail="Chemin de fichier invalide")
    destination.write_bytes(content)
    try:
        pipeline.ingest(destination)
    except Exception as exc:
        destination.unlink(missing_ok=True)
        raise HTTPException(
            status_code=422, detail="Échec de l'extraction ou de l'indexation"
        ) from exc
    return DocumentInfo(document_id=document_id, filename=destination.name, size_bytes=len(content))


@router.delete(
    "/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(_require_admin)],
)
def delete_document(
    document_id: str,
    settings: Annotated[Settings, Depends(_settings)],
    pipeline: Annotated[RagPipeline, Depends(_pipeline)],
) -> None:
    if not document_id.isalnum() or len(document_id) != 32:
        raise HTTPException(status_code=404, detail="Document introuvable")
    upload_dir = Path(settings.upload_dir).resolve()
    matches = list(upload_dir.glob(f"{document_id}.*")) if upload_dir.exists() else []
    matches = [path for path in matches if path.parent.resolve() == upload_dir and path.is_file()]
    if len(matches) != 1:
        raise HTTPException(status_code=404, detail="Document introuvable")
    pipeline.retriever.delete_document(document_id)
    matches[0].unlink()


@router.post("/search", response_model=DiagnosticAnswer)
def search(
    body: SearchRequest,
    pipeline: Annotated[RagPipeline, Depends(_pipeline)],
) -> DiagnosticAnswer:
    return pipeline.ask(body.query)


def _incident_response(incident: Incident) -> IncidentResponse:
    analysis = json.loads(incident.analysis_json) if incident.analysis_json else None
    return IncidentResponse(
        id=incident.id,
        title=incident.title,
        description=incident.description,
        service=incident.service,
        severity=incident.severity,
        status=incident.status,
        feedback=incident.feedback,
        created_at=incident.created_at,
        analysis=analysis,
    )


@router.post("/incidents", response_model=IncidentResponse, status_code=status.HTTP_201_CREATED)
def create_incident(
    body: IncidentCreate,
    session: Annotated[Session, Depends(_database)],
) -> IncidentResponse:
    incident = Incident(id=uuid.uuid4().hex, **body.model_dump())
    session.add(incident)
    session.commit()
    session.refresh(incident)
    return _incident_response(incident)


@router.get("/incidents", response_model=list[IncidentResponse])
def list_incidents(session: Annotated[Session, Depends(_database)]) -> list[IncidentResponse]:
    incidents = session.query(Incident).order_by(Incident.created_at.desc()).all()
    return [_incident_response(incident) for incident in incidents]


@router.get("/incidents/{incident_id}", response_model=IncidentResponse)
def get_incident(
    incident_id: str,
    session: Annotated[Session, Depends(_database)],
) -> IncidentResponse:
    incident = session.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident introuvable")
    return _incident_response(incident)


@router.post("/incidents/{incident_id}/analyze", response_model=IncidentResponse)
def analyze_incident(
    incident_id: str,
    session: Annotated[Session, Depends(_database)],
    pipeline: Annotated[RagPipeline, Depends(_pipeline)],
) -> IncidentResponse:
    incident = session.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident introuvable")
    answer = pipeline.ask(incident.description)
    incident.analysis_json = json.dumps(asdict(answer), ensure_ascii=False)
    session.commit()
    session.refresh(incident)
    return _incident_response(incident)


@router.patch("/incidents/{incident_id}", response_model=IncidentResponse)
def update_incident(
    incident_id: str,
    body: IncidentUpdate,
    session: Annotated[Session, Depends(_database)],
) -> IncidentResponse:
    incident = session.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident introuvable")
    changes = {
        field: value
        for field, value in body.model_dump(exclude_unset=True).items()
        if value is not None
    }
    if not changes:
        raise HTTPException(status_code=422, detail="Indiquez un statut ou un retour de pertinence")
    for field, value in changes.items():
        setattr(incident, field, value)
    session.commit()
    session.refresh(incident)
    return _incident_response(incident)
