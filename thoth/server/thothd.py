#!/usr/bin/env python3
"""Thoth Workbench local server.

Serves the offline web UI and a small JSON/SSE API on 127.0.0.1:8090.
Stdlib only; talks to llama-server on 127.0.0.1:8080, manages the local model,
searches the vault with FTS5, and turns model write requests into human-approved
proposals that are committed to vault git on acceptance.

Usage:
  python3 server/thothd.py
"""
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from .config import load_config, save_config
    from .models import (ModelError, ModelManager, is_provider, llm_base_url,
                     llm_headers, provider_public, resolve_model_id)
    from .profiles import ProfileError, ProfileStore
    from .book import BookBuilder, BookError
    from .proposals import ProposalError, ProposalStore
    from .vault import VaultError, VaultStore
    from .embeddings import EmbedError, EmbedManager
    from .library import LibraryError, LibraryStore
    from .voice import VoiceError, VoiceService
    from .tools import tool_status
except ImportError:
    from config import load_config, save_config
    from models import (ModelError, ModelManager, is_provider, llm_base_url,
                    llm_headers, provider_public, resolve_model_id)
    from profiles import ProfileError, ProfileStore
    from book import BookBuilder, BookError
    from proposals import ProposalError, ProposalStore
    from vault import VaultError, VaultStore
    from embeddings import EmbedError, EmbedManager
    from library import LibraryError, LibraryStore
    from voice import VoiceError, VoiceService
    from tools import tool_status

VERSION = "0.2.0"
MAX_BODY = 2 * 1024 * 1024
MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".webmanifest": "application/manifest+json",
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".ttf": "font/ttf",
    ".otf": "font/otf",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".txt": "text/plain; charset=utf-8",
}
CSP = ("default-src 'self'; connect-src 'self'; img-src 'self' data:; "
       "style-src 'self' 'unsafe-inline'; script-src 'self'; manifest-src 'self'; "
       "base-uri 'none'; form-action 'self'")

TOOLS = [
    {"type": "function", "function": {
        "name": "search_vault",
        "description": "Search the vault with short keywords; returns [S#] source excerpts.",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string"},
            "limit": {"type": "integer"},
        }, "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "list_files",
        "description": "List vault folders and text files.",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}}}}},
    {"type": "function", "function": {
        "name": "read_file",
        "description": "Read vault file lines as source [S#]; use before exact source answers.",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"},
            "start_line": {"type": "integer"},
            "end_line": {"type": "integer"},
        }, "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "propose_edit",
        "description": "Propose exact replacement (old_text occurs once); user approves; no write.",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"},
            "old_text": {"type": "string"},
            "new_text": {"type": "string"},
            "reason": {"type": "string"},
        }, "required": ["path", "old_text", "new_text"]}}},
    {"type": "function", "function": {
        "name": "propose_new_file",
        "description": "Propose new .md file (never overwrites); user approves; no write.",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"},
            "content": {"type": "string"},
            "reason": {"type": "string"},
        }, "required": ["path", "content"]}}},
]

TOOL_GUIDANCE = (
    "Use vault tools when a question depends on the user's vault or reference material. "
    "Start with ONE short keyword search, not a full sentence; the top result includes the full "
    "passage, so answer directly if it covers the question. Only call read_file if the passage "
    "is cut off or does not contain the answer, and never repeat the same search or read. "
    "Prefer the newest version when several versions exist. Cite exact [S#] tags; never invent "
    "citations, paths, facts, or numbers - if a detail is not in the sources you read, say it "
    "is not stated. Keep answers brief and direct unless the user asks for depth. File changes "
    "only via propose_edit/propose_new_file (proposals for user approval); never claim a file "
    "changed."
)


class ClientGone(Exception):
    pass


def log(*args):
    print(time.strftime("%F %T"), *args, flush=True)


