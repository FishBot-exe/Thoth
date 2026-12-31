#!/usr/bin/env python3
"""PC-side reference-library ingestion: inbox -> text-first library.

Usage:
  python3 thoth/library/ingest.py [--inbox DIR] [--out DIR] [--no-images] [--ocr] [--force]

Drops PDFs/EPUB/TXT/MD/HTML/DOCX from library-inbox/ into library/text/ as
Markdown sidecars with page markers, extracts useful diagrams/images to
library/assets/ (optional), and updates library/manifest.json. Original files
stay in the inbox; the boolean "sync_pdf" field is preserved in manifest metadata for
custom deployment scripts (ingestion itself only writes text sidecars/images/index data).
"""
import argparse
import hashlib
import html
import json
import re
import shutil
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_INBOX = ROOT / "library-inbox"
DEFAULT_OUT = ROOT / "library"
SUPPORTED = {".pdf", ".epub", ".txt", ".md", ".markdown", ".html", ".htm", ".docx"}
MAX_PAGES = 5000
MAX_ZIP_MEMBER = 100 * 1024 * 1024


def _safe_zip_read(zf, name, max_bytes=MAX_ZIP_MEMBER):
    try:
        info = zf.getinfo(name)
    except KeyError:
        raise FileNotFoundError(name)
    if info.file_size > max_bytes:
        raise ValueError(f"archive member too large: {name}")
    with zf.open(info) as f:
        data = f.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError(f"archive member too large: {name}")
    return data


def slugify(text):
    slug = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    return slug[:64] or "document"


def prettify(stem):
    text = re.sub(r"[-_]+", " ", stem).strip()
    return re.sub(r"\s+", " ", text).title() if text else "Untitled"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd, timeout=180, text=True):
    try:
        res = subprocess.run(cmd, capture_output=True, timeout=timeout)
        if text:
            return (res.stdout or b"").decode("utf-8", errors="replace"), (res.stderr or b"").decode("utf-8", errors="replace"), res.returncode
        return res.stdout, res.stderr, res.returncode
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return "", "", 1


class HTMLTextExtractor(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
             "section", "article", "blockquote", "pre", "table", "ul", "ol"}

    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self.skip += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head") and self.skip:
            self.skip -= 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)

    def text(self):
        raw = "".join(self.parts)
        lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in raw.splitlines()]
        out = []
        for ln in lines:
            if ln or (out and out[-1]):
                out.append(ln)
        return "\n".join(out).strip()


def strip_html(markup):
    p = HTMLTextExtractor()
    try:
        p.feed(markup)
        return p.text()
    except Exception:
        return html.unescape(re.sub(r"<[^>]+>", " ", markup))


def extract_pdf(path, images_dir, want_images=True, ocr=False):
    info, _, _ = run(["pdfinfo", str(path)], timeout=30)
    pages = None
    title = ""
    for line in info.splitlines():
        if line.startswith("Pages:"):
            try:
                pages = int(line.split(":", 1)[1].strip())
            except ValueError:
                pass
        elif line.startswith("Title:"):
            title = line.split(":", 1)[1].strip()
    if title.lower() in ("untitled", "unknown", ""):
        title = prettify(path.stem)
    txt, _, _ = run(["pdftotext", "-layout", str(path), "-"], timeout=180)
    if len(txt.strip()) < 40 and ocr:
        tmp_pdf = Path(tempfile.mkdtemp(prefix="thoth-ocr-")) / "ocr.pdf"
        try:
            _, _, rc = run(["ocrmypdf", "--skip-text", "--output-type", "pdf",
                            str(path), str(tmp_pdf)], timeout=300)
            if rc == 0 and tmp_pdf.is_file():
                txt, _, _ = run(["pdftotext", "-layout", str(tmp_pdf), "-"], timeout=180)
        finally:
            shutil.rmtree(tmp_pdf.parent, ignore_errors=True)
    parts = txt.replace("\r\n", "\n").split("\f")
    if parts and not parts[-1].strip():
        parts.pop()
    if pages is None or pages <= 0:
        pages = max(1, len(parts))
    pages = min(pages, MAX_PAGES)
    while len(parts) < pages:
        parts.append("")
    parts = parts[:pages]
    texts = []
    for i, part in enumerate(parts, 1):
        cleaned = "\n".join(line.rstrip() for line in part.splitlines()).strip()
        texts.append((i, cleaned))
    needs_ocr = sum(len(t.strip()) for _, t in texts) < max(80, pages * 20)
    images = []
    if want_images:
        images = extract_pdf_images(path, images_dir)
    return {"title": title, "pages": pages, "texts": texts, "images": images, "needs_ocr": needs_ocr}


