# Model Tier Evaluation Status

Thoth Workbench ships a Qwen3.5-first catalog in `thoth/model_catalog.json` with concrete URLs,
SHA-256 checksums, sizes, licenses, and 16K context entries. **No model weights are bundled.**
Tier choices are hardware-fit recommendations, not claims of benchmark wins.

## What has been verified in this repository

- Catalog structure and tier slot mappings are validated by the unit test suite.
- Hardware detection recommends a tier from detected GPU vendor/VRAM (or CPU-only fallback).
- Every catalog entry has a real upstream URL/filename/SHA/size/license and 16K context.
- Setup maps the chosen tier + Standard/Creative flavor to `default` and `compact` slots;
  profiles reference slots so moving machines does not rewrite profiles.
- Provider/OpenAI-compatible and local Ollama endpoints are validated with mocked streaming/tool
  calls in the API tests.
- `docs/MODEL-EVALS.md` is updated when real per-tier runs are performed; do not infer benchmark
  numbers from this table.

## Provisional hardware-fit matrix

| Tier | Target hardware | Default slot | Compact slot | Status |
|---|---|---|---|---|
| `mobile` | CPU-only / no discrete GPU | Qwen3.5-4B Q4_K_M | Qwen3.5-2B Q4_K_M | catalog + fit checked; real run pending |
| `gpu8` | ~8 GB VRAM | Qwen3.5-9B Q4_K_M | Qwen3.5-4B Q4_K_M | provisional fit; real run pending |
| `gpu12` | ~12 GB VRAM | Qwen3.5-9B Q6_K | Qwen3.5-4B Q8_0 | provisional fit; real run pending |
| `gpu16` | ~16 GB VRAM | Qwen3.5-27B Q3_K_M | Qwen3.5-9B Q6_K | provisional fit; real run pending |
| `gpu24` | ~24 GB VRAM | Qwen3.5-35B-A3B UD-IQ4_XS | Qwen3.5-9B Q8_0 | provisional fit; real run pending |

Apple unified memory uses an effective GPU budget (~60% of installed RAM). Desktop CPU-only
machines use `mobile`. The provided Qwen shelf aims to be lightweight; users can always choose
BYO local GGUF/Ollama or an OpenAI-compatible provider.

## Reproducible local smoke checklist

When validating a tier on real hardware, record:

1. Machine/OS, CPU/RAM, GPU/VRAM, backend (local shelf, BYO llama-server, Ollama, provider).
2. Model id/quantization from `thoth models -v` and `thoth healthcheck` output.
3. Cold-load time, time-to-first-token, tokens/sec from the chat message meta line.
4. Whether a normal chat, vault search/citation, proposal edit, and PDF build succeed.
5. Roleplay & Scene with `compact` slot + hidden planning and Manuscript Editor append flow.
6. Any context trimming, memory pressure, or tool-call formatting failures.

Record results in the release test notes before changing a tier recommendation in the catalog.
