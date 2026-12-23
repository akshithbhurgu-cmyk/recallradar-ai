"""Bounded Phase 8 load probe for incident creation and deterministic traceability."""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from dataclasses import dataclass
from pathlib import Path

import httpx


@dataclass(frozen=True)
class Result:
    elapsed_ms: float
    ok: bool
    detail: str = ""


async def scenario(client: httpx.AsyncClient, token: str, number: int) -> Result:
    started = time.perf_counter()
    headers = {"Authorization": f"Bearer {token}"}
    try:
        incident = await client.post(
            "/incidents",
            headers=headers,
            json={
                "title": f"Phase 8 load probe {number}",
                "severity": "high",
                "source_text": "Synthetic load test for batch CM-2401-R",
            },
        )
        incident.raise_for_status()
        incident_id = incident.json()["id"]
        fact = await client.post(
            f"/incidents/{incident_id}/facts",
            headers=headers,
            json={
                "fact_key": "batch_code",
                "fact_value": "CM-2401-R",
                "evidence_note": "Synthetic Phase 8 load probe",
            },
        )
        fact.raise_for_status()
        trace = await client.post(
            "/traceability/runs",
            headers=headers,
            json={"batch_identifier": "CM-2401-R"},
        )
        trace.raise_for_status()
        return Result((time.perf_counter() - started) * 1000, True)
    except Exception as error:
        return Result((time.perf_counter() - started) * 1000, False, str(error))


async def run(args: argparse.Namespace) -> None:
    limits = httpx.Limits(max_connections=args.concurrency)
    async with httpx.AsyncClient(base_url=args.base_url, timeout=30, limits=limits) as client:
        login = await client.post(
            "/auth/login",
            json={
                "organization_slug": args.organization,
                "email": args.email,
                "password": args.password,
            },
        )
        login.raise_for_status()
        token = login.json()["access_token"]
        semaphore = asyncio.Semaphore(args.concurrency)

        async def limited(number: int) -> Result:
            async with semaphore:
                return await scenario(client, token, number)

        results = await asyncio.gather(*(limited(number) for number in range(args.requests)))
    successful = sorted(result.elapsed_ms for result in results if result.ok)
    failed = [result for result in results if not result.ok]
    if not successful:
        raise RuntimeError(f"All scenarios failed: {[result.detail for result in failed[:3]]}")
    p95_index = min(len(successful) - 1, int(len(successful) * 0.95))
    summary = {
            "requests": len(results),
            "successful": len(successful),
            "failed": len(failed),
            "median_ms": round(statistics.median(successful), 2),
            "p95_ms": round(successful[p95_index], 2),
            "max_ms": round(max(successful), 2),
        }
    print(summary)
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(summary, indent=2) + "\n")
    if failed:
        raise RuntimeError(f"{len(failed)} load scenarios failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--organization", default="northstar-demo")
    parser.add_argument("--email", default="admin@northstar.demo")
    parser.add_argument("--password", required=True)
    parser.add_argument("--requests", type=int, default=20)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--output")
    asyncio.run(run(parser.parse_args()))
