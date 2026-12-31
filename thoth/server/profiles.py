"""Markdown profile and character-card files stored in the vault.

Each profile is one Markdown file in ``profiles_dir`` (normally
``<vault>/00-system/profiles``)::

    ---
    name: Writer
    description: ...
    model: default
    temperature: 0.7
    top_p: 0.9
    max_tokens: 1200
    context: 16384
    enable_thinking: false
    kind: assistant
    skills: ["research-citations"]
    tools: ["search_vault", "read_file"]
    ---
    System prompt / personality goes here.

Character cards use the same file and editor with ``kind: character`` and card
fields (role, appearance, personality, scenario, first_message, ...).
The filename stem is the profile id. Files are editable in Obsidian and the
web app; no external YAML library is required.
"""
import json
import re
import shutil
import time
from pathlib import Path

ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
FRONT_KEYS = [
    "name", "description", "model", "temperature", "top_p",
    "max_tokens", "context", "enable_thinking", "kind", "planning", "skills", "tools",
]
CARD_KEYS = [
    "role", "appearance", "background", "personality", "voice", "goals",
    "relationships", "boundaries", "scenario", "first_message", "example_dialogue",
    "pov", "tense", "tone", "content_rating", "prose_style", "agency_rules",
    "continuity_notes", "tags", "alternate_greetings", "creator_notes",
    "archetype", "motifs", "writing_rules", "private_notes",
]
CARD_LIST_KEYS = {"tags", "alternate_greetings"}
DEFAULTS = {
    "name": "Untitled profile",
    "description": "",
    "model": "",
    "temperature": 0.7,
    "top_p": 0.9,
    "max_tokens": 1200,
    "context": 16384,
    "enable_thinking": False,
    "kind": "assistant",
    "planning": False,
    "skills": [],
    "tools": None,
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


def _parse_inline_value(raw):
    if raw.startswith("[") and raw.endswith("]"):
        try:
            val = json.loads(raw)
            if isinstance(val, list):
                return val
        except Exception:
            pass
        inner = raw[1:-1].strip()
        return [_parse_scalar(x) for x in inner.split(",")] if inner else []
    return _parse_scalar(raw)


def _render_scalar(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    text = "" if value is None else str(value)
    if re.fullmatch(r"[A-Za-z0-9 _.,()/+;%_-]*", text) and text.strip() == text \
            and text.lower() not in ("true", "false", "yes", "no", "on", "off", "null", "~") \
            and not re.fullmatch(r"-?\d+(\.\d+)?", text) and text != "" \
            and not text.startswith("-"):
        return text
    return json.dumps(text, ensure_ascii=False)


def parse_profile_text(text):
    """Return (front_dict, body). Tolerates missing front matter."""
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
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
            lines = header.splitlines()
            i = 0
            while i < len(lines):
                line = lines[i]
                if not line.strip() or line.lstrip().startswith("#") or ":" not in line:
                    i += 1
                    continue
                key, raw = line.split(":", 1)
                key = key.strip()
                raw = raw.strip()
                if not key:
                    i += 1
                    continue
                if raw in ("|", "|-", ">", ">-"):
                    style = raw[0]
                    i += 1
                    block = []
                    while i < len(lines):
                        nxt = lines[i]
                        if nxt.strip() == "":
                            block.append("")
                            i += 1
                            continue
                        if not (nxt.startswith(" ") or nxt.startswith("\t")):
                            break
                        block.append(nxt)
                        i += 1
                    nonempty = [b for b in block if b.strip()]
                    indent = min((len(b) - len(b.lstrip(" \t")) for b in nonempty), default=0)
                    stripped = [b[indent:] if len(b) >= indent else "" for b in block]
                    while stripped and stripped[-1] == "":
                        stripped.pop()
                    front[key] = "\n".join(stripped) if style == "|" else " ".join(
                        b.strip() for b in stripped if b.strip())
                    continue
                if raw == "":
                    j = i + 1
                    items = []
                    block = []
                    while j < len(lines):
                        nxt = lines[j]
                        if not nxt.strip():
                            j += 1
                            continue
                        m = re.match(r"^\s*-\s+(.*)$", nxt)
                        if m:
                            items.append(_parse_scalar(m.group(1)))
                            j += 1
                            continue
                        if nxt.startswith((" ", "\t")):
                            block.append(nxt.strip())
                            j += 1
                            continue
                        break
                    if items:
                        front[key] = items
                    elif block:
                        front[key] = "\n".join(block)
                    else:
                        front[key] = ""
                    i = j
                    continue
                front[key] = _parse_inline_value(raw)
                i += 1
    return front, body


def _render_block(key, text):
    lines = [f"{key}: |"]
    for ln in str(text).rstrip("\n").splitlines():
        lines.append("  " + ln)
    return lines


def render_profile_text(profile):
    data = dict(profile)
    body = data.pop("body", "")
    extras = data.pop("extras", None) or {}
    card = data.pop("card", None) or {}
    lines = ["---"]
    for key in ("name", "description", "model", "temperature", "top_p",
                "max_tokens", "context", "enable_thinking"):
        if key in data and data[key] is not None:
            lines.append(f"{key}: {_render_scalar(data[key])}")
    kind = data.get("kind") or "assistant"
    lines.append(f"kind: {_render_scalar(kind)}")
    lines.append(f"planning: {_render_scalar(bool(data.get('planning', False)))}")
    skills = data.get("skills")
    if skills:
        lines.append("skills: " + json.dumps(list(skills), ensure_ascii=False))
    if "tools" in data and data.get("tools") is not None:
        lines.append("tools: " + json.dumps(list(data["tools"]), ensure_ascii=False))
    for key in CARD_KEYS:
        val = card.get(key)
        if val is None or val == "" or val == []:
            continue
        if isinstance(val, list):
            lines.append(f"{key}: " + json.dumps([str(x) for x in val], ensure_ascii=False))
        elif isinstance(val, str) and ("\n" in val or len(val) > 120):
            lines.extend(_render_block(key, val))
        else:
            lines.append(f"{key}: {_render_scalar(val)}")
    for key in sorted(extras):
        if key not in FRONT_KEYS and key not in CARD_KEYS and key not in ("id", "body"):
            lines.append(f"{key}: {_render_scalar(extras[key])}")
    lines.append("---")
    body = (body or "").rstrip("\n")
    return "\n".join(lines) + "\n" + body + ("\n" if body else "")


def _clean_id_list(val, field):
    if val is None:
        return [] if field == "skills" else None
    if isinstance(val, str):
        val = [x for x in re.split(r"[\s,]+", val.strip()) if x]
    if not isinstance(val, list):
        raise ProfileError(f"{field} must be a list")
    out = []
    for item in val:
        s = str(item).strip()
        if not s:
            continue
        if len(s) > 64 or not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", s):
            raise ProfileError(f"{field} entries must be lowercase ids")
        if s not in out:
            out.append(s)
    if len(out) > 80:
        raise ProfileError(f"{field} has too many entries")
    return out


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
        if key in ("skills", "tools"):
            continue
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
        elif key == "kind":
            val = str(val or "assistant").strip().lower()
            if val not in ("assistant", "character"):
                raise ProfileError("kind must be assistant or character")
        elif key == "planning":
            if isinstance(val, str):
                val = val.strip().lower() in ("true", "yes", "on", "1")
            val = bool(val)
        out[key] = val

    out["skills"] = _clean_id_list(profile.get("skills"), "skills")
    out["tools"] = _clean_id_list(profile.get("tools"), "tools")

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

    card_in = profile.get("card") if isinstance(profile.get("card"), dict) else {}
    # allow card keys at top level too (useful for imports/tests)
    for key in CARD_KEYS:
        if key in profile and key not in card_in:
            card_in[key] = profile.get(key)
    card = {}
    for key in CARD_KEYS:
        if key not in card_in:
            continue
        val = card_in.get(key)
        if key in CARD_LIST_KEYS:
            if val is None or val == "":
                continue
            if isinstance(val, str):
                val = [x.strip() for x in val.split(",") if x.strip()]
            if not isinstance(val, list):
                raise ProfileError(f"card.{key} must be a list")
            card[key] = [str(x).strip() for x in val if str(x).strip()]
        else:
            if val is None:
                continue
            if not isinstance(val, str):
                val = str(val)
            if len(val) > 20000:
                raise ProfileError(f"card.{key} is too long (max 20000 chars)")
            if val.strip():
                card[key] = val.strip("\n")
    out["card"] = card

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
    card = {k: front[k] for k in CARD_KEYS if k in front}
    extras = {k: v for k, v in front.items() if k not in FRONT_KEYS and k not in CARD_KEYS}
    data = {k: front.get(k, DEFAULTS.get(k)) for k in FRONT_KEYS if k not in ("skills", "tools")}
    if "skills" in front:
        data["skills"] = front["skills"]
    if "tools" in front:
        data["tools"] = front["tools"]
    data["card"] = card
    data["body"] = body
    data["extras"] = extras
    try:
        clean = validate_profile(data, cfg)
    except ProfileError:
        clean = {**DEFAULTS, **{k: data.get(k, DEFAULTS.get(k)) for k in FRONT_KEYS
                                if k not in ("skills", "tools")},
                 "skills": data.get("skills") if isinstance(data.get("skills"), list) else [],
                 "tools": data.get("tools") if isinstance(data.get("tools"), list) else None,
                 "card": card, "body": body, "extras": extras}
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
            if not ID_RE.fullmatch(p.stem):
                continue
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
                "kind": prof.get("kind", "assistant"),
                "planning": bool(prof.get("planning", False)),
                "first_message": (prof.get("card") or {}).get("first_message", ""),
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
        merged = {**{k: current.get(k) for k in FRONT_KEYS + ["body", "extras", "card"]}, **data}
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
