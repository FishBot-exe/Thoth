"""Vault file access and FTS5 passage index.

Used by chat tools (search_vault, list_files, read_file), the search panel,
and proposal application. All paths are relative to the vault root; hidden
and protected areas are blocked for writes.
"""
import os
import re
import sqlite3
import time
from pathlib import Path

TEXT_EXTS = {".md", ".markdown", ".txt", ".rst", ".org"}
INDEX_EXTS = {".md", ".markdown", ".txt", ".rst", ".org", ".tex"}
EXCLUDE_DIR_NAMES = {".obsidian", ".git", ".trash", ".stversions", ".stfolder", ".cache"}
PROTECTED_WRITE_PARTS = {"00-system", "originals", ".obsidian", ".git", ".trash",
                         ".stversions", ".stfolder"}
STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "of", "to", "in", "on", "at", "for", "from",
    "by", "with", "about", "as", "is", "are", "was", "were", "be", "been", "being",
    "do", "does", "did", "can", "could", "should", "would", "will", "what", "which",
    "who", "whom", "whose", "where", "when", "why", "how", "this", "that", "these",
    "those", "it", "its", "i", "me", "my", "you", "your", "we", "our", "they", "them",
    "their", "if", "then", "than", "so", "not", "no", "yes", "there", "here", "have",
    "has", "had", "into", "over", "under", "again", "please", "tell", "give", "find",
    "show", "rule", "rules",
}


class VaultError(ValueError):
    pass


def norm_rel(rel):
    if rel is None:
        rel = ""
    rel = str(rel).strip().replace("\\", "/")
    while rel.startswith("./"):
        rel = rel[2:]
    return rel.strip("/")


