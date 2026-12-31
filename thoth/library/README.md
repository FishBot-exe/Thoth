# Reference library pipeline

The reference library is a local, text-first searchable collection built from your own files.
Original PDFs/EPUBs stay in the inbox; the built library contains extracted Markdown, optional
images, a manifest, and a hybrid keyword + embedding index.

## Workflow

1. Put source files (PDF, EPUB, TXT, MD, HTML, DOCX) into `library-inbox/<collection>/`.
2. Extract text, images, and manifest:

   ```bash
   python3 thoth/library/ingest.py
   ```

   Outputs go to `library/` by default: `manifest.json`, `text/<collection>/<slug>.md`,
   `assets/<collection>/<slug>/...png`.

3. Build the search index (keyword-only fallback if no embedding server is available):

   ```bash
   python3 thoth/library/index.py --embed-url http://127.0.0.1:8081/v1
   # or keyword-only:
   python3 thoth/library/index.py --no-embed
   ```

4. Start the desktop app and use **Search → Library docs** or chat tools. Point `library_dir`
   in the app config at `library/`.

Useful options:
- `ingest.py --no-images` — skip PDF image extraction.
- `ingest.py --ocr` — try OCR via `ocrmypdf` when a PDF has no text layer.
- `ingest.py --force` — re-extract changed files.
- `index.py --embed-exclude-collection <name>` (repeatable) — keyword-index large collections
  without storing vectors.
- `fetch_urls.py urls.txt --inbox library-inbox` — optional direct-URL downloader for known
  public-domain/openly licensed documents.

No library data is bundled with the repository; only ingest what you have rights to use.
