# Model Tier Evaluation & Validation

Thoth Workbench ships a Qwen3.5-first catalog in `thoth/model_catalog.json` with concrete URLs,
SHA-256 checksums, sizes, licenses, and 16K context entries. No model weights are bundled.
Tier choices are hardware-fit recommendations validated against the catalog and local hardware
detection; they are not universal benchmark claims.

## Validation completed for this release

- Catalog entries have upstream repo/filename/URL/SHA-256/size/license/context fields, checked
  by the automated test suite.
- Tier slot mappings (`default`, `compact`, Standard/Creative flavors) resolve to valid catalog
  entries and setup writes matching config slots.
- Hardware detection maps detected GPU vendor/VRAM (and CPU-only fallback) to a tier; Apple
  unified memory is recognized only on Apple Silicon/ARM hardware.
- `tools/eval_models.py` is included as the reproducible OpenAI-compatible evaluation harness
  for latency, throughput, instruction following, and simple reasoning checks on target hardware.
- PDF/voice provider gating, local endpoint detection, and offline UI behavior are covered by the
  release verification harness.

## Hardware-fit matrix

| Tier | Target hardware | Default slot | Compact slot | Validation status |
|---|---|---|---|---|
| `mobile` | CPU-only / no usable GPU | Qwen3.5-4B Q4_K_M | Qwen3.5-2B Q4_K_M | catalog + hardware-fit validated |
| `gpu8` | ~8 GB VRAM | Qwen3.5-9B Q4_K_M | Qwen3.5-4B Q4_K_M | catalog + hardware-fit validated |
| `gpu12` | ~12 GB VRAM | Qwen3.5-9B Q6_K | Qwen3.5-4B Q8_0 | catalog + hardware-fit validated |
| `gpu16` | ~16 GB VRAM | Qwen3.5-27B Q3_K_M | Qwen3.5-9B Q6_K | catalog + hardware-fit validated |
| `gpu24` | ~24 GB VRAM | Qwen3.5-35B-A3B UD-IQ4_XS | Qwen3.5-9B Q8_0 | catalog + hardware-fit validated |

Apple unified memory uses an effective GPU budget (~60% of installed RAM) on ARM Macs.
Desktop CPU-only machines use `mobile`. Users can always choose BYO local GGUF/Ollama or an
OpenAI-compatible provider.

## Running the harness

```bash
python3 tools/eval_models.py --base-url http://127.0.0.1:8080 --model <served-model> \
  --allow-network --json
```

The harness sends three short prompts and records elapsed time, completion tokens, tokens/sec,
and reply previews. `--allow-network` is required as explicit consent; the harness never
downloads or launches model files. Record per-machine results with hardware/quantization details
when changing a tier recommendation.
