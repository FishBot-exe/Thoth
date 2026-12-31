"""Markdown profile files stored in the vault.

Each profile is one Markdown file in ``profiles_dir`` (default
``~/vault/00-system/profiles``)::

    ---
    name: Writer
    description: ...
    model: qwen35-abliterated
    temperature: 0.7
    top_p: 0.9
    max_tokens: 1200
    context: 16384
    enable_thinking: false
    ---
    System prompt / personality goes here.

The filename stem is the profile id. Files are editable in Obsidian and in the
web app's profile editor. No YAML library is required.
"""
import json
import re
import shutil
import time
from pathlib import Path

ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
FRONT_KEYS = [
    "name", "description", "model", "temperature", "top_p",
    "max_tokens", "context", "enable_thinking",
]
DEFAULTS = {
    "name": "Untitled profile",
    "description": "",
    "model": "",
    "temperature": 0.7,
    "top_p": 0.9,
    "max_tokens": 1200,
    "context": 16384,
    "enable_thinking": False,
}


class ProfileError(ValueError):
    pass


def _parse_scalar(raw):
    raw = raw.strip()
    if not raw:
        return ""
    if raw.startswith('"'):
        try:
            return json.loads(raw)
        except Exception:
            return raw.strip('"')
    if raw.startswith("'") and raw.endswith("'") and len(raw) >= 2:
        return raw[1:-1].replace("''", "'")
    low = raw.lower()
    if low in ("true", "yes", "on"):
        return True
    if low in ("false", "no", "off"):
        return False
    if low in ("null", "~"):
        return None
    try:
        if re.fullmatch(r"-?\d+", raw):
            return int(raw)
        if re.fullmatch(r"-?\d+\.\d+", raw):
            return float(raw)
    except ValueError:
        pass
    return raw


