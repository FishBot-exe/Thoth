"""Configuration loading for Thoth Workbench."""
import copy
import json
import os
import secrets
from pathlib import Path

try:
    from .paths import default_config_path, default_config_values
except ImportError:
    from paths import default_config_path, default_config_values

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_CONFIG_PATH = ROOT / "config.json"
DEFAULT_CONFIG_PATH = TEMPLATE_CONFIG_PATH
RUNTIME_ONLY = {"root", "web_dir", "seed_profiles_dir"}


def _expand(value):
    if isinstance(value, str):
        return os.path.expanduser(value)
    return value


def config_path_from_env(path=None):
    if path:
        return Path(path).expanduser()
    raw = os.environ.get("THOTH_CONFIG")
    if raw:
        return Path(raw).expanduser()
    user = default_config_path()
    if user.is_file():
        return user
    return TEMPLATE_CONFIG_PATH


def load_config(path=None):
    cfg_path = config_path_from_env(path)
    with open(cfg_path, encoding="utf-8") as f:
        cfg = json.load(f)
    cfg = copy.deepcopy(cfg)
    # Fill missing keys from OS-appropriate defaults when loading a partial/older config.
    base = default_config_values()
    base.update(cfg)
    cfg = base

    env_map = {
        "THOTH_HOST": "host",
        "THOTH_PORT": "port",
        "THOTH_BACKEND": "backend",
        "THOTH_LLAMA_URL": "llama_url",
        "THOTH_VAULT": "vault",
        "THOTH_PROFILES_DIR": "profiles_dir",
        "THOTH_MODELS_DIR": "models_dir",
        "THOTH_TOOLS_DIR": "tools_dir",
        "THOTH_LOGS_DIR": "logs_dir",
        "THOTH_STATE_DIR": "state_dir",
        "THOTH_CACHE_DIR": "cache_dir",
        "THOTH_RUNTIME_DIR": "runtime_dir",
        "THOTH_DATA_DIR": "data_dir",
        "THOTH_DEFAULT_PROFILE": "default_profile",
        "THOTH_MODEL_CONTROL": "model_control",
        "THOTH_LLAMA_BIN": "llama_bin",
        "THOTH_INDEX_PATH": "index_path",
        "THOTH_BOOK_OUTPUT_DIR": "book_output_dir",
        "THOTH_GIT_DIR": "git_dir",
        "THOTH_LIBRARY_DIR": "library_dir",
        "THOTH_EMBED_URL": "embed_url",
        "THOTH_EMBED_MODEL_FILE": "embed_model_file",
        "THOTH_WHISPER_BIN": "whisper_bin",
        "THOTH_WHISPER_MODEL": "whisper_model",
        "THOTH_TTS_BIN": "tts_bin",
        "THOTH_PROVIDER_URL": "provider.base_url",
        "THOTH_PROVIDER_MODEL": "provider.model",
        "THOTH_PROVIDER_KEY": "provider.api_key",
    }
    for env, key in env_map.items():
        val = os.environ.get(env)
        if not val:
            continue
        if "." in key:
            parent, child = key.split(".", 1)
            cfg.setdefault(parent, {})[child] = val
            if key == "provider.api_key":
                cfg["_provider_key_from_env"] = True
        else:
            cfg[key] = val

    cfg["port"] = int(cfg.get("port", 8090))
    cfg["min_free_mem_mb"] = int(cfg.get("min_free_mem_mb", 700))
    alm = cfg.get("auto_load_model", True)
    if isinstance(alm, str):
        alm = alm.strip().lower() not in ("0", "false", "no", "off", "")
    cfg["auto_load_model"] = bool(alm)
    cfg["backend"] = str(cfg.get("backend", "local")).strip().lower() or "local"
    if cfg["backend"] not in ("local", "provider"):
        cfg["backend"] = "local"
    prov = cfg.get("provider")
    if not isinstance(prov, dict):
        prov = {}
    prov.setdefault("base_url", "")
    prov.setdefault("model", "")
    prov.setdefault("api_key", "")
    prov.setdefault("context", 16384)
    try:
        prov["context"] = int(prov.get("context", 16384))
    except (TypeError, ValueError):
        prov["context"] = 16384
    prov["warn_on_vault_send"] = str(prov.get("warn_on_vault_send", True)).strip().lower() not in (
        "0", "false", "no", "off")
    prov["local"] = str(prov.get("local", False)).strip().lower() in (
        "1", "true", "yes", "on")
    cfg["provider"] = prov
    if not isinstance(cfg.get("model_slots"), dict):
        cfg["model_slots"] = {}
    if not isinstance(cfg.get("models"), dict):
        cfg["models"] = {}

    if not cfg.get("skills_dir") and cfg.get("vault"):
        cfg["skills_dir"] = str(Path(cfg["vault"]) / "00-system" / "skills")
    if not cfg.get("piper_model") and cfg.get("models_dir"):
        cfg["piper_model"] = str(Path(cfg["models_dir"]) / "en_US-lessac-medium.onnx")
    for key in ("vault", "profiles_dir", "skills_dir", "models_dir", "tools_dir", "logs_dir",
                "llama_bin", "state_dir", "cache_dir", "runtime_dir", "data_dir", "index_path",
                "book_output_dir", "git_dir", "library_dir", "whisper_model", "whisper_bin",
                "ffmpeg_bin", "tts_bin", "piper_model", "pandoc_bin", "tectonic_bin"):
        if key in cfg:
            cfg[key] = _expand(cfg.get(key, ""))
    cfg["voice_enabled"] = str(cfg.get("voice_enabled", True)).lower() not in ("0", "false", "no", "off")
    cfg["voice_max_bytes"] = int(cfg.get("voice_max_bytes", 16000000))
    cfg["embed_enabled"] = str(cfg.get("embed_enabled", True)).lower() not in ("0", "false", "no", "off")

    # llama_url is the root URL (no /v1 suffix); accept either form.
    url = str(cfg.get("llama_url", "http://127.0.0.1:8080")).rstrip("/")
    if url.endswith("/v1"):
        url = url[:-3]
    cfg["llama_url"] = url

    extra_models = os.environ.get("THOTH_MODELS_JSON")
    if extra_models:
        cfg["models"].update(json.loads(extra_models))

    cfg["root"] = str(ROOT)
    cfg["web_dir"] = str(ROOT / "web")
    cfg["seed_profiles_dir"] = str(ROOT / "seed_profiles")
    cfg["_config_path"] = str(cfg_path)
    return cfg


def save_config(cfg, path=None):
    """Persist user-editable configuration (strips runtime-only keys and env-only secrets)."""
    target = Path(path or cfg.get("_config_path") or default_config_path()).expanduser()
    # Never overwrite the repository template config.
    try:
        if target.resolve() == TEMPLATE_CONFIG_PATH.resolve():
            target = default_config_path()
    except OSError:
        pass
    target.parent.mkdir(parents=True, exist_ok=True)
    data = {k: v for k, v in cfg.items()
            if k not in RUNTIME_ONLY and not k.startswith("_")}
    if cfg.get("_provider_key_from_env"):
        # Do not persist a secret that came only from the environment; preserve any
        # previously saved local key if one exists.
        existing_key = ""
        if target.is_file():
            try:
                old = json.loads(target.read_text(encoding="utf-8"))
                existing_key = str(((old.get("provider") or {}).get("api_key")) or "")
            except Exception:
                pass
        prov = dict(data.get("provider") or {})
        if existing_key:
            prov["api_key"] = existing_key
        else:
            prov.pop("api_key", None)
        data["provider"] = prov
    tmp = target.with_name(target.name + f".{secrets.token_hex(4)}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(target)
    return target
