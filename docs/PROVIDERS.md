# Provider mode (OpenAI-compatible)

Thoth Workbench can send chats to any OpenAI-compatible `/v1/chat/completions` endpoint instead
of running a local model.

## Configuration

Run `thoth setup` and choose **Connect to an OpenAI-compatible provider**, or edit your config:

```json
{
  "backend": "provider",
  "provider": {
    "base_url": "https://api.example.com/v1",
    "model": "model-name",
    "api_key": "stored-locally",
    "context": 16384,
    "warn_on_vault_send": true
  }
}
```

## Local Ollama auto-detection

`thoth setup` probes a local Ollama instance by default (`OLLAMA_HOST` or
`http://127.0.0.1:11434`). When detected, the inference backend menu shows **Use detected
Ollama (...)** with the installed model names; choosing it writes:

```json
{
  "backend": "provider",
  "provider": {
    "base_url": "http://127.0.0.1:11434/v1",
    "model": "<ollama-model>",
    "api_key": "",
    "context": 16384,
    "warn_on_vault_send": false,
    "local": true
  }
}
```

`provider.local: true` marks the endpoint as on-device: the UI shows `· local endpoint`, no
remote-provider warning appears, and vault content stays on the machine. You can also run setup
non-interactively:

```bash
thoth setup --backend ollama --ollama-url http://127.0.0.1:11434 --ollama-model qwen2.5:7b
thoth discover                 # list detected Ollama models, llama-server, GGUF files
thoth discover --json          # machine-readable detection output
```

If Ollama is not running yet, `thoth setup --backend provider` still works with a manual
`http://127.0.0.1:11434/v1` base URL and blank key.

## Manual configuration

Local keyless endpoints (for example Ollama or LM Studio) can use a `http://127.0.0.1:...`
base URL and blank key. Add `"local": true` if it should be treated as on-device (no remote
warning). The key is stored only in your local config file (`~/.config/thoth/` on
Linux, `~/Library/Application Support/Thoth/` on macOS, `%APPDATA%\Thoth\` on Windows).

## Privacy behavior

- Provider chats are marked `· remote` in the status line; local provider endpoints
  (`"local": true`, including auto-detected Ollama) are marked `· local endpoint` instead.
- Before a message is sent to a remote provider, Thoth shows a warning explaining that your message
  and any vault/library content retrieved by tools will be sent off-device.
- The warning includes **Don’t warn me again**; toggling it persists
  `provider.warn_on_vault_send: false` in config. Re-enable by setting it to `true` or editing
  the config.
- Tool use (vault search/read/edit proposals) still operates on local files; only retrieved
  context and chat content leave the device. Local edit approval/git safety remains active.
- Streaming/tool calls require provider support for OpenAI-compatible tools; providers without
  tool support still work for plain chat but vault tools won’t run.
