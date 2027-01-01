#!/usr/bin/env python3
"""Thoth Workbench command-line entry point: setup, run, healthcheck, models."""
import argparse
import json
import os
import shutil
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent
REPO_ROOT = APP_ROOT.parent
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from server import paths, hardware, tools, discovery  # noqa: E402
from server.config import load_config, save_config  # noqa: E402


def catalog():
    return json.loads((APP_ROOT / "model_catalog.json").read_text(encoding="utf-8"))


def log(*a):
    try:
        print(*a, flush=True)
    except BrokenPipeError:
        raise SystemExit(0)


def _ask(prompt, default=None, assume=False):
    if assume:
        return default
    try:
        raw = input(prompt).strip()
    except EOFError:
        return default
    return raw if raw else default


def _ask_yes(prompt, default=True, assume=False):
    if assume:
        return default
    d = "Y/n" if default else "y/N"
    raw = _ask(f"{prompt} [{d}] ", "", assume=False).lower()
    if not raw:
        return default
    return raw in ("y", "yes", "1", "true")


def _ask_choice(prompt, options, default_idx=0, assume=False):
    if assume:
        return options[default_idx]["id"] if isinstance(options[default_idx], dict) else options[default_idx]
    log(prompt)
    for i, opt in enumerate(options, 1):
        if isinstance(opt, dict):
            log(f"  {i}. {opt['label']}" + (f" — {opt.get('notes','')}" if opt.get("notes") else ""))
        else:
            log(f"  {i}. {opt}")
    raw = _ask(f"Choose 1-{len(options)} [{default_idx + 1}]: ", str(default_idx + 1), assume=False)
    try:
        idx = int(raw) - 1
        if 0 <= idx < len(options):
            return options[idx]["id"] if isinstance(options[idx], dict) else options[idx]
    except Exception:
        pass
    return options[default_idx]["id"] if isinstance(options[default_idx], dict) else options[default_idx]


def _new_config(config_path):
    raw = json.loads((APP_ROOT / "config.json").read_text(encoding="utf-8"))
    raw.update(paths.default_config_values())
    raw["_config_path"] = str(config_path)
    return raw


def _ensure_dirs(cfg):
    for key in ("vault", "profiles_dir", "skills_dir", "models_dir", "tools_dir", "logs_dir",
                "state_dir", "cache_dir", "runtime_dir", "library_dir"):
        if cfg.get(key):
            Path(cfg[key]).expanduser().mkdir(parents=True, exist_ok=True)


def _copy_starter(cfg, log_fn=log):
    vault = Path(cfg["vault"]).expanduser()
    starter = REPO_ROOT / "examples" / "vault"
    if starter.is_dir():
        for src in starter.rglob("*"):
            if src.is_file():
                rel = src.relative_to(starter)
                dst = vault / rel
                if not dst.exists():
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(src.read_bytes())
    prof_dir = Path(cfg["profiles_dir"]).expanduser()
    prof_dir.mkdir(parents=True, exist_ok=True)
    if not any(prof_dir.glob("*.md")):
        seed = APP_ROOT / "seed_profiles"
        if seed.is_dir():
            for src in sorted(seed.glob("*.md")):
                dst = prof_dir / src.name
                if not dst.exists():
                    dst.write_bytes(src.read_bytes())
                    log_fn(f"seeded profile: {src.name}")
    (vault / "sessions").mkdir(parents=True, exist_ok=True)


def _model_cfg_entry(entry, downloaded_path=None, ngl=0):
    return {
        "label": entry["label"],
        "file": entry["file"],
        "context": int(entry.get("context", 16384) or 16384),
        "threads": max(1, min(8, os.cpu_count() or 4)),
        "ubatch": 256,
        "kv_type": "q4_0",
        "ngl": int(ngl),
    }


def _configure_local_provider(cfg, root, model, context, label_suffix=""):
    """Point provider mode at a local OpenAI-compatible endpoint (no off-device warning)."""
    base = str(root).rstrip("/") + "/v1"
    ctx = int(context or 16384)
    label = f"{model}" + (f" ({label_suffix})" if label_suffix else "")
    cfg["backend"] = "provider"
    cfg["provider"] = {
        "base_url": base,
        "model": model,
        "api_key": "",
        "context": ctx,
        "warn_on_vault_send": False,
        "local": True,
    }
    cfg["model_control"] = "none"
    cfg["auto_load_model"] = False
    cfg["embed_enabled"] = False
    cfg["models"] = {"provider-default": {"label": label, "file": model,
                                          "context": ctx, "provider": True}}
    cfg["model_slots"] = {"default": "provider-default", "compact": "provider-default"}


