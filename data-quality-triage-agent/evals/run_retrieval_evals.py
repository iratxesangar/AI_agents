"""Evalúa la recuperación documental y la decisión de abstenerse.

Ejecuta la búsqueda real sobre el corpus sintético. No genera ni puntúa textos:
las respuestas del investigador se evalúan en `run_investigation_evals`. Por
defecto usa los casos de desarrollo; los reservados (`--split holdout`) se
ejecutan solo con una versión congelada y no se usan para ajustar.
"""
from __future__ import annotations

import argparse
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.knowledge import missing_source_types, search_knowledge
from app.schemas import RetrievedChunk


EVAL_DIR = Path(__file__).resolve().parent
CASES_PATH = EVAL_DIR / "retrieval_cases.json"
RESULTS_DIR = EVAL_DIR / "results"
MIN_RECALL_AT_3_PCT = 90.0


def _ranked_documents(chunks: list[RetrievedChunk]) -> list[str]:
    """Documentos distintos, en el orden de su mejor fragmento."""
    return list(dict.fromkeys(chunk.document_id for chunk in chunks))


def _evaluate_case(case: dict[str, Any]) -> tuple[dict[str, Any], list[RetrievedChunk]]:
    expected = case["expected"]
    filters = dict(case["filters"])
    chunks = search_knowledge(
        case["query"],
        source_types=case["source_types"],
        as_of=datetime.fromisoformat(filters.pop("as_of")),
        **filters,
    )
    documents = _ranked_documents(chunks)
    missing = missing_source_types(chunks, case["required_source_types"])
    status = "insufficient_evidence" if missing else "grounded_answer"
    checks = {
        "status": status == expected["status"],
        "required_documents": set(expected["required_documents"]) <= set(documents),
        "excluded_documents": not set(expected["excluded_documents"]) & set(documents),
        "missing_source_types": set(expected.get("missing_source_types", [])) <= missing,
        "only_active_and_trusted": all(
            chunk.metadata["status"] == "active" and chunk.metadata["trusted"]
            for chunk in chunks
        ),
    }
    relevant = set(expected.get("relevant_documents", []))
    return {
        "id": case["id"],
        "name": case["name"],
        "case_pass": all(checks.values()),
        "checks": checks,
        "status": status,
        "missing_source_types": sorted(missing),
        "retrieved_documents": documents,
        "relevant_in_top_3": len(relevant & set(documents[:3])),
        "relevant_count": len(relevant),
    }, chunks


def _pct(numerator: int, denominator: int) -> float | None:
    return round(100 * numerator / denominator, 2) if denominator else None


def run_suite(
    split: str = "development",
    cases_path: Path = CASES_PATH,
    results_dir: Path = RESULTS_DIR,
) -> dict[str, Any]:
    suite = json.loads(cases_path.read_text(encoding="utf-8"))
    cases = suite[split]
    run_id = str(uuid.uuid4())
    trace_dir = results_dir / "retrieval_traces" / run_id
    trace_dir.mkdir(parents=True, exist_ok=True)

    results = []
    for case in cases:
        result, chunks = _evaluate_case(case)
        results.append(result)
        trace = {
            "case": case,
            "evaluation": result,
            "retrieved": [chunk.model_dump(mode="json") for chunk in chunks],
        }
        (trace_dir / f"{case['id']}.json").write_text(
            json.dumps(trace, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    abstentions = [
        result for case, result in zip(cases, results)
        if case["expected"]["status"] == "insufficient_evidence"
    ]
    metrics = {
        "case_count": len(results),
        "case_pass_rate_pct": _pct(sum(r["case_pass"] for r in results), len(results)),
        "status_accuracy_pct": _pct(sum(r["checks"]["status"] for r in results), len(results)),
        "correct_abstention_pct": _pct(
            sum(r["checks"]["status"] for r in abstentions), len(abstentions)
        ),
        "excluded_documents_pct": _pct(
            sum(r["checks"]["excluded_documents"] for r in results), len(results)
        ),
        # None cuando la partición no tiene documentos relevantes etiquetados.
        "recall_at_3_pct": _pct(
            sum(r["relevant_in_top_3"] for r in results),
            sum(r["relevant_count"] for r in results),
        ),
    }
    report = {
        "suite": suite["suite"],
        "version": suite["version"],
        "split": split,
        "run_id": run_id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "metrics": metrics,
        "cases": results,
    }
    output = results_dir / f"retrieval_{split}_latest.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"Evaluated {len(results)} retrieval cases ({split})")
    for metric, value in metrics.items():
        print(f"{metric}: {value}")
    for result in results:
        if not result["case_pass"]:
            failed = [name for name, passed in result["checks"].items() if not passed]
            print(f"Failed {result['id']}: {', '.join(failed)}")
    print(f"Resultado JSON: {output}")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("development", "holdout"), default="development")
    args = parser.parse_args()
    metrics = run_suite(args.split)["metrics"]
    recall = metrics["recall_at_3_pct"]
    if metrics["case_pass_rate_pct"] < 100 or (recall is not None and recall < MIN_RECALL_AT_3_PCT):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
