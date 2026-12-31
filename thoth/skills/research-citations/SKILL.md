---
name: research-citations
description: Grounded research and citation workflow for vault and reference-library sources; use when answering factual questions, checking references, or citing documents.
---
# Research & Citations

Use this workflow when an answer depends on the user's vault or reference library.

1. Start with one short keyword query using `search_vault` (or targeted library tools when enabled). Do not dump full questions into search.
2. Read the returned passage carefully. Only open a file with `read_file` or read a library page when the excerpt is truncated or does not contain the answer.
3. Quote or paraphrase the actual passage; never invent paths, page numbers, facts, or citations.
4. Cite every borrowed claim with the exact `[S#]` tags returned by tools. If a detail is not in the retrieved material, say it is not stated.
5. Prefer the newest version when multiple versions of a document exist, and mention conflicts plainly.
6. Keep conclusions concise: answer first, then supporting source references. Distinguish what the sources say from your own suggestion.
