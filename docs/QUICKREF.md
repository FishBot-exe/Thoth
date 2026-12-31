# Quick Reference

## Commands

```bash
thoth setup            # configure vault, backend, optional PDF/voice tools
thoth run              # start server; opens browser UI
thoth healthcheck      # verify config, vault, backend, tool status
thoth discover         # detect Ollama, llama-server, nearby GGUF files
thoth models -v        # show model catalog and sizes
```

## Composer

- **Send / Stop:** stream or interrupt a reply.
- **Append to document + Working document:** Manuscript Editor flow.
- **Save log:** manual transcript export into `sessions/YYYY-MM-DD-<profile>-<slug>.md`.
- **Voice:** toggle voice; PTT/AUTO switches; PTT button holds to record.
- **Clear:** clears active history and starts a new conversation id.

## Backends

- **Local shelf:** setup downloads Qwen3.5 models by hardware tier (Standard/Creative).
- **BYO/Ollama:** auto-detected local Ollama or running llama-server; local endpoints do not
  trigger remote warnings.
- **Provider:** OpenAI-compatible base URL/model/key; remote warning with “Don’t warn again”.

## Safety

- Vault writes are approval-only proposals; accepted changes snapshot and commit to vault git.
- Protected folders: `00-system`, `originals`, hidden paths.
- Hidden scene plans live under app state, never in chat or saved logs.
- No agent tool can save session logs or execute shell commands.
