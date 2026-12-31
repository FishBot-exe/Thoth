# Models, hardware tiers, and slots

Thoth Workbench ships a Qwen3.5-first model catalog in `thoth/model_catalog.json`. No model
weights are included in the repository; setup downloads the selected files with SHA-256
verification or lets you bring your own local GGUF/llama-server or an OpenAI-compatible provider.

## Hardware tiers

Setup detects GPU vendor/VRAM and system RAM and recommends a tier (overridable):

| Tier | Detection | Default slot | Compact slot (roleplay/long context) |
|---|---|---|---|
| `mobile` | CPU-only / no usable GPU | Qwen3.5-4B Q4_K_M | Qwen3.5-2B Q4_K_M (optional 0.8B) |
| `gpu8` | 8 GB VRAM | Qwen3.5-9B Q4_K_M | Qwen3.5-4B Q4_K_M |
| `gpu12` | 12 GB VRAM | Qwen3.5-9B Q6_K | Qwen3.5-4B Q8_0 |
| `gpu16` | 16 GB VRAM | Qwen3.5-27B Q3_K_M | Qwen3.5-9B Q6_K |
| `gpu24` | 24 GB VRAM | Qwen3.5-35B-A3B UD-IQ4_XS | Qwen3.5-9B Q8_0 |

Notes:
- Tier picks are hardware-fit validated and catalog-checked; see `docs/MODEL-EVALS.md` for the
  validation record and the optional `tools/eval_models.py` reproducibility harness for
  machine-specific throughput/quality measurements. These are fits from VRAM measurements, not
  universal benchmark claims.
- Apple unified memory uses an effective GPU budget (~60% of installed RAM).
- Setup asks **Standard** (official aligned Qwen) vs **Creative** (community
  uncensored/abliterated) flavor and maps the default/compact slots accordingly.
- Profiles reference **model slots** (`default`, `compact`) so switching machines/hardware does
  not require rewriting profiles; profiles can also name a concrete model id.

## BYO and provider

- **Auto-detection:** setup probes local Ollama (`OLLAMA_HOST` or `http://127.0.0.1:11434`),
  a running `llama-server`, and nearby `.gguf` files (`~/Downloads`, `~/Models`, `~/models`,
  `~/Documents`, `~/ThothModels`; override with `THOTH_GGUF_SEARCH_DIRS`). `thoth discover`
  prints the same detection results, with `--json` for scripting.
- **BYO local:** pass your own `llama-server` binary path and GGUF files; setup writes model
  entries with absolute paths and sets GPU layers for the detected tier. Nearby GGUF files are
  offered as a list; a running llama-server can be used directly as a local endpoint when no GGUF
  path is supplied.
- **Ollama:** choose the detected Ollama option (or `--backend ollama --ollama-model NAME`) to
  use Ollama's local OpenAI-compatible `/v1` endpoint without a remote warning. See
  `docs/PROVIDERS.md`.
- **Provider:** configure an OpenAI-compatible base URL/model/key; see `docs/PROVIDERS.md`.

## Catalog maintenance

Each catalog entry records repo, filename, URL, SHA-256, size, license, quantization, flavor,
and context. All current catalog entries are Apache-2.0 Qwen3.5/Nomic sources from Hugging Face;
verify upstream model cards before redistributing any derived model files.
