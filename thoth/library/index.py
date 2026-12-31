#!/usr/bin/env python3
"""Build the PC library search index (FTS5 + int8 embeddings).

Usage:
  python3 thoth/library/index.py [--library DIR] [--embed-url http://127.0.0.1:8081/v1]
                                  [--embed-model nomic-embed-text-v1.5.Q4_K_M.gguf]
                                  [--no-embed] [--batch 16]
"""
import argparse
import json
import math
import re
import sqlite3
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_LIBRARY = ROOT / "library"
DEFAULT_EMBED_URL = "http://127.0.0.1:8081/v1"
DEFAULT_EMBED_MODEL = "nomic-embed-text-v1.5.Q4_K_M.gguf"
EMBED_DIM = 768


def parse_sidecar(path):
    text = path.read_text(encoding="utf-8", errors="replace")
    fm = {}
    body = text
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end != -1:
            header = text[4:end]
            body = text[end + 4:]
            if body.startswith("\n"):
                body = body[1:]
            for line in header.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    v = v.strip()
                    if v.startswith('"'):
                        try:
                            v = json.loads(v)
                        except Exception:
                            v = v.strip('"')
                    fm[k.strip()] = v
    pages = []
    matches = list(re.finditer(r"<!--\s*page:\s*(\d+)\s*-->", body))
    if not matches:
        pages.append((1, body.strip()))
    else:
        for i, m in enumerate(matches):
            num = int(m.group(1))
            start = m.end()
            end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
            pages.append((num, body[start:end].strip()))
    return fm, pages


def chunk_page(text, max_chars=850):
    lines = text.splitlines()
    chunks = []
    heading = ""
    cur = []
    cur_len = 0

    def flush():
        nonlocal cur, cur_len
        body = "\n".join(cur).strip()
        if body:
            chunks.append((heading, body[:max_chars * 2]))
        cur = []
        cur_len = 0

    for line in lines:
        s = line.strip()
        if s.startswith("#") and len(s) <= 140:
            flush()
            heading = s.lstrip("#").strip()
            cur = [line]
            cur_len = len(line) + 1
            continue
        if not s:
            if cur:
                cur.append("")
                if cur_len > max_chars:
                    flush()
            continue
        if cur and cur_len + len(line) > max_chars:
            flush()
        cur.append(line)
        cur_len += len(line) + 1
        if cur_len > max_chars * 2:
            flush()
    flush()
    if not chunks and text.strip():
        chunks.append(("", text.strip()[:max_chars * 2]))
    return chunks


def normalize(vec):
    n = math.sqrt(sum(float(x) * float(x) for x in vec)) or 1.0
    return [float(x) / n for x in vec]


def quantize_int8(vec):
    v = normalize(vec)
    return bytes(max(0, min(255, int(round(x * 127.0)) + 128)) for x in v)


