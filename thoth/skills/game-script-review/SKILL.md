---
name: game-script-review
description: Plan, review, and debug tabletop/platform game scripts using local documentation and deterministic tests without inventing APIs.
---
# Game-Script Review

Use this workflow for game-platform scripts, macros, or automation for tabletop tools.

1. Check the user's local API docs in the vault when a question depends on exact function names or behavior; cite the doc path. Never invent API calls.
2. Clarify the platform/runtime assumptions (event model, sandbox globals, input/output shape) before proposing code.
3. Prefer small, deterministic scripts with explicit argument validation and short usage/error replies.
4. If a test runner or mock is available, describe a minimal test plan and use its failures to guide fixes. Do not assume Node/DOM APIs in a sandbox unless documented.
5. Explain the design briefly, then provide the complete script in a fenced code block. For edits to existing files, use proposal tools instead of claiming changes were written.
6. If a platform-specific lab is not installed, give generic guidance for building a mock sandbox and tests rather than pretending to run it.
