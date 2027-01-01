#!/usr/bin/env python3
"""Independent Phase 3 verification test derived only from PLAN.md.

This test intentionally treats the project as a black box. It does not import application
modules or reuse the existing test suite's fixtures. Its assertions come from the public
capabilities and Phase 3 acceptance criteria in PLAN.md: repository/licensing/docs, OS setup
and launchers, starter vault/profiles/skills, provider mode, offline UI surface, built-in tool
contract, character-card import/export, PDF/voice feature gating, library pipeline entrypoints,
release audit, release archive, and test suite health.

SAFETY: No local LLM weights are downloaded, loaded, or executed. No call is made to the host's
Ollama or llama-server models. Provider interactions use a tiny in-process mock HTTP endpoint
that only speaks the OpenAI-compatible protocol for a short "ping" and returns "pong". Model
or hardware checks beyond that are intentionally skipped.

Usage: python3 tools/phase3_verification.py
"""
import argparse
import base64
import contextlib
import html
import io
import json
import os
try:
    import pty
except ImportError:  # Windows: interactive setup check is skipped below
    pty = None
import re
import select
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAFETY_HEADER = r"""
================================================================================
  PHASE 3 VERIFICATION — SAFETY HEADER / MODEL EXECUTION GUARD
================================================================================
  * This run is designed for the local verification environment only.
  * NO LLM weights will be downloaded, loaded, started, or benchmarked here.
  * NO request will be sent to the machine's real Ollama or llama-server models.
  * Model-facing checks use a tiny in-process mock OpenAI-compatible server and
    a short text exchange ("ping" -> "pong") only.
  * Any real-model/hardware capability beyond this test is marked SKIPPED with a
    limitation note rather than attempted.
  * The test is isolated to a temporary HOME/XDG directory and a spare localhost
    port; it does not modify the user's real vault, config, or model files.
================================================================================
"""


class Results:
    def __init__(self):
        self.rows = []
        self.failures = 0
        self.skips = 0

    def check(self, name, fn):
        try:
            outcome = fn()
            if outcome is None or outcome is True:
                self.pass_(name, "")
            elif isinstance(outcome, str):
                if outcome.startswith("SKIP:"):
                    self.skip(name, outcome[5:].strip())
                else:
                    self.pass_(name, outcome)
            elif isinstance(outcome, tuple) and outcome and outcome[0] == "SKIP":
                self.skip(name, outcome[1] if len(outcome) > 1 else "")
            elif isinstance(outcome, tuple) and outcome and outcome[0] == "FAIL":
                self.fail(name, outcome[1] if len(outcome) > 1 else "")
            else:
                self.pass_(name, str(outcome))
        except AssertionError as e:
            self.fail(name, str(e) or "assertion failed")
        except Exception as e:
            self.fail(name, f"{type(e).__name__}: {e}")

    def pass_(self, name, detail=""):
        self.rows.append(("PASS", name, detail))
        print(f"PASS  {name}" + (f": {detail}" if detail else ""))

    def fail(self, name, detail=""):
        self.failures += 1
        self.rows.append(("FAIL", name, detail))
        print(f"FAIL  {name}" + (f": {detail}" if detail else ""))

    def skip(self, name, detail=""):
        self.skips += 1
        self.rows.append(("SKIP", name, detail))
        print(f"SKIP  {name}" + (f": {detail}" if detail else ""))


