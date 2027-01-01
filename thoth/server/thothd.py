#!/usr/bin/env python3
"""Thoth Workbench local server.

Serves the offline web UI and a small JSON/SSE API on 127.0.0.1:8090.
Stdlib only; talks to llama-server on 127.0.0.1:8080, manages the local model,
searches the vault with FTS5, and turns model write requests into human-approved
proposals that are committed to vault git on acceptance.

Usage:
  python3 server/thothd.py
"""
import base64
import json
import os
import platform
import re
import sys
import threading
import time
import zipfile
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from .config import load_config, save_config
    from .models import (ModelError, ModelManager, is_provider, llm_base_url,
                     llm_chat_url, llm_headers, provider_public, resolve_model_id)
    from .profiles import ProfileError, ProfileStore
    from .book import BookBuilder, BookError
    from .proposals import ProposalError, ProposalStore
    from .vault import TEXT_EXTS, VaultError, VaultStore
    from .embeddings import EmbedError, EmbedManager
    from .library import LibraryError, LibraryStore
    from .voice import VoiceError, VoiceService
    from .tools import tool_status, find_tool
    from .tool_registry import (TOOLS, TOOL_SPECS, ALL_TOOL_IDS, READ_ONLY_TOOLS,
                                DEFAULT_TOOL_IDS, INTERNAL_TOOL_IDS, specs_for, public_tools)
    from .skills import SkillStore, SkillError
    from .characters import read_card_bytes, card_to_profile, export_card_json
    from .profiles import render_profile_text, ProfileStore, ProfileError
    from .planning import PlanStore
except ImportError:
    from config import load_config, save_config
    from models import (ModelError, ModelManager, is_provider, llm_base_url,
                    llm_chat_url, llm_headers, provider_public, resolve_model_id)
    from profiles import ProfileError, ProfileStore
    from book import BookBuilder, BookError
    from proposals import ProposalError, ProposalStore
    from vault import TEXT_EXTS, VaultError, VaultStore
    from embeddings import EmbedError, EmbedManager
    from library import LibraryError, LibraryStore
    from voice import VoiceError, VoiceService
    from tools import tool_status, find_tool
    from tool_registry import (TOOLS, TOOL_SPECS, ALL_TOOL_IDS, READ_ONLY_TOOLS,
                               DEFAULT_TOOL_IDS, INTERNAL_TOOL_IDS, specs_for, public_tools)
    from skills import SkillStore, SkillError
    from characters import read_card_bytes, card_to_profile, export_card_json
    from profiles import render_profile_text, ProfileStore, ProfileError
    from planning import PlanStore

VERSION = "0.3.0"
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
       "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")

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


_LOG_FILE = None
_LOG_LOCK = threading.Lock()
_MAX_LOG_BYTES = 1_000_000


def configure_log_file(path):
    global _LOG_FILE
    try:
        p = Path(path).expanduser()
        p.parent.mkdir(parents=True, exist_ok=True)
        _LOG_FILE = p
    except Exception:
        _LOG_FILE = None


def log(*args):
    line = " ".join([time.strftime("%F %T")] + [str(a) for a in args])
    try:
        print(line, flush=True)
    except BrokenPipeError:
        pass
    path = _LOG_FILE
    if path is not None:
        try:
            with _LOG_LOCK:
                if path.is_file() and path.stat().st_size > _MAX_LOG_BYTES:
                    backup = path.with_name(path.name + ".1")
                    try:
                        backup.unlink(missing_ok=True)
                        path.replace(backup)
                    except OSError:
                        pass
                with open(path, "a", encoding="utf-8", errors="replace") as f:
                    f.write(line + "\n")
        except Exception:
            pass


