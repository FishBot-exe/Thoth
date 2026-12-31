import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

from server.voice import VoiceError, VoiceService, clean_for_speech


def make_script(path, body):
    path.write_text("#!/usr/bin/env python3\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


@unittest.skipIf(sys.platform == "win32", "fake shell-script voice fixtures are POSIX-only")
class VoiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.state = base / "state"
        self.model = base / "ggml-base.en.bin"
        self.model.write_bytes(b"fake-model")
        self.ffmpeg = base / "fake-ffmpeg"
        self.whisper = base / "fake-whisper"
        self.tts = base / "fake-tts"
        self.tts_log = base / "tts.txt"
        self.whisper_log = base / "whisper.txt"
        self.ffmpeg_log = base / "ffmpeg.txt"
        make_script(self.ffmpeg, f"""
import sys
from pathlib import Path
Path({str(self.ffmpeg_log)!r}).write_text(" ".join(sys.argv[1:]))
out = Path(sys.argv[-1])
out.write_bytes(b"RIFF" + b"0" * 100)
""")
        make_script(self.whisper, f"""
import sys
from pathlib import Path
args = sys.argv[1:]
Path({str(self.whisper_log)!r}).write_text(" ".join(args))
of = args[args.index("-of") + 1]
Path(of + ".txt").write_text("  hello from the fake whisper  \\n")
""")
        make_script(self.tts, f"""
import sys
from pathlib import Path
data = sys.stdin.read()
Path({str(self.tts_log)!r}).write_text(data + "\\nARGS:" + " ".join(sys.argv[1:]))
""")
        self.cfg = {
            "state_dir": str(self.state),
            "voice_enabled": True,
            "whisper_bin": str(self.whisper),
            "whisper_model": str(self.model),
            "whisper_threads": 4,
            "ffmpeg_bin": str(self.ffmpeg),
            "tts_bin": str(self.tts),
            "tts_stream": "MUSIC",
            "tts_rate": 1.1,
            "voice_max_bytes": 100000,
        }
        self.voice = VoiceService(self.cfg)

    def tearDown(self):
        self.tmp.cleanup()

    def test_status_ready(self):
        st = self.voice.status()
        self.assertTrue(st["enabled"])
        self.assertTrue(st["ready"])
        self.assertTrue(st["model_exists"])
        self.assertIsNone(st["error"])

    def test_transcribe_runs_ffmpeg_and_whisper(self):
        res = self.voice.transcribe(b"fake-webm-audio", "audio/webm;codecs=opus")
        self.assertTrue(res["ok"])
        self.assertEqual(res["text"], "hello from the fake whisper")
        ff = self.ffmpeg_log.read_text()
        self.assertIn("-ar 16000", ff)
        self.assertIn("-ac 1", ff)
        self.assertTrue(ff.rstrip().endswith("converted.wav"))
        wh = self.whisper_log.read_text()
        self.assertIn("-nt -otxt -np", wh)
        self.assertIn("-m " + str(self.model), wh)
        self.assertIn("-t 4", wh)

    def test_transcribe_errors(self):
        with self.assertRaises(VoiceError):
            self.voice.transcribe(b"", "audio/webm")
        with self.assertRaises(VoiceError):
            self.voice.transcribe(b"x" * 200000, "audio/webm")
        self.cfg["whisper_model"] = str(self.model.parent / "missing.bin")
        v = VoiceService(self.cfg)
        self.assertFalse(v.status()["ready"])
        with self.assertRaises(VoiceError):
            v.transcribe(b"x", "audio/webm")
        self.cfg["voice_enabled"] = False
        v2 = VoiceService(self.cfg)
        self.assertFalse(v2.status()["enabled"])
        with self.assertRaises(VoiceError):
            v2.speak("hello")

    def test_speak_cleans_text_and_passes_via_stdin(self):
        res = self.voice.speak("## Heading\n\nSee [S1] **bold** and `code` for more. https://x.test")
        self.assertTrue(res["ok"])
        self.assertTrue(res["spoken"])
        log = self.tts_log.read_text()
        text, args = log.rsplit("\nARGS:", 1)
        self.assertEqual(text, "Heading See bold and code for more.")
        self.assertIn("-s MUSIC", args)
        self.assertIn("-r 1.1", args)
        self.assertNotIn("https://", text)
        self.assertNotIn("[S1]", text)
        self.assertFalse(self.voice.speak("   " )["spoken"])

    def test_clean_for_speech(self):
        self.assertEqual(clean_for_speech("Use **this** [S2] `thing`\n- item"), "Use this thing item")


if __name__ == "__main__":
    unittest.main()
