# Character Cards & Profile Schema

Profiles are Markdown files with YAML front matter in `<vault>/00-system/profiles/`.
The filename stem is the profile id (lowercase letters/numbers/hyphens). The profile editor
edits both assistant profiles and character cards; files remain Obsidian-editable.

## Front matter

Common fields: `name`, `description`, `model` (slot `default`/`compact` or explicit id),
`temperature`, `top_p`, `max_tokens`, `context`, `enable_thinking`, `kind`
(`assistant`/`character`), `planning` (hidden scene planning), `skills` list, `tools` list
(omitted = all built-in tools), plus any extra preserved fields.

Character fields (`kind: character`):

- Identity: `role`, `archetype`, `appearance`, `background`, `personality`, `voice`, `goals`,
  `relationships`, `boundaries`, `motifs`, `private_notes`
- Scene: `scenario`, `pov`, `tense`, `tone`, `content_rating`, `prose_style`, `writing_rules`,
  `agency_rules`, `continuity_notes`
- Examples/metadata: `first_message`, `example_dialogue`, `alternate_greetings`, `tags`,
  `creator_notes`

## Import/export

- **JSON:** TavernAI/SillyTavern V2-style cards (`{ "spec": "chara_card_v2", "data": {...} }`)
  or flat card objects. Common fields map to the native schema; unknown flat fields and
  `extensions.thoth` values are preserved in the native profile.
- **PNG:** cards with embedded `chara` metadata in `tEXt`, `zTXt`, or `iTXt` chunks.
- **Export:** JSON card via profile editor export, or native Markdown.
- Imported cards default to the `compact` slot when available and the largest configured
  context (capped to 32768) and preserve planning/card metadata.

## Prompt composition

Character cards are rendered into distinct system sections: **Identity**, **Personality &
Voice**, **Scene & Writing Rules**, **Continuity, Motifs & Private Notes**, and **Examples &
Greetings**, followed by **Profile Instructions**, **Active skills**, **Private Planning Mod**,
and **Turn Note** sections. Use positive, directive writing rules and keep spoilers in private
notes.
