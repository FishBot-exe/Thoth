"""Agent Skills-compatible skill registry and importer (SKILL.md folders)."""
import json
import re
import shutil
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path

try:
    from .vault import norm_rel
except ImportError:
    from vault import norm_rel

NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MAX_NAME = 64
MAX_DESC = 1024


class SkillError(ValueError):
    pass


def _scalar(raw):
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
    return raw


def parse_skill_text(text, directory_name=None):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.startswith("---\n"):
        raise SkillError("SKILL.md must start with YAML front matter")
    end = text.find("\n---", 4)
    if end == -1:
        raise SkillError("SKILL.md front matter is not closed")
    header = text[4:end]
    body = text[end + 4:]
    if body.startswith("\n"):
        body = body[1:]
    front = {}
    i = 0
    lines = header.splitlines()
    while i < len(lines):
        line = lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        if ":" not in line:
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
            front[key] = "\n".join(stripped) if style == "|" else " ".join(x.strip() for x in stripped if x.strip())
            continue
        if raw == "":
            i += 1
            items = []
            nested = {}
            while i < len(lines):
                nxt = lines[i]
                if not nxt.strip():
                    i += 1
                    continue
                m = re.match(r"^\s{2,}([A-Za-z0-9_-]+)\s*:\s*(.*)$", nxt)
                if m:
                    nested[m.group(1)] = _scalar(m.group(2))
                    i += 1
                    continue
                m = re.match(r"^\s*-\s+(.*)$", nxt)
                if m:
                    items.append(_scalar(m.group(1)))
                    i += 1
                    continue
                break
            front[key] = nested if nested and not items else items
            continue
        if raw.startswith("[") and raw.endswith("]"):
            try:
                front[key] = json.loads(raw)
            except Exception:
                inner = raw[1:-1].strip()
                front[key] = [_scalar(x) for x in inner.split(",")] if inner else []
        else:
            front[key] = _scalar(raw)
        i += 1
    name = str(front.get("name") or "").strip()
    desc = str(front.get("description") or "").strip()
    if not name:
        raise SkillError("skill name is required")
    if not NAME_RE.fullmatch(name) or len(name) > MAX_NAME:
        raise SkillError("skill name must be lowercase letters/numbers/hyphens (1-64 chars)")
    if directory_name and name != directory_name:
        raise SkillError(f"skill name '{name}' must match folder name '{directory_name}'")
    if not desc:
        raise SkillError("skill description is required")
    if len(desc) > MAX_DESC:
        raise SkillError("skill description is too long (max 1024)")
    allowed_raw = front.get("allowed-tools", front.get("allowed_tools", ""))
    if isinstance(allowed_raw, str):
        allowed = [x for x in re.split(r"[\s,]+", allowed_raw.strip()) if x]
    elif isinstance(allowed_raw, list):
        allowed = [str(x).strip() for x in allowed_raw if str(x).strip()]
    else:
        allowed = []
    metadata = front.get("metadata") if isinstance(front.get("metadata"), dict) else {}
    return {
        "name": name,
        "description": desc,
        "license": str(front.get("license") or ""),
        "compatibility": str(front.get("compatibility") or ""),
        "allowed_tools": allowed,
        "metadata": metadata,
        "body": body,
        "raw_front": {k: v for k, v in front.items() if k not in (
            "name", "description", "license", "compatibility", "allowed-tools", "allowed_tools", "metadata")},
    }


def render_skill_text(name, description, body, allowed_tools=None, license_text="", compatibility=""):
    if not NAME_RE.fullmatch(name or "") or len(name) > MAX_NAME:
        raise SkillError("skill name must be lowercase letters/numbers/hyphens (1-64 chars)")
    desc = " ".join(str(description or "").split())
    if not desc or len(desc) > MAX_DESC:
        raise SkillError("description is required (max 1024 chars)")
    lines = ["---", f"name: {name}", f"description: {json.dumps(desc, ensure_ascii=False)}"]
    if license_text:
        lines.append(f"license: {json.dumps(str(license_text), ensure_ascii=False)}")
    if compatibility:
        lines.append(f"compatibility: {json.dumps(str(compatibility), ensure_ascii=False)}")
    if allowed_tools:
        lines.append(f"allowed-tools: {' '.join(allowed_tools)}")
    lines.append("---")
    body = (body or "").replace("\r\n", "\n").rstrip("\n")
    return "\n".join(lines) + "\n" + body + "\n"