class VaultStore:
    def __init__(self, cfg):
        self.root = Path(cfg["vault"]).expanduser().resolve()
        self.index_path = Path(cfg.get("index_path", "~/.cache/thoth-vault-index.db")).expanduser()
        self.exclude_prefixes = [norm_rel(p) for p in cfg.get("index_exclude_dirs", []) if p]
        self._index_lock = None
        import threading
        self._lock = threading.RLock()

    # ---- path safety ------------------------------------------------------
    def resolve(self, rel="", *, must_exist=False, for_write=False, allow_root=False):
        raw = str(rel or "").strip().replace("\\", "/")
        if raw.startswith("/") or raw.startswith("~") or re.match(r"^[A-Za-z]:", raw):
            raise VaultError("path must be relative to the vault")
        rel = norm_rel(rel)
        if "\x00" in rel:
            raise VaultError("invalid path")
        if rel.startswith("/") or rel.startswith("~"):
            raise VaultError("path must be relative to the vault")
        parts = [p for p in rel.split("/") if p and p != "."]
        if any(p == ".." for p in parts):
            raise VaultError("path may not contain '..'")
        if not parts:
            if allow_root:
                return self.root
            raise VaultError("path is required")
        if any(p.startswith(".") for p in parts):
            raise VaultError("hidden paths are not allowed")
        protected_fold = {p.casefold() for p in PROTECTED_WRITE_PARTS}
        if for_write and any(p.casefold() in protected_fold for p in parts):
            raise VaultError("that folder is protected from edits")
        # Reject symlinked write paths, including symlinked parent directories.
        current = self.root
        for part in parts:
            current = current / part
            try:
                if current.is_symlink():
                    if for_write:
                        raise VaultError("symlinked paths cannot be edited")
            except OSError:
                pass
        candidate = (self.root / Path(*parts)).resolve()
        if candidate != self.root and self.root not in candidate.parents:
            raise VaultError("path is outside the vault")
        try:
            resolved_parts = candidate.relative_to(self.root).parts
        except ValueError:
            raise VaultError("path is outside the vault")
        if any(p.startswith(".") for p in resolved_parts):
            raise VaultError("hidden paths are not allowed")
        if for_write and any(p.casefold() in protected_fold for p in resolved_parts):
            raise VaultError("that folder is protected from edits")
        if must_exist and not candidate.exists():
            raise FileNotFoundError(rel)
        if for_write and candidate.suffix.lower() not in TEXT_EXTS:
            raise VaultError("only Markdown/text files can be edited")
        return candidate

    def relpath(self, path):
        return str(Path(path).resolve().relative_to(self.root)).replace(os.sep, "/")

    # ---- file tools -------------------------------------------------------
    def list_files(self, rel="", limit=200):
        path = self.resolve(rel, allow_root=True)
        if not path.exists():
            raise FileNotFoundError(rel)
        if path.is_file():
            return {"path": self.relpath(path), "entries": [self.relpath(path)]}
        entries = []
        for child in sorted(path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            if child.name.startswith(".") or child.name in EXCLUDE_DIR_NAMES or child.is_symlink():
                continue
            if child.is_dir():
                if child.name in ("originals",):
                    continue
                entries.append(self.relpath(child) + "/")
            elif child.is_file() and child.suffix.lower() in TEXT_EXTS:
                entries.append(self.relpath(child))
            if len(entries) >= limit:
                break
        return {"path": self.relpath(path) if path != self.root else "", "entries": entries}

    def read_file(self, rel, start_line=None, end_line=None, max_lines=160):
        path = self.resolve(rel, must_exist=True)
        if not path.is_file():
            raise VaultError("not a file")
        if path.suffix.lower() not in TEXT_EXTS:
            raise VaultError("only text/Markdown files can be read")
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            raise VaultError(f"cannot read file: {e}")
        lines = text.splitlines()
        total = len(lines)
        if total == 0:
            lines = [""]
            total = 1
        try:
            start = int(start_line) if start_line not in (None, "") else 1
        except (TypeError, ValueError):
            start = 1
        try:
            end = int(end_line) if end_line not in (None, "") else start + max_lines - 1
        except (TypeError, ValueError):
            end = start + max_lines - 1
        start = max(1, min(start, total))
        end = max(start, min(end, total))
        if end - start + 1 > max_lines:
            end = start + max_lines - 1
        return {
            "path": self.relpath(path),
            "total_lines": total,
            "start_line": start,
            "end_line": end,
            "lines": [{"n": n, "text": lines[n - 1]} for n in range(start, end + 1)],
            "text": "\n".join(lines[start - 1:end]),
        }

    def list_markdown_writable(self, limit=500):
        """Return existing writable Markdown files for working-document pickers."""
        out = []
        root = self.root
        if not root.is_dir():
            return out
        for dirpath, dirnames, filenames in os.walk(root):
            rel_dir = os.path.relpath(dirpath, root)
            rel_dir = "" if rel_dir == "." else rel_dir.replace(os.sep, "/")
            protected_fold = {x.casefold() for x in PROTECTED_WRITE_PARTS}
            dirnames[:] = sorted(
                d for d in dirnames
                if not d.startswith(".") and d not in EXCLUDE_DIR_NAMES
                and d.casefold() not in protected_fold and d.casefold() != "originals"
                and not (Path(dirpath) / d).is_symlink()
                and not self._excluded(f"{rel_dir}/{d}" if rel_dir else d)
            )
            for fn in sorted(filenames):
                if fn.startswith("."):
                    continue
                p = Path(dirpath) / fn
                if p.is_symlink() or p.suffix.lower() not in (".md", ".markdown"):
                    continue
                rel = f"{rel_dir}/{fn}" if rel_dir else fn
                if self._excluded(rel):
                    continue
                out.append(rel)
                if len(out) >= limit:
                    return sorted(out, key=str.lower)
        return sorted(out, key=str.lower)

    # ---- indexing ---------------------------------------------------------
    def _excluded(self, rel):
        for pref in self.exclude_prefixes:
            if rel == pref or rel.startswith(pref + "/"):
                return True
        return False

    def _iter_index_files(self):
        root = self.root
        if not root.is_dir():
            return
        for dirpath, dirnames, filenames in os.walk(root):
            rel_dir = os.path.relpath(dirpath, root)
            rel_dir = "" if rel_dir == "." else rel_dir.replace(os.sep, "/")
            kept = []
            for d in sorted(dirnames):
                if d.startswith(".") or d in EXCLUDE_DIR_NAMES or d.casefold() in ("originals", "00-system"):
                    continue
                if (Path(dirpath) / d).is_symlink():
                    continue
                rel_child = f"{rel_dir}/{d}" if rel_dir else d
                if self._excluded(rel_child):
                    continue
                kept.append(d)
            dirnames[:] = kept
            for fn in sorted(filenames):
                if fn.startswith("."):
                    continue
                p = Path(dirpath) / fn
                if p.is_symlink() or p.suffix.lower() not in INDEX_EXTS:
                    continue
                rel = f"{rel_dir}/{fn}" if rel_dir else fn
                if self._excluded(rel):
                    continue
                try:
                    resolved = p.resolve()
                except OSError:
                    continue
                if self.root not in resolved.parents:
                    continue
                yield p, rel

    @staticmethod
    def chunk_text(text, max_chars=800):
        lines = text.replace("\r\n", "\n").replace("\r", "\n").splitlines()
        chunks = []
        heading = ""
        cur = []
        cur_start = None
        cur_end = None
        cur_len = 0

        def flush():
            nonlocal cur, cur_start, cur_end, cur_len
            body = "\n".join(cur).strip()
            if body:
                if heading and not body.lstrip().startswith("#"):
                    body = f"{heading}\n{body}"
                chunks.append((cur_start, cur_end, heading, body))
            cur = []
            cur_start = None
            cur_end = None
            cur_len = 0

        for i, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped.startswith("#") and len(stripped) <= 140:
                flush()
                heading = stripped.lstrip("#").strip()
                cur = [line]
                cur_start = cur_end = i
                cur_len = len(line) + 1
                continue
            if not stripped:
                if cur:
                    cur.append("")
                    cur_end = i
                    cur_len += 1
                if cur_len > max_chars:
                    flush()
                continue
            if cur and cur_len + len(line) > max_chars:
                flush()
            if cur_start is None:
                cur_start = i
            cur.append(line)
            cur_end = i
            cur_len += len(line) + 1
            if cur_len > max_chars * 2:
                flush()
        flush()
        if not chunks and text.strip():
            chunks.append((1, max(1, len(lines)), "", text.strip()[:max_chars * 2]))
        return chunks

    def index_exists(self):
        return self.index_path.is_file()

    def reindex(self):
        with self._lock:
            t0 = time.time()
            self.index_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.index_path.with_suffix(".db.tmp")
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            con = sqlite3.connect(str(tmp))
            try:
                con.execute("PRAGMA synchronous=OFF")
                con.execute("PRAGMA journal_mode=OFF")
                con.execute(
                    "CREATE VIRTUAL TABLE chunks USING fts5("
                    "path UNINDEXED, start_line UNINDEXED, end_line UNINDEXED, "
                    "heading UNINDEXED, body, tokenize='porter unicode61')"
                )
                con.execute("CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT)")
                files = 0
                n_chunks = 0
                batch = []
                for path, rel in self._iter_index_files():
                    try:
                        text = path.read_text(encoding="utf-8", errors="replace")
                    except OSError:
                        continue
                    if not text.strip():
                        continue
                    files += 1
                    for start, end, heading, body in self.chunk_text(text):
                        batch.append((rel, start, end, heading, body))
                        n_chunks += 1
                    if len(batch) >= 500:
                        con.executemany(
                            "INSERT INTO chunks(path,start_line,end_line,heading,body) VALUES (?,?,?,?,?)",
                            batch,
                        )
                        batch = []
                if batch:
                    con.executemany(
                        "INSERT INTO chunks(path,start_line,end_line,heading,body) VALUES (?,?,?,?,?)",
                        batch,
                    )
                meta = {
                    "indexed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "files": str(files),
                    "chunks": str(n_chunks),
                    "vault": str(self.root),
                }
                con.executemany("INSERT INTO meta(k,v) VALUES (?,?)", list(meta.items()))
                con.commit()
            finally:
                con.close()
            os.replace(tmp, self.index_path)
            return {
                "files": files, "chunks": n_chunks,
                "seconds": round(time.time() - t0, 2),
                "indexed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "db": str(self.index_path),
            }

    def ensure_index(self):
        if not self.index_exists():
            self.reindex()

    def index_status(self):
        if not self.index_exists():
            return {"exists": False, "files": 0, "chunks": 0, "indexed_at": None,
                    "db": str(self.index_path)}
        try:
            con = sqlite3.connect(str(self.index_path))
            try:
                meta = dict(con.execute("SELECT k,v FROM meta").fetchall())
            finally:
                con.close()
            return {
                "exists": True,
                "files": int(meta.get("files", 0)),
                "chunks": int(meta.get("chunks", 0)),
                "indexed_at": meta.get("indexed_at"),
                "db": str(self.index_path),
                "size_mb": round(self.index_path.stat().st_size / 1e6, 1),
            }
        except Exception as e:
            return {"exists": True, "error": str(e), "files": 0, "chunks": 0,
                    "indexed_at": None, "db": str(self.index_path)}

    def update_file_index(self, rel):
        """Refresh one file's rows after an accepted edit (best effort)."""
        with self._lock:
            if not self.index_exists():
                return
            try:
                path = self.resolve(norm_rel(rel), must_exist=False)
                rel_clean = self.relpath(path)
            except (VaultError, ValueError, OSError):
                return
            con = sqlite3.connect(str(self.index_path))
            try:
                con.execute("DELETE FROM chunks WHERE path = ?", (rel_clean,))
                if path.is_file() and path.suffix.lower() in INDEX_EXTS and not self._excluded(rel_clean):
                    try:
                        text = path.read_text(encoding="utf-8", errors="replace")
                    except OSError:
                        text = ""
                    rows = [[rel_clean, s, e, h, b] for s, e, h, b in self.chunk_text(text)]
                    if rows:
                        con.executemany(
                            "INSERT INTO chunks(path,start_line,end_line,heading,body) VALUES (?,?,?,?,?)",
                            rows,
                        )
                con.commit()
            finally:
                con.close()

    @staticmethod
    def _terms(query):
        raw = re.findall(r"[A-Za-z0-9_]+", (query or "").lower())
        terms = []
        for t in raw:
            if t not in STOPWORDS and len(t) > 1 and t not in terms:
                terms.append(t)
            if len(terms) >= 10:
                break
        if not terms:
            for t in raw[:6]:
                if t not in terms:
                    terms.append(t)
        return terms

    @staticmethod
    def _fts_expr(terms, op):
        parts = []
        for t in terms:
            safe = t.replace('"', '""')
            parts.append(f'"{safe}"*' if len(t) >= 3 else f'"{safe}"')
        return f" {op} ".join(parts)

    def search(self, query, limit=6):
        self.ensure_index()
        terms = self._terms(query)
        if not terms:
            return []
        limit = max(1, min(int(limit or 6), 20))
        con = sqlite3.connect(str(self.index_path))
        try:
            con.execute("PRAGMA busy_timeout=3000")
            results = []
            seen = set()
            def run(expr):
                rows = con.execute(
                    "SELECT path, start_line, end_line, heading, "
                    "snippet(chunks, 4, '[', ']', '…', 24), bm25(chunks), body "
                    "FROM chunks WHERE chunks MATCH ? ORDER BY bm25(chunks) LIMIT ?",
                    (expr, max(limit * 20, 120)),
                ).fetchall()
                return rows
            expressions = []
            if len(terms) > 1:
                expressions.append(self._fts_expr(terms, "AND"))
            expressions.append(self._fts_expr(terms, "OR"))
            candidates = []

            def version_num(path):
                m = re.search(r"(?:^|[-_/])v(\d{2,4})(?:[-_/.]|$)", path.lower())
                return int(m.group(1)) if m else 0

            for expr in expressions:
                try:
                    rows = run(expr)
                except sqlite3.OperationalError:
                    rows = []
                for path, start, end, heading, snip, rank, body in rows:
                    key = (path, start, end)
                    if key in seen:
                        continue
                    seen.add(key)
                    ver = version_num(path)
                    adjusted = float(rank) - 0.08 * ver
                    if path.startswith("02-projects/"):
                        adjusted -= 4.0
                    snip_clean = " ".join((snip or "").split())
                    body_clean = (body or "").strip()
                    candidates.append({
                        "path": path,
                        "start_line": start,
                        "end_line": end,
                        "heading": heading or "",
                        "snippet": snip_clean[:400],
                        "text": body_clean[:1000],
                        "score": round(adjusted, 3),
                    })
            candidates.sort(key=lambda r: r["score"])
            picked = []
            per_path = {}
            for r in candidates:
                count = per_path.get(r["path"], 0)
                if count >= 2:
                    continue
                per_path[r["path"]] = count + 1
                picked.append(r)
                if len(picked) >= limit:
                    break
            return picked
        finally:
            con.close()