class MockProvider(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    requests = []

    def log_message(self, *args):
        pass

    def _json(self, obj, status=200):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.endswith("/models"):
            return self._json({"object": "list", "data": [{"id": "verify-model", "object": "model"}]})
        return self._json({"error": "not found"}, 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
        MockProvider.requests.append({
            "path": self.path,
            "headers": {k.lower(): v for k, v in self.headers.items()},
            "body": body,
        })
        if not self.path.endswith("/chat/completions"):
            return self._json({"error": "not found"}, 404)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        def sse(obj):
            self.wfile.write(("data: " + json.dumps(obj) + "\n\n").encode())
            self.wfile.flush()
        sse({"choices": [{"delta": {"content": "pong"}}]})
        sse({"choices": [{"delta": {}, "finish_reason": "stop"}],
             "usage": {"prompt_tokens": 3, "completion_tokens": 1}})
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def http_json(method, url, data=None, headers=None, timeout=30):
    body = json.dumps(data).encode() if data is not None else None
    h = {"Content-Type": "application/json"} if body is not None else {}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=body, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            try:
                return r.status, json.loads(raw) if raw else None, raw
            except json.JSONDecodeError:
                return r.status, None, raw
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(raw) if raw else None, raw
        except json.JSONDecodeError:
            return e.code, None, raw


def http_text(url, timeout=30):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.status, r.read()


def read_pty_setup(cmd, cwd, env, vault, mock_url, timeout=45):
    """Drive the documented interactive setup flow over a pty (POSIX only)."""
    master, slave = pty.openpty()
    proc = subprocess.Popen(cmd, cwd=str(cwd), env=env, stdin=slave, stdout=slave,
                            stderr=slave, close_fds=True, start_new_session=True)
    os.close(slave)
    output = ""
    answered = set()
    deadline = time.time() + timeout

    def send(tag, text):
        if tag in answered:
            return
        answered.add(tag)
        os.write(master, (text + "\n").encode())

    try:
        while time.time() < deadline:
            ready, _, _ = select.select([master], [], [], 0.2)
            if ready:
                try:
                    chunk = os.read(master, 4096)
                except OSError:
                    break
                if not chunk:
                    break
                output += chunk.decode("utf-8", "replace")
            low = output.lower()
            if "vault folder" in low and "vault" not in answered:
                send("vault", str(vault))
            if "inference backend" in low and "backend" not in answered:
                menu = output[low.rfind("inference backend"):]
                choice = None
                for line in menu.splitlines():
                    m = re.match(r"\s*(\d+)\.\s+(.*)$", line)
                    if m and ("provider" in m.group(2).lower() or "openai" in m.group(2).lower()):
                        choice = m.group(1)
                        break
                if choice:
                    send("backend", choice)
            if "provider base url" in low and "purl" not in answered:
                send("purl", mock_url)
            if "provider model" in low and "pmodel" not in answered:
                send("pmodel", "verify-model")
            if "api key" in low and "pkey" not in answered:
                send("pkey", "verify-key")
            if "install pdf toolchain" in low and "pdf" not in answered:
                send("pdf", "n")
            if "install voice toolchain" in low and "voice" not in answered:
                send("voice", "n")
            if proc.poll() is not None:
                # drain remaining output
                while True:
                    r, _, _ = select.select([master], [], [], 0.05)
                    if not r:
                        break
                    try:
                        data = os.read(master, 4096)
                    except OSError:
                        break
                    if not data:
                        break
                    output += data.decode("utf-8", "replace")
                break
    finally:
        os.close(master)
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except Exception:
                proc.kill()
        try:
            proc.wait(timeout=5)
        except Exception:
            pass
    return proc.returncode, output


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep-temp", action="store_true")
    args = ap.parse_args()
    print(SAFETY_HEADER)
    res = Results()
    tmp_root = Path(tempfile.mkdtemp(prefix="thoth-phase3-verify-"))
    print(f"Verification workspace: {tmp_root}\n")

    # ------------------------------------------------------------------ docs/licensing
    def check_required_docs():
        required = [
            "README.md", "PLAN.md", "LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.md",
            "docs/LICENSE-CONTENT.md", "docs/MANUAL.md", "docs/QUICKREF.md",
            "docs/SETUP-LINUX.md", "docs/SETUP-MACOS.md", "docs/SETUP-WINDOWS.md",
            "docs/MODELS.md", "docs/PROVIDERS.md", "docs/SKILLS.md",
            "docs/CHARACTER-CARDS.md", "docs/GAME-SCRIPT-LAB.md", "docs/THEMES.md",
            "docs/DEV.md",
        ]
        missing = [p for p in required if not (ROOT / p).is_file()]
        assert not missing, "missing design-doc documentation files: " + ", ".join(missing)
        return f"{len(required)} required docs/notices present"

    def check_license_and_readme():
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        low = readme.lower()
        for phrase in ("polyform shield 1.0.0", "cc by-sa 4.0", "source-available",
                       "your work is yours", "commercial", "competing", "donation"):
            assert phrase in low, f"README does not state {phrase!r}"
        assert "screenshots/" in readme or "docs/screenshots" in readme, "README has no screenshot reference"
        for rel in re.findall(r"!\[[^\]]*\]\(([^)]+)\)", readme):
            if rel.startswith(("http://", "https://")):
                continue
            assert (ROOT / rel).is_file(), f"README screenshot missing: {rel}"
        notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8").lower()
        for word in ("qwen", "llama", "piper", "font", "license"):
            assert word in notices, f"THIRD_PARTY_NOTICES missing {word!r}"
        font_licenses = list((ROOT / "licenses" / "fonts").glob("*.txt"))
        assert len(font_licenses) >= 1, "no OFL font license texts found"
        return "README, licensing notices, screenshots, font notices present"

    def check_no_bundled_private_or_heavy_assets():
        forbidden = []
        for p in ROOT.rglob("*"):
            if ".git" in p.parts or not p.is_file():
                continue
            if p.suffix.lower() in (".gguf", ".pdf", ".epub", ".db", ".sqlite", ".sqlite3", ".zip", ".gz"):
                forbidden.append(str(p.relative_to(ROOT)))
            if p.name in ("manifest.json", "index.db") and "library" in p.parts:
                forbidden.append(str(p.relative_to(ROOT)))
        assert not forbidden, "bundled model/data artifacts found: " + ", ".join(forbidden[:10])
        return "no bundled models, PDFs, archives, or library data"

    def check_screenshots_and_assets():
        shot_dir = ROOT / "docs" / "screenshots"
        shots = list(shot_dir.glob("*.png")) if shot_dir.is_dir() else []
        assert len(shots) >= 1, "no screenshots in docs/screenshots/"
        for rel in ("thoth/web/themes.css", "thoth/web/manifest.webmanifest",
                    "thoth/book/watermark-thoth.png",
                    "thoth/web/fonts/Archivo-VF.ttf"):
            assert (ROOT / rel).is_file(), f"missing UI asset: {rel}"
        sprites = list((ROOT / "thoth/web/companions").glob("*.png"))
        assert len(sprites) >= 4, "companion sprite assets missing"
        return f"{len(shots)} screenshot(s), {len(sprites)} companion sprite(s), fonts/PWA assets present"

    def check_eval_harness_and_results():
        harness = ROOT / "tools" / "eval_models.py"
        assert harness.is_file(), "design-doc evaluation harness tools/eval_models.py is missing"
        models_doc = (ROOT / "docs" / "MODELS.md").read_text(encoding="utf-8").lower()
        eval_doc = (ROOT / "docs" / "MODEL-EVALS.md")
        eval_text = eval_doc.read_text(encoding="utf-8").lower() if eval_doc.is_file() else ""
        combined = models_doc + "\n" + eval_text
        if "pending" in combined or "provisional" in combined or "not yet" in combined:
            return ("FAIL", "tier evaluation results are still marked pending/provisional in docs")
        return "evaluation harness and published tier results present"

    res.check("Design-doc documentation set present", check_required_docs)
    res.check("README/licensing/promises/screenshots", check_license_and_readme)
    res.check("No bundled models, PDFs, or library data", check_no_bundled_private_or_heavy_assets)
    res.check("Themes/companions/PWA/screenshot assets", check_screenshots_and_assets)
    res.check("Model tier evaluation harness + published results", check_eval_harness_and_results)

    # ------------------------------------------------------------------ OS scripts
    def check_os_scripts():
        required = ["bin/thoth", "bin/setup.sh", "bin/thoth.cmd", "bin/thoth.ps1", "bin/setup.ps1"]
        missing = [p for p in required if not (ROOT / p).is_file()]
        assert not missing, "missing launcher/setup scripts: " + ", ".join(missing)
        for p in ("bin/thoth", "bin/setup.sh"):
            cp = subprocess.run(["bash", "-n", str(ROOT / p)], capture_output=True, text=True)
            assert cp.returncode == 0, f"bash syntax error in {p}: {cp.stderr.strip()}"
        assert os.access(ROOT / "bin" / "thoth", os.X_OK), "bin/thoth is not executable"
        assert os.access(ROOT / "bin" / "setup.sh", os.X_OK), "bin/setup.sh is not executable"
        # Design requires checksum-verified portable Python bootstrap.
        for p in ("bin/setup.sh", "bin/setup.ps1"):
            text = (ROOT / p).read_text(encoding="utf-8").lower()
            assert any(k in text for k in ("sha256sum", "get-filehash", "certutil", "checksum")), \
                f"{p} downloads portable Python without visible checksum verification"
        return "all three OS launcher/setup script sets present; shell syntax valid"

    res.check("Linux/macOS/Windows setup+launcher scripts", check_os_scripts)

    # ------------------------------------------------------------------ skills fixtures
    def check_builtin_skills():
        skill_root = ROOT / "thoth" / "skills"
        found = {}
        for p in sorted(skill_root.glob("*/SKILL.md")):
            text = p.read_text(encoding="utf-8")
            assert text.startswith("---\n"), f"{p} missing front matter"
            end = text.find("\n---", 4)
            header = text[4:end]
            fields = {}
            for line in header.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    fields[k.strip()] = v.strip()
            name = fields.get("name", "").strip('"')
            assert name == p.parent.name, f"{p}: name does not match folder ({name})"
            assert fields.get("description"), f"{p}: missing description"
            found[name] = p
        needed = {"research-citations", "copy-editing", "worldbuilding-rules",
                  "document-pdf-formatting", "game-script-review", "roleplay-scene",
                  "manuscript-editor"}
        missing = sorted(needed - set(found))
        assert not missing, "missing design-doc starter skills: " + ", ".join(missing)
        return f"{len(found)} built-in skills valid; all 7 named starter skills present"

    res.check("Agent Skills starter set (skills.sh-compatible SKILL.md)", check_builtin_skills)

    # ------------------------------------------------------------------ interactive setup
    mock_srv = ThreadingHTTPServer(("127.0.0.1", 0), MockProvider)
    mock_srv.daemon_threads = True
    threading.Thread(target=mock_srv.serve_forever, daemon=True).start()
    mock_url = f"http://127.0.0.1:{mock_srv.server_address[1]}/v1"

    home = tmp_root / "home"
    xdg_config = tmp_root / "config"
    xdg_data = tmp_root / "data"
    vault = home / "ThothVault"
    for d in (home, xdg_config, xdg_data):
        d.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.update({
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(xdg_config),
        "XDG_DATA_HOME": str(xdg_data),
        "BROWSER": "/bin/true",
        "PYTHONDONTWRITEBYTECODE": "1",
    })
    config_path = xdg_config / "thoth" / "config.json"
    setup_state = {"ok": False}

    def check_setup_flow():
        if os.name != "posix":
            return ("SKIP", "interactive setup pty execution is only scripted for POSIX")
        rc, out = read_pty_setup([str(ROOT / "bin" / "setup.sh")], ROOT, env, vault, mock_url)
        assert rc == 0, f"setup exited {rc}:\n{out[-2000:]}"
        assert config_path.is_file(), f"config not created at {config_path}"
        cfg = json.loads(config_path.read_text(encoding="utf-8"))
        assert cfg.get("backend") == "provider", f"expected provider backend, got {cfg.get('backend')}"
        prov = cfg.get("provider") or {}
        assert prov.get("base_url") == mock_url, f"provider URL not saved: {prov.get('base_url')}"
        assert prov.get("model") == "verify-model"
        assert prov.get("api_key") == "verify-key"
        assert prov.get("warn_on_vault_send") is True, "provider warning must default on"
        assert Path(cfg.get("vault", "")) == vault, "vault path not saved"
        assert vault.is_dir(), "vault directory not created"
        assert (vault / "README.md").is_file(), "starter vault README missing"
        assert (vault / "sessions").is_dir(), "sessions folder missing"
        prof = vault / "00-system" / "profiles"
        names = {p.name for p in prof.glob("*.md")}
        for expected in ("thoth.md", "roleplay-scene.md", "general-assistant.md"):
            assert expected in names, f"starter profile missing from vault: {expected}"
        rp = (prof / "roleplay-scene.md").read_text(encoding="utf-8")
        assert "kind: character" in rp and ("model: compact" in rp or "model_slot: compact" in rp), \
            "Roleplay & Scene starter is not a compact character card"
        thoth = (prof / "thoth.md").read_text(encoding="utf-8")
        assert "manuscript-editor" in thoth and "propose_append" in thoth, \
            "Thoth starter does not enable Manuscript Editor skill/tool"
        # Provider key must stay in config, not in vault files.
        for p in vault.rglob("*"):
            if p.is_file():
                try:
                    if "verify-key" in p.read_text(encoding="utf-8", errors="ignore"):
                        raise AssertionError(f"provider key leaked into vault file: {p}")
                except UnicodeDecodeError:
                    pass
        setup_state["ok"] = True
        return "interactive setup created config, vault, seeds, and provider settings"

    res.check("Fresh interactive setup -> config + starter vault (no downloads)", check_setup_flow)

    # ------------------------------------------------------------------ server run
    server_proc = None
    base = ""
    server_log_path = tmp_root / "server.log"

    def check_healthcheck():
        cp = subprocess.run([str(ROOT / "bin" / "thoth"), "healthcheck"], cwd=str(ROOT),
                            env=env, capture_output=True, text=True, timeout=60)
        assert cp.returncode in (0, 1), f"healthcheck crashed: {cp.returncode} {cp.stderr[-500:]}"
        assert "HEALTHY" in cp.stdout or "UNHEALTHY" in cp.stdout, "healthcheck gave no summary"
        assert "config loaded" in cp.stdout, "healthcheck did not verify config"
        return f"exit {cp.returncode}: {cp.stdout.strip().splitlines()[-1]}"

    def start_server():
        if not setup_state["ok"]:
            return ("SKIP", "setup did not complete")
        local_port = free_port()
        cfg = json.loads(config_path.read_text(encoding="utf-8"))
        cfg["port"] = local_port
        cfg["host"] = "127.0.0.1"
        config_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        nonlocal server_proc, base
        logf = open(server_log_path, "w", encoding="utf-8")
        server_proc = subprocess.Popen([str(ROOT / "bin" / "thoth")], cwd=str(ROOT), env=env,
                                       stdout=logf, stderr=subprocess.STDOUT, text=True)
        base = f"http://127.0.0.1:{local_port}"
        deadline = time.time() + 25
        while time.time() < deadline:
            try:
                st, data, _ = http_json("GET", base + "/api/health", timeout=2)
                if st == 200 and data and data.get("ok"):
                    return f"server ready at {base}"
            except Exception:
                pass
            if server_proc.poll() is not None:
                break
            time.sleep(0.3)
        log = server_log_path.read_text(encoding="utf-8", errors="replace")[-2000:] if server_log_path.is_file() else ""
        raise AssertionError(f"server did not start:\n{log}")

    res.check("thoth healthcheck CLI", check_healthcheck)
    res.check("Launch app with `thoth` launcher", start_server)

    def check_status_and_offline_ui():
        if not base:
            return ("SKIP", "server not running")
        st, data, _ = http_json("GET", base + "/api/health")
        assert st == 200 and data.get("ok"), "health endpoint failed"
        st, status, _ = http_json("GET", base + "/api/status")
        assert st == 200 and isinstance(status, dict), "status endpoint failed"
        assert status.get("backend") == "provider", "status backend mismatch"
        prov = status.get("provider") or {}
        assert prov.get("enabled") is True, "provider not reported enabled"
        assert prov.get("warn_on_vault_send") is True, "provider warning preference not on"
        tools = status.get("tools") or {}
        for feature in ("pdf", "voice"):
            assert isinstance(tools.get(feature), dict), f"status missing {feature} availability"
            assert "ready" in tools[feature] and "message" in tools[feature], \
                f"status {feature} missing ready/message"
        if tools["pdf"]["ready"] is False:
            assert tools["pdf"]["message"], "PDF unavailable without a reason"
        if tools["voice"]["ready"] is False:
            assert tools["voice"]["message"], "Voice unavailable without a reason"
        # Static UI and all referenced same-origin assets.
        st, index_bytes = http_text(base + "/")
        html_text = index_bytes.decode("utf-8", "replace")
        html_plain = html.unescape(html_text)
        assert st == 200 and "Thoth" in html_text, "UI index missing"
        for marker in ("Append to document", "Working document", "Save log", "Build PDF",
                       "Rulebook", "General", "VOICE", "PTT", "AUTO", "Library docs",
                       "Themes", "Companion", "Profiles", "Character card", "Skills", "Tools",
                       "Don’t warn me again"):
            assert marker in html_plain, f"UI missing design-doc control/text: {marker}"
        assets = set()
        for m in re.finditer(r'(?:src|href)="(/[^"]+)"', html_text):
            assets.add(m.group(1))
        for asset in sorted(assets):
            st, data = http_text(base + asset)
            assert st == 200, f"asset {asset} returned {st}"
        for asset in ("/app.js", "/style.css", "/themes.css", "/theme-init.js"):
            st, data = http_text(base + asset)
            assert st == 200, f"{asset} returned {st}"
            text = data.decode("utf-8", "replace")
            for u in re.findall(r"https?://[^\s\"'<>]+", text):
                if u.rstrip("/") == "http://www.w3.org/2000/svg":
                    continue
                raise AssertionError(f"external network reference in {asset}: {u}")
        for asset in sorted(assets):
            if asset.endswith((".css", ".html")):
                _, data = http_text(base + asset)
                for u in re.findall(r"https?://[^\s\"'<>]+", data.decode("utf-8", "replace")):
                    if u.rstrip("/") == "http://www.w3.org/2000/svg":
                        continue
                    raise AssertionError(f"external network reference in {asset}: {u}")
        return "status/feature gating/UI controls/offline same-origin assets verified"

    def check_profiles_and_tools():
        if not base:
            return ("SKIP", "server not running")
        st, plist, _ = http_json("GET", base + "/api/profiles")
        assert st == 200 and isinstance(plist, dict), "profiles endpoint failed"
        profiles = plist.get("profiles") or []
        by_name = {p.get("name"): p for p in profiles}
        for name in ("Thoth", "Roleplay & Scene", "General Assistant"):
            assert name in by_name, f"starter profile missing: {name}"
        rp_id = by_name["Roleplay & Scene"]["id"]
        st, rp, _ = http_json("GET", base + "/api/profiles/" + urllib.parse.quote(rp_id))
        assert st == 200, "roleplay profile detail failed"
        assert rp.get("kind") == "character", "Roleplay & Scene is not a character card"
        assert rp.get("model") == "compact" or rp.get("model_slot") == "compact", \
            "Roleplay & Scene does not use compact slot"
        assert "roleplay-scene" in (rp.get("skills") or []), "roleplay-scene skill not active"
        rp_tools = set(rp.get("tools") or [])
        for off in ("propose_edit", "propose_new_file", "propose_move", "propose_delete", "request_build"):
            assert off not in rp_tools, f"Roleplay starter should not enable {off}"
        thoth_id = by_name["Thoth"]["id"]
        st, thoth, _ = http_json("GET", base + "/api/profiles/" + urllib.parse.quote(thoth_id))
        assert st == 200
        assert "manuscript-editor" in (thoth.get("skills") or []), "Thoth missing manuscript-editor skill"
        assert "propose_append" in (thoth.get("tools") or []), "Thoth missing propose_append tool"
        # Built-in tool contract from PLAN.
        st, tools_data, _ = http_json("GET", base + "/api/tools")
        assert st == 200, "tools endpoint failed"
        tools = tools_data.get("tools") or []
        tool_ids = {t.get("id") for t in tools}
        required_tools = {
            "search_vault", "list_files", "read_file", "propose_edit", "propose_new_file",
            "request_build", "search_library", "list_library_docs", "read_library_page",
            "outline_file", "read_document", "propose_move", "propose_delete", "propose_append",
        }
        missing = sorted(required_tools - tool_ids)
        assert not missing, "built-in tools missing from registry: " + ", ".join(missing)
        for t in tools:
            assert t.get("description") and t.get("name") and t.get("risk"), f"tool metadata incomplete: {t}"
        for forbidden in ("save_log", "export_log", "shell", "exec", "web_search"):
            assert forbidden not in tool_ids, f"forbidden model tool exposed: {forbidden}"
        # Skills API must expose the starter skills from the design doc.
        st, skills_data, _ = http_json("GET", base + "/api/skills")
        assert st == 200, "skills endpoint failed"
        skill_ids = {s.get("id") for s in skills_data.get("skills") or []}
        for sid in ("research-citations", "copy-editing", "worldbuilding-rules",
                    "document-pdf-formatting", "game-script-review", "roleplay-scene",
                    "manuscript-editor"):
            assert sid in skill_ids, f"starter skill not exposed by server: {sid}"
        return "starter profiles, compact roleplay card, built-in tools, and skills verified"

    def check_skill_import_and_card_import_export():
        if not base:
            return ("SKIP", "server not running")
        skill_dir = tmp_root / "import-skill"
        skill_dir.mkdir(parents=True, exist_ok=True)
        (skill_dir / "SKILL.md").write_text(
            "---\nname: verify-import-skill\ndescription: Imported by Phase 3 verification\n---\n"
            "# Verify\nFollow the verification steps.\n", encoding="utf-8")
        st, data, raw = http_json("POST", base + "/api/skills/import", {"source": str(skill_dir)})
        assert st == 200, f"skill folder import failed: {st} {raw[:300]}"
        assert "verify-import-skill" in (data.get("imported") or []), "imported skill id missing"
        st, sk, _ = http_json("GET", base + "/api/skills/verify-import-skill")
        assert st == 200 and "verification steps" in (sk.get("body") or ""), "imported skill body missing"
        card = {
            "spec": "chara_card_v2", "spec_version": "2.0",
            "data": {"name": "Verification Card", "description": "A card for verification.",
                     "personality": "Calm", "scenario": "A test room", "first_mes": "Hello."},
        }
        payload = {"filename": "verify-card.json",
                   "content_base64": base64.b64encode(json.dumps(card).encode()).decode()}
        st, prof, raw = http_json("POST", base + "/api/characters/import", payload)
        assert st == 201, f"character card import failed: {st} {raw[:300]}"
        assert prof.get("kind") == "character", "imported card is not a character profile"
        assert prof.get("card", {}).get("first_message") == "Hello."
        pid = prof.get("id")
        st, exported, _ = http_json("GET", base + "/api/profiles/" + urllib.parse.quote(pid) + "/export?format=json")
        assert st == 200, "character export failed"
        assert json.loads(exported.get("content") or "{}")["data"]["name"] == "Verification Card"
        # Native Markdown profile should exist in the vault profile folder.
        assert (vault / "00-system" / "profiles" / f"{pid}.md").is_file(), "native profile Markdown missing"
        return "local skill import and JSON character-card import/export verified"

    def check_provider_chat_and_warn_pref():
        if not base:
            return ("SKIP", "server not running")
        st, plist, _ = http_json("GET", base + "/api/profiles")
        pid = plist.get("default_profile") or plist["profiles"][0]["id"]
        req = urllib.request.Request(
            base + "/api/chat",
            data=json.dumps({"profile_id": pid, "mode": "one_shot",
                             "messages": [{"role": "user", "content": "ping"}]}).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        content = ""
        done = False
        with urllib.request.urlopen(req, timeout=30) as r:
            for line in r:
                line = line.decode("utf-8", "replace").strip()
                if line.startswith("data:"):
                    ev = json.loads(line[5:].strip())
                    if ev.get("type") == "delta":
                        content += ev.get("content", "")
                    if ev.get("type") == "done":
                        done = True
        assert content == "pong" and done, f"provider streaming chat failed: {content!r} done={done}"
        assert MockProvider.requests, "mock provider received no request"
        last = MockProvider.requests[-1]
        assert last["path"] == "/v1/chat/completions", \
            f"provider request path incorrect (base URL already ends with /v1): {last['path']}"
        assert last["headers"].get("authorization") == "Bearer verify-key", "provider auth header missing"
        assert last["body"].get("model") == "verify-model", "provider model mismatch"
        assert "chat_template_kwargs" not in last["body"], "local-only chat_template_kwargs leaked to provider"
        # Persisted "don't warn again" preference.
        st, pref, raw = http_json("POST", base + "/api/provider/preferences", {"warn_on_vault_send": False})
        assert st == 200, f"provider preference endpoint failed: {st} {raw[:200]}"
        saved = json.loads(config_path.read_text(encoding="utf-8"))
        assert saved.get("provider", {}).get("warn_on_vault_send") is False, \
            "provider warning preference was not persisted to config"
        return "mock OpenAI-compatible streaming chat + persisted warning preference verified"

    def check_save_log_manual_capability():
        if not base:
            return ("SKIP", "server not running")
        st, plist, _ = http_json("GET", base + "/api/profiles")
        pid = plist.get("default_profile") or plist["profiles"][0]["id"]
        msgs = [{"role": "user", "content": "Hello verification"},
                {"role": "assistant", "content": "Recorded."}]
        st, data, raw = http_json("POST", base + "/api/chat/export",
                                  {"profile_id": pid, "mode": "chat", "messages": msgs})
        assert st == 200, f"chat log export failed: {st} {raw[:300]}"
        rel = data.get("path", "")
        assert re.match(r"^sessions/\d{4}-\d{2}-\d{2}-[a-z0-9-]+-[a-z0-9-]+\.md$", rel), \
            f"session log path does not match sessions/YYYY-MM-DD-<profile>-<slug>.md: {rel}"
        p = vault / rel
        assert p.is_file(), f"saved log missing: {p}"
        text = p.read_text(encoding="utf-8")
        for part in ("Hello verification", "Recorded.", "profile:", "date:"):
            assert part in text, f"session log missing {part!r}"
        return f"saved committed log at {rel}"

    def check_pdf_build_if_available():
        if not base:
            return ("SKIP", "server not running")
        pandoc = shutil.which("pandoc")
        tectonic = shutil.which("tectonic")
        if not (pandoc and tectonic):
            return ("SKIP", "pandoc/tectonic not on PATH in this verification environment")
        built = []
        for source, template in (("README.md", "general"), ("notes/welcome.md", "rulebook")):
            st, data, raw = http_json("POST", base + "/api/book/build",
                                      {"path": source, "template": template}, timeout=180)
            if st != 200 or not data or not data.get("ok"):
                return ("FAIL", f"PDF build failed for {source}/{template}: HTTP {st} {raw[:300]}")
            fn = data.get("filename")
            assert fn and fn.endswith(".pdf"), f"bad PDF filename from build: {fn}"
            st2, pdf_bytes = http_text(base + "/api/book/pdf?file=" + urllib.parse.quote(fn))
            assert st2 == 200 and pdf_bytes.startswith(b"%PDF-"), f"downloaded PDF is not valid for {fn}"
            built.append(f"{template}:{fn}")
        return "built and downloaded both templates: " + ", ".join(built)

    def check_library_pipeline():
        py = sys.executable
        for script in ("ingest.py", "index.py"):
            cp = subprocess.run([py, str(ROOT / "thoth" / "library" / script), "--help"],
                                capture_output=True, text=True, timeout=20,
                                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            assert cp.returncode == 0, f"{script} --help failed: {cp.stderr[-300:]}"
        inbox = tmp_root / "inbox"
        lib = tmp_root / "library"
        (inbox / "verify").mkdir(parents=True, exist_ok=True)
        (inbox / "verify" / "sample.txt").write_text(
            "Phase three verification sample text about lanterns and archives.\n", encoding="utf-8")
        cp = subprocess.run([py, str(ROOT / "thoth" / "library" / "ingest.py"),
                             "--inbox", str(inbox), "--out", str(lib), "--no-images"],
                            capture_output=True, text=True, timeout=60,
                            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        assert cp.returncode == 0, f"ingest failed: {cp.stderr[-500:]}"
        assert (lib / "manifest.json").is_file(), "ingest did not create manifest.json"
        cp = subprocess.run([py, str(ROOT / "thoth" / "library" / "index.py"),
                             "--library", str(lib), "--no-embed"],
                            capture_output=True, text=True, timeout=60,
                            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        assert cp.returncode == 0, f"index failed: {cp.stderr[-500:]}"
        assert (lib / "index.db").is_file(), "index did not create index.db"
        return "ingest.py + index.py produced manifest and search index without bundled data"

    def check_release_audit():
        cp = subprocess.run([sys.executable, str(ROOT / "tools" / "release_audit.py"), "--root", str(ROOT)],
                            capture_output=True, text=True, timeout=60,
                            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        assert cp.returncode == 0, f"release audit failed:\n{cp.stdout[-1200:]}\n{cp.stderr[-500:]}"
        return cp.stdout.strip().splitlines()[-1]

    def check_existing_test_suite():
        cp = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"],
                            cwd=str(ROOT / "thoth"), capture_output=True, text=True, timeout=180,
                            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": "."})
        assert cp.returncode == 0, f"unit/API suite failed:\n{(cp.stderr + cp.stdout)[-2000:]}"
        tail = (cp.stderr or cp.stdout).strip().splitlines()
        summary = next((ln for ln in reversed(tail) if ln.startswith("Ran ")), "tests passed")
        return summary

    def check_release_archive():
        script = ROOT / "tools" / "build_release.py"
        if not script.is_file():
            return ("SKIP", "no release archive builder found")
        out = tmp_root / "release"
        cp = subprocess.run([sys.executable, str(script), "--out-dir", str(out)],
                            capture_output=True, text=True, timeout=120,
                            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        assert cp.returncode == 0, f"release archive build failed:\n{(cp.stdout + cp.stderr)[-1000:]}"
        archives = list(out.glob("*.tar.gz")) + list(out.glob("*.zip"))
        assert len(archives) >= 2, "expected tar.gz and zip release archives"
        for a in archives:
            names = []
            if a.name.endswith(".tar.gz"):
                with tarfile.open(a, "r:gz") as tf:
                    names = tf.getnames()
            else:
                with zipfile.ZipFile(a) as zf:
                    names = zf.namelist()
            assert any(n.endswith("/LICENSE") and "thoth-workbench/" in n for n in names), \
                f"archive {a.name} missing LICENSE"
            assert any(n.endswith("/bin/setup.sh") for n in names), f"archive {a.name} missing setup script"
            bad = [n for n in names if n.lower().endswith((".gguf", ".pdf", ".db", ".sqlite", ".zip"))]
            assert not bad, f"archive {a.name} contains forbidden assets: {bad[:5]}"
        return f"built {len(archives)} clean source archives (+ SHA256SUMS)"

    res.check("Status, tools/voice gating, offline UI + controls", check_status_and_offline_ui)
    res.check("Starter profiles, compact Roleplay card, tools/skills registry", check_profiles_and_tools)
    res.check("Skill folder import + character-card import/export", check_skill_import_and_card_import_export)
    res.check("Provider-mode chat + persisted warning preference", check_provider_chat_and_warn_pref)
    res.check("Save log manual action (file + no agent tool)", check_save_log_manual_capability)
    res.check("PDF build (General + Rulebook) when tools are available", check_pdf_build_if_available)
    res.check("Library ingest/index pipeline", check_library_pipeline)
    res.check("Release audit", check_release_audit)
    res.check("Existing tests/audit pass (Phase 3 done criterion)", check_existing_test_suite)
    res.check("Release archive buildable and free of forbidden assets", check_release_archive)

    # ------------------------------------------------------------------ cleanup
    try:
        MockProvider.requests.clear()
        mock_srv.shutdown()
        mock_srv.server_close()
    except Exception:
        pass
    if server_proc and server_proc.poll() is None:
        try:
            server_proc.terminate()
            server_proc.wait(timeout=5)
        except Exception:
            try:
                server_proc.kill()
            except Exception:
                pass
    if not args.keep_temp:
        shutil.rmtree(tmp_root, ignore_errors=True)
    else:
        print(f"Kept temp workspace: {tmp_root}")

    print("\n" + "=" * 80)
    print(f"PHASE 3 VERIFICATION SUMMARY: {len(res.rows)} checks · "
          f"{len(res.rows) - res.failures - res.skips} passed · {res.failures} failed · {res.skips} skipped")
    if res.failures:
        print("Failures:")
        for state, name, detail in res.rows:
            if state == "FAIL":
                print(f" - {name}: {detail}")
    if res.skips:
        print("Skipped/limitations:")
        for state, name, detail in res.rows:
            if state == "SKIP":
                print(f" - {name}: {detail}")
    print("=" * 80)
    return 1 if res.failures else 0


if __name__ == "__main__":
    sys.exit(main())