def _fmt_bytes(n):
    n = int(n or 0)
    if n >= 1024 ** 3:
        return f"{n / (1024 ** 3):.1f} GB"
    if n >= 1024 ** 2:
        return f"{n / (1024 ** 2):.0f} MB"
    return f"{n} B"


def cmd_setup(args):
    if args.config:
        config_path = Path(args.config).expanduser()
    elif os.environ.get("THOTH_CONFIG"):
        config_path = Path(os.environ["THOTH_CONFIG"]).expanduser()
    else:
        config_path = paths.default_config_path()
    if config_path.is_file():
        try:
            cfg = load_config(config_path)
        except Exception as e:
            log(f"existing config could not be read ({e}); starting from defaults")
            cfg = _new_config(config_path)
    else:
        cfg = _new_config(config_path)
    cfg["_config_path"] = str(config_path)
    assume = bool(args.yes) or (not sys.stdin.isatty() and not any(
        [args.vault, args.provider_url, args.model_default, args.ollama_url,
         args.ollama_model]))
    # Vault
    if args.vault:
        vault = str(Path(args.vault).expanduser())
    elif assume and cfg.get("vault"):
        vault = cfg["vault"]
    else:
        vault = _ask(f"Vault folder [{cfg.get('vault')}]: ", cfg.get("vault")) or cfg.get("vault")
    cfg["vault"] = str(Path(vault).expanduser())
    # keep derived paths aligned when they still point at old defaults
    if args.vault or not cfg.get("profiles_dir") or str(Path(cfg.get("profiles_dir", "")).expanduser()).startswith(str(paths.default_vault_path())):
        cfg["profiles_dir"] = str(Path(cfg["vault"]) / "00-system" / "profiles")
        cfg["skills_dir"] = str(Path(cfg["vault"]) / "00-system" / "skills")
    if args.vault or not cfg.get("book_output_dir") or str(Path(cfg.get("book_output_dir", "")).expanduser()).startswith(str(paths.default_vault_path())):
        cfg["book_output_dir"] = str(Path(cfg["vault"]) / "print")
    dvals = paths.default_config_values()
    for k in ("skills_dir", "models_dir", "tools_dir", "logs_dir", "state_dir", "cache_dir", "runtime_dir",
              "library_dir", "index_path", "git_dir", "config_dir", "data_dir"):
        if not cfg.get(k):
            cfg[k] = dvals[k]
    for k in ("skills_dir", "models_dir", "tools_dir", "logs_dir", "state_dir", "cache_dir", "runtime_dir",
              "library_dir", "index_path", "git_dir", "config_dir", "data_dir"):
        cfg[k] = str(Path(cfg[k]).expanduser())
    _ensure_dirs(cfg)
    _copy_starter(cfg)

    # Detect hardware and recommend tier
    cat = catalog()
    hw = hardware.detect_hardware()
    rec = hardware.recommend_for_hw(hw, cat)
    gpu = hw.get("gpu") or {}
    log(f"Detected: {hw['platform']} · CPU {hw['cpu_count']} cores · RAM {hw['ram_gb']} GB · "
        f"GPU {gpu.get('name') or 'none'} ({gpu.get('vram_gb', 0)} GB) · free disk {hw.get('free_disk_gb')} GB")
    log(f"Recommended tier: {rec['label']} ({rec['tier']}) — {rec['notes']}")

    # Auto-detect local BYO backends/models (Ollama, running llama-server, nearby GGUF files).
    ollama_info = discovery.detect_ollama(args.ollama_url)
    llama_info = discovery.detect_llama_server([cfg.get("llama_url")])
    if ollama_info.get("detected"):
        names = [m["name"] for m in ollama_info.get("models") or []]
        if names:
            log(f"Detected local Ollama at {ollama_info['url']} ({len(names)} model"
                f"{'s' if len(names) != 1 else ''}): {', '.join(names[:5])}"
                + (" ..." if len(names) > 5 else ""))
        else:
            log(f"Detected Ollama at {ollama_info['url']}, but no models are pulled yet "
                "(use `ollama pull <model>` first).")
    if llama_info.get("detected"):
        log(f"Detected running llama-server at {llama_info['url']} serving: "
            f"{', '.join(llama_info.get('models') or [])}")

    backend_choice = args.backend
    if not backend_choice:
        backend_options = [
            {"id": "local", "label": "Lightweight local models (download Qwen shelf)"},
            {"id": "byo", "label": "Bring your own local llama-server/GGUF"},
        ]
        if ollama_info.get("detected") and ollama_info.get("models"):
            names = [m["name"] for m in ollama_info["models"]]
            backend_options.append({
                "id": "ollama",
                "label": f"Use detected Ollama ({', '.join(names[:3])}{' ...' if len(names) > 3 else ''})",
                "notes": f"local endpoint {ollama_info['url']} — no vault content leaves this device",
            })
        else:
            backend_options.append({
                "id": "ollama",
                "label": "Connect to local Ollama",
                "notes": f"{ollama_info['url']} — not detected; start Ollama or enter its URL",
            })
        backend_options.append({"id": "provider", "label": "Connect to an OpenAI-compatible provider"})
        backend_choice = _ask_choice("Inference backend:", backend_options,
                                     default_idx=0, assume=assume)
    cfg["setup_mode"] = backend_choice

    if backend_choice == "ollama":
        target = args.ollama_url or _ask(f"Ollama URL [{ollama_info.get('url')}]: ",
                                         ollama_info.get("url"), assume)
        info = discovery.detect_ollama(target)
        if info.get("detected"):
            if info.get("models"):
                log(f"Ollama models at {info['url']}: "
                    + ", ".join(m["name"] for m in info["models"]))
            else:
                log(f"Ollama is running at {info['url']} but has no pulled models yet.")
        else:
            log(f"Ollama not detected at {info.get('url') or target} ({info.get('error') or 'unreachable'})")
        if args.ollama_model:
            model = args.ollama_model
        elif info.get("models"):
            if assume:
                model = info["models"][0]["name"]
            else:
                opts = [{"id": m["name"], "label": m["name"],
                         "notes": " · ".join(x for x in (m.get("parameter_size"), m.get("quantization"),
                                                          _fmt_bytes(m.get("size"))) if x)}
                        for m in info["models"]]
                model = _ask_choice("Choose Ollama model:", opts, default_idx=0)
        else:
            model = _ask("Ollama model name (pull one first with `ollama pull <model>`): ", "", assume)
        if not model:
            log("Ollama setup needs a model name. Pull a model or pass --ollama-model.")
            return 2
        ctx = int(args.ollama_context or args.provider_context
                  or (cfg.get("provider") or {}).get("context") or 16384)
        _configure_local_provider(cfg, info.get("url") or target, model, ctx, "Ollama, local")
        log(f"Ollama selected: {cfg['provider']['base_url']} · model {model} "
            "(local endpoint; no vault content leaves this device).")
    elif backend_choice == "provider":
        prov = cfg.get("provider") or {}
        base = args.provider_url or _ask(f"Provider base URL [{prov.get('base_url') or 'https://api.openai.com/v1'}]: ",
                                         prov.get("base_url") or "https://api.openai.com/v1", assume)
        model = args.provider_model or _ask(f"Provider model [{prov.get('model') or ''}]: ",
                                            prov.get("model") or "", assume)
        key = args.provider_key or _ask("API key (stored locally; blank for keyless local endpoint): ",
                                        prov.get("api_key") or "", assume)
        ctx = int(args.provider_context or prov.get("context") or 16384)
        if not base or not model:
            log("Provider requires base_url and model; aborting setup.")
            return 2
        cfg["backend"] = "provider"
        cfg["provider"] = {"base_url": base, "model": model, "api_key": key,
                           "context": ctx, "warn_on_vault_send": True}
        cfg["model_control"] = "none"
        cfg["auto_load_model"] = False
        cfg["embed_enabled"] = False
        cfg["models"] = {"provider-default": {"label": f"{model} (provider)", "file": model,
                                               "context": ctx, "provider": True}}
        cfg["model_slots"] = {"default": "provider-default", "compact": "provider-default"}
        log("Provider mode selected: chats and any vault/tool context go off-device; the app will warn first.")
    elif backend_choice == "byo":
        ggufs = discovery.find_gguf_files(
            extra_dirs=[cfg.get("models_dir"), Path.home() / "ThothModels", Path.home() / "models"],
            limit=20)
        def_path = args.model_default
        used_running = False
        if (not def_path and not args.llama_bin and llama_info.get("detected")
                and not ggufs):
            if assume or _ask_yes(
                    f"Detected running llama-server at {llama_info['url']} serving "
                    f"{llama_info['models'][0]}. Use it directly?", True, False):
                ctx = int(args.provider_context or (cfg.get("provider") or {}).get("context") or 16384)
                _configure_local_provider(cfg, llama_info["url"], llama_info["models"][0],
                                          ctx, "llama-server, local")
                log(f"Using detected llama-server: {cfg['provider']['base_url']} · "
                    f"model {llama_info['models'][0]}")
                used_running = True
        if not used_running:
            if ggufs:
                if assume and not def_path:
                    def_path = ggufs[0]["path"]
                    log(f"Auto-selected GGUF model: {def_path}")
                elif not def_path:
                    opts = [{"id": g["path"], "label": g["name"],
                             "notes": f"{Path(g['path']).parent} · {_fmt_bytes(g['bytes'])}"}
                            for g in ggufs]
                    opts.append({"id": "__manual__", "label": "Enter a GGUF path manually"})
                    pick = _ask_choice("Detected GGUF files — choose default model:", opts, 0)
                    def_path = "" if pick == "__manual__" else pick
            llama_bin = args.llama_bin or _ask(
                f"llama-server binary or path [{cfg.get('llama_bin') or 'llama-server'}]: ",
                cfg.get("llama_bin") or "llama-server", assume)
            if not def_path:
                def_path = _ask("Path to default GGUF model: ", "", assume)
            comp_path = args.model_compact or _ask(
                "Path to compact GGUF model (blank = same as default): ", def_path or "", assume)
            if not def_path:
                log("BYO local setup needs a GGUF path for the default slot.")
                return 2
            def_p = Path(def_path).expanduser()
            comp_p = Path(comp_path or def_path).expanduser()
            for p in (def_p, comp_p):
                if not p.is_file():
                    log(f"warning: model file not found yet: {p}")
            ngl = 0 if rec["tier"] == "mobile" else 99
            models = {
                "byo-default": {"label": def_p.stem, "file": def_p.name, "path": str(def_p),
                                "context": 16384, "threads": max(1, min(8, os.cpu_count() or 4)),
                                "ubatch": 256, "kv_type": "q4_0", "ngl": ngl},
            }
            slots = {"default": "byo-default", "compact": "byo-default"}
            if comp_p != def_p:
                models["byo-compact"] = {"label": comp_p.stem, "file": comp_p.name, "path": str(comp_p),
                                         "context": 16384, "threads": max(1, min(8, os.cpu_count() or 4)),
                                         "ubatch": 256, "kv_type": "q4_0", "ngl": ngl}
                slots["compact"] = "byo-compact"
            cfg["backend"] = "local"
            cfg["model_control"] = "local"
            cfg["auto_load_model"] = True
            cfg["llama_bin"] = llama_bin
            cfg["models"] = models
            cfg["model_slots"] = slots
            cfg["embed_enabled"] = bool(cfg.get("embed_enabled", False)) and (Path(cfg["models_dir"]) / cfg.get("embed_model_file", "")).is_file()
    else:
        tier_id = args.tier or (rec["tier"] if assume else _ask_choice(
            "Model tier:", [{"id": t["id"], "label": t["label"], "notes": t.get("notes", "")} for t in cat["tiers"]],
            default_idx=max(0, [t["id"] for t in cat["tiers"]].index(rec["tier"])), assume=assume))
        tier = next((t for t in cat["tiers"] if t["id"] == tier_id), None)
        if not tier:
            log(f"unknown tier: {tier_id}")
            return 2
        flavor = args.flavor or (("standard" if assume else _ask_choice(
            "Model flavor:", [{"id": "standard", "label": "Standard (official aligned Qwen)"},
                              {"id": "creative", "label": "Creative (community uncensored/abliterated)"}],
            default_idx=0, assume=assume)))
        def_id = tier["creative_default"] if flavor == "creative" else tier["default"]
        comp_id = tier["creative_compact"] if flavor == "creative" else tier["compact"]
        def_entry = cat["models"][def_id]
        comp_entry = cat["models"][comp_id]
        total_gb = (int(def_entry.get("bytes", 0)) + (0 if comp_id == def_id else int(comp_entry.get("bytes", 0)))) / (1024 ** 3)
        log(f"Selected tier {tier['label']} / {flavor}:")
        log(f"  default: {def_entry['label']} ({int(def_entry.get('bytes', 0)) / (1024 ** 3):.1f} GB)")
        log(f"  compact: {comp_entry['label']} ({int(comp_entry.get('bytes', 0)) / (1024 ** 3):.1f} GB)")
        do_dl = False
        if args.no_download:
            do_dl = False
        elif args.download_models:
            do_dl = True
        else:
            do_dl = _ask_yes(f"Download the selected models now (~{total_gb:.1f} GB)?", True, assume)
        if do_dl:
            for eid in dict.fromkeys([def_id, comp_id]):
                try:
                    tools.download_model_entry(cat["models"][eid], cfg["models_dir"], log=log)
                except Exception as e:
                    log(f"model download failed for {eid}: {e}")
                    log("You can re-run setup later or place the GGUF file in the models folder.")
        ngl = 0 if tier["id"] == "mobile" else 99
        cfg["backend"] = "local"
        cfg["model_control"] = "local"
        cfg["auto_load_model"] = True
        cfg["models"] = {}
        for eid in dict.fromkeys([def_id, comp_id]):
            cfg["models"][eid] = _model_cfg_entry(cat["models"][eid], ngl=ngl)
        cfg["model_slots"] = {"default": def_id, "compact": comp_id}
        # embedding model (optional; keyword search works without it)
        embed_entry = cat["models"].get(cat.get("embedding_model", ""))
        do_embed = bool(args.install_embed)
        if embed_entry and not args.skip_embed and not args.no_download:
            if not args.install_embed and not assume:
                do_embed = _ask_yes(f"Download embedding model {embed_entry['label']} (~{int(embed_entry.get('bytes',0))/(1024**2):.0f} MB) for semantic search?",
                                    True, assume=False)
        if embed_entry and do_embed:
            try:
                tools.download_model_entry(embed_entry, cfg["models_dir"], log=log)
            except Exception as e:
                log(f"embedding model download failed: {e}")
        cfg["embed_model_file"] = embed_entry["file"] if embed_entry else cfg.get("embed_model_file", "")
        cfg["embed_model_alias"] = embed_entry["file"] if embed_entry else cfg.get("embed_model_alias", "")
        cfg["embed_enabled"] = bool(embed_entry and (Path(cfg["models_dir"]) / embed_entry["file"]).is_file())

    # Optional PDF toolchain
    pdf_status = tools.tool_status(cfg)["pdf"]
    if args.install_pdf:
        res = tools.install_pdf_tools(cfg, log=log)
        if res.get("pandoc"): cfg["pandoc_bin"] = res["pandoc"]
        if res.get("tectonic"): cfg["tectonic_bin"] = res["tectonic"]
    elif args.skip_pdf:
        if not pdf_status["ready"]:
            log("PDF tools skipped: Build PDF will remain unavailable until pandoc + Tectonic are installed.")
    elif not pdf_status["ready"]:
        if _ask_yes("Install PDF toolchain (portable pandoc + Tectonic) into Thoth's tools folder?",
                    True, assume):
            res = tools.install_pdf_tools(cfg, log=log)
            if res.get("pandoc"): cfg["pandoc_bin"] = res["pandoc"]
            if res.get("tectonic"): cfg["tectonic_bin"] = res["tectonic"]
        else:
            log("PDF tools skipped: Build PDF will remain unavailable until installed.")
    else:
        log("PDF tools already available.")

    # Optional voice toolchain
    voice_status = tools.tool_status(cfg)["voice"]
    if args.install_voice:
        res = tools.install_voice_tools(cfg, log=log)
        _apply_voice_result(cfg, res)
    elif args.skip_voice:
        if not voice_status["ready"]:
            log("Voice tools skipped: Voice controls will remain unavailable until installed.")
    elif not voice_status["ready"]:
        if _ask_yes("Install voice toolchain (portable ffmpeg + whisper.cpp + Piper TTS + models)?",
                    True, assume):
            res = tools.install_voice_tools(cfg, log=log)
            _apply_voice_result(cfg, res)
        else:
            log("Voice tools skipped: Voice controls will remain unavailable until installed.")
    else:
        log("Voice tools already available.")

    try:
        saved = save_config(cfg, config_path)
    except Exception as e:
        log(f"could not save config: {e}")
        return 1
    log(f"\nSetup complete. Config saved to {saved}")
    log(f"Vault: {cfg['vault']}\nStart with: thoth run")
    return 0