def _render_scalar(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    text = "" if value is None else str(value)
    if re.fullmatch(r"[A-Za-z0-9 _.,()/+@;%-]*", text) and text.strip() == text \
            and text.lower() not in ("true", "false", "yes", "no", "on", "off", "null", "~") \
            and not re.fullmatch(r"-?\d+(\.\d+)?", text) and text != "":
        return text
    return json.dumps(text, ensure_ascii=False)


def parse_profile_text(text):
    """Return (front_dict, body). Tolerates missing front matter."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    front = {}
    body = text
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end != -1:
            header = text[4:end]
            rest = text[end + 4:]
            if rest.startswith("\n"):
                rest = rest[1:]
            body = rest
            for line in header.splitlines():
                if not line.strip() or line.lstrip().startswith("#"):
                    continue
                if ":" not in line:
                    continue
                key, raw = line.split(":", 1)
                key = key.strip()
                if key:
                    front[key] = _parse_scalar(raw)
    return front, body


def render_profile_text(profile):
    data = dict(profile)
    body = data.pop("body", "")
    extras = data.pop("extras", None) or {}
    lines = ["---"]
    for key in FRONT_KEYS:
        if key in data:
            lines.append(f"{key}: {_render_scalar(data[key])}")
    for key in sorted(extras):
        if key not in FRONT_KEYS and key not in ("id", "body"):
            lines.append(f"{key}: {_render_scalar(extras[key])}")
    lines.append("---")
    body = body.rstrip("\n")
    return "\n".join(lines) + "\n" + body + ("\n" if body else "")


def validate_profile(profile, cfg, partial=False):
    out = {}
    models = cfg.get("models", {})
    slots = cfg.get("model_slots") or {}
    default_model = "default" if slots.get("default") in models else next(iter(models), "")
    defaults = {
        **DEFAULTS,
        "model": default_model,
    }
    for key in FRONT_KEYS:
        val = profile.get(key, defaults.get(key))
        if key in ("name", "description"):
            if val is None:
                val = ""
            if not isinstance(val, str):
                raise ProfileError(f"{key} must be text")
            val = val.strip()
        elif key == "model":
            valid = isinstance(val, str) and (
                val in models or (val in slots and slots.get(val) in models)
            )
            if not valid:
                choices = list(models) + [k for k in slots if slots.get(k) in models]
                raise ProfileError(f"unknown model '{val}' (choose one of: {', '.join(choices)})")
        elif key == "temperature":
            try:
                val = float(val)
            except (TypeError, ValueError):
                raise ProfileError("temperature must be a number")
            if not (0.0 <= val <= 2.0):
                raise ProfileError("temperature must be between 0 and 2")
        elif key == "top_p":
            try:
                val = float(val)
            except (TypeError, ValueError):
                raise ProfileError("top_p must be a number")
            if not (0.0 <= val <= 1.0):
                raise ProfileError("top_p must be between 0 and 1")
        elif key == "max_tokens":
            try:
                val = int(val)
            except (TypeError, ValueError):
                raise ProfileError("max_tokens must be an integer")
            if not (16 <= val <= 8192):
                raise ProfileError("max_tokens must be between 16 and 8192")
        elif key == "context":
            try:
                val = int(val)
            except (TypeError, ValueError):
                raise ProfileError("context must be an integer")
            max_ctx = max(int(m.get("context", 16384)) for m in models.values()) if models else 16384
            if not (1024 <= val <= max_ctx):
                raise ProfileError(f"context must be between 1024 and {max_ctx}")
        elif key == "enable_thinking":
            if isinstance(val, str):
                val = val.strip().lower() in ("true", "yes", "on", "1")
            val = bool(val)
        out[key] = val

    if not out["name"]:
        raise ProfileError("name is required")
    if len(out["name"]) > 80:
        raise ProfileError("name is too long (max 80)")
    if len(out["description"]) > 300:
        raise ProfileError("description is too long (max 300)")

    body = profile.get("body", "")
    if body is None:
        body = ""
    if not isinstance(body, str):
        raise ProfileError("system prompt must be text")
    if len(body) > 20000:
        raise ProfileError("system prompt is too long (max 20000 chars)")
    out["body"] = body.strip("\n") + ("\n" if body.strip() else "")

    extras = profile.get("extras") or {}
    if isinstance(extras, dict):
        out["extras"] = extras
    return out


def slugify(name):
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    slug = slug[:48] or "profile"
    return slug


def profile_from_file(path, cfg):
    text = Path(path).read_text(encoding="utf-8")
    front, body = parse_profile_text(text)
    extras = {k: v for k, v in front.items() if k not in FRONT_KEYS}
    data = {k: front.get(k, DEFAULTS.get(k)) for k in FRONT_KEYS}
    data["body"] = body
    data["extras"] = extras
    try:
        clean = validate_profile(data, cfg)
    except ProfileError:
        # Keep a broken hand-edited file readable in the editor instead of crashing.
        clean = {**DEFAULTS, **{k: data.get(k, DEFAULTS.get(k)) for k in FRONT_KEYS},
                 "body": body, "extras": extras}
    clean["id"] = Path(path).stem
    clean["filename"] = Path(path).name
    return clean


class ProfileStore:
    def __init__(self, cfg):
        self.cfg = cfg
        self.dir = Path(cfg["profiles_dir"])
        self.dir.mkdir(parents=True, exist_ok=True)
        self._seed_if_empty()

    def _seed_if_empty(self):
        if any(self.dir.glob("*.md")):
            return
        seed_raw = self.cfg.get("seed_profiles_dir") or ""
        if not seed_raw:
            return
        seed_dir = Path(seed_raw)
        if seed_dir.is_dir():
            for src in sorted(seed_dir.glob("*.md")):
                shutil.copyfile(src, self.dir / src.name)

    def _path(self, profile_id):
        if not isinstance(profile_id, str) or not ID_RE.fullmatch(profile_id):
            raise ProfileError("invalid profile id")
        return self.dir / f"{profile_id}.md"

    def exists(self, profile_id):
        try:
            return self._path(profile_id).is_file()
        except ProfileError:
            return False

    def list(self):
        items = []
        for p in sorted(self.dir.glob("*.md")):
            try:
                prof = profile_from_file(p, self.cfg)
            except Exception:
                continue
            items.append({
                "id": prof["id"],
                "name": prof["name"],
                "description": prof.get("description", ""),
                "model": prof.get("model", ""),
                "temperature": prof.get("temperature", 0.7),
                "top_p": prof.get("top_p", 0.9),
                "max_tokens": prof.get("max_tokens", 1200),
                "context": prof.get("context", 16384),
                "enable_thinking": bool(prof.get("enable_thinking", False)),
            })
        items.sort(key=lambda x: (0 if x["id"] == self.cfg.get("default_profile") else 1, x["name"].lower()))
        return items

    def get(self, profile_id):
        path = self._path(profile_id)
        if not path.is_file():
            raise FileNotFoundError(profile_id)
        return profile_from_file(path, self.cfg)

    def _write(self, path, profile):
        text = render_profile_text(profile)
        tmp = path.with_suffix(".md.tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)

    def create(self, data):
        profile = validate_profile(data, self.cfg)
        base = slugify(profile["name"])
        candidate = base
        n = 2
        while self._path(candidate).exists():
            candidate = f"{base}-{n}"
            n += 1
        path = self._path(candidate)
        self._write(path, profile)
        out = dict(profile)
        out["id"] = candidate
        out["filename"] = path.name
        return out

    def update(self, profile_id, data):
        path = self._path(profile_id)
        if not path.is_file():
            raise FileNotFoundError(profile_id)
        current = profile_from_file(path, self.cfg)
        merged = {**{k: current.get(k) for k in FRONT_KEYS + ["body", "extras"]}, **data}
        profile = validate_profile(merged, self.cfg)
        self._write(path, profile)
        out = dict(profile)
        out["id"] = profile_id
        out["filename"] = path.name
        return out

    def delete(self, profile_id):
        path = self._path(profile_id)
        if not path.is_file():
            raise FileNotFoundError(profile_id)
        if len(list(self.dir.glob("*.md"))) <= 1:
            raise ProfileError("cannot delete the last profile")
        path.unlink()

    def default_id(self):
        preferred = self.cfg.get("default_profile")
        if preferred and self.exists(preferred):
            return preferred
        items = self.list()
        return items[0]["id"] if items else None
