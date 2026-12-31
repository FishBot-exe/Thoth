import importlib.util
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from server.library import LibraryStore, LibraryError
from server.thothd import combine_search_results

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("lib_index", ROOT / "library" / "index.py")
lib_index = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lib_index)


class FakeEmbedHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length).decode())
        inputs = body.get("input")
        if isinstance(inputs, str):
            inputs = [inputs]
        data = []
        for i, text in enumerate(inputs):
            t = text.lower()
            if "blazing" in t or "fire" in t or "flame" in t:
                vec = [1.0] + [0.0] * 7
            elif "shield" in t or "armor" in t or "protect" in t:
                vec = [0.0, 1.0] + [0.0] * 6
            else:
                vec = [0.0] * 8
            data.append({"index": i, "embedding": vec})
        out = json.dumps({"data": data}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


class FakeEmbed:
    def __init__(self):
        self.calls = 0

    def embed(self, text):
        self.calls += 1
        t = str(text).lower()
        if "blazing" in t or "fire" in t or "flame" in t:
            return [1.0] + [0.0] * 7
        if "shield" in t or "armor" in t or "protect" in t:
            return [0.0, 1.0] + [0.0] * 6
        return [0.0] * 8

    def status(self):
        return {"enabled": True, "healthy": True}


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.lib = base / "library"
        (self.lib / "text" / "ttrpg").mkdir(parents=True)
        (self.lib / "text" / "ttrpg" / "spells.md").write_text(
            "---\n"
            "title: Spells Supplement\n"
            "collection: ttrpg\n"
            "source_file: spells.pdf\n"
            "pages: 2\n"
            "---\n"
            "<!-- page: 1 -->\n"
            "# Fire Magic\n"
            "A blazing fireball erupts from the caster's hands and burns everything in a wide cone of flame.\n\n"
            "<!-- page: 2 -->\n"
            "# Wards\n"
            "A shimmering ward of force protects the caster from arrows and spells.\n",
            encoding="utf-8",
        )
        manifest = {
            "version": 1,
            "documents": [{
                "id": "ttrpg/spells", "title": "Spells Supplement", "collection": "ttrpg",
                "source_file": "spells.pdf", "sha256": "abc", "pages": 2,
                "text_path": "text/ttrpg/spells.md", "images": [], "image_count": 4,
                "chars": 160, "needs_ocr": False, "sync_pdf": False,
                "ingested_at": "2026-01-01 00:00:00",
            }],
        }
        (self.lib / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        self.fake_embed = FakeEmbedHandler
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), self.fake_embed)
        self.srv.daemon_threads = True
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{self.srv.server_address[1]}/v1"
        self.stats = lib_index.build_index(self.lib, url, "fake-embed", use_embed=True, batch=2)
        self.cfg = {"library_dir": str(self.lib), "embed_enabled": False}

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.tmp.cleanup()

    def test_status_docs_read(self):
        store = LibraryStore(self.cfg, FakeEmbed())
        st = store.status()
        self.assertTrue(st["exists"])
        self.assertEqual(st["docs"], 1)
        self.assertEqual(st["chunks"], self.stats["chunks"])
        self.assertEqual(st["embedded"], self.stats["chunks"])
        docs = store.docs()
        self.assertEqual(docs[0]["title"], "Spells Supplement")
        self.assertEqual(docs[0]["text_path"], "library/text/ttrpg/spells.md")
        self.assertEqual(docs[0]["image_count"], 4)
        rd = store.read_text("library/text/ttrpg/spells.md", 1, 1)
        self.assertEqual(rd["total_pages"], 2)
        self.assertEqual(rd["start_page"], 1)
        self.assertIn("blazing fireball", rd["text"])
        self.assertNotIn("shimmering ward", rd["text"])
        with self.assertRaises(LibraryError):
            store.read_text("../manifest.json")
        with self.assertRaises(LibraryError):
            store.read_text("text/../../x.md")
        with self.assertRaises(FileNotFoundError):
            store.read_text("text/ttrpg/missing.md")

    def test_keyword_and_semantic_search(self):
        store = LibraryStore(self.cfg, FakeEmbed())
        kw = store.search("fireball", 5)
        self.assertTrue(kw)
        self.assertEqual(kw[0]["source"], "library")
        self.assertEqual(kw[0]["path"], "library/text/ttrpg/spells.md")
        self.assertEqual(kw[0]["page_start"], 1)
        self.assertIn("keyword", kw[0]["match"])
        # synonym query shares no content words with the passage but embedding matches fire
        sem = store.search("molten blazing inferno", 5)
        self.assertTrue(sem)
        top = sem[0]
        self.assertEqual(top["page_start"], 1)
        self.assertIn("semantic", top["match"])
        self.assertGreater(top["similarity"], 0.9)
        # ward query finds page 2 via semantic
        ward = store.search("magical armor protecting from arrows", 5)
        self.assertTrue(ward)
        self.assertEqual(ward[0]["page_start"], 2)

    def test_embed_exclude_collection_keyword_only(self):
        # add a second doc in the excluded collection
        (self.lib / "text" / "wikipedia").mkdir(parents=True)
        (self.lib / "text" / "wikipedia" / "wiki.md").write_text(
            "---\n"
            "title: Wiki Page\n"
            "collection: wikipedia\n"
            "source_file: wiki.txt\n"
            "pages: 1\n"
            "---\n"
            "<!-- page: 1 -->\n"
            "# Telescope\n"
            "An encyclopedia article about the telescope and astronomy.\n",
            encoding="utf-8",
        )
        manifest = json.loads((self.lib / "manifest.json").read_text(encoding="utf-8"))
        manifest["documents"].append({
            "id": "wikipedia/wiki", "title": "Wiki Page", "collection": "wikipedia",
            "source_file": "wiki.txt", "sha256": "def", "pages": 1,
            "text_path": "text/wikipedia/wiki.md", "images": [], "image_count": 0,
            "chars": 100, "needs_ocr": False, "sync_pdf": False,
            "ingested_at": "2026-01-01 00:00:00",
        })
        (self.lib / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        url = f"http://127.0.0.1:{self.srv.server_address[1]}/v1"
        stats = lib_index.build_index(self.lib, url, "fake-embed", use_embed=True, batch=2,
                                      exclude_collections=["wikipedia"])
        self.assertEqual(stats["docs"], 2)
        self.assertLess(stats["embedded"], stats["chunks"])
        self.assertEqual(stats["embed_target"], stats["embedded"])
        store = LibraryStore(self.cfg, FakeEmbed())
        self.assertEqual(store.status()["embed_target"], stats["embed_target"])
        self.assertIn("wikipedia", store.status()["embed_exclude_collections"])
        kw = store.search("telescope astronomy", 5)
        self.assertTrue(kw)
        self.assertEqual(kw[0]["doc_id"], "wikipedia/wiki")
        self.assertIn("keyword", kw[0]["match"])
        sem = store.search("molten blazing inferno", 5)
        self.assertTrue(sem)
        self.assertTrue(all(r["doc_id"] == "ttrpg/spells" for r in sem))

    def test_combine_order(self):
        vault_sample = [{"path": "02-projects/demo/book/sample-v045.md", "start_line": 1}]
        lib = [{"path": "library/text/x.md", "page_start": 1, "source": "library"}]
        out = combine_search_results(vault_sample, lib, 2)
        self.assertEqual(out[0]["source"], "vault")
        out = combine_search_results([{"path": "01-reference/x.txt", "start_line": 1}], lib, 2)
        self.assertEqual(out[0]["source"], "library")
        out = combine_search_results([], lib * 3, 2)
        self.assertEqual(len(out), 2)
        self.assertTrue(all(x["source"] == "library" for x in out))


if __name__ == "__main__":
    unittest.main()