def _apply_voice_result(cfg, res):
    tdir = Path(cfg["tools_dir"]).expanduser()
    mdir = Path(cfg["models_dir"]).expanduser()
    if res.get("whisper"):
        cfg["whisper_bin"] = res["whisper"]
    elif (tdir / ("whisper-cli.exe" if sys.platform == "win32" else "whisper-cli")).is_file():
        cfg["whisper_bin"] = str(tdir / ("whisper-cli.exe" if sys.platform == "win32" else "whisper-cli"))
    if res.get("whisper_model"):
        cfg["whisper_model"] = res["whisper_model"]
    else:
        cfg["whisper_model"] = str(mdir / "ggml-base.en.bin")
    if res.get("ffmpeg"):
        cfg["ffmpeg_bin"] = res["ffmpeg"]
    if res.get("piper"):
        cfg["tts_bin"] = res["piper"]
        cfg["tts_backend"] = "piper"
    if res.get("piper_model"):
        cfg["piper_model"] = res["piper_model"]
    else:
        cfg["piper_model"] = str(mdir / "en_US-lessac-medium.onnx")
    if res.get("errors"):
        log("Voice setup warnings: " + "; ".join(res["errors"]))


def cmd_run(args):
    config_path = Path(args.config).expanduser() if args.config else None
    try:
        cfg = load_config(config_path)
    except FileNotFoundError:
        log("No config found. Run setup first: thoth setup")
        return 1
    _ensure_dirs(cfg)
    from server.thothd import make_server
    srv, cfg, store, manager, vault, proposals, books, embed, library, voice = make_server(cfg, host=args.host, port=args.port)
    host, port = srv.server_address[0], srv.server_address[1]
    url = f"http://{host}:{port}"
    log(f"Thoth Workbench running at {url}  (vault: {cfg['vault']}, backend: {cfg.get('backend', 'local')})")
    log("Press Ctrl+C to stop.")
    if not args.no_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        log("\nshutting down")
    finally:
        srv.server_close()
    return 0


