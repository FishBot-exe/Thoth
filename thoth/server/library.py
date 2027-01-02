"""Text-first reference library search (FTS5 + int8 embeddings)."""
import json
import math
import re
import sqlite3
import threading
from pathlib import Path

try:
    from .vault import VaultStore
except ImportError:
    from vault import VaultStore

try:
    import numpy as np
except Exception:
    np = None

PAGE_RE = re.compile(r"<!--\s*page:\s*(\d+)\s*-->")


class LibraryError(ValueError):
    pass


def _sqlite_ro_uri(path):
    return Path(path).resolve().as_uri() + "?mode=ro"


def quantize_int8(vec):
    n = math.sqrt(sum(float(x) * float(x) for x in vec)) or 1.0
    return bytes(max(0, min(255, int(round((float(x) / n) * 127.0)) + 128)) for x in vec)


class LibraryStore:
    def __init__(self, cfg, embed=None):
        self.cfg = cfg
        self.embed = embed
        self.dir = Path(cfg.get("library_dir", "~/library")).expanduser().resolve()
        self.index_path = self.dir / "index.db"
        self.manifest_path = self.dir / "manifest.json"
        self._lock = threading.RLock()
        self._vec_cache_key = None
        self._vec_ids = []
        self._vec_blobs = []
        self._vec_np = None
        self._vec_dim = 0

    # ---- metadata ---------------------------------------------------------
    def _manifest(self):
        try:
            data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
        return {"documents": []}

    def docs(self):
        items = []
        for d in self._manifest().get("documents", []):
            items.append({
                "id": d.get("id"), "title": d.get("title", ""),
                "collection": d.get("collection", ""),
                "source_file": d.get("source_file", ""),
                "pages": d.get("pages", 0), "chars": d.get("chars", 0),
                "text_path": "library/" + d.get("text_path", ""),
                "text_rel": d.get("text_path", ""),
                "image_count": d.get("image_count", len(d.get("images", []))),
                "images": d.get("images", []),
                "needs_ocr": bool(d.get("needs_ocr")),
                "sync_pdf": bool(d.get("sync_pdf")),
            })
        items.sort(key=lambda x: (x["collection"], x["title"].lower()))
        return items

    def status(self):
        if not self.index_path.is_file():
            return {"exists": False, "docs": 0, "chunks": 0, "embedded": 0,
                    "indexed_at": None, "dir": str(self.dir), "embed": self.embed.status() if self.embed else None}
        try:
            con = sqlite3.connect(_sqlite_ro_uri(self.index_path), uri=True)
            try:
                meta = dict(con.execute("SELECT k,v FROM meta").fetchall())
            finally:
                con.close()
            return {
                "exists": True,
                "docs": int(meta.get("docs", 0)),
                "chunks": int(meta.get("chunks", 0)),
                "embedded": int(meta.get("embedded", 0)),
                "indexed_at": meta.get("indexed_at"),
                "embed_model": meta.get("embed_model", ""),
                "dim": int(meta.get("dim", 0) or 0),
                "embed_target": int(meta.get("embed_target", meta.get("chunks", 0)) or 0),
                "embed_exclude_collections": meta.get("embed_exclude_collections", ""),
                "size_mb": round(self.index_path.stat().st_size / 1e6, 2),
                "dir": str(self.dir),
                "embed": self.embed.status() if self.embed else None,
            }
        except Exception as e:
            return {"exists": True, "error": str(e), "docs": 0, "chunks": 0,
                    "embedded": 0, "indexed_at": None, "dir": str(self.dir)}

    # ---- reading ----------------------------------------------------------
    def _resolve(self, path):
        rel = str(path or "").strip().replace("\\", "/")
        if "\x00" in rel:
            raise LibraryError("invalid library path")
        if rel.startswith("library/"):
            rel = rel[len("library/"):]
        rel = rel.lstrip("/")
        parts = [p for p in rel.split("/") if p and p != "."]
        if not parts or any(p == ".." or p.startswith(".") for p in parts):
            raise LibraryError("invalid library path")
        if parts[0] != "text":
            raise LibraryError("library path must start with text/")
        root = (self.dir / "text").resolve()
        target = (self.dir / Path(*parts)).resolve()
        if root not in target.parents:
            raise LibraryError("path outside library")
        if target.suffix.lower() not in (".md", ".markdown"):
            raise LibraryError("only library Markdown sidecars can be read")
        if not target.is_file():
            raise FileNotFoundError(rel)
        return target, self.dir / rel

    def read_text(self, path, start_page=None, end_page=None, max_chars=45000):
        target, _ = self._resolve(path)
        rel = str(target.relative_to(self.dir)).replace("\\", "/")
        text = target.read_text(encoding="utf-8", errors="replace")
        title = ""
        collection = ""
        if text.startswith("---\n"):
            end = text.find("\n---", 4)
            if end != -1:
                header = text[4:end]
                for line in header.splitlines():
                    if line.startswith("title:"):
                        title = line.split(":", 1)[1].strip().strip('"')
                    elif line.startswith("collection:"):
                        collection = line.split(":", 1)[1].strip().strip('"')
                body = text[end + 4:]
            else:
                body = text
        else:
            body = text
        matches = list(PAGE_RE.finditer(body))
        pages = []
        if not matches:
            pages.append((1, body.strip()))
        else:
            for i, m in enumerate(matches):
                num = int(m.group(1))
                s = m.end()
                e = matches[i + 1].start() if i + 1 < len(matches) else len(body)
                pages.append((num, body[s:e].strip()))
        total = len(pages)
        try:
            sp = int(start_page) if start_page not in (None, "") else 1
        except (TypeError, ValueError):
            sp = 1
        try:
            ep = int(end_page) if end_page not in (None, "") else total
        except (TypeError, ValueError):
            ep = total
        sp = max(1, min(sp, total))
        ep = max(sp, min(ep, total))
        selected = [(n, t) for n, t in pages if sp <= n <= ep]
        out_parts = []
        out_pages = []
        chars = 0
        truncated = False
        for n, t in selected:
            prefix = f"[page {n}]\n"
            chunk = prefix + t + "\n"
            remaining = max_chars - chars
            if remaining <= 0:
                truncated = True
                break
            if len(chunk) > remaining:
                piece = chunk[:remaining]
                out_parts.append(piece)
                kept_text = piece[len(prefix):] if len(piece) > len(prefix) else ""
                out_pages.append({"page": n, "text": kept_text.rstrip("\n")})
                truncated = True
                break
            out_parts.append(chunk)
            out_pages.append({"page": n, "text": t})
            chars += len(chunk)
        return {
            "source": "library", "path": "library/" + rel, "text_rel": rel,
            "title": title or target.stem, "collection": collection,
            "total_pages": total, "start_page": sp, "end_page": ep,
            "truncated": truncated, "text": "\n".join(out_parts).strip(),
            "pages": out_pages,
        }

    # ---- search -----------------------------------------------------------
    def _open(self):
        if not self.index_path.is_file():
            return None
        con = sqlite3.connect(_sqlite_ro_uri(self.index_path), uri=True)
        con.execute("PRAGMA busy_timeout=3000")
        return con

    def _keyword(self, con, query, limit):
        terms = VaultStore._terms(query)
        if not terms:
            return []
        out = []
        seen = set()
        exprs = []
        if len(terms) > 1:
            exprs.append(VaultStore._fts_expr(terms, "AND"))
        exprs.append(VaultStore._fts_expr(terms, "OR"))
        for expr in exprs:
            try:
                rows = con.execute(
                    "SELECT c.id, c.doc_id, c.chunk_no, c.page_start, c.page_end, c.heading, "
                    "snippet(chunks_fts, 0, '[', ']', '…', 24), bm25(chunks_fts), c.text "
                    "FROM chunks_fts JOIN chunks c ON c.id = chunks_fts.rowid "
                    "WHERE chunks_fts MATCH ? ORDER BY bm25(chunks_fts) LIMIT ?",
                    (expr, limit * 3),
                ).fetchall()
            except sqlite3.OperationalError:
                rows = []
            for row in rows:
                cid = row[0]
                if cid in seen:
                    continue
                seen.add(cid)
                out.append({
                    "id": cid, "doc_id": row[1], "chunk_no": row[2],
                    "page_start": row[3], "page_end": row[4], "heading": row[5] or "",
                    "snippet": " ".join((row[6] or "").split()), "text": row[8] or "",
                    "rank": float(row[7]),
                })
            if len(out) >= limit * 2:
                break
        return out

    def _load_vectors(self, con):
        with self._lock:
            st = self.index_path.stat()
            key = (st.st_mtime_ns, st.st_size)
            if self._vec_cache_key == key:
                return
            rows = con.execute("SELECT chunk_id, vec FROM vectors ORDER BY chunk_id").fetchall()
            self._vec_ids = [r[0] for r in rows]
            self._vec_blobs = [r[1] for r in rows]
            self._vec_dim = len(self._vec_blobs[0]) if self._vec_blobs else 0
            if np is not None and self._vec_blobs and self._vec_dim:
                mat = np.frombuffer(b"".join(self._vec_blobs), dtype=np.uint8).reshape(len(self._vec_blobs), self._vec_dim)
                self._vec_np = mat.astype(np.int32) - 128
            else:
                self._vec_np = None
            self._vec_cache_key = key

    def _semantic(self, con, query, limit):
        if not self.embed:
            return []
        try:
            qvec = self.embed.embed(query)
        except Exception:
            return []
        if not qvec:
            return []
        with self._lock:
            self._load_vectors(con)
            if not self._vec_ids:
                return []
            qbytes = quantize_int8(qvec)
            dim = len(qbytes)
            if dim != self._vec_dim:
                return []
            qints = [b - 128 for b in qbytes]
            scores = []
            if self._vec_np is not None and self._vec_dim == dim:
                qnp = np.array(qints, dtype=np.int32)
                sims = self._vec_np.dot(qnp).astype(np.float32) / (127.0 * 127.0)
                top = np.argsort(-sims)[:limit * 3]
                scores = [(int(self._vec_ids[int(i)]), float(sims[int(i)])) for i in top]
            else:
                for cid, blob in zip(self._vec_ids, self._vec_blobs):
                    if len(blob) != dim:
                        continue
                    dot = 0
                    for b, q in zip(blob, qints):
                        dot += (b - 128) * q
                    scores.append((cid, dot / (127.0 * 127.0)))
                scores.sort(key=lambda x: -x[1])
                scores = scores[:limit * 3]
        return [(cid, float(sim)) for cid, sim in scores if sim > 0.15]

    def _hydrate(self, con, ids):
        if not ids:
            return {}
        placeholders = ",".join("?" for _ in ids)
        rows = con.execute(
            f"SELECT c.id, c.doc_id, c.chunk_no, c.page_start, c.page_end, c.heading, c.text, "
            f"d.title, d.collection, d.text_path "
            f"FROM chunks c JOIN documents d ON d.id = c.doc_id WHERE c.id IN ({placeholders})",
            list(ids),
        ).fetchall()
        out = {}
        for r in rows:
            out[r[0]] = {
                "id": r[0], "doc_id": r[1], "chunk_no": r[2],
                "page_start": r[3], "page_end": r[4], "heading": r[5] or "",
                "text": r[6] or "", "title": r[7] or "", "collection": r[8] or "",
                "text_path": r[9] or "",
            }
        return out

    def search(self, query, limit=5):
        query = (query or "").strip()
        if not query:
            return []
        limit = max(1, min(int(limit or 5), 20))
        con = self._open()
        if con is None:
            return []
        try:
            kw = self._keyword(con, query, limit)
            sem = self._semantic(con, query, limit)
        finally:
            con.close()
        kw_rank = {r["id"]: i + 1 for i, r in enumerate(kw)}
        sem_rank = {cid: i + 1 for i, (cid, _) in enumerate(sem)}
        sims = {cid: sim for cid, sim in sem}
        all_ids = []
        for r in kw:
            if r["id"] not in all_ids:
                all_ids.append(r["id"])
        for cid, _ in sem:
            if cid not in all_ids:
                all_ids.append(cid)
        if not all_ids:
            return []
        scored = []
        for cid in all_ids:
            kw_score = 1.0 / (60 + kw_rank[cid]) if cid in kw_rank else 0.0
            sem_score = 1.0 / (60 + sem_rank[cid]) if cid in sem_rank else 0.0
            if cid in kw_rank:
                # exact/lexical hits lead; a semantic match on the same chunk boosts it
                score = kw_score + sem_score * 0.5
            else:
                # semantic-only hits fill remaining slots but never outrank keyword hits
                score = sem_score * 0.35
            scored.append((score, cid))
        scored.sort(key=lambda x: (-x[0], x[1]))
        top_ids = [cid for _, cid in scored[:limit]]
        con = self._open()
        try:
            hydrated = self._hydrate(con, top_ids)
        finally:
            con.close()
        kw_map = {r["id"]: r for r in kw}
        results = []
        for score, cid in scored[:limit]:
            h = hydrated.get(cid)
            if not h:
                continue
            kr = kw_map.get(cid)
            snippet = kr["snippet"] if kr else " ".join(h["text"].split())[:400]
            match = []
            if cid in kw_rank:
                match.append("keyword")
            if cid in sem_rank:
                match.append("semantic")
            results.append({
                "source": "library",
                "doc_id": h["doc_id"],
                "path": "library/" + h["text_path"],
                "text_rel": h["text_path"],
                "title": h["title"],
                "collection": h["collection"],
                "page_start": h["page_start"],
                "page_end": h["page_end"],
                "heading": h["heading"],
                "snippet": snippet[:500],
                "text": h["text"],
                "score": round(score, 5),
                "match": "+".join(match),
                "similarity": round(sims.get(cid, 0.0), 3) if cid in sims else None,
            })
        return results