def extract_pdf_images(path, out_dir, max_images=20, min_bytes=12000, max_each=2_000_000, max_total=25_000_000):
    if not shutil.which("pdfimages"):
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="thoth-pdfimg-"))
    try:
        prefix = tmp / "img"
        _, _, rc = run(["pdfimages", "-png", "-p", "-q", str(path), str(prefix)], timeout=120)
        if rc != 0:
            return []
        files = sorted(tmp.glob("img-*.png"))
        seen = set()
        images = []
        total = 0
        for f in files:
            size = f.stat().st_size
            if size < min_bytes or size > max_each:
                continue
            digest = sha256_file(f)[:12]
            if digest in seen:
                continue
            seen.add(digest)
            if total + size > max_total:
                break
            name = f"{f.stem}-{digest[:8]}.png"
            target = out_dir / name
            shutil.copyfile(f, target)
            images.append({"file": name, "bytes": size})
            total += size
            if len(images) >= max_images:
                break
        return images
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def extract_epub(path):
    try:
        zf = zipfile.ZipFile(path)
    except Exception:
        return {"title": prettify(path.stem), "pages": 1, "texts": [(1, "")], "images": [], "needs_ocr": True}
    with zf:
        names = zf.namelist()
        title = prettify(path.stem)
        order = []
        try:
            container = ET.fromstring(_safe_zip_read(zf, "META-INF/container.xml"))
            ns = {"c": "urn:oasis:names:tc:opendocument:xmlns:container"}
            rootfile = container.find(".//c:rootfile", ns)
            if rootfile is not None:
                opf_path = rootfile.attrib.get("full-path")
                if opf_path and opf_path in names:
                    opf_dir = str(Path(opf_path).parent)
                    opf = ET.fromstring(_safe_zip_read(zf, opf_path))
                    ns2 = {"o": "http://www.idpf.org/2007/opf", "dc": "http://purl.org/dc/elements/1.1/"}
                    t = opf.find(".//dc:title", ns2)
                    if t is not None and t.text:
                        title = t.text.strip()
                    manifest = {}
                    for item in opf.findall(".//o:manifest/o:item", ns2):
                        manifest[item.attrib.get("id")] = item.attrib.get("href")
                    for ref in opf.findall(".//o:spine/o:itemref", ns2):
                        href = manifest.get(ref.attrib.get("idref"))
                        if href:
                            full = str(Path(opf_dir) / href) if opf_dir != "." else href
                            order.append(full.replace("\\", "/"))
        except Exception:
            order = []
        if not order:
            order = sorted(n for n in names if n.lower().endswith((".xhtml", ".html", ".htm")))
        texts = []
        for idx, name in enumerate(order, 1):
            if name not in names:
                continue
            try:
                markup = _safe_zip_read(zf, name).decode("utf-8", errors="replace")
            except Exception:
                continue
            text = strip_html(markup)
            if text.strip():
                texts.append((idx, text))
        chapters = [(i + 1, t) for i, (_, t) in enumerate(texts)]
        if not chapters:
            chapters = [(1, "")]
        return {"title": title, "pages": len(chapters), "texts": chapters,
                "images": [], "needs_ocr": not chapters or not chapters[0][1].strip()}


def extract_docx(path):
    try:
        with zipfile.ZipFile(path) as zf:
            xml = _safe_zip_read(zf, "word/document.xml").decode("utf-8", errors="replace")
        root = ET.fromstring(xml)
        ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        lines = []
        for p in root.iter(ns + "p"):
            text = "".join(t.text or "" for t in p.iter(ns + "t"))
            lines.append(text)
        return {"title": prettify(path.stem), "pages": 1,
                "texts": [(1, "\n".join(lines).strip())], "images": [], "needs_ocr": False}
    except Exception:
        return {"title": prettify(path.stem), "pages": 1, "texts": [(1, "")], "images": [], "needs_ocr": True}


def extract_plain(path):
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() in (".html", ".htm"):
        text = strip_html(text)
    parts = text.replace("\r\n", "\n").split("\f")
    texts = [(i + 1, p.strip()) for i, p in enumerate(parts)]
    if not texts:
        texts = [(1, "")]
    return {"title": prettify(path.stem), "pages": len(texts), "texts": texts,
            "images": [], "needs_ocr": False}