def estimate_tokens(text):
    return max(1, len(text or "") // 4 + 4)


def build_messages(profile, mode, incoming, model_ctx):
    """Build the final message list, trimming to the model context budget."""
    if not isinstance(incoming, list):
        raise ProfileError("messages must be a list")
    clean = []
    for item in incoming:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = item.get("content")
        if role not in ("user", "assistant") or not isinstance(content, str):
            continue
        content = content.strip()
        if content:
            clean.append({"role": role, "content": content})
    if not clean or clean[-1]["role"] != "user":
        raise ProfileError("the last message must be from the user")

    if mode == "one_shot":
        clean = [clean[-1]]

    while clean and clean[0]["role"] != "user":
        clean.pop(0)
    merged = []
    for msg in clean:
        if merged and merged[-1]["role"] == msg["role"]:
            merged[-1]["content"] += "\n\n" + msg["content"]
        else:
            merged.append(dict(msg))
    if not merged or merged[-1]["role"] != "user":
        raise ProfileError("nothing to send")

    system = (profile.get("body") or "").strip()
    if not system:
        system = ("You are a helpful offline writing and research assistant. "
                  "Be concise, accurate, and say when you do not know.")
    max_tokens = int(profile.get("max_tokens", 1200))
    budget = max(512, int(model_ctx or profile.get("context", 16384)) - max_tokens - 128)
    sys_tokens = estimate_tokens(system)
    used = sys_tokens
    trimmed = False

    kept = list(merged)
    while len(kept) > 1 and used + sum(estimate_tokens(m["content"]) for m in kept) > budget:
        kept.pop(0)
        trimmed = True
        while kept and kept[0]["role"] != "user":
            kept.pop(0)
    if not kept:
        kept = [merged[-1]]
    last_over = used + sum(estimate_tokens(m["content"]) for m in kept) - budget
    if last_over > 0:
        max_chars = max(512, len(kept[-1]["content"]) - last_over * 4)
        if len(kept[-1]["content"]) > max_chars:
            kept[-1] = dict(kept[-1])
            kept[-1]["content"] = kept[-1]["content"][:max_chars].rstrip() + "\n\n[...truncated to fit context...]"
            trimmed = True

    messages = [{"role": "system", "content": system}] + kept
    return messages, trimmed


class ChatContext:
    """Per-request citation registry and proposals."""
    def __init__(self, profile_id):
        self.profile_id = profile_id
        self.sources = []
        self.by_id = {}
        self.proposals = []
        self._proposal_ids = set()

    def add_source(self, path, start_line, end_line, heading, excerpt,
                   source="vault", page_start=None, page_end=None, title=""):
        sid = f"S{len(self.sources) + 1}"
        src = {
            "id": sid, "source": source, "path": path,
            "start_line": start_line, "end_line": end_line,
            "page_start": page_start, "page_end": page_end, "title": title or "",
            "heading": heading or "", "excerpt": (excerpt or "").strip()[:1200],
        }
        self.sources.append(src)
        self.by_id[sid] = src
        return src

    def register_proposal(self, proposal_public):
        pid = proposal_public["id"]
        if pid in self._proposal_ids:
            return
        self._proposal_ids.add(pid)
        self.proposals.append(proposal_public)


def combine_search_results(vres, lres, limit):
    """Interleave vault/library hits; project docs first for project queries, else library first."""
    def tagged(items, kind):
        out = []
        for r in items or []:
            d = dict(r)
            d["source"] = d.get("source") or kind
            out.append(d)
        return out
    v = tagged(vres, "vault")
    l = tagged(lres, "library")
    if not v:
        return l[:limit]
    if not l:
        return v[:limit]
    first_v = str(v[0].get("path", "")).startswith("02-projects/")
    primary, secondary = (v, l) if first_v else (l, v)
    out = []
    for i in range(max(len(primary), len(secondary))):
        if i < len(primary):
            out.append(primary[i])
        if i < len(secondary):
            out.append(secondary[i])
        if len(out) >= limit:
            break
    return out[:limit]


class ToolRunner:
    def __init__(self, cfg, vault, proposals, library=None):
        self.cfg = cfg
        self.vault = vault
        self.proposals = proposals
        self.library = library

    def run(self, name, args, ctx, emit):
        try:
            if name == "search_vault":
                return self._search(args, ctx)
            if name == "list_files":
                return self._list(args)
            if name == "read_file":
                return self._read(args, ctx)
            if name == "propose_edit":
                return self._propose_edit(args, ctx, emit)
            if name == "propose_new_file":
                return self._propose_new_file(args, ctx, emit)
            return f"ERROR: unknown tool '{name}'"
        except (VaultError, ProposalError, FileNotFoundError) as e:
            return f"ERROR: {e}"
        except Exception as e:
            log("tool error", name, repr(e))
            return f"ERROR: tool failed: {e}"

    def _search(self, args, ctx):
        query = str(args.get("query") or "").strip()
        if not query:
            return "ERROR: query is required"
        try:
            limit = int(args.get("limit") or 3)
        except (TypeError, ValueError):
            limit = 3
        limit = max(1, min(limit, 6))
        vault_results = []
        library_results = []
        try:
            vault_results = self.vault.search(query, limit)
        except Exception as e:
            log("vault search error", repr(e))
        if self.library is not None:
            try:
                library_results = self.library.search(query, limit)
            except Exception as e:
                log("library search error", repr(e))
        combined = combine_search_results(vault_results, library_results, limit)
        if not combined:
            return (f"No vault or library matches for '{query}'. Do not invent sources or rules; "
                    "tell the user the vault/library does not contain this or try different keywords.")
        lines = [f"Search results for '{query}' (vault + reference library):", ""]
        for idx, r in enumerate(combined):
            kind = r.get("source")
            if kind == "library":
                snippet = " ".join((r.get("snippet") or "").split())[:300]
                full = (r.get("text") or snippet or "").strip()[:900]
                body = full if idx < 2 else snippet
                ps = r.get("page_start")
                pe = r.get("page_end")
                page_label = f"p.{ps}" + (f"-{pe}" if pe and pe != ps else "") if ps else ""
                src = ctx.add_source(
                    r["path"], None, None, r.get("heading", ""), full,
                    source="library", page_start=ps, page_end=pe, title=r.get("title", ""),
                )
                head = f"[{src['id']}] {r['path']} {page_label}".strip()
                if r.get("title"):
                    head += f" — {r['title']}"
                lines.append(head)
                lines.append(body)
                lines.append("")
            else:
                snippet = " ".join((r.get("snippet") or "").split())[:340]
                full = (r.get("text") or snippet or "").strip()[:900]
                body = full if idx < 2 else snippet
                src = ctx.add_source(r["path"], r["start_line"], r["end_line"],
                                     r.get("heading", ""), full, source="vault")
                head = f"[{src['id']}] {r['path']}:{r['start_line']}-{r['end_line']}"
                if r.get("heading"):
                    head += f" — {r['heading']}"
                lines.append(head)
                lines.append(body)
                lines.append("")
        lines.append("The first two results include their full passages. Use the result that actually "
                     "answers the question and ignore irrelevant ones. Call read_file only for vault "
                     "files if needed. Cite the [S#] tags used; library sources use page numbers.")
        return "\n".join(lines).strip()

    def _list(self, args):
        try:
            data = self.vault.list_files(str(args.get("path") or ""), limit=120)
        except FileNotFoundError:
            return f"ERROR: folder not found: {args.get('path')}"
        entries = data.get("entries", [])
        if not entries:
            return f"No text files or folders in '{data.get('path') or '/'}'."
        return (f"Entries under '{data.get('path') or '/'}':\n" + "\n".join(entries))

    def _read(self, args, ctx):
        path = str(args.get("path") or "").strip()
        if not path:
            return "ERROR: path is required"
        try:
            data = self.vault.read_file(path, args.get("start_line"), args.get("end_line"))
        except FileNotFoundError:
            return f"ERROR: file not found: {path}. Use search_vault or list_files to find the path."
        lines_text = "\n".join(f"{ln['n']:4d}| {ln['text']}" for ln in data["lines"])
        src = ctx.add_source(data["path"], data["start_line"], data["end_line"], "",
                             data["text"][:900])
        head = (f"[{src['id']}] {data['path']}:{data['start_line']}-{data['end_line']} "
                f"(file has {data['total_lines']} lines)")
        if data["end_line"] < data["total_lines"]:
            head += " [more lines available with start_line/end_line]"
        return head + "\n" + lines_text

    def _propose_edit(self, args, ctx, emit):
        proposal = self.proposals.create(
            "edit", args.get("path", ""),
            old_text=args.get("old_text"), new_text=args.get("new_text"),
            reason=args.get("reason", ""), profile_id=ctx.profile_id,
        )
        pub = self.proposals.public(proposal)
        ctx.register_proposal(pub)
        emit({"type": "proposal", "proposal": pub})
        return (f"Edit proposal {pub['id']} created for {pub['path']}. It is pending the user's "
                "approval in the UI. Do not claim the file has changed; briefly summarize the "
                "proposed change and wait for the user to accept or reject it.")

    def _propose_new_file(self, args, ctx, emit):
        proposal = self.proposals.create(
            "new_file", args.get("path", ""), content=args.get("content"),
            reason=args.get("reason", ""), profile_id=ctx.profile_id,
        )
        pub = self.proposals.public(proposal)
        ctx.register_proposal(pub)
        emit({"type": "proposal", "proposal": pub})
        return (f"New-file proposal {pub['id']} created for {pub['path']}. It is pending the "
                "user's approval in the UI. Do not claim the file exists yet; briefly summarize "
                "what you proposed and wait for the user to accept or reject it.")


class ThothHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "Thoth/" + VERSION
    sys_version = ""

    cfg = None
    profiles = None
    manager = None
    vault = None
    proposals = None
    tools = None
    books = None
    embed = None
    library = None
    voice = None

    def log_message(self, fmt, *args):
        if os.environ.get("THOTH_DEBUG"):
            log("http:", fmt % args)

    # ---- response helpers -------------------------------------------------
    def _headers(self, status, ctype, length=None, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        if length is not None:
            self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra:
            for k, v in extra.items():
                self.send_header(k, v)
        self.end_headers()

    def send_json(self, status, obj, extra=None):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self._headers(status, "application/json; charset=utf-8", len(body), extra)
        self.wfile.write(body)

    def send_error_json(self, status, message):
        self.send_json(status, {"error": str(message)})

    def read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        if length > MAX_BODY:
            raise ValueError("request body too large")
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            raise ValueError("invalid JSON body")
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        return data

    def send_static(self, relpath):
        web_dir = Path(self.cfg["web_dir"]).resolve()
        candidate = (web_dir / relpath).resolve()
        if web_dir not in candidate.parents and candidate != web_dir:
            return self.send_error_json(404, "not found")
        if not candidate.is_file():
            return self.send_error_json(404, "not found")
        data = candidate.read_bytes()
        ctype = MIME.get(candidate.suffix.lower(), "application/octet-stream")
        extra = {"Content-Security-Policy": CSP, "Referrer-Policy": "no-referrer"}
        self._headers(200, ctype, len(data), extra)
        self.wfile.write(data)

    # ---- routing ----------------------------------------------------------
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        try:
            if path == "/api/health":
                return self.send_json(200, {"ok": True, "version": VERSION})
            if path == "/api/status":
                status = self.manager.status()
                status.update({
                    "provider": provider_public(self.cfg),
                    "tools": tool_status(self.cfg),
                    "version": VERSION,
                    "profiles_dir": self.cfg["profiles_dir"],
                    "vault": self.cfg["vault"],
                    "default_profile": self.profiles.default_id(),
                    "index": self.vault.index_status(),
                    "library": self.library.status(),
                    "embed": self.embed.status(),
                    "voice": self.voice.status(),
                    "git": self.proposals.git_ready(),
                })
                return self.send_json(200, status)
            if path == "/api/models":
                st = self.manager.status()
                return self.send_json(200, {"models": st["models"], "current": st["model_id"]})
            if path == "/api/profiles":
                return self.send_json(200, {"profiles": self.profiles.list(),
                                            "default_profile": self.profiles.default_id()})
            if path.startswith("/api/profiles/"):
                pid = urllib.parse.unquote(path[len("/api/profiles/"):])
                prof = self.profiles.get(pid)
                return self.send_json(200, self._profile_out(prof))
            if path == "/api/search":
                q = (qs.get("q") or [""])[0]
                try:
                    limit = int((qs.get("limit") or ["8"])[0])
                except ValueError:
                    limit = 8
                vres = self.vault.search(q, limit) if q.strip() else []
                lres = self.library.search(q, limit) if q.strip() else []
                combined = combine_search_results(vres, lres, limit)
                return self.send_json(200, {
                    "query": q, "results": combined,
                    "index": self.vault.index_status(),
                    "library": self.library.status(),
                    "counts": {"vault": len(vres), "library": len(lres)},
                })
            if path == "/api/voice/status":
                return self.send_json(200, self.voice.status())
            if path == "/api/library/docs":
                return self.send_json(200, {"docs": self.library.docs(),
                                            "status": self.library.status()})
            if path == "/api/library/read":
                rel = (qs.get("path") or [""])[0]
                start = (qs.get("start_page") or [None])[0]
                end = (qs.get("end_page") or [None])[0]
                data = self.library.read_text(rel, start, end)
                return self.send_json(200, data)
            if path == "/api/vault/read":
                rel = (qs.get("path") or [""])[0]
                start = (qs.get("start") or [None])[0]
                end = (qs.get("end") or [None])[0]
                data = self.vault.read_file(rel, start, end, max_lines=400)
                return self.send_json(200, data)
            if path.startswith("/api/proposals/"):
                pid = urllib.parse.unquote(path[len("/api/proposals/"):])
                proposal = self.proposals.get(pid)
                return self.send_json(200, self.proposals.public(proposal))
            if path == "/api/book/files":
                return self.send_json(200, self.books.list_sources())
            if path == "/api/book/recent":
                return self.send_json(200, self.books.recent())
            if path == "/api/book/pdf":
                filename = (qs.get("file") or [""])[0]
                pdf_path = self.books.pdf_path(filename)
                data = pdf_path.read_bytes()
                self._headers(200, "application/pdf", len(data), {
                    "Content-Disposition": f'inline; filename="{pdf_path.name}"',
                    "Content-Security-Policy": "default-src 'self'",
                })
                self.wfile.write(data)
                return
            if path in ("/", "/index.html"):
                return self.send_static("index.html")
            if path == "/favicon.ico":
                return self.send_static("icon.svg")
            rel = urllib.parse.unquote(path.lstrip("/"))
            if not rel or rel.startswith("."):
                return self.send_error_json(404, "not found")
            parts = rel.split("/")
            if any(part in ("", ".", "..") or part.startswith(".") for part in parts):
                return self.send_error_json(404, "not found")
            return self.send_static(rel)
        except FileNotFoundError:
            return self.send_error_json(404, "not found")
        except (ProfileError, VaultError, BookError, LibraryError, EmbedError, VoiceError) as e:
            return self.send_error_json(400, e)
        except Exception as e:
            log("GET error:", repr(e))
            return self.send_error_json(500, "internal error")

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            if path == "/api/voice/transcribe":
                length = int(self.headers.get("Content-Length") or 0)
                limit = int(self.cfg.get("voice_max_bytes", 16000000))
                if length <= 0:
                    raise VoiceError("no audio received")
                if length > limit:
                    raise VoiceError("audio recording is too large")
                audio = self.rfile.read(length)
                result = self.voice.transcribe(audio, self.headers.get("Content-Type", ""))
                return self.send_json(200, result)
            data = self.read_json()
            if path == "/api/provider/preferences":
                prov = self.cfg.setdefault("provider", {})
                if "warn_on_vault_send" in data:
                    prov["warn_on_vault_send"] = bool(data.get("warn_on_vault_send"))
                try:
                    save_config(self.cfg)
                except Exception as e:
                    log("provider prefs save failed:", repr(e))
                return self.send_json(200, {"ok": True, "provider": provider_public(self.cfg)})
            if path == "/api/profiles":
                prof = self.profiles.create(self._profile_in(data))
                return self.send_json(201, self._profile_out(prof))
            if path == "/api/model/ensure":
                model_id = data.get("model_id")
                status = self.manager.ensure(model_id)
                return self.send_json(200, status)
            if path == "/api/chat":
                return self.handle_chat(data)
            if path == "/api/reindex":
                return self.send_json(200, self.vault.reindex())
            if path == "/api/book/build":
                source = data.get("path")
                template = data.get("template") or "rulebook"
                result = self.books.build(source, template=template)
                return self.send_json(200, result)
            if path == "/api/voice/speak":
                return self.send_json(200, self.voice.speak(data.get("text", "")))
            if path.startswith("/api/proposals/"):
                rest = path[len("/api/proposals/"):]
                if rest.endswith("/accept"):
                    pid = urllib.parse.unquote(rest[:-len("/accept")])
                    proposal = self.proposals.accept(pid)
                    public = self.proposals.public(proposal)
                    return self.send_json(200, {"ok": True, "proposal": public,
                                                "commit": public.get("commit")})
                if rest.endswith("/reject"):
                    pid = urllib.parse.unquote(rest[:-len("/reject")])
                    proposal = self.proposals.reject(pid)
                    return self.send_json(200, {"ok": True,
                                                "proposal": self.proposals.public(proposal)})
            return self.send_error_json(404, "not found")
        except FileNotFoundError:
            return self.send_error_json(404, "not found")
        except (ProfileError, VaultError, ProposalError, BookError, LibraryError, EmbedError, VoiceError) as e:
            return self.send_error_json(400, e)
        except ModelError as e:
            return self.send_error_json(503, e)
        except ValueError as e:
            return self.send_error_json(400, e)
        except ClientGone:
            return
        except Exception as e:
            log("POST error:", repr(e))
            return self.send_error_json(500, "internal error")

    def do_PUT(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            if not path.startswith("/api/profiles/"):
                return self.send_error_json(404, "not found")
            pid = urllib.parse.unquote(path[len("/api/profiles/"):])
            data = self.read_json()
            prof = self.profiles.update(pid, self._profile_in(data))
            return self.send_json(200, self._profile_out(prof))
        except FileNotFoundError:
            return self.send_error_json(404, "profile not found")
        except ProfileError as e:
            return self.send_error_json(400, e)
        except ValueError as e:
            return self.send_error_json(400, e)
        except Exception as e:
            log("PUT error:", repr(e))
            return self.send_error_json(500, "internal error")

    def do_DELETE(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            if not path.startswith("/api/profiles/"):
                return self.send_error_json(404, "not found")
            pid = urllib.parse.unquote(path[len("/api/profiles/"):])
            self.profiles.delete(pid)
            return self.send_json(200, {"ok": True})
        except FileNotFoundError:
            return self.send_error_json(404, "profile not found")
        except ProfileError as e:
            return self.send_error_json(400, e)
        except Exception as e:
            log("DELETE error:", repr(e))
            return self.send_error_json(500, "internal error")

    # ---- profile helpers --------------------------------------------------
    @staticmethod
    def _profile_in(data):
        allowed = ("name", "description", "model", "temperature", "top_p",
                   "max_tokens", "context", "enable_thinking")
        out = {k: data[k] for k in allowed if k in data}
        if "system_prompt" in data:
            out["body"] = data.get("system_prompt") or ""
        elif "body" in data:
            out["body"] = data.get("body") or ""
        return out

    @staticmethod
    def _profile_out(prof):
        return {
            "id": prof["id"],
            "filename": prof.get("filename", prof["id"] + ".md"),
            "name": prof.get("name", ""),
            "description": prof.get("description", ""),
            "model": prof.get("model", ""),
            "temperature": prof.get("temperature", 0.7),
            "top_p": prof.get("top_p", 0.9),
            "max_tokens": prof.get("max_tokens", 1200),
            "context": prof.get("context", 16384),
            "enable_thinking": bool(prof.get("enable_thinking", False)),
            "system_prompt": prof.get("body", ""),
        }

    # ---- chat streaming ---------------------------------------------------
    def _start_sse(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.close_connection = True

    def _sse(self, event):
        payload = json.dumps(event, ensure_ascii=False)
        try:
            self.wfile.write(("data: " + payload + "\n\n").encode("utf-8"))
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            raise ClientGone()

    def handle_chat(self, data):
        profile_id = data.get("profile_id")
        mode = data.get("mode", "chat")
        if mode not in ("one_shot", "chat"):
            raise ProfileError("mode must be one_shot or chat")
        if not isinstance(profile_id, str) or not profile_id:
            raise ProfileError("profile_id is required")
        profile = self.profiles.get(profile_id)
        model_ref = profile.get("model")
        model_id = resolve_model_id(self.cfg, model_ref)
        model = self.manager.model_info(model_id)
        model_ctx = min(int(model.get("context", 16384)),
                        int(profile.get("context", 16384)))
        if is_provider(self.cfg):
            model_ctx = min(int(self.cfg.get("provider", {}).get("context", model_ctx) or model_ctx),
                            int(profile.get("context", 16384)))
        messages, trimmed = build_messages(profile, mode, data.get("messages"), model_ctx)
        messages[0]["content"] = messages[0]["content"].rstrip() + "\n\n" + TOOL_GUIDANCE
        max_tokens = int(profile.get("max_tokens", 1200))
        temperature = float(profile.get("temperature", 0.7))
        top_p = float(profile.get("top_p", 0.9))
        thinking = bool(profile.get("enable_thinking", False))

        self._start_sse()
        ctx = ChatContext(profile_id)
        self._sse({"type": "start", "profile_id": profile_id, "profile_name": profile["name"],
                   "model": model_id, "mode": mode, "trimmed": trimmed, "tools": True})
        try:
            status = self.manager.ensure(model_id, on_status=lambda m: self._sse({"type": "status", "message": m}))
            alias = status.get("alias") or model["file"]
            if trimmed:
                self._sse({"type": "status", "message": "older history trimmed to fit context"})
            self._sse({"type": "status", "message": "thinking..."})
            result = self._run_agent(alias, messages, profile, ctx, model_ctx, max_tokens,
                                      temperature, top_p, thinking)
            if result is None:
                return
            self._finish_answer(result, ctx)
        except ClientGone:
            return
        except ModelError as e:
            self._sse({"type": "error", "message": str(e)})
        except Exception as e:
            log("chat error:", repr(e))
            try:
                self._sse({"type": "error", "message": f"server error: {e}"})
            except ClientGone:
                pass

    def _run_agent(self, alias, messages, profile, ctx, model_ctx, max_tokens,
                   temperature, top_p, thinking):
        """Run completion + tool rounds. Returns result dict or None if cut short."""
        t0 = time.monotonic()
        answer_parts = []
        first_token_at = None
        chunks_total = 0
        timings = None
        usage = None
        finish_reason = None
        rounds = 5
        final_forced = False
        for round_no in range(rounds):
            # Safety check: keep context within budget if tool results grow large.
            est = sum(estimate_tokens(m.get("content") or "") for m in messages)
            if est > model_ctx - max_tokens - 256:
                # drop oldest non-system messages while keeping the last user/tool exchange
                idx = 1
                while len(messages) > 4 and est > model_ctx - max_tokens - 256:
                    messages.pop(idx)
                    est = sum(estimate_tokens(m.get("content") or "") for m in messages)
            r = self._stream_round(alias, messages, temperature, top_p, max_tokens,
                                   thinking, first_token_at, allow_tools=True)
            if r is None:
                return None
            content = r["content"]
            if content:
                answer_parts.append(content)
            chunks_total += r["chunks"]
            if r["first_token_at"] is not None and first_token_at is None:
                first_token_at = r["first_token_at"]
            timings = r["timings"] or timings
            usage = r["usage"] or usage
            finish_reason = r["finish_reason"] or finish_reason
            tool_calls = r["tool_calls"]
            if not tool_calls:
                break
            assistant_msg = {
                "role": "assistant",
                "content": content or "",
                "tool_calls": [
                    {"id": tc["id"], "type": "function",
                     "function": {"name": tc["name"], "arguments": json.dumps(tc["args"])}}
                    for tc in tool_calls
                ],
            }
            messages.append(assistant_msg)
            for tc in tool_calls:
                desc = tc["name"]
                q = tc["args"].get("query") or tc["args"].get("path") or ""
                if q:
                    desc += f": {str(q)[:60]}"
                self._sse({"type": "status", "message": f"vault: {desc}"})
                result_text = self.tools.run(tc["name"], tc["args"], ctx, self._sse)
                messages.append({
                    "role": "tool", "tool_call_id": tc["id"],
                    "name": tc["name"], "content": result_text,
                })
        else:
            # Used all tool rounds: force a final answer from retrieved sources without tools.
            self._sse({"type": "status", "message": "answering with sources retrieved..."})
            messages.append({"role": "user", "content": "Answer now using the sources already retrieved. Do not call more tools."})
            r = self._stream_round(alias, messages, temperature, top_p, max_tokens,
                                   thinking, first_token_at, allow_tools=False)
            if r is None:
                return None
            if r["content"]:
                answer_parts.append(r["content"])
            chunks_total += r["chunks"]
            if r["first_token_at"] is not None and first_token_at is None:
                first_token_at = r["first_token_at"]
            timings = r["timings"] or timings
            usage = r["usage"] or usage
            finish_reason = r["finish_reason"] or finish_reason
        elapsed = time.monotonic() - t0
        ttft = (first_token_at - t0) if first_token_at else None
        return {
            "content": "".join(answer_parts),
            "elapsed_s": round(elapsed, 2),
            "ttft_s": round(ttft, 2) if ttft is not None else None,
            "chunks": chunks_total,
            "chars": len("".join(answer_parts)),
            "finish_reason": finish_reason,
            "usage": usage,
            "timings": timings,
        }

    def _stream_round(self, alias, messages, temperature, top_p, max_tokens, thinking,
                      outer_first_token_at, allow_tools=True):
        """One streamed completion with tools. Returns content/tool_calls or None."""
        url = llm_base_url(self.cfg) + "/v1/chat/completions"
        provider = is_provider(self.cfg)
        body = {
            "model": alias,
            "messages": messages,
            "temperature": temperature,
            "top_p": top_p,
            "max_tokens": max_tokens,
            "stream": True,
        }
        if not provider:
            body["chat_template_kwargs"] = {"enable_thinking": bool(thinking)}
        if allow_tools:
            body["tools"] = TOOLS
        req = urllib.request.Request(
            url, data=json.dumps(body).encode("utf-8"),
            headers=llm_headers(self.cfg),
        )
        started = time.monotonic()
        first_token_at = None
        usage = None
        timings = None
        finish_reason = None
        chunks = 0
        content_parts = []
        tc_acc = {}
        try:
            resp = urllib.request.urlopen(req, timeout=900)
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")[:500]
            raise ModelError(f"model backend HTTP {e.code}: {detail}")
        except Exception as e:
            raise ModelError(f"cannot reach model backend: {e}")
        try:
            with resp:
                for raw in resp:
                    line = raw.decode("utf-8", errors="replace").strip()
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        break
                    try:
                        d = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                    if d.get("usage"):
                        usage = d["usage"]
                    if d.get("timings"):
                        timings = d["timings"]
                    for choice in d.get("choices") or []:
                        if choice.get("finish_reason"):
                            finish_reason = choice["finish_reason"]
                        delta = choice.get("delta") or {}
                        reasoning = delta.get("reasoning_content") or delta.get("reasoning")
                        piece = delta.get("content") or ""
                        if reasoning:
                            if first_token_at is None:
                                first_token_at = time.monotonic()
                            self._sse({"type": "reasoning", "content": reasoning})
                        if piece:
                            if first_token_at is None:
                                first_token_at = time.monotonic()
                            chunks += 1
                            content_parts.append(piece)
                            self._sse({"type": "delta", "content": piece})
                        for tc in delta.get("tool_calls") or []:
                            idx = tc.get("index", 0)
                            slot = tc_acc.setdefault(idx, {"id": None, "name": "", "arguments": ""})
                            if tc.get("id"):
                                slot["id"] = tc["id"]
                            fn = tc.get("function") or {}
                            if fn.get("name"):
                                slot["name"] += fn["name"]
                            args = fn.get("arguments")
                            if isinstance(args, str):
                                slot["arguments"] += args
                            elif isinstance(args, dict):
                                slot["arguments"] += json.dumps(args)
        except ClientGone:
            raise
        except Exception as e:
            self._sse({"type": "error", "message": f"stream error: {e}"})
            return None
        content = "".join(content_parts)
        tool_calls = []
        for idx in sorted(tc_acc):
            slot = tc_acc[idx]
            raw_args = (slot.get("arguments") or "").strip()
            try:
                args = json.loads(raw_args) if raw_args else {}
                if not isinstance(args, dict):
                    args = {"__value__": args}
            except json.JSONDecodeError:
                args = {"__invalid_json__": raw_args}
            tool_calls.append({
                "index": idx,
                "id": slot.get("id") or f"call_{idx}_{int(time.time() * 1000)}",
                "name": slot.get("name") or "",
                "args": args,
                "raw_arguments": raw_args,
            })
        return {
            "content": content, "tool_calls": tool_calls,
            "finish_reason": finish_reason, "usage": usage, "timings": timings,
            "chunks": chunks, "first_token_at": first_token_at,
        }

    def _finish_answer(self, result, ctx):
        content = result["content"]
        cited = []
        for m in re.finditer(r"\[(S\d+)\]", content):
            sid = m.group(1)
            if sid not in cited:
                cited.append(sid)
        invalid = [sid for sid in cited if sid not in ctx.by_id]
        warnings = []
        if invalid:
            warnings.append(
                "Citation check: " + ", ".join(f"[{s}]" for s in invalid) +
                " was not returned by a vault tool and is not a valid source."
            )
        # Also flag path-like mentions in answer that don't exist in the vault and weren't retrieved.
        paths_mentioned = set(re.findall(
            r"(?<![\w/])((?:02-projects|01-reference|00-system)/[A-Za-z0-9_./ -]+?\.(?:md|txt|rst|org|tex))",
            content,
        ))
        for p in sorted(paths_mentioned):
            if p in {s["path"] for s in ctx.sources}:
                continue
            try:
                self.vault.resolve(p)
            except Exception:
                warnings.append(f"Citation check: mentioned path does not exist in the vault: {p}")
        known_ids = {s["id"] for s in ctx.sources}
        for s in ctx.sources:
            s["cited"] = s["id"] in cited
        self._sse({
            "type": "done",
            "profile_id": ctx.profile_id,
            "finish_reason": result.get("finish_reason"),
            "elapsed_s": result.get("elapsed_s"),
            "ttft_s": result.get("ttft_s"),
            "chunks": result.get("chunks"),
            "chars": result.get("chars"),
            "usage": result.get("usage"),
            "timings": result.get("timings"),
            "sources": ctx.sources,
            "citations": {"valid": [s for s in cited if s in known_ids], "invalid": invalid},
            "proposals": ctx.proposals,
            "warnings": warnings,
        })

    # ---- lifecycle --------------------------------------------------------
    def do_HEAD(self):
        self.send_error_json(405, "method not allowed")


def make_server(cfg=None, host=None, port=None):
    cfg = cfg or load_config()
    store = ProfileStore(cfg)
    manager = ModelManager(cfg)
    vault = VaultStore(cfg)
    proposals = ProposalStore(cfg, vault)
    embed = EmbedManager(cfg)
    library = LibraryStore(cfg, embed)
    tools = ToolRunner(cfg, vault, proposals, library)
    books = BookBuilder(cfg, vault)
    voice = VoiceService(cfg)
    handler = type("BoundThothHandler", (ThothHandler,), {
        "cfg": cfg, "profiles": store, "manager": manager,
        "vault": vault, "proposals": proposals, "tools": tools, "books": books,
        "embed": embed, "library": library, "voice": voice,
    })
    srv = ThreadingHTTPServer((host or cfg["host"], int(port if port is not None else cfg["port"])), handler)
    srv.daemon_threads = True
    return srv, cfg, store, manager, vault, proposals, books, embed, library, voice


def prewarm_prefix(cfg, store, manager, profile_id):
    """Populate llama-server's prompt cache with the default profile's system+tools prefix."""
    if is_provider(cfg):
        return False
    try:
        prof = store.get(profile_id)
        model = manager.model_info(prof.get("model"))
        alias = manager.served_model()
        if not alias:
            return False
        system = (prof.get("body") or "").strip()
        if not system:
            system = ("You are a helpful offline writing and research assistant. "
                      "Be concise, accurate, and say when you do not know.")
        system = system.rstrip() + "\n\n" + TOOL_GUIDANCE
        body = {
            "model": alias,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": "hi"}],
            "max_tokens": 1,
            "temperature": 0.0,
            "stream": False,
            "tools": TOOLS,
            "chat_template_kwargs": {"enable_thinking": bool(prof.get("enable_thinking", False))},
        }
        req = urllib.request.Request(
            llm_base_url(cfg) + "/v1/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers=llm_headers(cfg),
        )
        with urllib.request.urlopen(req, timeout=180) as r:
            r.read()
        log(f"prewarmed prompt prefix for profile {profile_id}")
        return True
    except Exception as e:
        log("prewarm failed:", e)
        return False


def main():
    cfg = load_config()
    srv, cfg, store, manager, vault, proposals, books, embed, library, voice = make_server(cfg)
    log(f"thothd {VERSION} on http://{cfg['host']}:{cfg['port']} "
        f"backend={cfg.get('backend', 'local')} vault={cfg['vault']}")

    def warm_index():
        try:
            if not vault.index_exists():
                log("building vault index...")
                stats = vault.reindex()
                log(f"vault index ready: {stats['files']} files, {stats['chunks']} chunks "
                    f"in {stats['seconds']}s")
        except Exception as e:
            log("vault index build failed:", e)

    threading.Thread(target=warm_index, daemon=True, name="warm-index").start()

    if (not is_provider(cfg)) and cfg.get("auto_load_model") and cfg.get("model_control", "local") == "local":
        def warm():
            try:
                desired = store.default_id()
                if desired:
                    prof = store.get(desired)
                    log(f"auto-loading model {prof.get('model')} for default profile {desired}")
                    status = manager.ensure(prof.get("model"))
                    log(f"model ready: {status.get('alias')} ctx={status.get('context')}")
                    prewarm_prefix(cfg, store, manager, desired)
                    if cfg.get("embed_enabled", True):
                        try:
                            est = embed.ensure()
                            log(f"embed server ready: {est.get('alias')} on {est.get('url')}")
                        except Exception as ee:
                            log("embed server not ready:", ee)
            except Exception as e:
                log("auto-load failed:", e)
        threading.Thread(target=warm, daemon=True, name="warm-model").start()

    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        log("shutting down")
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
