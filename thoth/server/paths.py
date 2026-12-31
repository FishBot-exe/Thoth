"""OS-appropriate config, data, and default runtime paths for Thoth Workbench."""
import os
import sys
from pathlib import Path


def app_name():
    return "Thoth" if sys.platform in ("win32", "darwin") else "thoth"


def config_dir():
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
        return base / "Thoth"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Thoth"
    base = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    return base / "thoth"


def data_dir():
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return base / "Thoth"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Thoth"
    base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return base / "thoth"


def default_config_path():
    return config_dir() / "config.json"


def default_vault_path():
    return Path.home() / "ThothVault"


def runtime_python():
    """Expected path of the portable Python runtime, if bootstrapped."""
    if sys.platform == "win32":
        return data_dir() / "runtime" / "python" / "python.exe"
    return data_dir() / "runtime" / "python" / "bin" / "python3"


def default_config_values():
    cfg_dir = config_dir()
    data = data_dir()
    vault = default_vault_path()
    return {
        "host": "127.0.0.1",
        "port": 8090,
        "backend": "local",
        "llama_url": "http://127.0.0.1:8080",
        "vault": str(vault),
        "profiles_dir": str(vault / "00-system" / "profiles"),
        "skills_dir": str(vault / "00-system" / "skills"),
        "models_dir": str(data / "models"),
        "tools_dir": str(data / "tools"),
        "logs_dir": str(data / "logs"),
        "state_dir": str(data / "state"),
        "cache_dir": str(data / "cache"),
        "runtime_dir": str(data / "runtime"),
        "library_dir": str(data / "library"),
        "index_path": str(data / "cache" / "vault-index.db"),
        "book_output_dir": str(vault / "print"),
        "git_dir": str(data / "state" / "vault.git"),
        "config_dir": str(cfg_dir),
        "data_dir": str(data),
    }