def cmd_healthcheck(args):
    config_path = Path(args.config).expanduser() if args.config else paths.default_config_path()
    if not config_path.is_file():
        if os.environ.get("THOTH_CONFIG"):
            config_path = Path(os.environ["THOTH_CONFIG"]).expanduser()
        if not config_path.is_file():
            log(f"FAIL  config not found: {config_path} (run thoth setup)")
            return 1
    try:
        cfg = load_config(config_path)
    except Exception as e:
        log(f"FAIL  config load: {e}")
        return 1
    checks = []  # (ok, level, name, detail)
    def add(ok, name, detail="", warn=False):
        checks.append((bool(ok), "WARN" if warn else "FAIL", name, detail))
    add(True, "config loaded", str(config_path))
    vault = Path(cfg["vault"]).expanduser()
    add(vault.is_dir(), "vault folder exists", str(vault), warn=True)
    writable = vault.is_dir() and os.access(vault, os.W_OK)
    add(writable, "vault writable", str(vault), warn=True)
    prof = Path(cfg["profiles_dir"]).expanduser()
    add(prof.is_dir(), "profiles folder exists", str(prof), warn=True)
    ts = tools.tool_status(cfg)
    add(ts["pdf"]["ready"], "PDF toolchain", ts["pdf"]["message"], warn=True)
    add(ts["voice"]["ready"], "Voice toolchain", ts["voice"]["message"], warn=True)
    try:
        from server.models import ModelManager
        m = ModelManager(cfg)
        st = m.status()
        if cfg.get("backend") == "provider":
            local = bool((cfg.get("provider") or {}).get("local"))
            add(st["healthy"], "local endpoint configured" if local else "provider backend configured",
                f"{st.get('alias') or ''} @ {(cfg.get('provider') or {}).get('base_url','')}", warn=False)
        else:
            add(st["healthy"], "local model backend healthy",
                st.get("alias") or f"start llama-server at {cfg.get('llama_url')}", warn=True)
    except Exception as e:
        add(False, "model backend", str(e), warn=True)
    failed = 0
    for ok, level, name, detail in checks:
        if ok:
            log(f"PASS  {name}" + (f": {detail}" if detail else ""))
        else:
            if level == "FAIL":
                failed += 1
            log(f"{level}  {name}" + (f": {detail}" if detail else ""))
    log(f"\n{'HEALTHY' if failed == 0 else 'UNHEALTHY'}: {len(checks) - failed} checks passed")
    return 0 if failed == 0 else 1


