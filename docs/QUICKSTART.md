# Quickstart (developer preview)

This Phase 0 scaffold covers the sanitized core server, web UI, PDF templates, library pipeline,
starter profiles, and tests. One-click setup scripts (portable Python, model shelf, PDF/voice
dependencies) are the next phase.

1. Run the test suite:

   ```bash
   cd thoth
   PYTHONPATH=. python3 -m unittest discover -s tests
   ```

2. Create a local vault folder (or copy `examples/vault`) and make a config from
   `thoth/config.json` pointing `vault`, `profiles_dir`, `book_output_dir`, and `git_dir` at
   your local paths.

3. Build the reference library only if you want one (optional; no library is bundled). See
   `thoth/library/README.md`.

4. Start the local server:

   ```bash
   cd thoth
   python3 server/thothd.py
   ```

   Open `http://127.0.0.1:8090` in your browser. With `model_control: none` you can connect an
   existing OpenAI-compatible local server; otherwise start/manage `llama-server` through the
   app once models and tool paths are configured.

Full setup automation, model downloads, PDF/voice dependency prompts, skills UI, and character
cards are scheduled in upcoming phases.