def yaml_quote(value):
    text = str(value)
    if re.fullmatch(r"[A-Za-z0-9 .,()/+;%&'_-]+", text) and text.strip() == text:
        return text
    return json.dumps(text, ensure_ascii=False)


def write_sidecar(path, entry, texts):
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "---",
        f"title: {yaml_quote(entry['title'])}",
        f"collection: {yaml_quote(entry['collection'])}",
        f"source_file: {yaml_quote(entry['source_file'])}",
        f"pages: {entry['pages']}",
        f"sha256: {entry['sha256']}",
        f"ingested: {entry['ingested_at']}",
        "---",
        "",
    ]
    for num, text in texts:
        lines.append(f"<!-- page: {num} -->")
        lines.append(text)
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def load_manifest(out_dir):
    p = out_dir / "manifest.json"
    if p.is_file():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("documents"), list):
                return data
        except Exception:
            pass
    return {"version": 1, "generated_at": "", "documents": []}


def ingest(inbox, out_dir, want_images=True, ocr=False, force=False):
    inbox = Path(inbox).expanduser().resolve()
    out_dir = Path(out_dir).expanduser().resolve()
    if not inbox.is_dir():
        raise SystemExit(f"inbox not found: {inbox}")
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = load_manifest(out_dir)
    existing = {d["id"]: d for d in manifest["documents"]}
    processed = skipped = 0
    results = []
    for src in sorted(inbox.rglob("*")):
        if not src.is_file() or src.name.startswith("."):
            continue
        if src.suffix.lower() not in SUPPORTED:
            continue
        rel = src.relative_to(inbox).as_posix()
        collection = src.relative_to(inbox).parts[0] if len(src.relative_to(inbox).parts) > 1 else "reference"
        collection = slugify(collection)
        slug = slugify(src.stem)
        doc_id = f"{collection}/{slug}"
        sha = sha256_file(src)
        old = existing.get(doc_id)
        if old and old.get("source_file") != rel:
            doc_id = f"{collection}/{slug}-{sha[:8]}"
            old = existing.get(doc_id)
            slug = f"{slug}-{sha[:8]}"
        text_rel = f"text/{collection}/{slug}.md"
        text_path = out_dir / text_rel
        if old and old.get("sha256") == sha and text_path.is_file() and not force:
            skipped += 1
            results.append({"id": doc_id, "status": "unchanged"})
            continue
        images_dir = out_dir / "assets" / collection / slug
        if images_dir.exists():
            shutil.rmtree(images_dir)
        images = []
        try:
            if src.suffix.lower() == ".pdf":
                ex = extract_pdf(src, images_dir, want_images=want_images, ocr=ocr)
            elif src.suffix.lower() == ".epub":
                ex = extract_epub(src)
            elif src.suffix.lower() == ".docx":
                ex = extract_docx(src)
            else:
                ex = extract_plain(src)
        except Exception as e:
            results.append({"id": doc_id, "status": "error", "error": str(e)})
            continue
        entry = {
            "id": doc_id,
            "title": ex.get("title") or prettify(src.stem),
            "collection": collection,
            "source_file": rel,
            "sha256": sha,
            "pages": ex.get("pages") or 1,
            "text_path": text_rel,
            "images": [f"assets/{collection}/{slug}/{img['file']}" for img in ex.get("images", [])],
            "image_count": len(ex.get("images", [])),
            "chars": sum(len(t) for _, t in ex.get("texts", [])),
            "needs_ocr": bool(ex.get("needs_ocr")),
            "sync_pdf": bool(old.get("sync_pdf")) if old else False,
            "ingested_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        write_sidecar(text_path, entry, ex.get("texts", []))
        existing[doc_id] = entry
        processed += 1
        results.append({"id": doc_id, "status": "ingested", "pages": entry["pages"],
                        "chars": entry["chars"], "images": entry["image_count"],
                        "needs_ocr": entry["needs_ocr"]})
    manifest["documents"] = sorted(existing.values(), key=lambda d: d["id"])
    manifest["generated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"inbox": str(inbox), "out": str(out_dir), "processed": processed,
            "skipped": skipped, "documents": len(manifest["documents"]), "results": results}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inbox", default=str(DEFAULT_INBOX))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--no-images", action="store_true")
    ap.add_argument("--ocr", action="store_true", help="try OCR when a PDF has no text layer")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    res = ingest(args.inbox, args.out, want_images=not args.no_images, ocr=args.ocr, force=args.force)
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