def _profiles_config_path(args):
    if getattr(args, "config", None):
        return Path(args.config).expanduser()
    if os.environ.get("THOTH_CONFIG"):
        return Path(os.environ["THOTH_CONFIG"]).expanduser()
    return paths.default_config_path()


def _backup_profiles(vault, profiles_dir, app_version=""):
    stamp = time.strftime("%Y%m%d-%H%M%S")
    base = vault / "00-system" / "profile-backups"
    dest = base / stamp
    n = 2
    while dest.exists():
        dest = base / f"{stamp}-{n}"
        n += 1
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(profiles_dir, dest)
    try:
        (dest / "backup-info.txt").write_text(
            f"Thoth Workbench profile backup\ncreated: {time.strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"app_version: {app_version or 'unknown'}\nsource: {profiles_dir}\n",
            encoding="utf-8")
    except OSError:
        pass
    return dest


def cmd_profiles(args):
    action = getattr(args, "profiles_cmd", None)
    if not action:
        log("Usage: thoth profiles backup | sync [--update-defaults] [--no-backup]")
        return 2
    cfg_path = _profiles_config_path(args)
    if not cfg_path.is_file():
        log(f"No Thoth config found at {cfg_path}; skipping profile {action}.")
        return 0
    try:
        cfg = load_config(cfg_path)
    except Exception as e:
        log(f"Could not load config: {e}")
        return 1
    vault = Path(cfg["vault"]).expanduser()
    profiles_dir = Path(cfg.get("profiles_dir") or (vault / "00-system" / "profiles")).expanduser()
    if not profiles_dir.is_dir():
        log(f"No profile folder found at {profiles_dir}; skipping profile {action}.")
        return 0
    version = getattr(args, "version", "") or ""
    if action == "backup":
        if not any(profiles_dir.glob("*.md")):
            log("No profiles found to back up.")
            return 0
        dest = _backup_profiles(vault, profiles_dir, version)
        log(f"Profile backup saved to: {dest}")
        return 0
    # sync
    seed = APP_ROOT / "seed_profiles"
    if not seed.is_dir():
        log("Bundled seed_profiles folder not found.")
        return 1
    if getattr(args, "update_defaults", False) and any(profiles_dir.glob("*.md")) and not getattr(args, "no_backup", False):
        dest = _backup_profiles(vault, profiles_dir, version)
        log(f"Profile backup saved to: {dest}")
    added, updated, kept = [], [], []
    for src in sorted(seed.glob("*.md")):
        dst = profiles_dir / src.name
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            added.append(src.name)
        elif getattr(args, "update_defaults", False):
            if dst.read_bytes() != src.read_bytes():
                shutil.copy2(src, dst)
                updated.append(src.name)
            else:
                kept.append(src.name)
        else:
            kept.append(src.name)
    log("Profile sync complete: "
        f"added={len(added)} updated={len(updated)} kept/untouched={len(kept)}")
    if added:
        log("  added: " + ", ".join(added))
    if updated:
        log("  updated: " + ", ".join(updated))
    return 0


