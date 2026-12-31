# Game-Script Lab Guide

Thoth Workbench does not bundle a platform-specific game-script lab. The built-in
`game-script-review` skill and your local vault are enough to plan, review, and test scripts for
tabletop/platform automation without inventing APIs or relying on a hosted sandbox.

## Suggested vault layout

```text
05-lab/
  api-notes/           excerpts from the platform's own API documentation
  scripts/             working scripts and experiments
  tests/               deterministic local tests and fixtures
  notes/               findings, bugs, and playtest questions
```

Put API reference material in the vault (or an imported reference-library document) before asking
for code. The `research-citations` and `game-script-review` skills will search it and cite paths
instead of guessing function names.

## Build a tiny local mock first

A reliable loop is:

1. **Describe the contract.** Event names, sandbox globals, input shape, output shape, limits.
2. **Write a mock runtime.** Emit fake events, capture outgoing messages/calls, and record state.
3. **Write deterministic tests.** Assert exact commands/replies for normal, edge, and invalid input.
4. **Move the script into the real platform** only after the mock tests pass.
5. **Record differences.** Note every behavior the mock did not capture in `05-lab/notes/`.

Minimal JavaScript mock shape (adapt to the platform's actual event API):

```js
export function createMockRuntime() {
  const sent = [];
  const state = {};
  return {
    sent,
    state,
    on(event) {
      // Replace with the real event subscription call shown in your API notes.
      this.handler = event;
    },
    emit(event) { return this.handler?.(event, state); },
    send(message) { sent.push(message); },
  };
}
```

Example test checklist:

- valid command produces the expected short reply;
- unknown command returns a helpful usage error;
- malformed arguments do not throw uncaught errors;
- state persists across events and resets on a new session;
- the script works without browser globals unless the API notes say otherwise.

## Prompting Thoth for script help

- Enable `game-script-review` and (optionally) `research-citations` on the profile.
- Give the event model, runtime assumptions, and API doc path.
- Ask for a small design first, then the complete script in a fenced block.
- If you want edits saved into a script file in the vault, use proposal tools and review the diff
  before accepting. Keep API notes and scripts in separate folders.
- If a platform-specific lab is not installed, ask for generic mock-sandbox guidance and tests
  rather than pretending the script ran on the platform.

## Debug loop

1. Reproduce with the smallest event or input.
2. Capture the exact payload/response and any console error.
3. Compare against the cited API notes; update the mock if the real platform differs.
4. Add a regression test before fixing.
5. Ask Thoth to review only the failing slice and explain the change briefly.

No network access or external service is required for this workflow.
