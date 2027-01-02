import importlib.util
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from server.book import BookBuilder, BookError
from server.thothd import make_server
from server.vault import VaultStore

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("book_build", ROOT / "book" / "build.py")
book_build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(book_build)

FAKE_SCRIPT = r'''
import argparse, json, sys
from pathlib import Path
p = argparse.ArgumentParser()
p.add_argument("--vault", required=True)
p.add_argument("--assets", required=True)
p.add_argument("--out", required=True)
p.add_argument("--input", required=True)
p.add_argument("--slug", default=None)
p.add_argument("--template", default="rulebook")
a = p.parse_args()
vault = Path(a.vault).resolve()
src = Path(a.input)
if not src.is_absolute():
    src = vault / src
src = src.resolve()
if not src.is_file():
    print(json.dumps({"ok": False, "error": "missing input"})); sys.exit(1)
out = Path(a.out).resolve(); out.mkdir(parents=True, exist_ok=True)
target = out / (src.stem + ".pdf")
target = target.resolve()
target.write_bytes(b"%PDF-1.4\n% fake test pdf\n")
print(json.dumps({
    "ok": True, "source": src.relative_to(vault).as_posix(), "filename": target.name,
    "output_path": str(target), "rel_output": target.relative_to(vault).as_posix(),
    "slug": src.stem, "template": a.template, "pages": 3,
    "size_bytes": target.stat().st_size,
    "elapsed_s": 0.1, "built_at": "2026-01-01 00:00:00",
}))
'''


