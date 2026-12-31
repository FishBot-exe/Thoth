"""Voice helpers: whisper.cpp transcription + local text-to-speech adapter."""
import base64
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path


class VoiceError(ValueError):
    pass


def _resolve_bin(value, fallback):
    raw = value or fallback
    if "/" in str(raw) or "\\" in str(raw):
        p = Path(raw).expanduser()
        return str(p) if p.is_file() else None
    return shutil.which(raw)


def clean_for_speech(text):
    t = str(text or "")
    t = re.sub(r"```[^\n]*\n.*?```", " ", t, flags=re.S)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"\[S\d+\]", "", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)
    t = re.sub(r"https?://\S+", " ", t)
    t = re.sub(r"^\s{0,3}#{1,6}\s*", "", t, flags=re.M)
    t = re.sub(r"^\s*[-*+]\s+", "", t, flags=re.M)
    t = re.sub(r"[*_#>`~|]+", " ", t)
    t = " ".join(t.split())
    return t.strip()


class VoiceService:
    def __init__(self, cfg):
        self.cfg = cfg
        self.enabled = str(cfg.get("voice_enabled", True)).lower() not in ("0", "false", "no", "off")
        self.whisper_bin = cfg.get("whisper_bin", "whisper-cli")
        self.whisper_model = Path(cfg.get("whisper_model", "~/src/whisper.cpp/models/ggml-base.en.bin")).expanduser()
        self.whisper_threads = int(cfg.get("whisper_threads", 4))
        self.ffmpeg_bin = cfg.get("ffmpeg_bin", "ffmpeg")
        self.tts_backend = str(cfg.get("tts_backend", "command")).strip().lower() or "command"
        self.tts_bin = cfg.get("tts_bin", "piper" if self.tts_backend == "piper" else "tts")
        self.piper_model = Path(cfg.get("piper_model", cfg.get("tts_model", ""))).expanduser() if (cfg.get("piper_model") or cfg.get("tts_model")) else None
        self.audio_player = cfg.get("audio_player", "")
        self.tts_stream = cfg.get("tts_stream", "MUSIC")
        try:
            self.tts_rate = float(cfg.get("tts_rate", 1.0))
        except (TypeError, ValueError):
            self.tts_rate = 1.0
        self.max_bytes = int(cfg.get("voice_max_bytes", 16_000_000))
        self.tmp_dir = Path(cfg.get("state_dir", "~/thoth/state")).expanduser() / "voice-tmp"

    def _which(self, value, fallback):
        return _resolve_bin(value, fallback)

    def status(self):
        whisper = self._which(self.whisper_bin, "whisper-cli")
        ffmpeg = self._which(self.ffmpeg_bin, "ffmpeg")
        tts = self._which(self.tts_bin, "piper" if self.tts_backend == "piper" else "tts")
        model_ok = self.whisper_model.is_file()
        tts_model_ok = True
        if self.tts_backend == "piper":
            tts_model_ok = bool(self.piper_model and self.piper_model.is_file())
        stt_ready = bool(whisper and ffmpeg and model_ok)
        tts_ready = bool(tts and tts_model_ok)
        ready = bool(self.enabled and stt_ready and tts_ready)
        return {
            "enabled": bool(self.enabled),
            "ready": ready,
            "stt_ready": bool(self.enabled and stt_ready),
            "tts_ready": bool(self.enabled and tts_ready),
            "whisper": whisper,
            "whisper_model": str(self.whisper_model),
            "model_exists": model_ok,
            "ffmpeg": ffmpeg,
            "tts": tts,
            "tts_backend": self.tts_backend,
            "tts_model": str(self.piper_model) if self.piper_model else "",
            "tts_stream": self.tts_stream,
            "error": None if ready else (
                "voice is disabled" if not self.enabled else
                ("voice: whisper-cli/ffmpeg/whisper model missing" if not (whisper and ffmpeg and model_ok)
                 else "voice: TTS tool or voice model missing")
            ),
        }

    def transcribe(self, audio_bytes, content_type=""):
        if not self.enabled:
            raise VoiceError("voice is disabled")
        if not audio_bytes:
            raise VoiceError("empty audio")
        if len(audio_bytes) > self.max_bytes:
            raise VoiceError("audio recording is too large")
        st = self.status()
        if not st.get("stt_ready"):
            raise VoiceError("voice input tools unavailable: whisper-cli/ffmpeg/whisper model missing")
        ctype = (content_type or "").split(";")[0].strip().lower()
        ext = {
            "audio/webm": ".webm", "video/webm": ".webm", "audio/ogg": ".ogg",
            "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/wave": ".wav",
            "audio/mp4": ".m4a", "audio/m4a": ".m4a", "audio/x-m4a": ".m4a",
            "audio/mpeg": ".mp3",
        }.get(ctype, ".webm")
        self.tmp_dir.mkdir(parents=True, exist_ok=True)
        t0 = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="voice-", dir=str(self.tmp_dir)) as td:
            tmp = Path(td)
            src = tmp / f"input{ext}"
            wav = tmp / "converted.wav"
            prefix = tmp / "out"
            src.write_bytes(audio_bytes)
            conv = subprocess.run(
                [st["ffmpeg"], "-y", "-loglevel", "error", "-i", str(src),
                 "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(wav)],
                capture_output=True, text=True, timeout=60,
            )
            if conv.returncode != 0 or not wav.is_file():
                tail = (conv.stderr or conv.stdout or "").strip()[-300:]
                raise VoiceError(f"could not convert audio: {tail or 'ffmpeg failed'}")
            cmd = [
                st["whisper"], "-m", str(self.whisper_model), "-f", str(wav),
                "-nt", "-otxt", "-np", "-t", str(self.whisper_threads),
                "-of", str(prefix),
            ]
            try:
                res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            except subprocess.TimeoutExpired:
                raise VoiceError("transcription timed out")
            out_txt = prefix.with_suffix(".txt")
            if res.returncode != 0 or not out_txt.is_file():
                tail = (res.stderr or res.stdout or "").strip()[-300:]
                raise VoiceError(f"transcription failed: {tail or 'whisper-cli error'}")
            text = " ".join(out_txt.read_text(encoding="utf-8", errors="replace").split()).strip()
            return {"ok": True, "text": text, "seconds": round(time.monotonic() - t0, 2)}

    def speak(self, text):
        if not self.enabled:
            raise VoiceError("voice is disabled")
        spoken = clean_for_speech(text)
        if not spoken:
            return {"ok": True, "spoken": False, "chars": 0, "elapsed_s": 0.0}
        if len(spoken) > 3500:
            spoken = spoken[:3500].rsplit(" ", 1)[0] + "…"
        st = self.status()
        if not st.get("tts_ready"):
            raise VoiceError("voice output tools unavailable: TTS tool or voice model missing")
        timeout = min(240, max(30, int(len(spoken) / 8) + 30))
        t0 = time.monotonic()
        if self.tts_backend == "piper":
            self._speak_piper(spoken, st, timeout)
        else:
            cmd = [st["tts"], "-s", self.tts_stream, "-r", str(self.tts_rate)]
            try:
                # pass text on stdin so leading dashes/options are never misread by the TTS tool
                res = subprocess.run(cmd, input=spoken, capture_output=True, text=True,
                                     encoding="utf-8", errors="replace", timeout=timeout)
            except subprocess.TimeoutExpired:
                raise VoiceError("text-to-speech timed out")
            if res.returncode != 0:
                tail = (res.stderr or res.stdout or "").strip()[-300:]
                raise VoiceError(f"TTS failed: {tail or 'tts error'}")
        return {"ok": True, "spoken": True, "chars": len(spoken),
                "elapsed_s": round(time.monotonic() - t0, 2)}

    def _speak_piper(self, spoken, st, timeout):
        import sys
        self.tmp_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="tts-", dir=str(self.tmp_dir)) as td:
            wav = Path(td) / "speech.wav"
            try:
                res = subprocess.run(
                    [st["tts"], "--model", st["tts_model"], "--output_file", str(wav)],
                    input=spoken, capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=timeout,
                )
            except subprocess.TimeoutExpired:
                raise VoiceError("text-to-speech timed out")
            if res.returncode != 0 or not wav.is_file():
                tail = (res.stderr or res.stdout or "").strip()[-300:]
                raise VoiceError(f"Piper TTS failed: {tail or 'piper error'}")
            player = None
            if self.audio_player:
                player = self.audio_player.split()
            elif sys.platform == "darwin":
                player = [shutil.which("afplay") or "afplay"]
            elif sys.platform == "win32":
                encoded = base64.b64encode(str(wav).encode("utf-8")).decode("ascii")
                script = ("$p=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"
                          + encoded + "')); (New-Object Media.SoundPlayer $p).PlaySync()")
                player = ["powershell", "-NoProfile", "-Command", script]
            else:
                ffplay = shutil.which("ffplay")
                if ffplay:
                    player = [ffplay, "-nodisp", "-autoexit", "-loglevel", "quiet"]
                else:
                    paplay = shutil.which("paplay") or shutil.which("aplay")
                    if paplay:
                        player = [paplay]
            if not player:
                raise VoiceError("no audio player found for Piper output (install ffplay or set audio_player)")
            try:
                play = subprocess.run(player + [str(wav)], capture_output=True, text=True,
                                      encoding="utf-8", errors="replace", timeout=timeout)
            except subprocess.TimeoutExpired:
                raise VoiceError("audio playback timed out")
            if play.returncode != 0:
                tail = (play.stderr or play.stdout or "").strip()[-300:]
                raise VoiceError(f"audio playback failed: {tail}")
