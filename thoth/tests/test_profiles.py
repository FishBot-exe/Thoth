import tempfile
import unittest
from pathlib import Path

from server.profiles import (
    ProfileError, ProfileStore, parse_profile_text, render_profile_text, validate_profile,
)


class ProfileFormatTests(unittest.TestCase):
    def test_roundtrip(self):
        prof = {
            "name": "Writer", "description": "Main: prose & edits",
            "model": "abl", "temperature": 0.7, "top_p": 0.9,
            "max_tokens": 1200, "context": 16384, "enable_thinking": False,
            "body": "You are a careful assistant.\nUse exact facts.\n",
        }
        text = render_profile_text(prof)
        front, body = parse_profile_text(text)
        self.assertEqual(front["name"], "Writer")
        self.assertEqual(front["description"], "Main: prose & edits")
        self.assertEqual(front["model"], "abl")
        self.assertEqual(front["temperature"], 0.7)
        self.assertIs(front["enable_thinking"], False)
        self.assertEqual(body, "You are a careful assistant.\nUse exact facts.\n")

    def test_quoted_strings_and_unknown_keys(self):
        text = '---\nname: "A: B"\nmodel: m\ncustom: 42\n---\nBody\n'
        front, body = parse_profile_text(text)
        self.assertEqual(front["name"], "A: B")
        self.assertEqual(front["custom"], 42)
        self.assertEqual(body, "Body\n")


class ProfileStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "profiles"
        self.cfg = {
            "profiles_dir": str(self.dir),
            "default_profile": "writer",
            "seed_profiles_dir": "",
            "models": {
                "abl": {"label": "Abl", "file": "abl.gguf", "context": 16384},
                "aligned": {"label": "Aligned", "file": "aligned.gguf", "context": 16384},
            },
        }
        self.store = ProfileStore(self.cfg)

    def tearDown(self):
        self.tmp.cleanup()

    def test_create_list_update_delete(self):
        p = self.store.create({
            "name": "Writer", "description": "d", "model": "abl",
            "temperature": 0.7, "top_p": 0.9, "max_tokens": 1200,
            "context": 16384, "enable_thinking": False, "body": "Prompt.\n",
        })
        self.assertEqual(p["id"], "writer")
        self.assertTrue((self.dir / "writer.md").is_file())
        self.assertEqual([x["id"] for x in self.store.list()], ["writer"])
        # duplicate name gets a suffix
        p2 = self.store.create({"name": "Writer", "model": "aligned"})
        self.assertEqual(p2["id"], "writer-2")
        # update preserves unspecified fields
        u = self.store.update("writer", {"temperature": 0.2, "body": "New prompt"})
        self.assertEqual(u["temperature"], 0.2)
        self.assertEqual(u["model"], "abl")
        self.assertEqual(u["body"].strip(), "New prompt")
        # delete one; deleting last is refused
        self.store.delete("writer-2")
        with self.assertRaises(ProfileError):
            self.store.delete("writer")

    def test_validation(self):
        with self.assertRaises(ProfileError):
            self.store.create({"name": "x", "model": "nope"})
        with self.assertRaises(ProfileError):
            self.store.create({"name": "", "model": "abl"})
        with self.assertRaises(ProfileError):
            validate_profile({"name": "x", "model": "abl", "temperature": 5}, self.cfg)
        with self.assertRaises(ProfileError):
            self.store.get("../etc/passwd")
        with self.assertRaises(ProfileError):
            self.store.get("Bad ID")
        with self.assertRaises(FileNotFoundError):
            self.store.get("missing")

    def test_manual_edit_parsed(self):
        (self.dir / "hand.md").write_text(
            "---\nname: Hand Edited\nmodel: aligned\ntemperature: 0.3\n---\nHello\n"
        )
        p = self.store.get("hand")
        self.assertEqual(p["name"], "Hand Edited")
        self.assertEqual(p["temperature"], 0.3)
        self.assertEqual(p["body"].strip(), "Hello")
        # defaults fill missing keys
        self.assertEqual(p["max_tokens"], 1200)
        self.assertFalse(p["enable_thinking"])


if __name__ == "__main__":
    unittest.main()
