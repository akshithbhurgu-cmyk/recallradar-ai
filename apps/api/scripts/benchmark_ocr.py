"""Validate the supplied OCR benchmark fixture before provider selection.

This deliberately does not select or install an OCR provider.  It records why
the benchmark cannot run until the committed image fixtures and labels arrive.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

from recall_radar_api.ai.evaluation import make_report, write_report


def main(samples: Path, output: Path) -> None:
    labels = samples / "labels.csv"
    images = [path for path in samples.glob("**/*") if path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}]
    not_verified: list[str] = []
    if not labels.is_file():
        not_verified.append("Missing docs/ocr_samples/labels.csv.")
    if not images:
        not_verified.append("Missing OCR image samples in docs/ocr_samples/.")
    if labels.is_file():
        with labels.open(newline="") as handle:
            row_count = sum(1 for _ in csv.DictReader(handle))
        if row_count < 20:
            not_verified.append(f"OCR sample count is {row_count}; minimum required is 20.")
    report = make_report(
        model="ocr-provider-unselected",
        prompt_versions={"ocr_benchmark": "phase7-v1"},
        dataset={"samples_path": str(samples), "image_count": len(images)},
        observed={"ocr_samples": {"count": len(images)}},
        not_verified=not_verified or ["Provider benchmark implementation is pending an explicit provider choice."],
    )
    write_report(report, output)
    print(report.as_json())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--samples", type=Path, default=Path("docs/ocr_samples"))
    parser.add_argument("--output", type=Path, default=Path("reports/ocr-benchmark.json"))
    arguments = parser.parse_args()
    main(arguments.samples, arguments.output)
