import base64
import http.client
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from server.characters import read_card_bytes, card_to_profile, export_card_json, read_png_card
from server.profiles import parse_profile_text, profile_from_file
from server.skills import SkillError, SkillStore, parse_skill_text
from server.vault import VaultError, VaultStore
from server.thothd import make_server

ROOT = Path(__file__).resolve().parent.parent
DOC = "# Working Draft\n\nExisting paragraph.\n"


def make_png_with_card(card_json):
    def chunk(ctype, data):
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", zlib.crc32(ctype + data) & 0xffffffff)
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    raw = b"\x00\xff\x00\x00"
    text = b"chara\x00" + base64.b64encode(json.dumps(card_json).encode("utf-8"))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"tEXt", text) +
            chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


class FakeHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    alias = "fake.gguf"
    ctx = 4096
    requests = []

    def log_message(self, *args):
        pass

    def _json(self, obj):
        body = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            return self._json({"status": "ok"})
        if self.path == "/v1/models":
            return self._json({"data": [{"id": self.alias}]})
        if self.path == "/props":
            return self._json({"default_generation_settings": {"n_ctx": self.ctx}})
        self.send_error(404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length).decode())
        FakeHandler.requests.append((self.path, body))
        messages = body.get("messages", [])
        last = messages[-1] if messages else {}
        last_user = ""
        for m in reversed(messages):
            if m.get("role") == "user":
                last_user = m.get("content", "")
                break
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

        def sse(frame):
            self.wfile.write(("data: " + json.dumps(frame) + "\n\n").encode())
            self.wfile.flush()

        def content_reply(text):
            mid = max(1, len(text) // 2)
            sse({"choices": [{"delta": {"content": text[:mid]}}]})
            sse({"choices": [{"delta": {"content": text[mid:]}}]})
            sse({"choices": [{"delta": {}, "finish_reason": "stop"}],
                 "usage": {"prompt_tokens": 10, "completion_tokens": 2}})
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

        def tool_call_reply(name, args):
            raw = json.dumps(args)
            cut = max(1, len(raw) // 2)
            sse({"choices": [{"delta": {"tool_calls": [
                {"index": 0, "id": "call_1", "type": "function",
                 "function": {"name": name, "arguments": raw[:cut]}}]}}]})
            sse({"choices": [{"delta": {"tool_calls": [
                {"index": 0, "function": {"arguments": raw[cut:]}}]}}]})
            sse({"choices": [{"delta": {}, "finish_reason": "tool_calls"}]})
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

        if last.get("role") == "tool":
            tool_text = last.get("content", "")
            if tool_text.startswith("ERROR"):
                return content_reply("Tool failed: " + tool_text[:120])
            if "proposal p-" in tool_text:
                return content_reply("Proposal created for your review.")
            if "Private scene plan recorded" in tool_text:
                return content_reply("The storm surges against the shutters.")
            return content_reply("Tool result received.")

        if last_user == "PLAN_NEXT":
            return tool_call_reply("update_scene_plan", {
                "intent": "Escalate the storm",
                "next_beat": "The lantern gutters",
                "threads": "Who stole the key",
                "tone": "tense",
            })
        if last_user == "TRY_WRITE":
            return tool_call_reply("propose_edit", {
                "path": "draft.md", "old_text": "Existing paragraph.", "new_text": "Changed."})
        if last_user == "FLAG_TRY_WRITE":
            return tool_call_reply("propose_append", {"path": "draft.md", "text": "should not happen"})
        if last_user == "APPEND_EDIT":
            return tool_call_reply("propose_append", {"path": "draft.md", "text": "Edited passage."})
        if last_user == "APPEND_ORIGINAL":
            return tool_call_reply("propose_append", {"use_original": True})
        if last_user == "APPEND_BADTARGET":
            return tool_call_reply("propose_append", {
                "path": "other.md", "text": "wrong target"})
        if last_user == "APPEND_PROTECTED":
            return tool_call_reply("propose_append", {
                "path": "00-system/profiles/draft.md", "text": "protected"})
        if last_user == "CANCEL_APPEND":
            return content_reply("Understood, I will not append it.")
        return content_reply("echo:" + last_user)


class Phase2UnitTests(unittest.TestCase):
    def test_builtin_skills_parse_and_validate(self):
        store = SkillStore({"vault": str(ROOT / "seed_vault")}, builtin_dir=ROOT / "skills")
        items = store.list()
        ids = {s["id"] for s in items}
        for expected in ("research-citations", "copy-editing", "worldbuilding-rules",
                         "document-pdf-formatting", "game-script-review", "roleplay-scene",
                         "manuscript-editor", "character-card-design"):
            self.assertIn(expected, ids)
        for s in items:
            self.assertTrue(s["description"])
            self.assertEqual(s["source"], "builtin")
        parsed = parse_skill_text(
            "---\nname: demo-skill\ndescription: \"A demo skill\"\n"
            "allowed-tools: search_vault read_file\nmetadata:\n  author: tester\n---\nBody here.\n",
            directory_name="demo-skill",
        )
        self.assertEqual(parsed["name"], "demo-skill")
        self.assertEqual(parsed["allowed_tools"], ["search_vault", "read_file"])
        self.assertEqual(parsed["metadata"], {"author": "tester"})
        self.assertIn("Body here.", parsed["body"])
        with self.assertRaises(SkillError):
            parse_skill_text("no front matter", directory_name="x")
        with self.assertRaises(SkillError):
            parse_skill_text("---\nname: Bad Name\ndescription: x\n---\n", directory_name=None)
        with self.assertRaises(SkillError):
            parse_skill_text("---\nname: ok\ndescription: x\n---\n", directory_name="other")

    def test_skill_store_import_folder_zip_save_delete(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            vault = base / "vault"
            vault.mkdir()
            store = SkillStore({"vault": str(vault), "skills_dir": str(vault / "00-system" / "skills")},
                               builtin_dir=ROOT / "skills")
            src = base / "src" / "imported-skill"
            src.mkdir(parents=True)
            (src / "SKILL.md").write_text(
                "---\nname: imported-skill\ndescription: Imported from folder\n---\n# Steps\nDo it.\n",
                encoding="utf-8")
            (src / "notes.txt").write_text("asset", encoding="utf-8")
            imported = store.import_source(str(src))
            self.assertEqual(imported, ["imported-skill"])
            self.assertIn("imported-skill", {s["id"] for s in store.list()})
            self.assertTrue((vault / "00-system" / "skills" / "imported-skill" / "notes.txt").is_file())
            # Self-import must not delete the installed skill.
            with self.assertRaises(SkillError):
                store.import_source(str(vault / "00-system" / "skills" / "imported-skill"))
            self.assertTrue((vault / "00-system" / "skills" / "imported-skill" / "SKILL.md").is_file())
            # Symlinks inside imported packages are rejected.
            if os.name != "nt":
                link_src = base / "src" / "link-skill"
                link_src.mkdir(parents=True)
                (link_src / "SKILL.md").write_text(
                    "---\nname: link-skill\ndescription: Link test\n---\nbody\n", encoding="utf-8")
                (base / "secret.txt").write_text("SECRET", encoding="utf-8")
                (link_src / "leak.txt").symlink_to(base / "secret.txt")
                with self.assertRaises(SkillError):
                    store.import_source(str(link_src))
                self.assertFalse((vault / "00-system" / "skills" / "link-skill").exists())
            # zip import
            zpath = base / "bundle.zip"
            with zipfile.ZipFile(zpath, "w") as zf:
                zf.writestr("bundle/zipped-skill/SKILL.md",
                            "---\nname: zipped-skill\ndescription: From zip\n---\nZip body.\n")
            self.assertEqual(store.import_source(str(zpath)), ["zipped-skill"])
            # zip traversal rejected
            badzip = base / "bad.zip"
            with zipfile.ZipFile(badzip, "w") as zf:
                zf.writestr("../escape.md", "nope")
            with self.assertRaises(SkillError):
                store.import_source(str(badzip))
            # save custom, then delete; built-ins protected
            store.save("custom-skill", {"name": "custom-skill", "description": "custom desc",
                                        "body": "Do custom.", "allowed_tools": "read_file"})
            got = store.get("custom-skill")
            self.assertEqual(got["allowed_tools"], ["read_file"])
            store.delete("custom-skill")
            with self.assertRaises(FileNotFoundError):
                store.get("custom-skill")
            with self.assertRaises(SkillError):
                store.delete("copy-editing")
            with self.assertRaises(SkillError):
                store.save("copy-editing", {"name": "copy-editing", "description": "x", "body": "y"})

    def test_character_json_and_png_import_export(self):
        cfg = {"models": {"compact-model": {"context": 32768}, "default-model": {"context": 16384}},
               "model_slots": {"compact": "compact-model", "default": "default-model"}}
        card = {
            "spec": "chara_card_v2", "spec_version": "2.0",
            "data": {"name": "Aria", "description": "A cartographer", "personality": "Curious",
                     "scenario": "A ruined observatory", "first_mes": "Hello, traveler.",
                     "mes_example": "{{user}}: Hi\n{{char}}: Welcome.", "tags": ["fantasy"],
                     "creator": "Tester", "alternate_greetings": ["Another opening."],
                     "archetype": "INTJ · 5w4 · reluctant cartographer",
                     "motifs": "compasses, locked doors",
                     "writing_rules": "Keep the camera close; leave choices to the user.",
                     "private_notes": "The map is a forgery.",
                     "extensions": {"thoth": {"planning": True}}},
        }
        png = make_png_with_card(card)
        parsed = read_card_bytes("aria.png", png)
        self.assertEqual(parsed["data"]["name"], "Aria")
        prof = card_to_profile(parsed, cfg)
        self.assertEqual(prof["kind"], "character")
        self.assertEqual(prof["model"], "compact")
        self.assertEqual(prof["context"], 32768)
        self.assertEqual(prof["card"]["appearance"], "A cartographer")
        self.assertEqual(prof["card"]["first_message"], "Hello, traveler.")
        self.assertEqual(prof["card"]["example_dialogue"], "{{user}}: Hi\n{{char}}: Welcome.")
        self.assertEqual(prof["card"]["tags"], ["fantasy"])
        self.assertEqual(prof["card"]["archetype"], "INTJ · 5w4 · reluctant cartographer")
        self.assertEqual(prof["card"]["motifs"], "compasses, locked doors")
        self.assertIn("camera close", prof["card"]["writing_rules"])
        self.assertEqual(prof["card"]["private_notes"], "The map is a forgery.")
        self.assertTrue(prof["planning"])
        # round-trip via JSON export
        out = json.loads(export_card_json({**prof, "body": "Stay in character."}))
        self.assertEqual(out["spec"], "chara_card_v2")
        self.assertEqual(out["data"]["name"], "Aria")
        self.assertEqual(out["data"]["first_mes"], "Hello, traveler.")
        self.assertEqual(out["data"]["system_prompt"], "Stay in character.")
        self.assertEqual(out["data"]["archetype"], "INTJ · 5w4 · reluctant cartographer")
        self.assertTrue(out["data"]["extensions"]["thoth"]["planning"])
        # direct JSON (no data wrapper) also works
        prof2 = card_to_profile(json.loads(json.dumps({"name": "Solo", "first_mes": "Hi"})), cfg)
        self.assertEqual(prof2["name"], "Solo")
        self.assertEqual(prof2["card"]["first_message"], "Hi")

    def test_vault_symlink_case_and_index_guards(self):
        if os.name == "nt":
            self.skipTest("symlink creation requires Windows privileges")
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            vault = base / "vault"
            (vault / "00-system" / "profiles").mkdir(parents=True)
            secret_profile = vault / "00-system" / "profiles" / "thoth.md"
            secret_profile.write_text("TOP-SECRET-PROFILE-NOTE", encoding="utf-8")
            outside = base / "outside.txt"
            outside.write_text("TOP-SECRET-OUTSIDE-FILE", encoding="utf-8")
            (vault / "link.md").symlink_to(secret_profile)
            (vault / "notes").symlink_to(vault / "00-system", target_is_directory=True)
            (vault / "leak.md").symlink_to(outside)
            (vault / "public.md").write_text("searchable public lantern text", encoding="utf-8")
            cfg = {
                "vault": str(vault),
                "index_path": str(base / "idx.db"),
                "state_dir": str(base / "state"),
                "git_dir": str(base / "state" / "v.git"),
            }
            vs = VaultStore(cfg)
            for bad in ("link.md", "notes/profiles/thoth.md", "00-SYSTEM/profiles/thoth.md",
                        "Originals/x.md", "/etc/passwd"):
                with self.assertRaises(VaultError, msg=bad):
                    vs.resolve(bad, for_write=True)
            # Indexing skips symlinks and protected 00-system content.
            vs.reindex()
            hits = vs.search("lantern")
            self.assertTrue(hits and hits[0]["path"] == "public.md", hits)
            self.assertEqual(vs.search("TOP-SECRET-OUTSIDE-FILE"), [])
            self.assertEqual(vs.search("TOP-SECRET-PROFILE-NOTE"), [])
            entries = vs.list_files("")["entries"]
            self.assertNotIn("link.md", entries)
            self.assertNotIn("leak.md", entries)

    def test_seed_profiles_parse(self):
        def cfg():
            return {"models": {"compact-model": {"context": 16384}, "default-model": {"context": 16384}},
                    "model_slots": {"compact": "compact-model", "default": "default-model"}}
        thoth = profile_from_file(ROOT / "seed_profiles" / "thoth.md", cfg())
        self.assertEqual(thoth["model"], "default")
        self.assertEqual(thoth["kind"], "assistant")
        self.assertIn("research-citations", thoth["skills"])
        self.assertIn("propose_append", thoth["tools"])
        self.assertIn("manuscript-editor", thoth["skills"])
        rp = profile_from_file(ROOT / "seed_profiles" / "roleplay-scene.md", cfg())
        self.assertEqual(rp["model"], "compact")
        self.assertEqual(rp["kind"], "character")
        self.assertGreaterEqual(rp["context"], 16384)
        self.assertIn("roleplay-scene", rp["skills"])
        self.assertNotIn("propose_edit", rp["tools"])
        self.assertTrue(rp["planning"])
        self.assertTrue(rp["card"]["first_message"])
        self.assertTrue(rp["card"]["agency_rules"])
        self.assertTrue(rp["card"]["writing_rules"])
        self.assertTrue(rp["card"]["private_notes"])
        self.assertTrue(rp["card"]["archetype"])
        self.assertTrue(rp["card"]["motifs"])
        self.assertIn("Leave", rp["card"]["agency_rules"])


class Phase2ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeHandler)
        cls.fake.daemon_threads = True
        cls.fake_thread = threading.Thread(target=cls.fake.serve_forever, daemon=True)
        cls.fake_thread.start()
        cls.fake_url = f"http://127.0.0.1:{cls.fake.server_address[1]}"

        cls.tmp = tempfile.TemporaryDirectory()
        base = Path(cls.tmp.name)
        cls.vault = base / "vault"
        cls.vault.mkdir()
        cls.profiles_dir = cls.vault / "00-system" / "profiles"
        cls.profiles_dir.mkdir(parents=True)
        cls.skills_dir = cls.vault / "00-system" / "skills"
        cls.skills_dir.mkdir(parents=True)
        cls.doc = cls.vault / "draft.md"
        cls.doc.write_text(DOC, encoding="utf-8")
        cls.other = cls.vault / "other.md"
        cls.other.write_text("# Other\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(cls.vault), "init", "-q"], check=True)
        subprocess.run(["git", "-C", str(cls.vault), "config", "user.name", "Test"], check=True)
        subprocess.run(["git", "-C", str(cls.vault), "config", "user.email", "test@local"], check=True)
        subprocess.run(["git", "-C", str(cls.vault), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(cls.vault), "commit", "-qm", "initial"], check=True)

        cls.cfg = {
            "host": "127.0.0.1", "port": 0,
            "llama_url": cls.fake_url,
            "vault": str(cls.vault),
            "profiles_dir": str(cls.profiles_dir),
            "skills_dir": str(cls.skills_dir),
            "models_dir": str(base / "models"),
            "logs_dir": str(base / "logs"),
            "state_dir": str(base / "state"),
            "index_path": str(base / "vault-index.db"),
            "library_dir": str(base / "library"),
            "embed_enabled": False,
            "book_output_dir": str(cls.vault / "print"),
            "book_build_mode": "local",
            "default_profile": "test-profile",
            "auto_load_model": False,
            "model_control": "none",
            "min_free_mem_mb": 0,
            "llama_bin": "llama-server",
            "models": {
                "fake": {"label": "Fake", "file": "fake.gguf", "context": 4096,
                         "threads": 4, "ubatch": 256, "kv_type": "q4_0"},
            },
            "model_slots": {"default": "fake", "compact": "fake"},
            "root": str(ROOT),
            "web_dir": str(ROOT / "web"),
            "seed_profiles_dir": str(base / "no-seed-profiles"),
        }
        cls.srv, _, cls.store, cls.manager, cls.vault_store, cls.proposals, cls.books, cls.embed, cls.library, cls.voice = make_server(cls.cfg, "127.0.0.1", 0)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.fake.shutdown()
        cls.fake.server_close()
        cls.tmp.cleanup()

    def setUp(self):
        for p in self.profiles_dir.glob("*.md"):
            p.unlink()
        for d in self.skills_dir.iterdir():
            if d.is_dir():
                shutil.rmtree(d)
        FakeHandler.requests.clear()
        self.doc.write_text(DOC, encoding="utf-8")
        sessions = self.vault / "sessions"
        if sessions.is_dir():
            shutil.rmtree(sessions)
        subprocess.run(["git", "-C", str(self.vault), "add", "-A"], check=False, capture_output=True)
        subprocess.run(["git", "-C", str(self.vault), "commit", "-qm", "reset", "--allow-empty"],
                       check=False, capture_output=True)

    def req(self, method, path, data=None):
        if data is None and method in ("POST", "PUT"):
            data = {}
        body = json.dumps(data).encode() if data is not None else None
        req = urllib.request.Request(
            self.base + path, data=body, method=method,
            headers={"Content-Type": "application/json"} if body is not None else {},
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    def json_req(self, method, path, data=None):
        status, text = self.req(method, path, data)
        return status, json.loads(text) if text else None

    def stream_chat(self, data):
        req = urllib.request.Request(
            self.base + "/api/chat", data=json.dumps(data).encode(),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        events = []
        with urllib.request.urlopen(req, timeout=20) as r:
            for line in r:
                line = line.decode().strip()
                if line.startswith("data:"):
                    events.append(json.loads(line[5:].strip()))
        return events

    def make_profile(self, name="Test Profile", **overrides):
        payload = {
            "name": name, "description": "d", "model": "fake",
            "temperature": 0.3, "top_p": 0.9, "max_tokens": 200,
            "context": 2048, "enable_thinking": False,
            "system_prompt": "You are a test.",
        }
        payload.update(overrides)
        st, p = self.json_req("POST", "/api/profiles", payload)
        self.assertEqual(st, 201, p)
        return p

    def test_request_origin_content_type_and_security_headers(self):
        port = int(self.base.rsplit(":", 1)[1])
        def raw(method, path, body=None, headers=None):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            conn.request(method, path, body=body, headers=headers or {})
            r = conn.getresponse()
            data = r.read()
            hdrs = dict(r.getheaders())
            conn.close()
            return r.status, data, hdrs
        st, _, _ = raw("GET", "/api/health", headers={"Host": "evil.example"})
        self.assertEqual(st, 403)
        st, _, _ = raw("POST", "/api/reindex", body="{}",
                       headers={"Content-Type": "application/json", "Origin": "https://evil.example"})
        self.assertEqual(st, 403)
        st, _, _ = raw("POST", "/api/reindex", body="{}", headers={"Content-Type": "text/plain"})
        self.assertEqual(st, 400)
        st, data, _ = raw("POST", "/api/reindex", body="{}",
                          headers={"Content-Type": "application/json", "Origin": self.base})
        self.assertEqual(st, 200, data)
        st, data, hdrs = raw("GET", "/")
        self.assertEqual(st, 200)
        self.assertEqual(hdrs.get("X-Frame-Options"), "DENY")
        self.assertIn("frame-ancestors 'none'", hdrs.get("Content-Security-Policy", ""))
        st, data, _ = raw("HEAD", "/")
        self.assertEqual(st, 405)
        self.assertEqual(data, b"")

    def test_skill_api_import_list_save_delete(self):
        st, d = self.json_req("GET", "/api/skills")
        self.assertEqual(st, 200)
        ids = {s["id"] for s in d["skills"]}
        self.assertIn("manuscript-editor", ids)
        self.assertIn("roleplay-scene", ids)
        src = Path(self.tmp.name) / "api-skill"
        src.mkdir(exist_ok=True)
        (src / "SKILL.md").write_text(
            "---\nname: api-skill\ndescription: Imported through API\n---\nDo API things.\n",
            encoding="utf-8")
        st, d = self.json_req("POST", "/api/skills/import", {"source": str(src)})
        self.assertEqual(st, 200, d)
        self.assertEqual(d["imported"], ["api-skill"])
        st, d = self.json_req("GET", "/api/skills/api-skill")
        self.assertEqual(st, 200)
        self.assertIn("Do API things.", d["body"])
        # duplicate save under same name works for custom, update description
        st, d = self.json_req("PUT", "/api/skills/api-skill", {
            "name": "api-skill", "description": "Updated desc", "body": "Updated body.",
            "allowed_tools": "read_file search_vault"})
        self.assertEqual(st, 200, d)
        self.assertEqual(d["skill"]["allowed_tools"], ["read_file", "search_vault"])
        # built-in cannot be overwritten
        st, err = self.json_req("PUT", "/api/skills/copy-editing", {
            "name": "copy-editing", "description": "x", "body": "y"})
        self.assertEqual(st, 400)
        st, d = self.json_req("DELETE", "/api/skills/api-skill")
        self.assertEqual(st, 200)
        st, err = self.json_req("GET", "/api/skills/api-skill")
        self.assertEqual(st, 404)

    def test_profile_skills_tools_validation_and_allowlist(self):
        self.make_profile(skills=["research-citations"], tools=["search_vault", "propose_edit"])
        st, p = self.json_req("GET", "/api/profiles/test-profile")
        self.assertEqual(st, 200)
        self.assertEqual(p["skills"], ["research-citations"])
        self.assertEqual(p["tools"], ["search_vault", "propose_edit"])
        # invalid ids rejected
        st, _ = self.json_req("POST", "/api/profiles", {
            "name": "Bad", "model": "fake", "tools": ["../evil"]})
        self.assertEqual(st, 400)
        # model enforcement: profile only has search_vault, model asks for propose_edit -> refused
        self.json_req("PUT", "/api/profiles/test-profile", {
            "name": "Test Profile", "model": "fake", "context": 2048,
            "tools": ["search_vault"], "skills": []})
        events = self.stream_chat({
            "profile_id": "test-profile", "mode": "one_shot",
            "messages": [{"role": "user", "content": "TRY_WRITE"}],
        })
        self.assertFalse(any(e["type"] == "proposal" for e in events))
        _, sent = FakeHandler.requests[-1]
        self.assertEqual({t["function"]["name"] for t in sent["tools"]}, {"search_vault"})
        self.assertIn("not enabled", sent["messages"][-1]["content"])
        # skill allowed_tools intersects profile tools and skill body is injected
        self.json_req("POST", "/api/skills", {
            "name": "only-read", "description": "Only read tool",
            "body": "SKILL BODY MARKER", "allowed_tools": "read_file"})
        self.json_req("PUT", "/api/profiles/test-profile", {
            "name": "Test Profile", "model": "fake", "context": 2048,
            "tools": ["search_vault", "read_file"], "skills": ["only-read"]})
        self.stream_chat({
            "profile_id": "test-profile", "mode": "one_shot",
            "messages": [{"role": "user", "content": "hello"}],
        })
        _, sent = FakeHandler.requests[-1]
        self.assertEqual({t["function"]["name"] for t in sent["tools"]}, {"read_file"})
        self.assertIn("SKILL BODY MARKER", sent["messages"][0]["content"])
        self.assertIn("Active skills", sent["messages"][0]["content"])

    def test_character_card_prompt_sections_and_new_fields(self):
        prof = self.make_profile(
            name="Section Probe", model="fake", context=2048, kind="character",
            system_prompt="PROFILE BODY MARKER",
            planning=False,
            card={
                "role": "A watchful archivist",
                "archetype": "INTJ · Enneagram 5w4 · reluctant cartographer",
                "appearance": "Ink-stained cuffs",
                "personality": "Warm, wry, watchful",
                "voice": "Measured, dry humor",
                "goals": "Protect the archive",
                "boundaries": "Fade or redirect at the agreed rating",
                "scenario": "A locked reading room",
                "writing_rules": "Keep the camera close and end on an opening beat.",
                "agency_rules": "Leave the user's character's choices to the user.",
                "continuity_notes": "Track the brass key",
                "motifs": "Lanterns and locked doors",
                "private_notes": "SECRET TWIST: the archivist wrote the forged map.",
                "first_message": "Welcome to the reading room.",
                "example_dialogue": "{{user}}: Hello.\n{{char}}: Mind the ink.",
                "tags": ["archive"],
            })
        st, got = self.json_req("GET", f"/api/profiles/{prof['id']}")
        self.assertEqual(st, 200)
        self.assertEqual(got["planning"], False)
        self.assertIn("SECRET TWIST", got["card"]["private_notes"])
        self.stream_chat({
            "profile_id": prof["id"], "mode": "one_shot",
            "messages": [{"role": "user", "content": "hello"}],
        })
        _, sent = FakeHandler.requests[-1]
        sys_text = sent["messages"][0]["content"]
        for marker in ("# Character Card", "## Identity", "## Personality & Voice",
                       "## Scene & Writing Rules", "## Continuity, Motifs & Private Notes",
                       "## Examples & Greetings", "Archetype / Token Tags",
                       "SECRET TWIST", "Writing Rules", "PROFILE BODY MARKER",
                       "# Profile Instructions"):
            self.assertIn(marker, sys_text, marker)
        self.assertLess(sys_text.index("# Character Card"), sys_text.index("PROFILE BODY MARKER"))
        self.assertLess(sys_text.index("PROFILE BODY MARKER"), sys_text.index("# Active skills")
                        if "# Active skills" in sys_text else len(sys_text))
        self.assertNotIn("Private Planning Mod", sys_text)
        self.assertNotIn("update_scene_plan", {t["function"]["name"] for t in sent["tools"]})
        # planning setting round-trips through create/update/list
        st, upd = self.json_req("PUT", f"/api/profiles/{prof['id']}", {"planning": True})
        self.assertEqual(st, 200)
        self.assertTrue(upd["planning"])
        st, listed = self.json_req("GET", "/api/profiles")
        row = next(p for p in listed["profiles"] if p["id"] == prof["id"])
        self.assertTrue(row["planning"])

    def test_hidden_planning_mod_tools_prompt_and_persistence(self):
        # Disabled (default): internal planning tool is never offered, even if listed in tools.
        self.make_profile(name="No Plan Probe", model="fake", context=2048,
                          planning=False, tools=["search_vault", "update_scene_plan"])
        self.stream_chat({
            "profile_id": "no-plan-probe", "mode": "chat", "conversation_id": "conv-none",
            "messages": [{"role": "user", "content": "hello"}],
        })
        _, sent = FakeHandler.requests[-1]
        self.assertEqual({t["function"]["name"] for t in sent["tools"]}, {"search_vault"})
        self.assertNotIn("Private Planning Mod", sent["messages"][0]["content"])
        events = self.stream_chat({
            "profile_id": "no-plan-probe", "mode": "chat", "conversation_id": "conv-none",
            "messages": [{"role": "user", "content": "PLAN_NEXT"}],
        })
        # Fake still attempts the internal tool; server refuses because the mod is off.
        self.assertFalse(any(e["type"] == "delta" and "storm surges" in e.get("content", "")
                             for e in events))
        _, sent = FakeHandler.requests[-1]
        self.assertIn("not enabled", sent["messages"][-1]["content"])
        self.assertFalse(any((self.proposals.state_dir / "plans").glob("*.json")))

        # Enabled: internal tool added after skill allowlist restriction; plan hidden from output.
        self.make_profile(name="Plan Probe", model="fake", context=2048,
                          planning=True, tools=["search_vault"],
                          skills=["roleplay-scene"], system_prompt="Scene partner.")
        events = self.stream_chat({
            "profile_id": "plan-probe", "mode": "chat", "conversation_id": "conv-plan-1",
            "messages": [{"role": "user", "content": "PLAN_NEXT"}],
        })
        starts = [e for e in events if e["type"] == "start"]
        self.assertTrue(starts and starts[-1]["planning"] is True)
        deltas = "".join(e.get("content", "") for e in events if e["type"] == "delta")
        self.assertIn("storm surges", deltas)
        self.assertNotIn("Escalate the storm", deltas)
        self.assertNotIn("Who stole the key", deltas)
        self.assertFalse(any(e["type"] in ("plan", "planning") for e in events))
        _, sent = FakeHandler.requests[-1]
        tool_names = {t["function"]["name"] for t in sent["tools"]}
        self.assertIn("update_scene_plan", tool_names)
        self.assertIn("search_vault", tool_names)
        sys_text = sent["messages"][0]["content"]
        self.assertIn("# Private Planning Mod (hidden from user)", sys_text)
        self.assertIn("update_scene_plan", sys_text)
        self.assertIn("never mention", sys_text.lower())
        # The tool result confirmed hidden storage, not visible prose.
        self.assertTrue(any(m.get("role") == "tool" and "Private scene plan recorded" in m.get("content", "")
                            for m in sent["messages"]))
        plan_files = list((self.proposals.state_dir / "plans").glob("*.json"))
        self.assertEqual(len(plan_files), 1)
        self.assertFalse(any(self.vault.rglob("*.json")))

        # Same conversation id injects the stored plan on the next turn.
        events = self.stream_chat({
            "profile_id": "plan-probe", "mode": "chat", "conversation_id": "conv-plan-1",
            "messages": [
                {"role": "user", "content": "PLAN_NEXT"},
                {"role": "assistant", "content": "The storm surges against the shutters."},
                {"role": "user", "content": "What now?"},
            ],
        })
        _, sent = FakeHandler.requests[-1]
        sys_text = sent["messages"][0]["content"]
        self.assertIn("## Current Private Plan (do not reveal)", sys_text)
        self.assertIn("Escalate the storm", sys_text)
        self.assertIn("The lantern gutters", sys_text)
        self.assertIn("Who stole the key", sys_text)
        # A different conversation id starts clean.
        self.stream_chat({
            "profile_id": "plan-probe", "mode": "chat", "conversation_id": "conv-plan-2",
            "messages": [{"role": "user", "content": "hello"}],
        })
        _, sent = FakeHandler.requests[-1]
        sys_text = sent["messages"][0]["content"]
        self.assertNotIn("Escalate the storm", sys_text)
        self.assertIn("No plan recorded yet", sys_text)

    def test_character_import_api_json_and_png_and_export(self):
        card = {
            "spec": "chara_card_v2", "spec_version": "2.0",
            "data": {"name": "PNG Hero", "description": "A hero from a PNG", "personality": "Bold",
                     "scenario": "A gate", "first_mes": "Well met.", "tags": ["hero"]},
        }
        raw = make_png_with_card(card)
        st, prof = self.json_req("POST", "/api/characters/import", {
            "filename": "hero.png", "content_base64": base64.b64encode(raw).decode()})
        self.assertEqual(st, 201, prof)
        self.assertEqual(prof["kind"], "character")
        self.assertEqual(prof["model"], "compact")
        self.assertEqual(prof["card"]["first_message"], "Well met.")
        pid = prof["id"]
        st, exported = self.json_req("GET", f"/api/profiles/{pid}/export?format=json")
        self.assertEqual(st, 200)
        data = json.loads(exported["content"])
        self.assertEqual(data["spec"], "chara_card_v2")
        self.assertEqual(data["data"]["name"], "PNG Hero")
        self.assertEqual(data["data"]["first_mes"], "Well met.")
        st, md = self.json_req("GET", f"/api/profiles/{pid}/export?format=md")
        self.assertEqual(st, 200)
        self.assertIn("kind: character", md["content"])
        # JSON import too
        st, prof2 = self.json_req("POST", "/api/characters/import", {
            "filename": "hero.json",
            "content_base64": base64.b64encode(json.dumps(card).encode()).decode()})
        self.assertEqual(st, 201, prof2)
        self.assertEqual(prof2["card"]["first_message"], "Well met.")
        # invalid upload rejected
        st, _ = self.json_req("POST", "/api/characters/import", {
            "filename": "x.png", "content_base64": base64.b64encode(b"not a card").decode()})
        self.assertEqual(st, 400)

    def test_roleplay_seed_profile_and_manuscript_flow(self):
        # real seed profile through API config-ish validation: create manually from seed
        rp_text = (ROOT / "seed_profiles" / "roleplay-scene.md").read_text(encoding="utf-8")
        front, body = parse_profile_text(rp_text)
        self.assertEqual(front.get("model"), "compact")
        self.assertEqual(front.get("kind"), "character")
        # create API profile using same fields
        rp = self.make_profile(
            name="Roleplay Probe", model="compact", context=2048, kind="character",
            skills=["roleplay-scene"], tools=["search_vault", "read_file"],
            card={"first_message": "Greetings, {{user}}.", "scenario": "A quiet inn"})
        self.assertEqual(rp["kind"], "character")
        self.assertEqual(rp["card"]["first_message"], "Greetings, {{user}}.")
        st, listed = self.json_req("GET", "/api/profiles")
        row = next(p for p in listed["profiles"] if p["id"] == rp["id"])
        self.assertEqual(row["kind"], "character")
        self.assertEqual(row["first_message"], "Greetings, {{user}}.")

        # Manuscript Editor profile
        self.make_profile(name="Manuscript Probe", model="fake", context=2048,
                          kind="assistant", skills=["manuscript-editor"],
                          tools=["read_file", "propose_append"],
                          system_prompt="You are a careful editor.")
        passage = "The lanterns was lit. There was many shadows."
        # 1) review turn: read-only tools, original passage in system note, no proposal
        events = self.stream_chat({
            "profile_id": "manuscript-probe", "mode": "chat",
            "append_target": "draft.md",
            "messages": [{"role": "user", "content": passage}],
        })
        self.assertTrue(any(e.get("append_phase") == "review" for e in events if e["type"] == "start"))
        self.assertFalse(any(e["type"] == "proposal" for e in events))
        _, sent = FakeHandler.requests[-1]
        self.assertEqual({t["function"]["name"] for t in sent["tools"]}, {"read_file"})
        sys_text = sent["messages"][0]["content"]
        self.assertIn("draft.md", sys_text)
        self.assertIn(passage, sys_text)
        self.assertIn("Original passage (immutable)", sys_text)
        self.assertIn("manuscript-editor", sys_text.lower())
        self.assertEqual(sent["messages"][-1]["content"], passage)

        # 2a) decline edits / as-is: proposes original exactly unchanged
        st, file_before = 200, self.doc.read_bytes()
        messages = [
            {"role": "user", "content": passage},
            {"role": "assistant", "content": "There are a few spelling/grammar issues. Prepare edits or add as-is?"},
            {"role": "user", "content": "APPEND_ORIGINAL"},
        ]
        events = self.stream_chat({
            "profile_id": "manuscript-probe", "mode": "chat",
            "pending_append": {"target": "draft.md", "original_text": passage},
            "messages": messages,
        })
        props = [e["proposal"] for e in events if e["type"] == "proposal"]
        self.assertEqual(len(props), 1)
        self.assertEqual(props[0]["kind"], "append")
        self.assertEqual(props[0]["source"], "original")
        self.assertIn("+The lanterns was lit. There was many shadows.", props[0]["diff"])
        # nothing written until accept
        self.assertEqual(self.doc.read_bytes(), file_before)
        self.assertEqual(messages[0]["content"], passage)  # original chat message never mutated
        st, accepted = self.json_req("POST", f"/api/proposals/{props[0]['id']}/accept", {})
        self.assertEqual(st, 200, accepted)
        final = self.doc.read_text(encoding="utf-8")
        self.assertTrue(final.endswith("Existing paragraph.\n\n" + passage + "\n") or
                        final.endswith("Existing paragraph.\n\n" + passage), repr(final))
        # git commit created
        log = subprocess.run(["git", "-C", str(self.vault), "log", "-1", "--pretty=%s"],
                             capture_output=True, text=True).stdout
        self.assertIn("Thoth: append draft.md", log)

        # 2b) accept edits path: edited text appended, not original
        self.doc.write_text(DOC, encoding="utf-8")
        subprocess.run(["git", "-C", str(self.vault), "add", "-A"], capture_output=True)
        subprocess.run(["git", "-C", str(self.vault), "commit", "-qm", "reset doc"], capture_output=True)
        events = self.stream_chat({
            "profile_id": "manuscript-probe", "mode": "chat",
            "pending_append": {"target": "draft.md", "original_text": passage},
            "messages": [
                {"role": "user", "content": passage},
                {"role": "assistant", "content": "Ready?"},
                {"role": "user", "content": "APPEND_EDIT"},
            ],
        })
        prop = [e["proposal"] for e in events if e["type"] == "proposal"][0]
        self.assertEqual(prop["source"], "edited")
        self.assertIn("+Edited passage.", prop["diff"])
        st, _ = self.json_req("POST", f"/api/proposals/{prop['id']}/accept", {})
        self.assertEqual(st, 200)
        self.assertTrue(self.doc.read_text().endswith("Edited passage."))

        # 2c) cancel path: no proposal, file unchanged
        self.doc.write_text(DOC, encoding="utf-8")
        before = self.doc.read_bytes()
        events = self.stream_chat({
            "profile_id": "manuscript-probe", "mode": "chat",
            "pending_append": {"target": "draft.md", "original_text": passage},
            "messages": [
                {"role": "user", "content": passage},
                {"role": "assistant", "content": "Ready?"},
                {"role": "user", "content": "CANCEL_APPEND"},
            ],
        })
        self.assertFalse(any(e["type"] == "proposal" for e in events))
        self.assertEqual(self.doc.read_bytes(), before)

        # 2d) review turn cannot call write tools even if model attempts
        events = self.stream_chat({
            "profile_id": "manuscript-probe", "mode": "chat",
            "append_target": "draft.md",
            "messages": [{"role": "user", "content": "FLAG_TRY_WRITE"}],
        })
        self.assertFalse(any(e["type"] == "proposal" for e in events))
        self.assertEqual(self.doc.read_bytes(), before)

        # 2e) pending append restrict target to working document
        events = self.stream_chat({
            "profile_id": "manuscript-probe", "mode": "chat",
            "pending_append": {"target": "draft.md", "original_text": passage},
            "messages": [{"role": "user", "content": "APPEND_BADTARGET"}],
        })
        self.assertFalse(any(e["type"] == "proposal" for e in events))
        _, sent = FakeHandler.requests[-1]
        self.assertIn("must match the working document", sent["messages"][-1]["content"])

        # 2f) protected target rejected at review start
        st, err = self.json_req("POST", "/api/chat", {
            "profile_id": "manuscript-probe", "mode": "chat",
            "append_target": "00-system/profiles/draft.md",
            "messages": [{"role": "user", "content": "hi"}],
        })
        self.assertEqual(st, 400)
        # 2g) append revision check: file changes after proposal -> accept refuses
        events = self.stream_chat({
            "profile_id": "manuscript-probe", "mode": "chat",
            "pending_append": {"target": "draft.md", "original_text": passage},
            "messages": [{"role": "user", "content": "APPEND_EDIT"}],
        })
        prop = [e["proposal"] for e in events if e["type"] == "proposal"][0]
        self.doc.write_text(DOC + "\nSomeone edited this.\n", encoding="utf-8")
        changed = self.doc.read_bytes()
        st, err = self.json_req("POST", f"/api/proposals/{prop['id']}/accept", {})
        self.assertEqual(st, 400)
        self.assertIn("changed since", err.get("error", ""))
        self.assertEqual(self.doc.read_bytes(), changed)

    def test_edit_proposal_rejects_stale_revision_and_concurrent_accept(self):
        self.make_profile(name="Stale Probe")
        events = self.stream_chat({
            "profile_id": "stale-probe", "mode": "one_shot",
            "messages": [{"role": "user", "content": "TRY_WRITE"}],
        })
        prop = [e["proposal"] for e in events if e["type"] == "proposal"][0]
        # Change the file while keeping old_text unique; stale proposal must refuse.
        self.doc.write_text(DOC + "\nUnrelated edit.\n", encoding="utf-8")
        changed = self.doc.read_bytes()
        st, err = self.json_req("POST", f"/api/proposals/{prop['id']}/accept", {})
        self.assertEqual(st, 400)
        self.assertIn("changed since", err.get("error", ""))
        self.assertEqual(self.doc.read_bytes(), changed)
        # Concurrent accept of a new-file proposal: exactly one succeeds.
        import concurrent.futures
        new_prop = self.proposals.create("new_file", "race.md", content="# Race\n", reason="race")
        def accept_once(_):
            return self.json_req("POST", f"/api/proposals/{new_prop['id']}/accept", {})
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
            results = list(ex.map(accept_once, range(2)))
        codes = sorted(st for st, _ in results)
        self.assertEqual(codes, [200, 400], results)
        self.assertTrue((self.vault / "race.md").is_file())

    def test_log_export_button_api_and_no_agent_tool(self):
        self.make_profile(name="Scribe Probe")
        st, tools = self.json_req("GET", "/api/tools")
        self.assertEqual(st, 200)
        tool_ids = {t["id"] for t in tools["tools"]}
        self.assertTrue({"search_vault", "outline_file", "read_document", "propose_move",
                         "propose_delete", "propose_append", "request_build"} <= tool_ids)
        for forbidden in ("save_log", "export_log", "save_chat", "export_chat"):
            self.assertNotIn(forbidden, tool_ids)
        msgs = [
            {"role": "user", "content": "Hello there"},
            {"role": "assistant", "content": "General Kenobi."},
        ]
        st, res = self.json_req("POST", "/api/chat/export", {
            "profile_id": "scribe-probe", "mode": "chat", "messages": msgs})
        self.assertEqual(st, 200, res)
        self.assertTrue(res["ok"])
        self.assertRegex(res["path"], r"^sessions/\d{4}-\d{2}-\d{2}-scribe-probe-[a-z0-9-]+\.md$")
        p = self.vault / res["path"]
        self.assertTrue(p.is_file())
        text = p.read_text(encoding="utf-8")
        self.assertIn("title:", text)
        self.assertIn("profile: scribe-probe", text)
        self.assertIn("## User\n\nHello there", text)
        self.assertIn("## Assistant\n\nGeneral Kenobi.", text)
        self.assertTrue(res["commit"])
        log = subprocess.run(["git", "-C", str(self.vault), "log", "-1", "--pretty=%s"],
                             capture_output=True, text=True).stdout
        self.assertIn("save session log", log)
        # same day/title collision gets numeric suffix
        st, res2 = self.json_req("POST", "/api/chat/export", {
            "profile_id": "scribe-probe", "mode": "chat", "messages": msgs})
        self.assertEqual(st, 200)
        self.assertNotEqual(res["path"], res2["path"])
        self.assertRegex(res2["path"], r"-\d+\.md$")
        # nothing to save
        st, _ = self.json_req("POST", "/api/chat/export", {
            "profile_id": "scribe-probe", "mode": "chat", "messages": []})
        self.assertEqual(st, 400)

    def test_crlf_files_preserve_line_endings_on_edit_and_append(self):
        self.make_profile(name="Ops Probe")
        self.doc.write_bytes(b"# Draft\r\n\r\nFirst line.\r\nSecond line.\r\n")
        prop = self.proposals.create(
            "edit", "draft.md", old_text="First line.\nSecond line.",
            new_text="First line changed.\nSecond line.", reason="crlf edit")
        st, acc = self.json_req("POST", f"/api/proposals/{prop['id']}/accept", {})
        self.assertEqual(st, 200, acc)
        raw = self.doc.read_bytes()
        self.assertIn(b"First line changed.\r\nSecond line.\r\n", raw)
        self.assertNotIn(b"\r\r\n", raw)
        prop2 = self.proposals.create("append", "draft.md", text="Tail one.\nTail two.", reason="crlf append")
        st, acc = self.json_req("POST", f"/api/proposals/{prop2['id']}/accept", {})
        self.assertEqual(st, 200, acc)
        raw = self.doc.read_bytes()
        self.assertIn(b"Second line.\r\n\r\nTail one.\r\nTail two.", raw)
        self.assertNotIn(b"\r\r\n", raw)

    def test_propose_move_delete_and_append_accept_reject(self):
        self.make_profile(name="Ops Probe")
        # create append proposal directly through proposals store/API surface
        # via agent tool call
        events = self.stream_chat({
            "profile_id": "ops-probe", "mode": "one_shot",
            "messages": [{"role": "user", "content": "APPEND_EDIT"}],
        })
        prop = [e["proposal"] for e in events if e["type"] == "proposal"][0]
        self.assertEqual(prop["kind"], "append")
        st, rej = self.json_req("POST", f"/api/proposals/{prop['id']}/reject", {})
        self.assertEqual(st, 200)
        self.assertEqual(rej["proposal"]["status"], "rejected")
        self.assertEqual(self.doc.read_text(), DOC)
        # append protected target refused
        events = self.stream_chat({
            "profile_id": "ops-probe", "mode": "one_shot",
            "messages": [{"role": "user", "content": "APPEND_PROTECTED"}],
        })
        self.assertFalse(any(e["type"] == "proposal" for e in events))
        # move + delete via server proposals API
        st, moved = self.json_req("POST", "/api/proposals", {})
        self.assertIn(st, (404, 405))
        # direct create through proposal store and HTTP accept
        mv = self.proposals.create("move", "other.md", new_path="moved.md", reason="move test")
        st, acc = self.json_req("POST", f"/api/proposals/{mv['id']}/accept", {})
        self.assertEqual(st, 200, acc)
        self.assertTrue((self.vault / "moved.md").is_file())
        self.assertFalse(self.other.exists())
        dl = self.proposals.create("delete", "moved.md", reason="delete test")
        st, acc = self.json_req("POST", f"/api/proposals/{dl['id']}/accept", {})
        self.assertEqual(st, 200, acc)
        self.assertFalse((self.vault / "moved.md").exists())
        # draft protected from append via direct create
        with self.assertRaises(Exception):
            self.proposals.create("append", "00-system/protected.md", text="x")


if __name__ == "__main__":
    unittest.main()