class FrontMatterTests(unittest.TestCase):
    def test_parse_book_front_matter(self):
        text = """---
title: Handbook
subtitle: Basic Rules
version: v0.45
date: 23 Dec 2026
type: book
cover: true
toc: false
credits: |
  Created by Author.
  Built for play.
highlights:
  - One change.
  - "Second: change"
  - Third & last
---
# Heading

Body text.
"""
        fm, body = book_build.parse_front_matter(text)
        self.assertEqual(fm["title"], "Handbook")
        self.assertEqual(fm["subtitle"], "Basic Rules")
        self.assertIs(fm["cover"], True)
        self.assertIs(fm["toc"], False)
        self.assertEqual(fm["credits"], "Created by Author.\nBuilt for play.")
        self.assertEqual(fm["highlights"], ["One change.", "Second: change", "Third & last"])
        self.assertEqual(body, "# Heading\n\nBody text.\n")

    def test_no_front_matter(self):
        fm, body = book_build.parse_front_matter("# Just a doc\n\ntext\n")
        self.assertEqual(fm, {})
        self.assertEqual(body, "# Just a doc\n\ntext\n")

    def test_wrapper_book_cover(self):
        fm, _ = book_build.parse_front_matter("""---
title: Handbook
subtitle: Basic Rules
version: v0.45
date: 23 Dec 2026
type: book
credits: |
  Created by Author.
  Line two.
highlights:
  - One thing.
  - Another & thing.
---
""")
        tex = book_build.compose_wrapper(fm, "sample-v045")
        self.assertIn("\\begin{titlepage}", tex)
        self.assertIn("Handbook", tex)
        self.assertIn("\\MakeUppercase{Basic Rules} \\textbullet{} v0.45", tex)
        self.assertIn("23 Dec 2026", tex)
        self.assertIn("\\section*{Credits}", tex)
        self.assertIn("Created by Author.\\par", tex)
        self.assertIn("Line two.\\par", tex)
        self.assertIn("\\section*{Version highlights}", tex)
        self.assertIn("\\item Another \\& thing.", tex)
        self.assertIn("\\tableofcontents", tex)
        self.assertIn("\\input{body.tex}", tex)
        self.assertIn("\\renewcommand{\\rulebooktitle}{Handbook}", tex)

    def test_wrapper_simple_doc_and_escaping(self):
        fm = {"title": "Rules & Notes_100%", "subtitle": "Draft", "version": "v1",
              "toc": False, "cover": False}
        tex = book_build.compose_wrapper(fm, "fallback")
        self.assertNotIn("\\begin{titlepage}", tex)
        self.assertNotIn("\\tableofcontents", tex)
        self.assertIn("Rules \\& Notes\\_100\\%", tex)
        self.assertIn("\\begin{center}", tex)
        self.assertIn("\\input{body.tex}", tex)

    def test_wrapper_plain_document_uses_fallback_title(self):
        tex = book_build.compose_wrapper({}, "my-doc")
        self.assertIn("\\renewcommand{\\rulebooktitle}{my-doc}", tex)
        self.assertNotIn("\\begin{center}", tex)
        self.assertNotIn("\\tableofcontents", tex)
        self.assertIn("\\input{body.tex}", tex)

    def test_general_wrapper_plain_and_book(self):
        fm = {"title": "My Notes & Things", "subtitle": "Draft", "version": "v1",
              "author": "Author", "date": "30 Dec 2026", "toc": False, "cover": True,
              "credits": "Created by Author.\nLine two.", "highlights": ["One & two"]}
        tex = book_build.compose_wrapper(fm, "fallback", template="general")
        self.assertIn("\\usepackage{general}", tex)
        self.assertNotIn("\\usepackage{rulebook}", tex)
        self.assertNotIn("\\begin{titlepage}", tex)
        self.assertIn("\\renewcommand{\\generaltitle}{My Notes \\& Things}", tex)
        self.assertIn("My Notes \\& Things", tex)
        self.assertIn("Draft \\textbullet{} v1", tex)
        self.assertIn("Author", tex)
        self.assertIn("30 Dec 2026", tex)
        self.assertIn("\\section*{Credits}", tex)
        self.assertIn("Created by Author.\\par", tex)
        self.assertIn("One \\& two", tex)
        self.assertNotIn("\\tableofcontents", tex)
        self.assertIn("\\input{body.tex}", tex)
        plain = book_build.compose_wrapper({}, "notes", template="general")
        self.assertIn("\\renewcommand{\\generaltitle}{notes}", plain)
        self.assertNotIn("\\begin{center}", plain)
        self.assertNotIn("\\tableofcontents", plain)
        book = book_build.compose_wrapper({"type": "book"}, "notes", template="general")
        self.assertIn("\\tableofcontents", book)
        wm = book_build.compose_wrapper({"title": "Notes", "watermark": "thoth"}, "notes", template="general")
        self.assertIn("\\thothwatermark", wm)
        self.assertNotIn("\\thothwatermark", tex)
        with self.assertRaises(book_build.BuildError):
            book_build.compose_wrapper({}, "notes", template="bogus")

    def test_general_latex_hardening(self):
        tex = (r"\texttt{/very/long/path_with-dots.name/that/keeps/going/on}" "\n"
               r"\begin{longtable}[]{@{}ll@{}}" "\n"
               r"A & B \\" "\n"
               r"\end{longtable}")
        out = book_build.harden_general_latex(tex)
        self.assertIn(r"\allowbreak{}", out)
        self.assertIn(r"p{", out)
        self.assertNotIn(r"\begin{longtable}[]{@{}ll@{}}", out)
        self.assertIn(r"\end{longtable}", out)

    def test_general_callouts_and_image_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            vault = base / "vault"
            src = vault / "docs"
            src.mkdir(parents=True)
            (src / "pic.png").write_bytes(b"\x89PNG\r\n\x1a\n")
            body = ("::: callout\nRule line\n:::\n\n"
                    "![local](pic.png) ![missing](nope.png) "
                    "![remote](https://example.com/a.png)\n")
            out = book_build.prepare_general_markdown(body, src, vault.resolve(), base)
            self.assertIn("> Rule line", out)
            self.assertIn("![local](images/image-1.png)", out)
            self.assertTrue((base / "images" / "image-1.png").is_file())
            self.assertIn("*[Image: missing]*", out)
            self.assertIn("*[Image: remote]*", out)


class BookBuilderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.root = base / "root"
        (self.root / "book").mkdir(parents=True)
        self.vault = base / "vault"
        (self.vault / "02-projects" / "demo" / "book").mkdir(parents=True)
        (self.vault / "02-projects" / "demo" / "design").mkdir(parents=True)
        (self.vault / "01-reference").mkdir(parents=True)
        (self.vault / "00-system" / "profiles").mkdir(parents=True)
        (self.vault / "02-projects" / "demo" / "book" / "sample-v045.md").write_text("# Book\n")
        (self.vault / "02-projects" / "demo" / "design" / "notes.md").write_text("# Notes\n")
        (self.vault / "01-reference" / "big.md").write_text("# Ref\n")
        (self.vault / "00-system" / "profiles" / "p.md").write_text("# P\n")
        (self.vault / "README.md").write_text("# Top\n")
        self.fake = base / "fake_build.py"
        self.fake.write_text(FAKE_SCRIPT)
        self.cfg = {
            "root": str(self.root),
            "vault": str(self.vault),
            "state_dir": str(base / "state"),
            "book_output_dir": str(self.vault / "02-projects" / "demo" / "print"),
            "book_build_cmd": [sys.executable, str(self.fake)],
            "index_path": str(base / "idx.db"),
            "models": {},
        }
        self.vault_store = VaultStore(self.cfg)
        self.books = BookBuilder(self.cfg, self.vault_store)

    def tearDown(self):
        self.tmp.cleanup()

    def test_list_sources_excludes_reference_and_system(self):
        data = self.books.list_sources()
        paths = [f["path"] for f in data["files"]]
        self.assertIn("02-projects/demo/book/sample-v045.md", paths)
        self.assertIn("02-projects/demo/design/notes.md", paths)
        self.assertIn("README.md", paths)
        self.assertNotIn("01-reference/big.md", paths)
        self.assertNotIn("00-system/profiles/p.md", paths)
        self.assertEqual(data["output_rel"], "02-projects/demo/print")
        self.assertEqual([t["id"] for t in data["templates"]], ["rulebook", "general"])
        self.assertEqual(data["default_template"], "rulebook")

    def test_build_and_recent_and_pdf(self):
        res = self.books.build("02-projects/demo/book/sample-v045.md")
        self.assertEqual(res["filename"], "sample-v045.pdf")
        self.assertEqual(res["template"], "rulebook")
        self.assertEqual(res["pages"], 3)
        self.assertEqual(res["output_url"], "/api/book/pdf?file=sample-v045.pdf")
        out = (self.vault / "02-projects" / "demo" / "print" / "sample-v045.pdf").resolve()
        self.assertTrue(out.is_file())
        recent = self.books.recent()
        self.assertEqual(recent["builds"][0]["filename"], "sample-v045.pdf")
        self.assertEqual(self.books.pdf_path("sample-v045.pdf"), out)
        with self.assertRaises(BookError):
            self.books.pdf_path("../secret.pdf")
        with self.assertRaises(BookError):
            self.books.pdf_path("notpdf.txt")
        with self.assertRaises(BookError):
            self.books.build("../outside.md")
        with self.assertRaises(BookError):
            self.books.build("02-projects/demo/design/missing.md")
        with self.assertRaises(BookError):
            self.books.build("")
        gen = self.books.build("02-projects/demo/design/notes.md", template="general")
        self.assertEqual(gen["template"], "general")
        self.assertEqual(self.books.recent()["builds"][0]["template"], "general")
        with self.assertRaises(BookError):
            self.books.build("02-projects/demo/design/notes.md", template="bogus")


class BookApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        base = Path(cls.tmp.name)
        cls.root = base / "root"
        (cls.root / "book").mkdir(parents=True)
        cls.vault = base / "vault"
        (cls.vault / "02-projects" / "demo" / "book").mkdir(parents=True)
        (cls.vault / "02-projects" / "demo" / "book" / "doc.md").write_text("# Doc\n")
        (cls.vault / "00-system" / "profiles").mkdir(parents=True)
        cls.fake = base / "fake_build.py"
        cls.fake.write_text(FAKE_SCRIPT)
        cls.cfg = {
            "host": "127.0.0.1", "port": 0,
            "llama_url": "http://127.0.0.1:1",
            "vault": str(cls.vault),
            "profiles_dir": str(cls.vault / "00-system" / "profiles"),
            "models_dir": str(base / "models"),
            "logs_dir": str(base / "logs"),
            "state_dir": str(base / "state"),
            "index_path": str(base / "idx.db"),
            "index_exclude_dirs": [],
            "library_dir": str(base / "library"),
            "embed_enabled": False,
            "book_output_dir": str(cls.vault / "02-projects" / "demo" / "print"),
            "book_build_cmd": [sys.executable, str(cls.fake)],
            "default_profile": "test",
            "auto_load_model": False,
            "model_control": "none",
            "min_free_mem_mb": 0,
            "llama_bin": "llama-server",
            "models": {"m": {"label": "M", "file": "m.gguf", "context": 4096}},
            "root": str(cls.root),
            "web_dir": str(ROOT / "web"),
            "seed_profiles_dir": str(base / "none"),
        }
        cls.srv, *_ = make_server(cls.cfg, "127.0.0.1", 0)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.tmp.cleanup()

    def json_req(self, method, path, data=None):
        if data is None and method in ("POST", "PUT"):
            data = {}
        body = json.dumps(data).encode() if data is not None else None
        req = urllib.request.Request(
            self.base + path, data=body, method=method,
            headers={"Content-Type": "application/json"} if body is not None else {},
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                text = r.read().decode()
                return r.status, json.loads(text) if text else None
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode() or "{}")

    def test_book_endpoints(self):
        st, files = self.json_req("GET", "/api/book/files")
        self.assertEqual(st, 200)
        self.assertIn("02-projects/demo/book/doc.md", [f["path"] for f in files["files"]])
        self.assertEqual([t["id"] for t in files["templates"]], ["rulebook", "general"])
        self.assertEqual(files["default_template"], "rulebook")
        st, res = self.json_req("POST", "/api/book/build", {"path": "02-projects/demo/book/doc.md"})
        self.assertEqual(st, 200, res)
        self.assertEqual(res["filename"], "doc.pdf")
        self.assertEqual(res["template"], "rulebook")
        self.assertEqual(res["pages"], 3)
        st, res_gen = self.json_req("POST", "/api/book/build", {
            "path": "02-projects/demo/book/doc.md", "template": "general"})
        self.assertEqual(st, 200, res_gen)
        self.assertEqual(res_gen["template"], "general")
        st, recent = self.json_req("GET", "/api/book/recent")
        self.assertEqual(st, 200)
        self.assertEqual(recent["builds"][0]["filename"], "doc.pdf")
        self.assertEqual(recent["builds"][0]["template"], "general")
        st, err = self.json_req("POST", "/api/book/build", {
            "path": "02-projects/demo/book/doc.md", "template": "bogus"})
        self.assertEqual(st, 400)
        self.assertIn("unknown template", str(err.get("error", err)))
        with urllib.request.urlopen(self.base + "/api/book/pdf?file=doc.pdf", timeout=10) as r:
            self.assertEqual(r.headers.get("Content-Type"), "application/pdf")
            self.assertTrue(r.read().startswith(b"%PDF"))
        st, err = self.json_req("POST", "/api/book/build", {"path": "../bad.md"})
        self.assertEqual(st, 400)
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(self.base + "/api/book/pdf?file=../x.pdf", timeout=10)
        self.assertIn(cm.exception.code, (400, 404))


if __name__ == "__main__":
    unittest.main()
