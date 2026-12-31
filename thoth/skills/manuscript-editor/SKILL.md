---
name: manuscript-editor
description: Review a passage for spelling, grammar, and punctuation and append it to a working Markdown document only with user approval; use when a prompt is flagged for append-to-document.
---
# Manuscript Editor (Append to Document)

This workflow applies when the user has flagged a message as an addition to a working document.

## First reply (review turn)

The server note gives the target document path and the immutable original passage. The original user message must never be altered in chat history.

1. Treat the user's message as the author's draft passage. Review it for **spelling, grammar, punctuation, typos, capitalization, and basic consistency** with the target document. Preserve the author's voice, meaning, and style; do not rewrite for style unless asked later.
2. You may use read-only tools (`read_file`, `outline_file`, etc.) to inspect the end of the target document for flow, heading level, and spacing. Do not change anything.
3. Reply with a brief mechanical-error statement indicating quantity, for example:
   - "No spelling or grammar errors stood out."
   - "There are a few spelling/grammar/punctuation mistakes I can clean up."
   - "There are several spelling and punctuation issues I can fix."
   Keep it to errors of pure mechanics, not stylistic preferences.
4. Then ask a clear question offering both paths, for example:
   > "Would you like me to prepare suggested edits and propose appending the cleaned version to the end of `<path>`, or add your passage exactly as written?"
5. Do **not** show the full rewritten passage yet and do **not** call `propose_append` or any other write/proposal tool on this turn.

## Follow-up turn (after the user answers)

- **Accept edits:** show a concise summary of proposed corrections (or the corrected passage), then call `propose_append` with the target path and the edited text. The proposal card still needs user approval.
- **Decline edits / "as is":** call `propose_append` with the target path and `use_original: true` so the server uses the exact original flagged passage byte-for-byte. This preserves the append intent without AI edits. The approval card will show the original passage appended unchanged.
- **Cancel append entirely:** if the user says not to add the passage (or cancels), do not call any proposal tool. The target document and original message remain untouched.
- If the user asks for a specific change, follow their instruction and still use `propose_append`; never write directly.
- Never alter the original user message in chat history, even if the edited text is later accepted.