class SkillStore:
    def __init__(self, cfg, builtin_dir=None):
        self.cfg = cfg
        self.builtin_dir = Path(builtin_dir or (Path(__file__).resolve().parent.parent / "skills"))
        vault = Path(cfg.get("vault", ".")).expanduser()
        raw = cfg.get("skills_dir") or (vault / "00-system" / "skills")
        self.user_dir = Path(raw).expanduser()
        self.user_dir.mkdir(parents=True, exist_ok=True)

    def _parse_dir(self, d, source):
        p = Path(d) / "SKILL.md"
        if not p.is_file():
            return None
        data = parse_skill_text(p.read_text(encoding="utf-8"), directory_name=Path(d).name)
        data.update({"id": data["name"], "source": source, "path": str(p),
                     "dir": str(Path(d))})
        return data

    def _all(self):
        found = {}
        for source, root in (("builtin", self.builtin_dir), ("user", self.user_dir)):
            if not root.is_dir():
                continue
            for d in sorted(root.iterdir()):
                if not d.is_dir() or d.name.startswith("."):
                    continue
                try:
                    skill = self._parse_dir(d, source)
                except Exception:
                    continue
                if skill:
                    found[skill["id"]] = skill
        return found

    def list(self):
        items = []
        for sid, s in sorted(self._all().items()):
            items.append({
                "id": sid, "name": s["name"], "description": s["description"],
                "source": s["source"], "allowed_tools": s["allowed_tools"],
                "license": s["license"], "compatibility": s["compatibility"],
                "metadata": s["metadata"],
            })
        items.sort(key=lambda x: (0 if x["source"] == "builtin" else 1, x["id"]))
        return items

    def get(self, skill_id):
        sid = str(skill_id or "")
        if not NAME_RE.fullmatch(sid):
            raise SkillError("invalid skill id")
        s = self._all().get(sid)
        if not s:
            raise FileNotFoundError(sid)
        return s

    def body_for(self, skill_ids):
        """Return list of (id, spec) for active ids that exist."""
        out = []
        for sid in skill_ids or []:
            try:
                out.append(self.get(sid))
            except Exception:
                continue
        return out

    def save(self, skill_id, data):
        sid = str(skill_id or "").strip()
        if not NAME_RE.fullmatch(sid) or len(sid) > MAX_NAME:
            raise SkillError("invalid skill name")
        if (self.builtin_dir / sid).is_dir():
            raise SkillError("built-in skills are read-only; duplicate/import under a new name to edit")
        name = str(data.get("name") or sid)
        if name != sid:
            raise SkillError("skill name must match its id")
        desc = str(data.get("description") or "")
        body = str(data.get("body") or "")
        allowed = data.get("allowed_tools") or []
        if isinstance(allowed, str):
            allowed = [x for x in re.split(r"[\s,]+", allowed.strip()) if x]
        text = render_skill_text(name, desc, body, allowed, data.get("license", ""),
                                 data.get("compatibility", ""))
        # validate round-trip before writing
        parse_skill_text(text, directory_name=sid)
        dest = self.user_dir / sid
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "SKILL.md").write_text(text, encoding="utf-8")
        return self.get(sid)

    def delete(self, skill_id):
        sid = str(skill_id or "")
        if not NAME_RE.fullmatch(sid):
            raise SkillError("invalid skill id")
        if (self.builtin_dir / sid).is_dir() and not (self.user_dir / sid).is_dir():
            raise SkillError("built-in skills cannot be deleted")
        target = (self.user_dir / sid).resolve()
        if self.user_dir.resolve() not in target.parents:
            raise SkillError("invalid skill path")
        if not target.is_dir():
            raise FileNotFoundError(sid)
        shutil.rmtree(target)

    def _import_dirs(self, root):
        root = Path(root)
        candidates = []
        if (root / "SKILL.md").is_file():
            candidates = [root]
        else:
            for p in sorted(root.rglob("SKILL.md")):
                candidates.append(p.parent)
        imported = []
        for d in candidates:
            try:
                data = parse_skill_text((Path(d) / "SKILL.md").read_text(encoding="utf-8"))
            except Exception as e:
                raise SkillError(str(e))
            sid = data["name"]
            dest = self.user_dir / sid
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(d, dest)
            imported.append(sid)
        if not imported:
            raise SkillError("no valid SKILL.md found in source")
        return imported

    def import_source(self, source):
        raw = str(source or "").strip()
        if not raw:
            raise SkillError("source is required")
        with tempfile.TemporaryDirectory(prefix="thoth-skill-") as td:
            tmp = Path(td)
            if raw.startswith(("http://", "https://", "git@", "ssh://")) or raw.endswith(".git"):
                if not shutil.which("git"):
                    raise SkillError("git is required to import from a repository URL")
                target = tmp / "repo"
                res = subprocess.run(["git", "clone", "--depth", "1", raw, str(target)],
                                     capture_output=True, text=True, timeout=120)
                if res.returncode != 0:
                    raise SkillError("git clone failed: " + (res.stderr or res.stdout).strip()[:300])
                return self._import_dirs(target)
            p = Path(raw).expanduser()
            if not p.exists():
                raise SkillError(f"source not found: {raw}")
            if p.is_dir():
                return self._import_dirs(p)
            if p.suffix.lower() == ".zip":
                ex = tmp / "zip"
                try:
                    with zipfile.ZipFile(p) as zf:
                        for info in zf.infolist():
                            if Path(info.filename).is_absolute() or ".." in Path(info.filename).parts:
                                raise SkillError("unsafe path in zip")
                        zf.extractall(ex)
                except SkillError:
                    raise
                except Exception as e:
                    raise SkillError(f"could not extract zip: {e}")
                return self._import_dirs(ex)
            if p.name.lower() == "skill.md":
                return self._import_dirs(p.parent)
            raise SkillError("source must be a skill folder, SKILL.md, zip, or Git URL")
