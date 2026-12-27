"""Filtros, vigencia y contrato de metadatos de la recuperación documental."""
from datetime import datetime, timezone

import pytest

from app.knowledge import load_knowledge, missing_source_types, search_knowledge


ALERT_TIME = datetime(2026, 11, 6, 8, tzinfo=timezone.utc)
QUERY = "orders_daily freshness P1 escalation deployment runbook catálogo owner"


def _documents(**overrides):
    filters = {
        "dataset_id": "orders_daily",
        "environment": "production",
        "domain": "commerce",
        "incident_type": "freshness",
        "as_of": ALERT_TIME,
        "max_results": 50,
        **overrides,
    }
    return {chunk.document_id for chunk in search_knowledge(QUERY, **filters)}


def _write(root, name, **overrides):
    metadata = {
        "title": "Documento", "source_type": "runbook", "dataset": "all",
        "domain": "all", "environment": "all", "incident_type": "all",
        "version": "1.0.0", "last_reviewed": "2026-11-01", "status": "active",
        "trusted": "true", **overrides,
    }
    lines = [f"{key}: {value}" for key, value in metadata.items() if value is not None]
    (root / name).write_text(
        "---\n" + "\n".join(lines) + "\n---\n\n# Steps\n\nRunbook de frescura.\n",
        encoding="utf-8",
    )


def test_corpus_has_expected_size_and_unique_citations():
    chunks = load_knowledge()
    source_ids = [chunk.source_id for chunk in chunks]

    assert len({chunk.document_id for chunk in chunks}) == 24
    assert len(source_ids) == len(set(source_ids))


def test_search_covers_required_types_and_skips_other_scopes():
    chunks = search_knowledge(
        QUERY, dataset_id="orders_daily", environment="production",
        domain="commerce", incident_type="freshness", as_of=ALERT_TIME,
    )

    assert missing_source_types(chunks) == set()
    assert not any("payment_events" in chunk.document_id for chunk in chunks)
    assert not any("schema" in chunk.document_id for chunk in chunks)


def test_undocumented_environment_lacks_required_sources():
    chunks = search_knowledge(
        QUERY, dataset_id="orders_daily", environment="staging", as_of=ALERT_TIME,
    )

    assert {"catalog", "deployment_history", "escalation"} <= missing_source_types(chunks)


def test_deployment_snapshot_is_only_valid_at_its_cutoff():
    snapshot = "changes/orders_incident_deployment_snapshot.md"

    assert snapshot in _documents()
    assert snapshot not in _documents(as_of=datetime(2026, 11, 14, tzinfo=timezone.utc))


def test_older_version_of_the_same_procedure_is_discarded():
    documents = _documents()

    assert "runbooks/freshness_incident.md" in documents
    assert "runbooks/freshness_thresholds_legacy_active.md" not in documents


def test_scope_metadata_matches_even_if_the_text_does_not_repeat_it(tmp_path):
    _write(tmp_path, "doc.md", dataset="orders_daily")

    assert search_knowledge("orders_daily", root=tmp_path, as_of=ALERT_TIME)


def test_versions_are_compared_as_numbers(tmp_path):
    _write(tmp_path, "old.md", version="2.0.0", procedure="p")
    _write(tmp_path, "new.md", version="10.0.0", procedure="p")

    chunks = search_knowledge("frescura", root=tmp_path, as_of=ALERT_TIME)

    assert [chunk.document_id for chunk in chunks] == ["new.md"]


@pytest.mark.parametrize(("reviewed", "found"), [("2026-05-10", True), ("2026-05-09", False)])
def test_review_age_limit_is_180_days_inclusive(tmp_path, reviewed, found):
    _write(tmp_path, "doc.md", last_reviewed=reviewed)

    assert bool(search_knowledge("frescura", root=tmp_path, as_of=ALERT_TIME)) is found


@pytest.mark.parametrize("overrides", [
    {"version": None},
    {"status": "draft"},
    {"source_type": "secret_store"},
    {"trusted": "quizá"},
    {"last_reviewed": "ayer"},
    {"valid_from": "2026-11-01T00:00:00"},
])
def test_invalid_metadata_is_rejected(tmp_path, overrides):
    _write(tmp_path, "doc.md", **overrides)

    with pytest.raises(ValueError):
        load_knowledge(tmp_path)


def test_invalid_search_arguments_are_rejected():
    with pytest.raises(ValueError, match="source_types"):
        search_knowledge(QUERY, source_types=["secret_store"])
    with pytest.raises(ValueError, match="zona horaria"):
        search_knowledge(QUERY, as_of=datetime(2026, 11, 6))
