"""Configuration loading for Thoth Workbench."""
import copy
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = ROOT / "config.json"


def _expand(value):
    if isinstance(value, str):
        return os.path.expanduser(value)
    return value


def load_config(path=None):
    cfg_path = Path(os.environ.get("THOTH_CONFIG", path or DEFAULT_CONFIG_PATH))
    with open(cfg_path, encoding="utf-8") as f:
        cfg = json.load(f)

    cfg = copy.deepcopy(cfg)
    env_map = {
        "THOTH_HOST": "host",
        "THOTH_PORT": "port",
        "THOTH_LLAMA_URL": "llama_url",
        "THOTH_VAULT": "vault",
        "THOTH_PROFILES_DIR": "profiles_dir",
        "THOTH_MODELS_DIR": "models_dir",
        "THOTH_LOGS_DIR": "logs_dir",
        "THOTH_DEFAULT_PROFILE": "default_profile",
        "THOTH_MODEL_CONTROL": "model_control",
        "THOTH_LLAMA_BIN": "llama_bin",
        "THOTH_STATE_DIR": "state_dir",
        "THOTH_INDEX_PATH": "index_path",
        "THOTH_BOOK_OUTPUT_DIR": "book_output_dir",
        "THOTH_BOOK_BUILD_MODE": "book_build_mode",
        "THOTH_GIT_DIR": "git_dir",
        "THOTH_LIBRARY_DIR": "library_dir",
        "THOTH_EMBED_URL": "embed_url",
        "THOTH_WHISPER_BIN": "whisper_bin",
        "THOTH_WHISPER_MODEL": "whisper_model",
        "THOTH_TTS_BIN": "tts_bin",
    }
    for env, key in env_map.items():
        if os.environ.get(env):
            cfg[key] = os.environ[env]

    cfg["port"] = int(cfg.get("port", 8090))
    cfg["min_free_mem_mb"] = int(cfg.get("min_free_mem_mb", 700))
    cfg["auto_load_model"] = bool(cfg.get("auto_load_model", True))

    for key in ("vault", "profiles_dir", "models_dir", "logs_dir", "llama_bin",
                "state_dir", "index_path", "book_output_dir", "git_dir", "library_dir",
                "whisper_model"):
        cfg[key] = _expand(cfg.get(key, ""))
    cfg["voice_enabled"] = str(cfg.get("voice_enabled", True)).lower() not in ("0", "false", "no", "off")
    cfg["voice_max_bytes"] = int(cfg.get("voice_max_bytes", 16000000))

    # llama_url is the root URL (no /v1 suffix); accept either form.
    url = str(cfg.get("llama_url", "http://127.0.0.1:8080")).rstrip("/")
    if url.endswith("/v1"):
        url = url[:-3]
    cfg["llama_url"] = url

    # Optional override of model definitions from a JSON env var (useful for tests).
    extra_models = os.environ.get("THOTH_MODELS_JSON")
    if extra_models:
        cfg["models"].update(json.loads(extra_models))

    cfg["root"] = str(ROOT)
    cfg["web_dir"] = str(ROOT / "web")
    cfg["seed_profiles_dir"] = str(ROOT / "seed_profiles")
    return cfg