def cmd_discover(args):
    ollama = discovery.detect_ollama(args.ollama_url)
    llama = discovery.detect_llama_server()
    ggufs = discovery.find_gguf_files(extra_dirs=[args.search_dir] if args.search_dir else None,
                                      limit=args.limit)
    if args.json:
        log(json.dumps({"ollama": ollama, "llama_server": llama, "gguf": ggufs}, indent=2))
        return 0
    if ollama.get("detected"):
        log(f"Ollama: detected at {ollama['url']}")
        if ollama.get("models"):
            for m in ollama["models"]:
                extra = " · ".join(x for x in (m.get("parameter_size"), m.get("quantization"),
                                               _fmt_bytes(m.get("size"))) if x)
                log(f"  - {m['name']}" + (f" ({extra})" if extra else ""))
        else:
            log("  (no models pulled yet)")
    else:
        log(f"Ollama: not detected at {ollama.get('url')} ({ollama.get('error') or 'unreachable'})")
    if llama.get("detected"):
        log(f"llama-server: detected at {llama['url']} serving {', '.join(llama.get('models') or [])}")
    else:
        log("llama-server: not detected at http://127.0.0.1:8080")
    if ggufs:
        log("GGUF files found:")
        for g in ggufs:
            log(f"  - {g['path']} ({_fmt_bytes(g['bytes'])})")
    else:
        log("GGUF files: none found in common folders")
    return 0