def embed_batch(url, model, texts, timeout=120):
    payload = {"model": model, "input": texts, "encoding_format": "float"}
    req = urllib.request.Request(
        url.rstrip("/") + "/embeddings",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.load(r)
    rows = sorted(data.get("data") or [], key=lambda x: x.get("index", 0))
    return [row.get("embedding") or [] for row in rows]


def build_index(library_dir, embed_url, embed_model, use_embed=True, batch=16, exclude_collections=None):
    library_dir = Path(library_dir).expanduser().resolve()
    manifest_path = library_dir / "manifest.json"
    if not manifest_path.is_file():
        raise SystemExit(f"manifest not found: {manifest_path} (run ingest.py first)")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    docs = manifest.get("documents", [])
    exclude = {str(c).strip().lower() for c in (exclude_collections or []) if str(c).strip()}
    tmp = library_dir / "index.db.tmp"
    if tmp.exists():
        tmp.unlink()
    con = sqlite3.connect(str(tmp))
    try:
        con.execute("PRAGMA synchronous=OFF")
        con.execute("PRAGMA journal_mode=OFF")
        con.executescript("""
            CREATE TABLE documents(
                id TEXT PRIMARY KEY, title TEXT, collection TEXT, source_file TEXT,
                pages INTEGER, text_path TEXT, images_json TEXT, meta_json TEXT
            );
            CREATE TABLE chunks(
                id INTEGER PRIMARY KEY, doc_id TEXT NOT NULL, chunk_no INTEGER NOT NULL,
                page_start INTEGER, page_end INTEGER, heading TEXT, text TEXT NOT NULL
            );
            CREATE VIRTUAL TABLE chunks_fts USING fts5(
                text, doc_id UNINDEXED, chunk_no UNINDEXED, page_start UNINDEXED,
                page_end UNINDEXED, heading UNINDEXED, tokenize='porter unicode61'
            );
            CREATE TABLE vectors(chunk_id INTEGER PRIMARY KEY, vec BLOB NOT NULL);
            CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT);
        """)
        all_chunks = []
        n_chunks = 0
        for doc in docs:
            text_rel = doc.get("text_path", "")
            text_file = library_dir / text_rel
            con.execute(
                "INSERT OR REPLACE INTO documents(id,title,collection,source_file,pages,text_path,images_json,meta_json) VALUES (?,?,?,?,?,?,?,?)",
                (doc["id"], doc.get("title", ""), doc.get("collection", ""),
                 doc.get("source_file", ""), int(doc.get("pages", 1) or 1), text_rel,
                 json.dumps(doc.get("images", [])), json.dumps(doc)),
            )
            if not text_file.is_file():
                continue
            doc_embed = use_embed and str(doc.get("collection", "")).strip().lower() not in exclude
            fm, pages = parse_sidecar(text_file)
            chunk_no = 0
            for page_no, page_text in pages:
                for heading, body in chunk_page(page_text):
                    if not body.strip():
                        continue
                    chunk_no += 1
                    cur = con.execute(
                        "INSERT INTO chunks(doc_id,chunk_no,page_start,page_end,heading,text) VALUES (?,?,?,?,?,?)",
                        (doc["id"], chunk_no, page_no, page_no, heading, body),
                    )
                    cid = cur.lastrowid
                    con.execute(
                        "INSERT INTO chunks_fts(rowid,text,doc_id,chunk_no,page_start,page_end,heading) VALUES (?,?,?,?,?,?,?)",
                        (cid, body, doc["id"], chunk_no, page_no, page_no, heading),
                    )
                    if doc_embed:
                        all_chunks.append((cid, body))
                    n_chunks += 1
        embedded = 0
        if use_embed and all_chunks:
            dim = None
            last_norm = 0
            for i in range(0, len(all_chunks), batch):
                part = all_chunks[i:i + batch]
                texts = [t[:2000] for _, t in part]
                try:
                    vecs = embed_batch(embed_url, embed_model, texts)
                except Exception as e:
                    raise SystemExit(f"embedding failed at chunk {i}: {e}")
                if len(vecs) != len(part):
                    raise SystemExit(f"embedding count mismatch at chunk {i}: {len(vecs)} != {len(part)}")
                rows = []
                for (cid, _), vec in zip(part, vecs):
                    if not vec:
                        continue
                    dim = dim or len(vec)
                    rows.append((cid, quantize_int8(vec)))
                    embedded += 1
                con.executemany("INSERT OR REPLACE INTO vectors(chunk_id,vec) VALUES (?,?)", rows)
                if i - last_norm >= max(batch * 20, 200):
                    print(f"embedded {i + len(part)}/{len(all_chunks)}", file=sys.stderr, flush=True)
                    last_norm = i
            meta = {
                "indexed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "docs": str(len(docs)), "chunks": str(n_chunks),
                "embedded": str(embedded), "embed_model": embed_model,
                "dim": str(dim or EMBED_DIM),
                "embed_target": str(len(all_chunks)),
            }
            if exclude:
                meta["embed_exclude_collections"] = ",".join(sorted(exclude))
        else:
            meta = {
                "indexed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "docs": str(len(docs)), "chunks": str(n_chunks),
                "embedded": "0", "embed_model": "", "dim": "0",
                "embed_target": "0",
            }
        con.executemany("INSERT INTO meta(k,v) VALUES (?,?)", list(meta.items()))
        con.commit()
    finally:
        con.close()
    tmp.replace(library_dir / "index.db")
    return {"ok": True, "library": str(library_dir), "docs": len(docs),
            "chunks": n_chunks, "embedded": embedded if use_embed else 0,
            "embed_target": len(all_chunks) if use_embed else 0,
            "indexed_at": meta["indexed_at"], "index_bytes": (library_dir / "index.db").stat().st_size}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--library", default=str(DEFAULT_LIBRARY))
    ap.add_argument("--embed-url", default=DEFAULT_EMBED_URL)
    ap.add_argument("--embed-model", default=DEFAULT_EMBED_MODEL)
    ap.add_argument("--no-embed", action="store_true")
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--embed-exclude-collection", action="append", default=[],
                    help="collection to keyword-index only (FTS, no vectors); repeatable")
    args = ap.parse_args()
    res = build_index(args.library, args.embed_url, args.embed_model,
                      use_embed=not args.no_embed, batch=max(1, args.batch),
                      exclude_collections=args.embed_exclude_collection)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
