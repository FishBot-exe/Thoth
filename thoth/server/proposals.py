"""Edit proposals: nothing touches disk until the user accepts."""
import difflib
import hashlib
import json
import re
import secrets
import shutil
import subprocess
import threading
import time
from pathlib import Path

try:
    from .vault import TEXT_EXTS, VaultError, norm_rel
except ImportError:
    from vault import TEXT_EXTS, VaultError, norm_rel


class ProposalError(ValueError):
    pass


def _diff(old_text, new_text, path):
    old_lines = (old_text or "").splitlines(keepends=True)
    new_lines = (new_text or "").splitlines(keepends=True)
    diff = difflib.unified_diff(
        old_lines, new_lines,
        fromfile=f"a/{path}", tofile=f"b/{path}", n=3,
    )
    lines = []
    for line in diff:
        if line.endswith("\n"):
            line = line[:-1]
        lines.append(line)
    return "\n".join(lines)


def _sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def _preferred_newline(text):
    m = re.search(r"\r\n|\n|\r", text or "")
    return m.group(0) if m else "\n"


def _normalize_newlines(text):
    return (text or "").replace("\r\n", "\n").replace("\r", "\n")


def _match_text(current, text):
    """Normalize both sides to LF for tool-provided text matching/diffs."""
    return _normalize_newlines(current), _normalize_newlines(text)


def _with_newline(text, newline):
    return _normalize_newlines(text).replace("\n", newline)


def _append_full(current, text):
    newline = _preferred_newline(current)
    current_norm = _normalize_newlines(current)
    sep = ""
    if current_norm:
        if not current_norm.endswith("\n"):
            sep += "\n"
        if not current_norm.endswith("\n\n"):
            sep += "\n"
    return _with_newline(current_norm + sep + _normalize_newlines(text), newline)