def cmd_models(args):
    cat = catalog()
    log("Tiers:")
    for t in cat["tiers"]:
        log(f"  {t['id']:8s} {t['label']:18s} default={t['default']} compact={t['compact']}")
    if args.verbose:
        log("\nModels:")
        for mid, m in cat["models"].items():
            gb = int(m.get("bytes", 0)) / (1024 ** 3)
            log(f"  {mid:36s} {gb:5.2f} GB  {m['label']}  ({m.get('license')})")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="thoth", description="Thoth Workbench")
    sub = ap.add_subparsers(dest="cmd")

    sp = sub.add_parser("setup", help="configure vault, backend/models, and optional PDF/voice tools")
    sp.add_argument("--config")
    sp.add_argument("--yes", action="store_true", help="accept defaults without prompts")
    sp.add_argument("--vault")
    sp.add_argument("--backend", choices=["local", "byo", "ollama", "provider"])
    sp.add_argument("--tier")
    sp.add_argument("--flavor", choices=["standard", "creative"])
    sp.add_argument("--no-download", action="store_true")
    sp.add_argument("--download-models", action="store_true")
    sp.add_argument("--install-embed", action="store_true")
    sp.add_argument("--skip-embed", action="store_true")
    sp.add_argument("--provider-url")
    sp.add_argument("--provider-model")
    sp.add_argument("--provider-key")
    sp.add_argument("--provider-context", type=int)
    sp.add_argument("--ollama-url")
    sp.add_argument("--ollama-model")
    sp.add_argument("--ollama-context", type=int)
    sp.add_argument("--llama-bin")
    sp.add_argument("--model-default")
    sp.add_argument("--model-compact")
    sp.add_argument("--install-pdf", action="store_true")
    sp.add_argument("--skip-pdf", action="store_true")
    sp.add_argument("--install-voice", action="store_true")
    sp.add_argument("--skip-voice", action="store_true")
    sp.set_defaults(func=cmd_setup)

    rp = sub.add_parser("run", help="start the local web UI/server")
    rp.add_argument("--config")
    rp.add_argument("--host")
    rp.add_argument("--port", type=int)
    rp.add_argument("--no-browser", action="store_true")
    rp.set_defaults(func=cmd_run)

    hp = sub.add_parser("healthcheck", help="check config, vault, backend, tools")
    hp.add_argument("--config")
    hp.set_defaults(func=cmd_healthcheck)

    pp = sub.add_parser("profiles", help="back up or sync bundled starter profiles")
    psub = pp.add_subparsers(dest="profiles_cmd")
    pb = psub.add_parser("backup", help="back up vault profiles to 00-system/profile-backups/<timestamp>/")
    pb.add_argument("--config")
    pb.add_argument("--version", default="")
    pb.set_defaults(func=cmd_profiles)
    ps = psub.add_parser("sync", help="add missing starter profiles; optionally update existing starter profiles")
    ps.add_argument("--config")
    ps.add_argument("--update-defaults", action="store_true",
                    help="overwrite existing bundled starter profiles (backup is created first)")
    ps.add_argument("--no-backup", action="store_true")
    ps.add_argument("--version", default="")
    ps.set_defaults(func=cmd_profiles)
    pp.set_defaults(func=cmd_profiles)

    dp = sub.add_parser("discover", help="auto-detect Ollama, llama-server, and local GGUF models")
    dp.add_argument("--ollama-url")
    dp.add_argument("--search-dir")
    dp.add_argument("--limit", type=int, default=25)
    dp.add_argument("--json", action="store_true")
    dp.set_defaults(func=cmd_discover)

    mp = sub.add_parser("models", help="show the model catalog")
    mp.add_argument("-v", "--verbose", action="store_true")
    mp.set_defaults(func=cmd_models)

    raw = list(sys.argv[1:] if argv is None else argv)
    commands = {"setup", "run", "healthcheck", "discover", "models", "profiles"}
    if not raw or (raw[0] not in commands and raw[0] not in ("-h", "--help")):
        raw = ["run"] + raw
    args = ap.parse_args(raw)
    if not getattr(args, "cmd", None):
        args = ap.parse_args(["run"] + raw)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
