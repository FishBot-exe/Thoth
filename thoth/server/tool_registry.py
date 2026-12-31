"""Built-in tool registry: model-facing specs, display metadata, and policy sets."""


def _fn(name, description, properties=None, required=None):
    return {
        "type": "object",
        "properties": properties or {},
        "required": required or [],
    }


TOOL_SPECS = {
    "search_vault": {
        "name": "Search Vault", "risk": "read",
        "description": "Search the vault and reference library with short keywords; returns [S#] source excerpts.",
        "parameters": _fn("search_vault", "", {
            "query": {"type": "string"},
            "limit": {"type": "integer"},
        }, ["query"]),
    },
    "list_files": {
        "name": "List Files", "risk": "read",
        "description": "List vault folders and text files.",
        "parameters": _fn("list_files", "", {"path": {"type": "string"}}),
    },
    "read_file": {
        "name": "Read File", "risk": "read",
        "description": "Read vault file lines as source [S#]; use before exact source answers.",
        "parameters": _fn("read_file", "", {
            "path": {"type": "string"},
            "start_line": {"type": "integer"},
            "end_line": {"type": "integer"},
        }, ["path"]),
    },
    "propose_edit": {
        "name": "Propose Edit", "risk": "proposal",
        "description": "Propose exact replacement (old_text occurs once); user approves; no write.",
        "parameters": _fn("propose_edit", "", {
            "path": {"type": "string"},
            "old_text": {"type": "string"},
            "new_text": {"type": "string"},
            "reason": {"type": "string"},
        }, ["path", "old_text", "new_text"]),
    },
    "propose_new_file": {
        "name": "Propose New File", "risk": "proposal",
        "description": "Propose new .md file (never overwrites); user approves; no write.",
        "parameters": _fn("propose_new_file", "", {
            "path": {"type": "string"},
            "content": {"type": "string"},
            "reason": {"type": "string"},
        }, ["path", "content"]),
    },
    "search_library": {
        "name": "Search Library", "risk": "read",
        "description": "Search only the reference library index; returns [S#] excerpts with page numbers.",
        "parameters": _fn("search_library", "", {
            "query": {"type": "string"},
            "limit": {"type": "integer"},
        }, ["query"]),
    },
    "list_library_docs": {
        "name": "List Library Docs", "risk": "read",
        "description": "List ingested reference-library documents (title, collection, pages).",
        "parameters": _fn("list_library_docs", "", {}),
    },
    "read_library_page": {
        "name": "Read Library Page", "risk": "read",
        "description": "Read a page range from a reference-library document as source [S#].",
        "parameters": _fn("read_library_page", "", {
            "path": {"type": "string"},
            "start_page": {"type": "integer"},
            "end_page": {"type": "integer"},
        }, ["path"]),
    },
    "outline_file": {
        "name": "Outline File", "risk": "read",
        "description": "Return Markdown headings of a vault file with line numbers for navigation.",
        "parameters": _fn("outline_file", "", {
            "path": {"type": "string"},
        }, ["path"]),
    },
    "read_document": {
        "name": "Read Document", "risk": "read",
        "description": "Extract readable text from a vault document (Markdown, text, HTML, DOCX, EPUB, PDF).",
        "parameters": _fn("read_document", "", {
            "path": {"type": "string"},
            "max_chars": {"type": "integer"},
        }, ["path"]),
    },
    "propose_move": {
        "name": "Propose Move", "risk": "proposal",
        "description": "Propose moving/renaming a vault text file; user approves; no write.",
        "parameters": _fn("propose_move", "", {
            "path": {"type": "string"},
            "new_path": {"type": "string"},
            "reason": {"type": "string"},
        }, ["path", "new_path"]),
    },
    "propose_delete": {
        "name": "Propose Delete", "risk": "proposal",
        "description": "Propose deleting a vault text file; user approves; no write.",
        "parameters": _fn("propose_delete", "", {
            "path": {"type": "string"},
            "reason": {"type": "string"},
        }, ["path"]),
    },
    "propose_append": {
        "name": "Propose Append", "risk": "proposal",
        "description": "Propose appending text to the end of an existing Markdown file; user approves; no write. In a pending append review use use_original=true to append the author's exact original passage.",
        "parameters": _fn("propose_append", "", {
            "path": {"type": "string"},
            "text": {"type": "string"},
            "use_original": {"type": "boolean"},
            "source": {"type": "string"},
            "reason": {"type": "string"},
        }, ["path"]),
    },
    "update_scene_plan": {
        "name": "Update Scene Plan", "risk": "planning",
        "description": ("Internal planning-mod tool: privately record the scene's current direction "
                        "plan (intent, next beat, open threads). Hidden from the user; never reveal it."),
        "parameters": _fn("update_scene_plan", "", {
            "intent": {"type": "string", "description": "What the scene is moving toward next."},
            "next_beat": {"type": "string", "description": "The immediate beat or development to deliver."},
            "threads": {"type": "string", "description": "Open promises, tensions, or clues to carry forward."},
            "tone": {"type": "string", "description": "Optional tone or pacing reminder."},
        }, ["intent"]),
    },
    "request_build": {
        "name": "Request Build", "risk": "action",
        "description": "Ask the local book builder to render a vault Markdown file to PDF with the chosen template.",
        "parameters": _fn("request_build", "", {
            "path": {"type": "string"},
            "template": {"type": "string"},
        }, ["path"]),
    },
}

TOOLS = [
    {"type": "function", "function": {
        "name": tid, "description": spec["description"], "parameters": spec["parameters"],
    }}
    for tid, spec in TOOL_SPECS.items()
]

READ_ONLY_TOOLS = {"search_vault", "list_files", "read_file", "search_library",
                   "list_library_docs", "read_library_page", "outline_file", "read_document"}
PROPOSAL_TOOLS = {"propose_edit", "propose_new_file", "propose_move", "propose_delete", "propose_append"}
# Internal tools are injected only by a profile mod (e.g. hidden scene planning), not shown as
# normal checkboxes and never enabled just because profile.tools is unset.
INTERNAL_TOOL_IDS = {"update_scene_plan"}
ALL_TOOL_IDS = set(TOOL_SPECS)
DEFAULT_TOOL_IDS = ALL_TOOL_IDS - INTERNAL_TOOL_IDS


def public_tools():
    return [
        {"id": tid, "name": spec.get("name", tid), "description": spec["description"],
         "risk": spec.get("risk", "read")}
        for tid, spec in TOOL_SPECS.items() if tid not in INTERNAL_TOOL_IDS
    ]


def specs_for(allowed_ids):
    if allowed_ids is None:
        return list(TOOLS)
    allowed = set(allowed_ids)
    return [{"type": "function", "function": {
        "name": tid, "description": TOOL_SPECS[tid]["description"],
        "parameters": TOOL_SPECS[tid]["parameters"],
    }} for tid in TOOL_SPECS if tid in allowed]
