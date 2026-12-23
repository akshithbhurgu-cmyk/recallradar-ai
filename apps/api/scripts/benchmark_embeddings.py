"""Run the opt-in local multilingual embedding comparison; it never changes pgvector."""

from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path

from recall_radar_api.ai.evaluation import make_report, recall_at_k, write_report
from recall_radar_api.ai.gateway import LiteLLMOllamaGateway
from recall_radar_api.config import Settings

# Labelled synthetic Hindi/Hinglish retrieval set. It is a report-only Tier C
# baseline; it cannot claim the Tier B English gate.
CORPUS = [
    "Batch B-17 ko quarantine karein aur outlet stock verify karein.",
    "Supplier lot and GST receipt must be retained as evidence.",
    "Affected recipe version and menu item must be listed before notification.",
    "Cold storage temperature records ko incident evidence ke saath preserve karein.",
    "Outlet manager ko assigned recall task acknowledge aur complete karna hoga.",
    "Customer notification sirf approved response plan ke baad bheji ja sakti hai.",
    "Transfer records warehouse se outlet tak affected stock ka path dikhate hain.",
    "Rejected batch ko production inventory mein dobara use nahi karna hai.",
    "Food safety manager confirmed facts ko source document se verify karega.",
    "Final recall report containment, evidence aur completed tasks summarize karti hai.",
]
QUERIES = [
    ("B-17 batch ko alag rakhna hai", "0"),
    ("supplier ka receipt aur GST proof", "1"),
    ("kaunsa menu item aur recipe affected hai", "2"),
    ("temperature log ko evidence ke liye bachao", "3"),
    ("outlet task ko accept aur finish kaun karega", "4"),
    ("customer ko kab notify kar sakte hain", "5"),
    ("warehouse se outlet transfer history", "6"),
    ("rejected lot ko inventory mein reuse", "7"),
    ("confirmed facts source se verify karo", "8"),
    ("final report mein containment aur task summary", "9"),
]


def cosine(left: list[float], right: list[float]) -> float:
    return sum(a * b for a, b in zip(left, right, strict=True))


async def score(model: str, settings: Settings) -> dict[str, object]:
    gateway = LiteLLMOllamaGateway(
        settings.model_copy(update={"ai_embedding_model": model, "ai_enable_real_model": True})
    )
    corpus = [await gateway.embed(text) for text in CORPUS]
    ranked: list[list[str]] = []
    for query, _ in QUERIES:
        vector = await gateway.embed(query)
        order = sorted(range(len(corpus)), key=lambda index: cosine(vector, corpus[index]), reverse=True)
        ranked.append([str(index) for index in order])
    expected = [target for _, target in QUERIES]
    hits_1, total, value_1 = recall_at_k(ranked, expected, 1)
    hits_5, _, value_5 = recall_at_k(ranked, expected, 5)
    return {
        "model": model,
        "dimension": len(corpus[0]),
        "recall_at_1": {"hits": hits_1, "total": total, "value": value_1},
        "recall_at_5": {"hits": hits_5, "total": total, "value": value_5},
    }


async def main(output: Path) -> None:
    settings = Settings(
        database_url=os.environ.get("DATABASE_URL", "postgresql+psycopg://unused:unused@localhost/unused"),
        redis_url=os.environ.get("REDIS_URL", "redis://localhost:6379/0"),
    )
    models = ["ollama/nomic-embed-text", "ollama/bge-m3"]
    observed: dict[str, dict[str, int | float]] = {}
    not_verified: list[str] = [
        "No pgvector migration was performed; production SOP vectors remain 384 dimensions pending user approval."
    ]
    for model in models:
        try:
            result = await score(model, settings)
            observed[f"{model}:recall_at_1"] = result["recall_at_1"]  # type: ignore[assignment]
            observed[model] = result["recall_at_5"]  # type: ignore[assignment]
            observed[f"{model}:dimension"] = {"value": result["dimension"]}  # type: ignore[dict-item]
        except Exception as error:
            not_verified.append(f"{model}: {type(error).__name__}: {error}")
    report = make_report(
        model="embedding-comparison",
        prompt_versions={"embedding_benchmark": "phase7-v1"},
        dataset={"corpus": CORPUS, "queries": QUERIES},
        observed=observed,
        not_verified=not_verified,
    )
    write_report(report, output)
    print(report.as_json())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("reports/embedding-benchmark.json"))
    arguments = parser.parse_args()
    asyncio.run(main(arguments.output))
