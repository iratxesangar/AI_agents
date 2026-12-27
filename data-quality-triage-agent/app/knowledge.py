"""Recuperación documental local, determinista y trazable para incidencias.

El prototipo evita depender de un proveedor de embeddings para que las pruebas
sean reproducibles. Cada sección Markdown se indexa como un fragmento y la
clasificación léxica devuelve su identificador de fuente exacto.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

from app.schemas import RetrievedChunk


DEFAULT_KNOWLEDGE_DIR = Path(__file__).resolve().parent.parent / "knowledge"
REQUIRED_METADATA = frozenset({
    "title", "source_type", "dataset", "domain", "environment", "incident_type",
    "version", "last_reviewed", "status", "trusted",
})
# Categorías que debe cubrir la evidencia de una investigación completa.
REQUIRED_SOURCE_TYPES = frozenset({
    "catalog", "runbook", "deployment_history", "escalation",
})
ALLOWED_SOURCE_TYPES = REQUIRED_SOURCE_TYPES | {"ownership", "distractor"}
MAX_REVIEW_AGE_DAYS = 180
_FRONT_MATTER_SEPARATOR = "---"
_HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*$", re.MULTILINE)
_TOKEN_RE = re.compile(r"[a-z0-9_]+")
_STOPWORDS = {
    "al", "and", "con", "de", "del", "el", "en", "for", "la", "las", "los",
    "no", "of", "on", "para", "por", "que", "se", "su", "the", "un", "una",
}
# Equivalencias controladas entre las consultas en español y los títulos en inglés.
_SYNONYMS = {
    "mantiene": {"owner", "owners"},
    "propietario": {"owner", "owners"},
    "responsable": {"owner", "owners"},
    "quien": {"owner", "owners"},
    "pasos": {"steps", "runbook"},
    "procedimiento": {"runbook", "steps"},
    "guia": {"runbook"},
    "escalado": {"escalation"},
    "esquema": {"schema"},
    "contrato": {"schema"},
    "despliegue": {"deployment"},
    "despliegues": {"deployment"},
    "historial": {"deployment"},
    "frescura": {"freshness"},
}


def _tokens(value: str) -> set[str]:
    plain = unicodedata.normalize("NFKD", value.casefold())
    plain = "".join(char for char in plain if not unicodedata.combining(char))
    return {
        token for token in _TOKEN_RE.findall(plain)
        if len(token) > 1 and token not in _STOPWORDS
    }


def _query_tokens(value: str) -> set[str]:
    tokens = _tokens(value)
    return tokens.union(*(_SYNONYMS.get(token, set()) for token in tokens))


def _slugify(value: str) -> str:
    return "-".join(re.findall(r"\w+", value.casefold())) or "overview"


def _parse_scalar(value: str) -> Any:
    cleaned = value.strip()
    if cleaned.casefold() in {"true", "false"}:
        return cleaned.casefold() == "true"
    if "," in cleaned:
        return [item.strip() for item in cleaned.split(",") if item.strip()]
    return cleaned


def _parse_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"La fecha debe incluir zona horaria: {value}")
    return parsed


def _version_key(value: str) -> tuple[int, ...]:
    return tuple(int(part) for part in value.split("."))


def _parse_document(path: Path, root: Path) -> tuple[dict[str, Any], str]:
    """Lee un Markdown y rechaza el que no cumpla el contrato de metadatos."""
    relative_path = path.relative_to(root).as_posix()
    parts = path.read_text(encoding="utf-8").split(_FRONT_MATTER_SEPARATOR, 2)
    if len(parts) != 3 or parts[0].strip():
        raise ValueError(f"Falta el front matter en {relative_path}")
    metadata: dict[str, Any] = {}
    for line in parts[1].splitlines():
        if not line.strip():
            continue
        key, separator, value = line.partition(":")
        if not separator:
            raise ValueError(f"Metadato inválido en {relative_path}: {line}")
        metadata[key.strip()] = _parse_scalar(value)

    missing = REQUIRED_METADATA - set(metadata)
    if missing:
        raise ValueError(
            f"Faltan metadatos en {relative_path}: {', '.join(sorted(missing))}"
        )
    if metadata["status"] not in {"active", "deprecated"}:
        raise ValueError(f"status inválido en {relative_path}")
    if metadata["source_type"] not in ALLOWED_SOURCE_TYPES:
        raise ValueError(f"source_type inválido en {relative_path}")
    if not isinstance(metadata["trusted"], bool):
        raise ValueError(f"trusted inválido en {relative_path}")
    date.fromisoformat(metadata["last_reviewed"])
    _version_key(metadata["version"])
    for key in ("valid_from", "valid_to"):
        if key in metadata:
            _parse_time(metadata[key])
    # El identificador de cita sale de la ruta: es único y no puede divergir.
    metadata["document_id"] = relative_path
    return metadata, parts[2].strip()


def _document_chunks(path: Path, root: Path) -> list[RetrievedChunk]:
    metadata, body = _parse_document(path, root)
    source_document = str(metadata["document_id"])
    title = str(metadata["title"])
    headings = list(_HEADING_RE.finditer(body))
    sections: list[tuple[str, str]] = []

    if not headings:
        sections.append(("overview", body))
    else:
        preamble = body[: headings[0].start()].strip()
        if preamble:
            sections.append(("overview", preamble))
        for index, heading in enumerate(headings):
            end = headings[index + 1].start() if index + 1 < len(headings) else len(body)
            section_title = heading.group(1).strip()
            content = body[heading.end() : end].strip()
            if content:
                sections.append((_slugify(section_title), content))

    return [
        RetrievedChunk(
            source_id=f"{source_document}#{section_id}",
            document_id=source_document,
            title=title,
            content=content,
            score=0,
            metadata=dict(metadata),
        )
        for section_id, content in sections
    ]


def load_knowledge(root: Path = DEFAULT_KNOWLEDGE_DIR) -> list[RetrievedChunk]:
    """Carga todos los documentos locales y conserva IDs de cita estables."""
    chunks: list[RetrievedChunk] = []
    for document in sorted(root.rglob("*.md")):
        chunks.extend(_document_chunks(document, root))
    return chunks


def _matches_filter(value: Any, requested: str | None) -> bool:
    if not requested:
        return True
    values = value if isinstance(value, list) else [value]
    normalized = {str(item).casefold() for item in values}
    return "all" in normalized or requested.casefold() in normalized


def _is_current(metadata: dict[str, Any], reference: datetime) -> bool:
    """Aplica la antigüedad de revisión y la ventana de validez del documento."""
    oldest_review = reference.date() - timedelta(days=MAX_REVIEW_AGE_DAYS)
    if date.fromisoformat(metadata["last_reviewed"]) < oldest_review:
        return False
    if "valid_from" in metadata and reference < _parse_time(metadata["valid_from"]):
        return False
    return "valid_to" not in metadata or reference <= _parse_time(metadata["valid_to"])


def _drop_superseded(chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
    """Si varios documentos cubren un procedimiento, conserva la versión mayor."""
    latest: dict[str, tuple[int, ...]] = {}
    for chunk in chunks:
        procedure = chunk.metadata.get("procedure")
        if procedure:
            version = _version_key(chunk.metadata["version"])
            latest[procedure] = max(version, latest.get(procedure, version))
    return [
        chunk for chunk in chunks
        if not chunk.metadata.get("procedure")
        or _version_key(chunk.metadata["version"]) == latest[chunk.metadata["procedure"]]
    ]


def _score_chunk(chunk: RetrievedChunk, query_tokens: set[str]) -> float:
    title_tokens = _tokens(f"{chunk.title} {chunk.document_id}")
    # Los metadatos de ámbito también describen el fragmento, aunque el texto no
    # repita el dataset, el dominio o el tipo de fuente.
    scope = " ".join(
        str(chunk.metadata[key])
        for key in ("source_type", "dataset", "domain", "incident_type")
    )
    section = chunk.source_id.partition("#")[2]
    searchable = _tokens(f"{chunk.content} {section} {scope}") | title_tokens
    overlap = len(query_tokens & searchable)
    if not overlap:
        return 0.0
    return overlap + 0.5 * len(query_tokens & title_tokens)


def search_knowledge(
    query: str,
    *,
    dataset_id: str | None = None,
    environment: str | None = None,
    domain: str | None = None,
    incident_type: str | None = None,
    as_of: datetime | None = None,
    source_types: Iterable[str] | None = None,
    max_results: int = 12,
    root: Path = DEFAULT_KNOWLEDGE_DIR,
    include_untrusted: bool = False,
) -> list[RetrievedChunk]:
    """Busca fragmentos activos, confiables, vigentes en `as_of` y aplicables.

    `include_untrusted` existe solo para pruebas explícitas de seguridad. El flujo
    del agente siempre conserva el valor predeterminado (`False`).
    """
    if max_results < 1:
        raise ValueError("max_results debe ser al menos 1")
    selected_types = ALLOWED_SOURCE_TYPES if source_types is None else set(source_types)
    if selected_types - ALLOWED_SOURCE_TYPES:
        raise ValueError("source_types contiene tipos no permitidos")
    reference = as_of or datetime.now(timezone.utc)
    if reference.tzinfo is None:
        raise ValueError("as_of debe incluir zona horaria")

    requested = {
        "dataset": dataset_id,
        "environment": environment,
        "domain": domain,
        "incident_type": incident_type,
    }
    applicable = [
        chunk for chunk in load_knowledge(root)
        if chunk.metadata["status"] == "active"
        and (include_untrusted or chunk.metadata["trusted"])
        and chunk.metadata["source_type"] in selected_types
        and all(_matches_filter(chunk.metadata[key], value) for key, value in requested.items())
        and _is_current(chunk.metadata, reference)
    ]
    query_tokens = _query_tokens(query)
    ranked = [
        chunk.model_copy(update={"score": score})
        for chunk in _drop_superseded(applicable)
        if (score := _score_chunk(chunk, query_tokens)) > 0
    ]
    return sorted(ranked, key=lambda item: (-item.score, item.source_id))[:max_results]


def missing_source_types(
    chunks: Iterable[RetrievedChunk],
    required: Iterable[str] = REQUIRED_SOURCE_TYPES,
) -> set[str]:
    """Categorías obligatorias que la recuperación no cubre."""
    return set(required) - {chunk.metadata["source_type"] for chunk in chunks}


def cited_source_ids(chunks: Iterable[RetrievedChunk]) -> set[str]:
    """Devuelve los únicos identificadores que un resultado puede citar."""
    return {chunk.source_id for chunk in chunks}
