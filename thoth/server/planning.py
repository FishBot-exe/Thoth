"""Hidden, per-conversation scene planning state (lightweight planning mod).

Plans are stored outside the vault under ``state_dir/plans`` and are never returned to the
browser UI or included in session logs. The model updates/reads them through the internal
``update_scene_plan`` tool and the system prompt only.
"""
import hashlib
import json
import re
import time
from pathlib import Path

PLAN_FIELDS = ("intent", "next_beat", "threads", "tone")
MAX_FIELD_CHARS = 400


class PlanStore:
    def __init__(self, cfg):
        state_dir = Path(cfg.get("state_dir", "~/.thoth/state")).expanduser()
        self.dir = state_dir / "plans"
        self.dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def key(profile_id, conversation_id="", incoming=None):
        cid = str(conversation_id or "").strip()[:160]
        if not cid and isinstance(incoming, list):
            for m in incoming:
                if isinstance(m, dict) and m.get("role") == "user" and isinstance(m.get("content"), str):
                    cid = "first:" + m["content"][:500]
                    break
        raw = f"{profile_id}\n{cid or 'default'}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:40]

    def _path(self, plan_key):
        if not re.fullmatch(r"[0-9a-f]{16,64}", str(plan_key or "")):
            raise ValueError("invalid plan key")
        return self.dir / f"{plan_key}.json"

    def get(self, plan_key):
        try:
            path = self._path(plan_key)
            if not path.is_file():
                return None
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
        if not isinstance(data, dict):
            return None
        plan = {k: str(data.get(k, "")).strip()[:MAX_FIELD_CHARS]
                for k in PLAN_FIELDS if str(data.get(k, "")).strip()}
        return plan or None

    def set(self, plan_key, plan):
        if not isinstance(plan, dict):
            raise ValueError("plan must be an object")
        clean = {}
        for key in PLAN_FIELDS:
            val = plan.get(key)
            if val is None:
                continue
            text = " ".join(str(val).split())
            if not text:
                continue
            clean[key] = text[:MAX_FIELD_CHARS]
        if not clean.get("intent"):
            raise ValueError("plan intent is required")
        clean["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        path = self._path(plan_key)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
        return clean

    def clear(self, plan_key):
        try:
            self._path(plan_key).unlink()
        except FileNotFoundError:
            pass
