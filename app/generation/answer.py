"""Réponse prudente et citations validées à partir des chunks récupérés."""

from app.schemas.rag import Citation, DiagnosticAnswer, SearchResult


def build_answer(
    query: str, results: list[SearchResult], *, threshold: float = 0.0
) -> DiagnosticAnswer:
    if not results or threshold >= 1.0:
        return DiagnosticAnswer(
            summary="Les sources disponibles ne permettent pas d'établir un diagnostic étayé.",
            facts=(),
            hypotheses=(),
            checks=(),
            procedures=(),
            citations=(),
            missing_information=(
                "Journaux horodatés",
                "Contexte du déploiement et service concerné",
            ),
            uncertainty="Élevée : aucun passage suffisamment pertinent n'a été récupéré.",
            abstained=True,
        )
    citations = tuple(
        Citation(r.chunk.chunk_id, r.chunk.source, r.chunk.page_number, r.chunk.content[:500])
        for r in results
    )
    return DiagnosticAnswer(
        summary=(
            "Des passages ont été retrouvés, mais le fournisseur LLM n'a pas généré de synthèse. "
            "Les extraits cités ne constituent pas une synthèse de votre demande."
        ),
        facts=(),
        hypotheses=(),
        checks=(),
        procedures=(),
        citations=citations,
        missing_information=(
            "Vérifier la clé API, le nom du modèle et les erreurs du serveur FastAPI.",
        ),
        uncertainty=(
            "Élevée : les passages ont été récupérés mais ne sont pas synthétisés par un LLM."
        ),
        abstained=True,
    )


def validate_citations(answer: DiagnosticAnswer, retrieved: list[SearchResult]) -> DiagnosticAnswer:
    allowed = {result.chunk.chunk_id for result in retrieved}
    citations = tuple(citation for citation in answer.citations if citation.chunk_id in allowed)
    return DiagnosticAnswer(
        answer.summary,
        answer.facts,
        answer.hypotheses,
        answer.checks,
        answer.procedures,
        citations,
        answer.missing_information,
        answer.uncertainty,
        answer.abstained,
    )