class ProposalStore:
    def __init__(self, cfg, vault):
        self.cfg = cfg
        self.vault = vault
        self.state_dir = Path(cfg.get("state_dir", "~/.thoth/state")).expanduser()
        self.dir = self.state_dir / "proposals"
        self.snapshots = self.state_dir / "snapshots"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.snapshots.mkdir(parents=True, exist_ok=True)
        gd = cfg.get("git_dir") or ""
        self.git_dir = Path(gd).expanduser() if gd else None
        self._lock = threading.RLock()

    def _path(self, proposal_id):
        if not isinstance(proposal_id, str) or not proposal_id.startswith("p-"):
            raise ProposalError("invalid proposal id")
        if any(c not in "0123456789abcdef-" for c in proposal_id[2:]):
            raise ProposalError("invalid proposal id")
        return self.dir / f"{proposal_id}.json"

    def _save(self, proposal):
        path = self._path(proposal["id"])
        tmp = path.with_name(path.name + f".{secrets.token_hex(4)}.tmp")
        tmp.write_text(json.dumps(proposal, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)

    def get(self, proposal_id):
        path = self._path(proposal_id)
        if not path.is_file():
            raise FileNotFoundError(proposal_id)
        return json.loads(path.read_text(encoding="utf-8"))

    def create(self, kind, path, *, old_text=None, new_text=None, content=None,
               text=None, new_path=None, source=None, reason="", profile_id=""):
        with self._lock:
            return self._create_locked(kind, path, old_text=old_text, new_text=new_text,
                                       content=content, text=text, new_path=new_path,
                                       source=source, reason=reason, profile_id=profile_id)

    def _create_locked(self, kind, path, *, old_text=None, new_text=None, content=None,
                       text=None, new_path=None, source=None, reason="", profile_id=""):
        if kind not in ("edit", "new_file", "append", "move", "delete"):
            raise ProposalError("unknown proposal kind")
        rel = norm_rel(path)
        try:
            target = self.vault.resolve(rel, for_write=True)
        except VaultError as e:
            raise ProposalError(str(e))
        rel = self.vault.relpath(target)
        reason = str(reason or "").strip()[:500]
        base = {
            "id": "p-" + secrets.token_hex(6),
            "kind": kind,
            "path": rel,
            "reason": reason,
            "profile_id": profile_id,
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "status": "pending",
        }
        if kind == "edit":
            if not isinstance(old_text, str) or not isinstance(new_text, str):
                raise ProposalError("old_text and new_text must be text")
            if not old_text:
                raise ProposalError("old_text is required")
            if old_text == new_text:
                raise ProposalError("new_text is identical to old_text")
            if not target.is_file():
                raise ProposalError(f"file does not exist: {rel} (use propose_new_file)")
            original_bytes = target.read_bytes()
            current = original_bytes.decode("utf-8", errors="replace")
            current_norm, old_norm = _match_text(current, old_text)
            new_norm = _normalize_newlines(new_text)
            if old_norm == new_norm:
                raise ProposalError("new_text is identical to old_text")
            count = current_norm.count(old_norm)
            if count == 0:
                raise ProposalError(
                    "old_text was not found exactly; read the file and copy the exact text "
                    "(including punctuation and line text)"
                )
            if count > 1:
                raise ProposalError(
                    f"old_text occurs {count} times; include more surrounding text so it matches exactly once"
                )
            new_full_norm = current_norm.replace(old_norm, new_norm, 1)
            proposal = {**base, "old_text": old_norm, "new_text": new_norm,
                        "base_sha256": _sha256_bytes(original_bytes),
                        "diff": _diff(current_norm, new_full_norm, rel)}
        elif kind == "new_file":
            if not isinstance(content, str) or not content.strip():
                raise ProposalError("content is required")
            if target.exists():
                raise ProposalError(f"file already exists: {rel} (choose a new path, never overwrite)")
            if target.suffix.lower() != ".md":
                raise ProposalError("new files must be .md")
            proposal = {**base, "content": content, "diff": _diff("", content, rel)}
        elif kind == "append":
            if not target.is_file():
                raise ProposalError(f"file does not exist: {rel}")
            if target.suffix.lower() not in (".md", ".markdown"):
                raise ProposalError("append target must be a Markdown file")
            if not isinstance(text, str) or not text.strip():
                raise ProposalError("text is required")
            raw = target.read_bytes()
            current = raw.decode("utf-8", errors="replace")
            new_full = _append_full(current, text)
            proposal = {
                **base, "text": text, "source": str(source or "edited")[:40],
                "base_sha256": _sha256_bytes(raw),
                "base_size": len(raw),
                "diff": _diff(current, new_full, rel),
            }
        elif kind == "move":
            if not target.is_file():
                raise ProposalError(f"file does not exist: {rel}")
            new_rel = norm_rel(new_path)
            if not new_rel:
                raise ProposalError("new_path is required")
            try:
                new_target = self.vault.resolve(new_rel, for_write=True)
            except VaultError as e:
                raise ProposalError(str(e))
            new_rel = self.vault.relpath(new_target)
            if new_rel == rel:
                raise ProposalError("new_path is the same as path")
            if new_target.exists():
                raise ProposalError(f"destination already exists: {new_rel}")
            proposal = {
                **base, "new_path": new_rel,
                "base_sha256": _sha256_bytes(target.read_bytes()),
                "diff": f"--- a/{rel}\n+++ b/{new_rel}\n@@ move @@\n- {rel}\n+ {new_rel}",
            }
        else:  # delete
            if not target.is_file():
                raise ProposalError(f"file does not exist: {rel}")
            raw = target.read_bytes()
            current = raw.decode("utf-8", errors="replace")
            proposal = {
                **base,
                "base_sha256": _sha256_bytes(raw),
                "diff": _diff(current, "", rel),
            }
        self._save(proposal)
        return proposal

    def public(self, proposal):
        out = {
            "id": proposal["id"],
            "kind": proposal["kind"],
            "path": proposal["path"],
            "reason": proposal.get("reason", ""),
            "diff": proposal.get("diff", ""),
            "status": proposal.get("status", "pending"),
            "commit": proposal.get("commit"),
            "created_at": proposal.get("created_at"),
            "accepted_at": proposal.get("accepted_at"),
            "rejected_at": proposal.get("rejected_at"),
        }
        if proposal.get("new_path"):
            out["new_path"] = proposal["new_path"]
        if proposal.get("source"):
            out["source"] = proposal["source"]
        return out

    # ---- git helper -------------------------------------------------------
    def _git(self, *args, timeout=60):
        cmd = ["git"]
        if self.git_dir is not None:
            cmd += [f"--git-dir={self.git_dir}", f"--work-tree={self.vault.root}"]
        else:
            cmd += ["-C", str(self.vault.root)]
        cmd += list(args)
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except FileNotFoundError:
            raise ProposalError("git executable not found; install git to commit vault changes")
        except subprocess.TimeoutExpired:
            raise ProposalError("git command timed out")
        return res

    def git_ready(self):
        if self.git_dir is not None:
            return (self.git_dir / "HEAD").exists()
        return (self.vault.root / ".git").exists()

    def _ensure_git(self):
        if not self.git_ready():
            if self.git_dir is not None:
                self.git_dir.parent.mkdir(parents=True, exist_ok=True)
            res = self._git("init", "-q")
            if res.returncode != 0:
                raise ProposalError("git init failed: " + (res.stderr or res.stdout)[:300])
            self._git("config", "user.name", "Thoth")
            self._git("config", "user.email", "thoth@local")
        else:
            if self._git("config", "user.name").stdout.strip() == "":
                self._git("config", "user.name", "Thoth")
            if self._git("config", "user.email").stdout.strip() == "":
                self._git("config", "user.email", "thoth@local")

    def _commit(self, rels, message):
        if isinstance(rels, str):
            rels = [rels]
        self._ensure_git()
        add = self._git("add", "-A", "--", *rels)
        if add.returncode != 0:
            raise ProposalError("git add failed: " + (add.stderr or add.stdout)[:300])
        res = self._git("commit", "-q", "-m", message, "--", *rels)
        if res.returncode != 0:
            # handle initial commit / absent path edge cases with a general add
            raise ProposalError("git commit failed: " + (res.stderr or res.stdout)[:300])
        head = self._git("rev-parse", "--short", "HEAD")
        return head.stdout.strip()

    def _sha_ok(self, proposal, target):
        expected = proposal.get("base_sha256")
        if not expected:
            return True
        return target.is_file() and _sha256_bytes(target.read_bytes()) == expected

    # ---- accept / reject --------------------------------------------------
    def accept(self, proposal_id):
        with self._lock:
            return self._accept_locked(proposal_id)

    def _accept_locked(self, proposal_id):
        proposal = self.get(proposal_id)
        if proposal.get("status") != "pending":
            raise ProposalError(f"proposal is already {proposal.get('status')}")
        rel = proposal["path"]
        kind = proposal["kind"]
        target = self.vault.resolve(rel, for_write=True)
        new_rel = None
        new_target = None

        if kind == "edit":
            if not target.is_file():
                raise ProposalError(f"file no longer exists: {rel}")
            if not self._sha_ok(proposal, target):
                raise ProposalError("file changed since edit proposal; re-run the edit")
            original_bytes = target.read_bytes()
            original = original_bytes.decode("utf-8", errors="replace")
            newline = _preferred_newline(original)
            original_norm, old_text = _match_text(original, proposal["old_text"])
            new_text = _normalize_newlines(proposal["new_text"])
            count = original_norm.count(old_text)
            if count == 0:
                raise ProposalError("file changed since proposal; old_text no longer matches exactly")
            if count > 1:
                raise ProposalError("file changed since proposal; old_text now matches more than once")
            new_full = _with_newline(original_norm.replace(old_text, new_text, 1), newline)
            (self.snapshots / f"{proposal_id}-{target.name}").write_bytes(original_bytes)
            tmp = target.with_name(target.name + ".thoth.tmp")
            tmp.write_bytes(new_full.encode("utf-8"))
            tmp.replace(target)
            try:
                commit = self._commit(rel, f"Thoth: edit {rel}")
            except Exception:
                target.write_bytes(original_bytes)
                raise
        elif kind == "new_file":
            if target.exists():
                raise ProposalError(f"file already exists: {rel}")
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.name + ".thoth.tmp")
            tmp.write_bytes(proposal["content"].encode("utf-8"))
            tmp.replace(target)
            try:
                commit = self._commit(rel, f"Thoth: add {rel}")
            except Exception:
                try:
                    target.unlink()
                except OSError:
                    pass
                raise
        elif kind == "append":
            if not target.is_file():
                raise ProposalError(f"file no longer exists: {rel}")
            original_bytes = target.read_bytes()
            if proposal.get("base_sha256") and _sha256_bytes(original_bytes) != proposal["base_sha256"]:
                raise ProposalError("file changed since append proposal; re-run the review")
            current = original_bytes.decode("utf-8", errors="replace")
            new_full = _append_full(current, proposal["text"])
            (self.snapshots / f"{proposal_id}-{target.name}").write_bytes(original_bytes)
            tmp = target.with_name(target.name + ".thoth.tmp")
            tmp.write_bytes(new_full.encode("utf-8"))
            tmp.replace(target)
            try:
                commit = self._commit(rel, f"Thoth: append {rel}")
            except Exception:
                target.write_bytes(original_bytes)
                raise
        elif kind == "move":
            if not target.is_file():
                raise ProposalError(f"file no longer exists: {rel}")
            original_bytes = target.read_bytes()
            if proposal.get("base_sha256") and _sha256_bytes(original_bytes) != proposal["base_sha256"]:
                raise ProposalError("file changed since move proposal; re-run it")
            new_rel = proposal["new_path"]
            new_target = self.vault.resolve(new_rel, for_write=True)
            if new_target.exists():
                raise ProposalError(f"destination already exists: {new_rel}")
            (self.snapshots / f"{proposal_id}-{target.name}").write_bytes(original_bytes)
            new_target.parent.mkdir(parents=True, exist_ok=True)
            target.rename(new_target)
            try:
                commit = self._commit([rel, new_rel], f"Thoth: move {rel} -> {new_rel}")
            except Exception:
                new_target.rename(target)
                raise
        else:  # delete
            if not target.is_file():
                raise ProposalError(f"file no longer exists: {rel}")
            original_bytes = target.read_bytes()
            if proposal.get("base_sha256") and _sha256_bytes(original_bytes) != proposal["base_sha256"]:
                raise ProposalError("file changed since delete proposal; re-run it")
            (self.snapshots / f"{proposal_id}-{target.name}").write_bytes(original_bytes)
            target.unlink()
            try:
                commit = self._commit(rel, f"Thoth: delete {rel}")
            except Exception:
                target.write_bytes(original_bytes)
                raise

        proposal["status"] = "accepted"
        proposal["commit"] = commit
        proposal["accepted_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        self._save(proposal)
        for r in (rel, new_rel):
            if not r:
                continue
            try:
                self.vault.update_file_index(r)
            except Exception:
                pass
        return proposal

    def reject(self, proposal_id):
        with self._lock:
            return self._reject_locked(proposal_id)

    def _reject_locked(self, proposal_id):
        proposal = self.get(proposal_id)
        if proposal.get("status") != "pending":
            raise ProposalError(f"proposal is already {proposal.get('status')}")
        proposal["status"] = "rejected"
        proposal["rejected_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        self._save(proposal)
        return proposal