def estimate_tokens(text):
    return max(1, len(text or "") // 4 + 4)


CARD_SECTIONS = [
    ("Identity", [
        ("role", "Role"),
        ("archetype", "Archetype / Token Tags"),
        ("appearance", "Appearance / Description"),
        ("background", "Background"),
    ]),
    ("Personality & Voice", [
        ("personality", "Personality"),
        ("voice", "Voice / Speech Style"),
        ("goals", "Goals / Motivations"),
        ("relationships", "Relationships"),
        ("boundaries", "Boundaries"),
    ]),
    ("Scene & Writing Rules", [
        ("scenario", "Scenario / Setting"),
        ("pov", "POV"),
        ("tense", "Tense"),
        ("tone", "Tone / Genre"),
        ("content_rating", "Content Rating"),
        ("prose_style", "Prose Style"),
        ("writing_rules", "Writing Rules"),
        ("agency_rules", "Player Agency Rules"),
    ]),
    ("Continuity, Motifs & Private Notes", [
        ("continuity_notes", "Continuity Notes"),
        ("motifs", "Motifs / Symbols"),
        ("private_notes", "Private Notes (hidden from user; guide behavior without revealing directly)"),
        ("creator_notes", "Creator Notes"),
    ]),
    ("Examples & Greetings", [
        ("first_message", "Opening Message (already shown when a new scene starts; use for voice, do not repeat verbatim)"),
        ("example_dialogue", "Example Dialogue"),
    ]),
]
CARD_LABELS = {key: label for _, fields in CARD_SECTIONS for key, label in fields}


def profile_system_text(profile, skills=None, append_note="", planning=False, planning_plan=None):
    """Compose the system prompt as distinct sections: card, instructions, skills, notes."""
    parts = []
    if profile.get("kind") == "character" and profile.get("card"):
        card = profile["card"]
        card_lines = ["# Character Card"]
        for section, fields in CARD_SECTIONS:
            field_lines = []
            for key, label in fields:
                val = card.get(key)
                if val:
                    field_lines.append(f"**{label}:** {val}")
            if field_lines:
                card_lines.append(f"## {section}")
                card_lines.extend(field_lines)
        alt = card.get("alternate_greetings")
        if alt:
            card_lines.append("**Alternate Greetings:** " + " | ".join(alt))
        tags = card.get("tags")
        if tags:
            card_lines.append("**Tags:** " + ", ".join(tags))
        parts.append("\n".join(card_lines))
    body = (profile.get("body") or "").strip()
    if body:
        if profile.get("kind") == "character":
            parts.append("# Profile Instructions\n" + body)
        else:
            parts.append(body)
    if skills:
        sk_lines = ["# Active skills"]
        budget = 6000
        used = 0
        for s in skills:
            body_txt = (s.get("body") or "").strip()
            if not body_txt:
                continue
            entry = f"## {s['name']}\n{s.get('description','')}\n{body_txt}"
            if used + len(entry) > budget:
                entry = entry[:max(0, budget - used)]
            if entry:
                sk_lines.append(entry)
                used += len(entry)
            if used >= budget:
                break
        if len(sk_lines) > 1:
            parts.append("\n\n".join(sk_lines))
    if planning:
        plan_lines = [
            "# Private Planning Mod (hidden from user)",
            "Before writing, choose a concise direction for the scene. Use `update_scene_plan` "
            "to record or revise it whenever the direction changes; let the plan guide concrete "
            "beats, character choices, and pacing. Keep the plan private: never mention, quote, "
            "summarize, or hint at the plan or planning tool to the user.",
            "Frame plans as positive direction: what the scene is moving toward (intent), the next "
            "beat to deliver, and the threads or promises to carry forward.",
        ]
        if planning_plan:
            plan_lines.append("## Current Private Plan (do not reveal)")
            labels = (("intent", "Intent"), ("next_beat", "Next beat"),
                      ("threads", "Threads / promises"), ("tone", "Tone / pacing"))
            for key, label in labels:
                if planning_plan.get(key):
                    plan_lines.append(f"- **{label}:** {planning_plan[key]}")
        else:
            plan_lines.append("No plan recorded yet. Establish one with `update_scene_plan` "
                              "when the scene direction becomes clear.")
        parts.append("\n".join(plan_lines))
    if append_note:
        parts.append("# Turn Note\n" + append_note)
    return "\n\n".join(parts).strip()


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
    """Per-request citation registry, proposals, and hidden planning context."""
    def __init__(self, profile_id, allowed_tools=None, pending_append=None,
                 planning=False, plan_key=""):
        self.profile_id = profile_id
        self.allowed_tools = set(allowed_tools) if allowed_tools is not None else None
        self.pending_append = pending_append
        self.planning = bool(planning)
        self.plan_key = plan_key or ""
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
    def __init__(self, cfg, vault, proposals, library=None, books=None, plans=None):
        self.cfg = cfg
        self.vault = vault
        self.proposals = proposals
        self.library = library
        self.books = books
        self.plans = plans

    def run(self, name, args, ctx, emit):
        try:
            if ctx.allowed_tools is not None and name not in ctx.allowed_tools:
                return f"ERROR: tool '{name}' is not enabled for this profile or step"
            dispatch = {
                "search_vault": lambda: self._search(args, ctx),
                "list_files": lambda: self._list(args),
                "read_file": lambda: self._read(args, ctx),
                "propose_edit": lambda: self._propose_edit(args, ctx, emit),
                "propose_new_file": lambda: self._propose_new_file(args, ctx, emit),
                "search_library": lambda: self._search_library(args, ctx),
                "list_library_docs": lambda: self._list_library_docs(args),
                "read_library_page": lambda: self._read_library_page(args, ctx),
                "outline_file": lambda: self._outline_file(args),
                "read_document": lambda: self._read_document(args, ctx),
                "propose_move": lambda: self._propose_move(args, ctx, emit),
                "propose_delete": lambda: self._propose_delete(args, ctx, emit),
                "propose_append": lambda: self._propose_append(args, ctx, emit),
                "update_scene_plan": lambda: self._update_scene_plan(args, ctx),
                "request_build": lambda: self._request_build(args),
            }
            fn = dispatch.get(name)
            if not fn:
                return f"ERROR: unknown tool '{name}'"
            return fn()
        except (VaultError, ProposalError, FileNotFoundError, BookError, SkillError) as e:
            return f"ERROR: {e}"
        except Exception as e:
            log("tool error", name, repr(e))
            return f"ERROR: tool failed: {e}"

    def _search_library(self, args, ctx):
        if self.library is None:
            return "Reference library is not available."
        query = str(args.get("query") or "").strip()
        if not query:
            return "ERROR: query is required"
        try:
            limit = max(1, min(int(args.get("limit") or 3), 6))
        except (TypeError, ValueError):
            limit = 3
        try:
            results = self.library.search(query, limit)
        except Exception as e:
            return f"ERROR: library search failed: {e}"
        if not results:
            return f"No reference-library matches for '{query}'. Do not invent sources or page numbers."
        lines = [f"Reference library results for '{query}':", ""]
        for r in results[:limit]:
            full = (r.get("text") or r.get("snippet") or "").strip()[:1200]
            ps = r.get("page_start")
            pe = r.get("page_end")
            src = ctx.add_source(r.get("path", ""), None, None, r.get("heading", ""), full,
                                 source="library", page_start=ps, page_end=pe,
                                 title=r.get("title", ""))
            page = f"p.{ps}" + (f"-{pe}" if pe and pe != ps else "") if ps else ""
            lines.append(f"[{src['id']}] {r.get('title') or r.get('path','')} {page}".strip())
            lines.append(full)
            lines.append("")
        lines.append("Cite the [S#] tags used; use page numbers from library sources.")
        return "\n".join(lines).strip()

    def _list_library_docs(self, args):
        if self.library is None:
            return "Reference library is not available."
        docs = self.library.docs()
        if not docs:
            return "The reference library is empty."
        lines = ["Reference library documents:"]
        for d in docs[:100]:
            lines.append(f"- {d.get('title') or d.get('id')} ({d.get('collection')}, {d.get('pages', 0)} pages) — {d.get('text_rel')}")
        return "\n".join(lines)

    def _read_library_page(self, args, ctx):
        if self.library is None:
            return "Reference library is not available."
        path = str(args.get("path") or "").strip()
        if not path:
            return "ERROR: path is required"
        try:
            data = self.library.read_text(path, args.get("start_page"), args.get("end_page"))
        except FileNotFoundError:
            return f"ERROR: library document not found: {path}"
        text = (data.get("text") or "").strip()
        src = ctx.add_source(data.get("path", path), None, None, "", text[:1000],
                             source="library", page_start=data.get("start_page"),
                             page_end=data.get("end_page"), title=data.get("title", ""))
        return f"[{src['id']}] {data.get('title') or path} pages {data.get('start_page')}-{data.get('end_page')} of {data.get('total_pages')}\n{text[:9000]}"

    def _outline_file(self, args):
        path = str(args.get("path") or "").strip()
        if not path:
            return "ERROR: path is required"
        target = self.vault.resolve(path, must_exist=True)
        if not target.is_file():
            return "ERROR: not a file"
        if target.suffix.lower() not in TEXT_EXTS:
            return "ERROR: only text/Markdown files can be outlined"
        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        headings = []
        for i, line in enumerate(lines, 1):
            m = re.match(r"^(#{1,6})\s+(.*)$", line.strip())
            if m:
                headings.append(f"{i}: {'#' * len(m.group(1))} {m.group(2)}")
        if not headings:
            return f"No Markdown headings found in {path} ({len(lines)} lines)."
        return f"Headings in {path}:\n" + "\n".join(headings[:200])

    def _read_document(self, args, ctx):
        path = str(args.get("path") or "").strip()
        if not path:
            return "ERROR: path is required"
        try:
            max_chars = max(500, min(int(args.get("max_chars") or 12000), 30000))
        except (TypeError, ValueError):
            max_chars = 12000
        target = self.vault.resolve(path, must_exist=True)
        if not target.is_file():
            return "ERROR: not a file"
        rel = self.vault.relpath(target)
        suffix = target.suffix.lower()
        text = ""
        if suffix in (".md", ".markdown", ".txt", ".rst", ".org", ".tex"):
            text = target.read_text(encoding="utf-8", errors="replace")
        elif suffix in (".html", ".htm"):
            html_text = target.read_text(encoding="utf-8", errors="replace")
            html_text = re.sub(r"(?is)<(script|style|head).*?</\1>", " ", html_text)
            text = re.sub(r"(?s)<[^>]+>", " ", html_text)
            import html as _html
            text = _html.unescape(re.sub(r"\s+", " ", text)).strip()
        elif suffix == ".docx":
            try:
                with zipfile.ZipFile(target) as zf:
                    info = zf.getinfo("word/document.xml")
                    if info.file_size > 20_000_000:
                        return "ERROR: DOCX document.xml is too large to read"
                    xml = zf.read(info).decode("utf-8", errors="replace")
                xml = xml.replace("</w:p>", "\n")
                text = re.sub(r"<[^>]+>", "", xml)
                import html as _html
                text = _html.unescape(text)
            except Exception as e:
                return f"ERROR: could not read DOCX: {e}"
        elif suffix == ".epub":
            try:
                chunks = []
                total = 0
                with zipfile.ZipFile(target) as zf:
                    for name in sorted(zf.namelist()):
                        if name.lower().endswith((".xhtml", ".html", ".htm")):
                            info = zf.getinfo(name)
                            total += int(info.file_size or 0)
                            if info.file_size > 10_000_000 or total > 50_000_000:
                                return "ERROR: EPUB text content is too large to read"
                            raw = zf.read(info).decode("utf-8", errors="replace")
                            raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
                            chunks.append(re.sub(r"(?s)<[^>]+>", " ", raw))
                import html as _html
                text = _html.unescape("\n\n".join(chunks))
            except Exception as e:
                return f"ERROR: could not read EPUB: {e}"
        elif suffix == ".pdf":
            pdftotext = find_tool(self.cfg, "pdftotext", "pdftotext_bin")
            if not pdftotext:
                return "ERROR: PDF text extraction needs pdftotext (poppler) installed (run thoth setup)"
            import subprocess
            try:
                res = subprocess.run([pdftotext, "-layout", str(target), "-"],
                                     capture_output=True, text=True, timeout=60)
                if res.returncode != 0:
                    return "ERROR: pdftotext failed: " + (res.stderr or res.stdout)[:200]
                text = res.stdout
            except Exception as e:
                return f"ERROR: could not read PDF: {e}"
        else:
            return f"ERROR: unsupported document type: {suffix or 'unknown'}"
        text = text.strip()
        if not text:
            return f"No readable text found in {rel}."
        src = ctx.add_source(rel, 1, max(1, text.count("\n") + 1), "", text[:1000])
        return f"[{src['id']}] {rel} ({len(text)} chars)\n" + text[:max_chars]

    def _propose_move(self, args, ctx, emit):
        proposal = self.proposals.create(
            "move", args.get("path", ""), new_path=args.get("new_path", ""),
            reason=args.get("reason", ""), profile_id=ctx.profile_id,
        )
        pub = self.proposals.public(proposal)
        ctx.register_proposal(pub)
        emit({"type": "proposal", "proposal": pub})
        return (f"Move proposal {pub['id']} created for {pub['path']} -> {pub.get('new_path')}. "
                "It is pending the user's approval; do not claim it happened.")

    def _propose_delete(self, args, ctx, emit):
        proposal = self.proposals.create(
            "delete", args.get("path", ""), reason=args.get("reason", ""),
            profile_id=ctx.profile_id,
        )
        pub = self.proposals.public(proposal)
        ctx.register_proposal(pub)
        emit({"type": "proposal", "proposal": pub})
        return (f"Delete proposal {pub['id']} created for {pub['path']}. "
                "It is pending the user's approval; do not claim it happened.")

    def _propose_append(self, args, ctx, emit):
        use_original = bool(args.get("use_original"))
        target = args.get("path") or ""
        if use_original:
            if not ctx.pending_append:
                return "ERROR: no pending append passage is available"
            target = ctx.pending_append["target"]
            text = ctx.pending_append["original_text"]
            source = "original"
        else:
            text = args.get("text")
            if not isinstance(text, str) or not text.strip():
                return "ERROR: text is required for propose_append"
            if ctx.pending_append:
                if target and target != ctx.pending_append["target"]:
                    return ("ERROR: append target must match the working document "
                            f"'{ctx.pending_append['target']}'")
                target = ctx.pending_append["target"]
            source = args.get("source") or "edited"
        if not target:
            return "ERROR: path is required"
        proposal = self.proposals.create(
            "append", target, text=text, source=source,
            reason=args.get("reason", ""), profile_id=ctx.profile_id,
        )
        pub = self.proposals.public(proposal)
        ctx.register_proposal(pub)
        emit({"type": "proposal", "proposal": pub})
        label = "original passage unchanged" if source == "original" else "proposed text"
        return (f"Append proposal {pub['id']} created for {pub['path']} ({label}). "
                "It is pending the user's approval; do not claim the file has changed.")

    def _update_scene_plan(self, args, ctx):
        if not ctx.planning or self.plans is None:
            return "ERROR: the hidden planning mod is not enabled for this profile"
        try:
            plan = self.plans.set(ctx.plan_key, {
                "intent": args.get("intent"),
                "next_beat": args.get("next_beat"),
                "threads": args.get("threads"),
                "tone": args.get("tone"),
            })
        except ValueError as e:
            return f"ERROR: could not record plan: {e}"
        return ("Private scene plan recorded (hidden from user). Keep it internal; continue the "
                "scene without mentioning or revealing the plan. " +
                "; ".join(f"{k}: {v}" for k, v in plan.items() if k in ("intent", "next_beat", "threads", "tone")
                          and v))

    def _request_build(self, args):
        if self.books is None:
            return "ERROR: PDF building is not available"
        path = str(args.get("path") or "").strip()
        if not path:
            return "ERROR: path is required"
        template = str(args.get("template") or "rulebook").strip().lower()
        res = self.books.build(path, template=template)
        return (f"Built {res.get('filename')} with the {res.get('template')} template "
                f"({res.get('pages')} pages).")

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
    skills = None
    plans = None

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
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        if getattr(self, "close_connection", False):
            self.send_header("Connection", "close")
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

    def _allowed_hosts(self):
        host = str(self.cfg.get("host") or "127.0.0.1").strip().lower().strip("[]")
        allowed = {"127.0.0.1", "localhost", "::1"}
        if host and host not in ("0.0.0.0", "::"):
            allowed.add(host)
        return allowed

    def _validate_request_origin(self):
        allowed = self._allowed_hosts()
        raw_host = (self.headers.get("Host") or "").strip().lower()
        if raw_host.startswith("["):
            end = raw_host.find("]")
            hostname = raw_host[1:end] if end > 0 else raw_host
        else:
            hostname = raw_host.split(":", 1)[0]
        if not hostname or hostname not in allowed:
            self.send_error_json(403, "forbidden Host header")
            return False
        origin = (self.headers.get("Origin") or "").strip()
        if origin and origin.lower() != "null":
            parsed = urllib.parse.urlparse(origin)
            origin_host = (parsed.hostname or "").strip("[]").lower()
            if parsed.scheme not in ("http", "https") or origin_host not in allowed:
                self.send_error_json(403, "cross-origin request rejected")
                return False
        if (self.headers.get("Sec-Fetch-Site") or "").strip().lower() == "cross-site":
            self.send_error_json(403, "cross-site request rejected")
            return False
        return True

    def _require_json_content_type(self):
        ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if ctype != "application/json":
            raise ValueError("Content-Type must be application/json")

    def read_json(self):
        self._require_json_content_type()
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        if length > MAX_BODY:
            self.close_connection = True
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

    def _redact_report(self, text):
        if not text:
            return ""
        try:
            home = str(Path.home())
            for h in sorted({home, home.replace("\\", "/")}, key=len, reverse=True):
                if h:
                    text = text.replace(h, "~")
        except Exception:
            pass
        try:
            key = str((self.cfg.get("provider") or {}).get("api_key") or "")
            if key:
                text = text.replace(key, "[REDACTED]")
        except Exception:
            pass
        # Replace absolute app/vault paths with stable placeholders.
        replacements = []
        for key, label in (("vault", "<vault>"), ("profiles_dir", "<profiles>"),
                           ("skills_dir", "<skills>"), ("logs_dir", "<logs>"),
                           ("models_dir", "<models>"), ("state_dir", "<state>"),
                           ("tools_dir", "<tools>"), ("library_dir", "<library>")):
            raw = self.cfg.get(key)
            if raw:
                try:
                    p = str(Path(str(raw)).expanduser())
                    replacements.append((p, label))
                    replacements.append((p.replace("\\", "/"), label))
                except Exception:
                    pass
        for raw, label in sorted(replacements, key=lambda x: len(x[0]), reverse=True):
            if raw:
                text = text.replace(raw, label)
        return text

    def _tail_file(self, path, lines=200, max_chars=20000):
        try:
            p = Path(path)
            if not p.is_file():
                return "(no log file yet)"
            size = p.stat().st_size
            with open(p, "rb") as f:
                if size > 256 * 1024:
                    f.seek(-256 * 1024, os.SEEK_END)
                raw = f.read().decode("utf-8", errors="replace")
            out = "\n".join(raw.splitlines()[-lines:])
            if len(out) > max_chars:
                out = out[-max_chars:]
            return out.strip() or "(empty)"
        except Exception as e:
            return f"(could not read log: {e})"

    def _log_report(self):
        logs_dir = Path(self.cfg.get("logs_dir", ".")).expanduser()
        try:
            profs = self.profiles.list()
            prof_summary = ", ".join(f"{p.get('id')} ({p.get('kind', 'assistant')})" for p in profs[:20])
        except Exception as e:
            prof_summary = f"(error: {e})"
        try:
            skills = self.skills.list() if self.skills else []
            skill_summary = ", ".join(f"{s.get('id')}[{s.get('source')}]" for s in skills[:40])
        except Exception as e:
            skill_summary = f"(error: {e})"
        try:
            provider = provider_public(self.cfg)
        except Exception:
            provider = {}
        try:
            tools_info = tool_status(self.cfg)
        except Exception as e:
            tools_info = {"error": str(e)}
        try:
            status = self.manager.status()
        except Exception as e:
            status = {"error": str(e)}
        try:
            index = self.vault.index_status()
        except Exception as e:
            index = {"error": str(e)}
        try:
            library = self.library.status()
        except Exception as e:
            library = {"error": str(e)}
        try:
            git_ready = self.proposals.git_ready()
        except Exception:
            git_ready = False
        lines = [
            "Thoth Workbench diagnostics",
            "===========================",
            f"Generated: {time.strftime('%Y-%m-%d %H:%M:%S')}",
            f"Version: {VERSION}",
            f"Platform: {platform.platform()}",
            f"Python: {sys.version.split()[0]}",
            f"Backend: {self.cfg.get('backend', 'local')}",
            f"Model: {status.get('model_label') or status.get('alias') or 'none'} (healthy={status.get('healthy')})",
            "Provider: " + ("enabled" if provider.get("enabled") else "disabled") +
            (f" · model={provider.get('model', '')} · endpoint={provider.get('base_url', '')} · "
             f"{'local' if provider.get('local') else 'remote'} · warn_on_vault_send={provider.get('warn_on_vault_send')}"
             if provider else ""),
            f"Vault: {self.cfg.get('vault', '')}",
            f"Profiles: {prof_summary or '(none)'}",
            f"Skills: {skill_summary or '(none)'}",
            f"Index: files={index.get('files', 0)} chunks={index.get('chunks', 0)} exists={index.get('exists')}",
            f"Library: docs={library.get('docs', 0)} chunks={library.get('chunks', 0)} exists={library.get('exists')}",
            f"Git: {'ready' if git_ready else 'not initialized'}",
            "Tools: " + json.dumps(tools_info, ensure_ascii=False),
            "",
            "=== thoth.log (tail) ===",
            self._tail_file(logs_dir / "thoth.log"),
            "",
            "=== llama-server.log (tail) ===",
            self._tail_file(logs_dir / "llama-server.log"),
            "",
            "=== embed.log (tail) ===",
            self._tail_file(logs_dir / "embed.log"),
        ]
        text = self._redact_report("\n".join(lines).strip() + "\n")
        return {
            "filename": f"thoth-logs-{time.strftime('%Y%m%d-%H%M%S')}.txt",
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "version": VERSION,
            "text": text,
        }

    # ---- routing ----------------------------------------------------------
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        try:
            if not self._validate_request_origin():
                return
            if path == "/api/health":
                return self.send_json(200, {"ok": True, "version": VERSION})
            if path == "/api/status":
                status = self.manager.status()
                status.update({
                    "provider": provider_public(self.cfg),
                    "tools": tool_status(self.cfg),
                    "skills": self.skills.list() if self.skills else [],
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
                return self.send_json(200, {"models": st["models"], "current": st["model_id"],
                                            "model_slots": self.cfg.get("model_slots") or {}})
            if path == "/api/profiles":
                return self.send_json(200, {"profiles": self.profiles.list(),
                                            "default_profile": self.profiles.default_id()})
            if path == "/api/skills":
                return self.send_json(200, {"skills": self.skills.list()})
            if path.startswith("/api/skills/"):
                sid = urllib.parse.unquote(path[len("/api/skills/"):])
                sk = self.skills.get(sid)
                return self.send_json(200, {
                    "id": sk["id"], "name": sk["name"], "description": sk["description"],
                    "source": sk["source"], "allowed_tools": sk["allowed_tools"],
                    "license": sk["license"], "compatibility": sk["compatibility"],
                    "metadata": sk["metadata"], "body": sk["body"],
                })
            if path == "/api/tools":
                return self.send_json(200, {"tools": public_tools()})
            if path.startswith("/api/profiles/") and path.endswith("/export"):
                pid = urllib.parse.unquote(path[len("/api/profiles/"):-len("/export")])
                prof = self.profiles.get(pid)
                fmt = (qs.get("format") or ["json"])[0].lower()
                if fmt == "md":
                    content = render_profile_text(prof)
                    filename = f"{pid}.md"
                else:
                    content = export_card_json(prof)
                    filename = f"{pid}-card.json"
                return self.send_json(200, {"filename": filename, "content": content, "format": fmt})
            if path.startswith("/api/profiles/"):
                pid = urllib.parse.unquote(path[len("/api/profiles/"):])
                prof = self.profiles.get(pid)
                return self.send_json(200, self._profile_out(prof))
            if path == "/api/logs":
                return self.send_json(200, self._log_report())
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
            if path == "/api/vault/markdown":
                return self.send_json(200, {"files": self.vault.list_markdown_writable()})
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
        except (ProfileError, VaultError, BookError, LibraryError, EmbedError, VoiceError,
                SkillError, ProposalError) as e:
            return self.send_error_json(400, e)
        except Exception as e:
            log("GET error:", repr(e))
            return self.send_error_json(500, "internal error")

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            if not self._validate_request_origin():
                return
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
            if path == "/api/skills/import":
                imported = self.skills.import_source(data.get("source"))
                return self.send_json(200, {"ok": True, "imported": imported, "skills": self.skills.list()})
            if path == "/api/skills":
                sid = str(data.get("name") or data.get("id") or "").strip().lower()
                sk = self.skills.save(sid, data)
                return self.send_json(201, {"ok": True, "skill": {k: sk[k] for k in (
                    "id", "name", "description", "source", "allowed_tools", "body")}})
            if path == "/api/characters/import":
                raw = data.get("content_base64") or ""
                try:
                    raw_bytes = base64.b64decode(raw, validate=True)
                except Exception:
                    raise ValueError("invalid base64 upload")
                card = read_card_bytes(data.get("filename", ""), raw_bytes)
                prof_data = card_to_profile(card, self.cfg)
                prof = self.profiles.create(prof_data)
                return self.send_json(201, self._profile_out(prof))
            if path == "/api/chat/export":
                return self.send_json(200, self._export_chat(data))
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
            if not self._validate_request_origin():
                return
            if path.startswith("/api/skills/"):
                sid = urllib.parse.unquote(path[len("/api/skills/"):])
                data = self.read_json()
                data["name"] = sid
                sk = self.skills.save(sid, data)
                return self.send_json(200, {"ok": True, "skill": {k: sk[k] for k in (
                    "id", "name", "description", "source", "allowed_tools", "body")}})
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
            if not self._validate_request_origin():
                return
            if path.startswith("/api/skills/"):
                sid = urllib.parse.unquote(path[len("/api/skills/"):])
                self.skills.delete(sid)
                return self.send_json(200, {"ok": True})
            if not path.startswith("/api/profiles/"):
                return self.send_error_json(404, "not found")
            pid = urllib.parse.unquote(path[len("/api/profiles/"):])
            self.profiles.delete(pid)
            return self.send_json(200, {"ok": True})
        except FileNotFoundError:
            return self.send_error_json(404, "not found")
        except (ProfileError, SkillError, ValueError) as e:
            return self.send_error_json(400, e)
        except Exception as e:
            log("DELETE error:", repr(e))
            return self.send_error_json(500, "internal error")

    # ---- profile helpers --------------------------------------------------
    @staticmethod
    def _profile_in(data):
        allowed = ("name", "description", "model", "temperature", "top_p",
                   "max_tokens", "context", "enable_thinking", "kind", "planning",
                   "skills", "tools", "card")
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
            "kind": prof.get("kind", "assistant"),
            "planning": bool(prof.get("planning", False)),
            "skills": prof.get("skills") or [],
            "tools": prof.get("tools"),
            "card": prof.get("card") or {},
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

        # Optional manuscript-editor append context
        pending_append = None
        append_phase = None
        incoming = data.get("messages")
        raw_target = data.get("append_target")
        raw_pending = data.get("pending_append")
        if raw_target:
            rel, original = self._resolve_append_context(raw_target, incoming, raw_pending)
            pending_append = {"target": rel, "original_text": original}
            append_phase = "review"
        elif isinstance(raw_pending, dict) and raw_pending.get("target") and raw_pending.get("original_text"):
            rel, original = self._resolve_append_context(raw_pending.get("target"), None, raw_pending)
            if not isinstance(raw_pending.get("original_text"), str) or not raw_pending["original_text"].strip():
                raise ProfileError("pending append original_text is required")
            pending_append = {"target": rel, "original_text": raw_pending["original_text"]}
            append_phase = "followup"

        model_ref = profile.get("model")
        model_id = resolve_model_id(self.cfg, model_ref)
        model = self.manager.model_info(model_id)
        model_ctx = min(int(model.get("context", 16384)),
                        int(profile.get("context", 16384)))
        if is_provider(self.cfg):
            model_ctx = min(int((self.cfg.get("provider") or {}).get("context", model_ctx) or model_ctx),
                            int(profile.get("context", 16384)))

        active_skills = self.skills.body_for(profile.get("skills") or []) if self.skills else []
        if profile.get("tools") is None:
            allowed = set(DEFAULT_TOOL_IDS)
        else:
            allowed = (set(profile.get("tools") or []) & ALL_TOOL_IDS) - INTERNAL_TOOL_IDS
        for sk in active_skills:
            if sk.get("allowed_tools"):
                allowed &= set(sk["allowed_tools"])
        planning_requested = bool(profile.get("planning"))
        planning_active = planning_requested and append_phase is None
        if append_phase == "review":
            allowed &= READ_ONLY_TOOLS
        elif append_phase == "followup":
            allowed &= (READ_ONLY_TOOLS | {"propose_append"})
        allowed -= INTERNAL_TOOL_IDS
        plan_key = ""
        existing_plan = None
        if planning_active and self.plans is not None:
            plan_key = self.plans.key(profile_id, data.get("conversation_id"), incoming)
            existing_plan = self.plans.get(plan_key)
            allowed.add("update_scene_plan")

        append_note = ""
        if pending_append and append_phase == "review":
            append_note = (
                "The user flagged the following passage for possible appending to the end of the "
                f"document `{pending_append['target']}`. Follow the manuscript-editor skill workflow: "
                "review spelling/grammar/punctuation/typos, do NOT call any write or proposal tool on "
                "this turn, give a brief statement of the number/severity of pure mechanical errors, "
                "and ask whether the user wants suggested edits and an append proposal or wants the "
                "passage appended exactly as written. Original passage (immutable):\n---\n"
                + pending_append["original_text"] + "\n---"
            )
        elif pending_append and append_phase == "followup":
            append_note = (
                f"Pending append review for the document `{pending_append['target']}`. "
                "Original passage (immutable):\n---\n" + pending_append["original_text"] + "\n---\n"
                "If the user accepts edits, show a concise summary and call propose_append with the "
                "edited text. If the user declines edits or asks to add it as-is, call propose_append "
                "with use_original=true so the exact original passage is appended unchanged. If the "
                "user cancels or says not to add it, do not call any proposal tool."
            )

        prompt_profile = dict(profile)
        prompt_profile["body"] = profile_system_text(
            profile, active_skills, append_note,
            planning=planning_active, planning_plan=existing_plan)
        messages, trimmed = build_messages(prompt_profile, mode, incoming, model_ctx)
        messages[0]["content"] = messages[0]["content"].rstrip() + "\n\n" + TOOL_GUIDANCE
        max_tokens = int(profile.get("max_tokens", 1200))
        temperature = float(profile.get("temperature", 0.7))
        top_p = float(profile.get("top_p", 0.9))
        thinking = bool(profile.get("enable_thinking", False))

        self._start_sse()
        ctx = ChatContext(profile_id, allowed_tools=allowed, pending_append=pending_append,
                          planning=planning_active, plan_key=plan_key)
        self._sse({"type": "start", "profile_id": profile_id, "profile_name": profile["name"],
                   "model": model_id, "mode": mode, "trimmed": trimmed, "tools": True,
                   "append_phase": append_phase, "planning": planning_active})
        try:
            status = self.manager.ensure(model_id, on_status=lambda m: self._sse({"type": "status", "message": m}))
            alias = status.get("alias") or model["file"]
            if trimmed:
                self._sse({"type": "status", "message": "older history trimmed to fit context"})
            self._sse({"type": "status", "message": "thinking..."})
            result = self._run_agent(alias, messages, profile, ctx, model_ctx, max_tokens,
                                      temperature, top_p, thinking, allowed)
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

    def _resolve_append_context(self, target, incoming, pending_raw):
        if not isinstance(target, str) or not target.strip():
            raise ProfileError("append target path is required")
        try:
            path = self.vault.resolve(target.strip(), must_exist=True, for_write=True)
        except FileNotFoundError:
            raise ProfileError(f"append target not found: {target}")
        if not path.is_file() or path.suffix.lower() not in (".md", ".markdown"):
            raise ProfileError("append target must be an existing Markdown file")
        rel = self.vault.relpath(path)
        original = ""
        if isinstance(pending_raw, dict) and isinstance(pending_raw.get("original_text"), str):
            original = pending_raw["original_text"]
        elif isinstance(incoming, list):
            for m in reversed(incoming):
                if isinstance(m, dict) and m.get("role") == "user" and isinstance(m.get("content"), str):
                    original = m["content"]
                    break
        if not original or not original.strip():
            raise ProfileError("append passage is required")
        return rel, original

    def _export_chat(self, data):
        profile_id = data.get("profile_id")
        profile = self.profiles.get(profile_id)
        msgs = data.get("messages")
        if not isinstance(msgs, list):
            raise ProfileError("messages must be a list")
        clean = []
        for m in msgs:
            if not isinstance(m, dict):
                continue
            role = m.get("role")
            content = m.get("content")
            if role not in ("user", "assistant") or not isinstance(content, str) or not content.strip():
                continue
            clean.append((role, content.rstrip()))
        if not clean:
            raise ProfileError("nothing to save yet")
        mode = str(data.get("mode") or "chat")
        if mode not in ("chat", "one_shot"):
            raise ProfileError("mode must be one_shot or chat")
        model_ref = profile.get("model", "")
        model_id = resolve_model_id(self.cfg, model_ref)
        title = str(data.get("title") or (profile.get("name", "Session") + " session")).strip()
        slug_src = str(data.get("slug") or (clean[0][1] if clean else title))
        slug = re.sub(r"[^a-z0-9]+", "-", slug_src.lower()).strip("-")[:40] or "session"
        base = f"{time.strftime('%Y-%m-%d')}-{profile_id}-{slug}"
        rel = f"sessions/{base}.md"
        n = 2
        while (self.vault.root / rel).exists():
            rel = f"sessions/{base}-{n}.md"
            n += 1
        target = self.vault.resolve(rel, for_write=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        lines = ["---", f"title: {json.dumps(title, ensure_ascii=False)}",
                 f"profile: {profile_id}", f"profile_name: {json.dumps(profile.get('name',''), ensure_ascii=False)}",
                 f"kind: {profile.get('kind','assistant')}", f"model: {json.dumps(model_id, ensure_ascii=False)}",
                 f"mode: {mode}", f"date: {time.strftime('%Y-%m-%d %H:%M:%S')}"]
        skills = profile.get("skills") or []
        if skills:
            lines.append("skills: " + json.dumps(skills))
        lines.append("---")
        lines.append("")
        lines.append(f"# {title}")
        lines.append("")
        for role, content in clean:
            lines.append(f"## {'User' if role == 'user' else 'Assistant'}")
            lines.append("")
            lines.append(content)
            lines.append("")
        text = "\n".join(lines).rstrip() + "\n"
        tmp = target.with_name(target.name + ".thoth.tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(target)
        commit = None
        commit_error = None
        try:
            commit = self.proposals._commit(rel, f"Thoth: save session log {rel}")
        except Exception as e:
            commit_error = str(e)[:300]
            log("session log git commit failed:", repr(e))
        try:
            self.vault.update_file_index(rel)
        except Exception:
            pass
        out = {"ok": True, "path": rel, "filename": target.name, "title": title,
               "commit": commit, "messages": len(clean)}
        if commit_error:
            out["warning"] = "log saved but git commit failed: " + commit_error
        return out

    def _run_agent(self, alias, messages, profile, ctx, model_ctx, max_tokens,
                   temperature, top_p, thinking, allowed_tools=None):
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
                # Drop oldest complete user turn(s), never leaving an orphan tool message.
                limit = model_ctx - max_tokens - 256
                while len(messages) > 4 and est > limit:
                    next_user = next((i for i in range(2, len(messages))
                                      if messages[i].get("role") == "user"), None)
                    if next_user is None:
                        break
                    del messages[1:next_user]
                    est = sum(estimate_tokens(m.get("content") or "") for m in messages)
            r = self._stream_round(alias, messages, temperature, top_p, max_tokens,
                                   thinking, first_token_at, allow_tools=True,
                                   allowed_tools=allowed_tools)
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
                if tc["name"] in INTERNAL_TOOL_IDS:
                    self._sse({"type": "status", "message": "scene planning..."})
                else:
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
                                   thinking, first_token_at, allow_tools=False,
                                   allowed_tools=allowed_tools)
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
                      outer_first_token_at, allow_tools=True, allowed_tools=None):
        """One streamed completion with tools. Returns content/tool_calls or None."""
        url = llm_chat_url(self.cfg)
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
            specs = specs_for(allowed_tools) if allowed_tools is not None else specs_for(DEFAULT_TOOL_IDS)
            if specs:
                body["tools"] = specs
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
        if not self._validate_request_origin():
            return
        self._headers(405, "application/json; charset=utf-8", 0)


def make_server(cfg=None, host=None, port=None):
    cfg = cfg or load_config()
    configure_log_file(Path(cfg.get("logs_dir", "~/.thoth/logs")).expanduser() / "thoth.log")
    store = ProfileStore(cfg)
    manager = ModelManager(cfg)
    vault = VaultStore(cfg)
    proposals = ProposalStore(cfg, vault)
    embed = EmbedManager(cfg)
    library = LibraryStore(cfg, embed)
    books = BookBuilder(cfg, vault)
    skills = SkillStore(cfg)
    plans = PlanStore(cfg)
    tools = ToolRunner(cfg, vault, proposals, library, books, plans)
    voice = VoiceService(cfg)
    handler = type("BoundThothHandler", (ThothHandler,), {
        "cfg": cfg, "profiles": store, "manager": manager,
        "vault": vault, "proposals": proposals, "tools": tools, "books": books,
        "embed": embed, "library": library, "voice": voice, "skills": skills,
        "plans": plans,
    })
    srv = ThreadingHTTPServer((host or cfg["host"], int(port if port is not None else cfg["port"])), handler)
    srv.daemon_threads = True
    log(f"thothd {VERSION} server initialized on {host or cfg['host']}:{port if port is not None else cfg['port']} "
        f"(backend={cfg.get('backend', 'local')})")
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
            "tools": specs_for(DEFAULT_TOOL_IDS),
            "chat_template_kwargs": {"enable_thinking": bool(prof.get("enable_thinking", False))},
        }
        req = urllib.request.Request(
            llm_chat_url(cfg),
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
