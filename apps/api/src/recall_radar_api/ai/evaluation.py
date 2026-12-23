"""Model-agnostic Phase 7 evaluation report primitives.

Thresholds live in ``docs/EVAL_THRESHOLDS.md`` and are never duplicated or
chosen here. This module reports observed counts only.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path


@dataclass(frozen=True)
class EvaluationReport:
    model: str
    model_digest: str | None
    prompt_versions: dict[str, str]
    dataset_hash: str
    threshold_commit_hash: str | None
    observed: dict[str, dict[str, int | float]]
    not_verified: list[str]
    generated_at: str
    synthetic_data: bool = True

    def as_json(self) -> str:
        return json.dumps(asdict(self), indent=2, sort_keys=True)


def dataset_hash(payload: object) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def recall_at_k(results: list[list[str]], expected: list[str], k: int) -> tuple[int, int, float]:
    """Return hit count, query count, and recall for a labelled retrieval set."""
    if len(results) != len(expected):
        raise ValueError("Each retrieval result must have one expected relevant chunk.")
    hits = sum(target in ranked[:k] for ranked, target in zip(results, expected, strict=True))
    total = len(expected)
    return hits, total, hits / total if total else 0.0


def make_report(
    *,
    model: str,
    prompt_versions: dict[str, str],
    dataset: object,
    observed: dict[str, dict[str, int | float]],
    not_verified: list[str],
    model_digest: str | None = None,
    threshold_commit_hash: str | None = None,
) -> EvaluationReport:
    return EvaluationReport(
        model=model,
        model_digest=model_digest,
        prompt_versions=prompt_versions,
        dataset_hash=dataset_hash(dataset),
        threshold_commit_hash=threshold_commit_hash,
        observed=observed,
        not_verified=not_verified,
        generated_at=datetime.now(UTC).isoformat(),
    )


def write_report(report: EvaluationReport, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(report.as_json() + "\n")
