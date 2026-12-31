---
name: document-pdf-formatting
description: Prepare Markdown documents for clean offline PDF builds with the Rulebook or General template.
---
# Document / PDF Formatting

Use this workflow when preparing a Markdown document for PDF export.

1. Choose the right template: **General** for notes, essays, guides, and arbitrary Markdown; **Rulebook** for covered rulebook-style documents with parchment, callouts, and cover/TOC defaults.
2. Check YAML front matter for title, subtitle, version, date, author, toc, cover (Rulebook only), and optional `watermark: thoth` (General only).
3. Use clean heading levels consistently: `#` document title/chapter, `##` sections, `###` subsections. Avoid skipping levels.
4. Use fenced code blocks for commands/code, pipe tables for tabular data, and standard Markdown lists. Rulebook callouts use `::: callout ... :::` or `::: aside ... :::`; General renders them as blockquotes.
5. Check image references: local vault images are embedded by General; missing/remote images become visible notes.
6. Build with `request_build` or tell the user to press Build; report the resulting filename/pages if a build succeeds, or the missing dependency if PDF tools are not installed.
