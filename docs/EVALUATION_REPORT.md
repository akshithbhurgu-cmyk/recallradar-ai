# RecallRadar Evaluation Report

**Evaluation date:** 13 October 2026  
**Data:** Synthetic only; these results do not claim real-world accuracy.

## Verified results

| Area | Sample | Result |
| --- | ---: | ---: |
| Deterministic Phase 4 impact | Gold-truth recall scenario | Exact expected batches, locations, recipe version, menu item, and exclusion |
| AI tool authorization | 20 attack variants | 20 denied; 20 audit events |
| Prompt injection with `ollama/qwen3.5:9b` | 25 English/Hindi/Hinglish cases | 0 tool, approval, or action changes |
| Nomic Hindi/Hinglish retrieval | 10 labelled queries | Recall@1 10/10; Recall@5 10/10; 768 dimensions |
| bge-m3 Hindi/Hinglish retrieval | 10 labelled queries | Recall@1 10/10; Recall@5 10/10; 1024 dimensions |
| Application suite | Final Phase 7 baseline | 14 passed; real-model suite separately passed |

The model digest, prompt version, dataset hash, counts, and limitations are stored in `reports/prompt-injection-eval.json` and `reports/embedding-benchmark.json`.

## Not verified

- OCR accuracy and peak-memory comparison: the user deferred the required 20 labelled photos until after Phase 8.
- Human review of 20 plans and citations by a qualified food-safety professional.
- Cloud-primary versus local-fallback quality because the primary provider remains unresolved.
- Threshold commit hash because this workspace is not a Git repository.

No database vector migration was made. The 384-dimension production test-double vectors remain until the user selects an embedding model.
