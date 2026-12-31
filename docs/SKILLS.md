# Skills, Tools, Character Cards, Roleplay & Manuscript Editor

Thoth Workbench uses Agent Skills-compatible `SKILL.md` packs, a built-in tool registry, dual
assistant/character-card profiles, and approval-only document proposals.

## Skills

Skills are Markdown folders stored in `<vault>/00-system/skills/<name>/SKILL.md` (protected from
casual edits; managed through the Profiles panel). Built-in starter skills live with the app:

- `research-citations` — grounded vault/library research and `[S#]` citations
- `copy-editing` — voice-preserving proofreading and clarity passes
- `worldbuilding-rules` — tabletop rules, lore, factions, and scenario organization
- `document-pdf-formatting` — clean Markdown prep for Rulebook/General PDF builds
- `game-script-review` — generic game-script planning/review workflow
- `roleplay-scene` — collaborative scene writing with positive rules, agency, continuity, and hidden planning support
- `character-card-design` — top-down card authoring: positive wording, distinct sections, naming, token compression, spoiler-safe design
- `manuscript-editor` — append-to-document review workflow

A skill file uses YAML front matter followed by Markdown instructions:

```markdown
---
name: my-skill
description: When and how the model should use this skill (max 1024 chars).
allowed-tools: search_vault read_file
---
# My Skill
Instructions for the model...
```

- `name` must be lowercase letters/numbers/hyphens and match the folder name.
- `description` is required.
- Optional `allowed-tools` restricts the tools available when the skill is active (intersected
  with the profile's tool allowlist).
- Optional `license`, `compatibility`, and `metadata` fields are accepted.

**Import:** In **Profiles → Skills**, enter a local skill folder, a `.zip` path, or a Git URL, then
press **Import skill**. Imported packs copy into `00-system/skills/`. You can also create or edit
custom skills from the panel. Built-in skills are read-only; save under a new name to copy.
v1 supports declarative instruction skills only (no executable tool plugins).

## Tools

Profiles select tools from the built-in registry in **Profiles → Tools**. Tool calls are enforced
server-side against the profile allowlist and any active skill `allowed-tools` restrictions.

Read tools: `search_vault`, `list_files`, `read_file`, `search_library`, `list_library_docs`,
`read_library_page`, `outline_file`, `read_document`.

Approval-only proposal tools: `propose_edit`, `propose_new_file`, `propose_move`,
`propose_delete`, `propose_append` (nothing touches disk until you accept; protected folders are
blocked and accepted changes are snapshotted and committed to the vault git repo).

Action tool: `request_build` (render a Markdown file to PDF with the selected template).

## Character cards & Roleplay & Scene

Profiles can be **Assistant** profiles or **Character cards**. In the profile editor, switch
**Profile type** to *Character card* to edit role, appearance, background, personality, voice,
goals, relationships, boundaries, scenario, opening message, example dialogue, POV, tense, tone,
content rating, prose style, player-agency rules, continuity notes, tags, alternate greetings,
creator notes, and the design fields:

- **Archetype / token tags** — compact personality anchors (for example MBTI/Enneagram shorthand,
  eponymous archetype phrases) that steer behavior with few tokens.
- **Motifs / symbols** — recurring images, objects, and themes.
- **Writing rules** — positive, directive rules for pacing, camera distance, and agency.
- **Private notes / hidden truths** — arc direction and spoilers that guide behavior without being
  revealed directly.

Cards are rendered to the model as distinct sections: **Identity**, **Personality & Voice**,
**Scene & Writing Rules**, **Continuity, Motifs & Private Notes**, and **Examples & Greetings**,
followed by separate **Profile Instructions**, **Active skills**, **Private Planning Mod**, and
**Turn Note** sections. Prefer positive wording ("Leave the user's character's choices to the
user") over bare prohibitions. Keep names distinct in first letter and sound; use short descriptor
pools and brief example exchanges rather than long prose dumps. Build cards top-down (premise and
role first, then voice, goals, scene rules, private notes, examples) so spoilers and arc direction
stay out of the greeting and public fields.

### Hidden scene planning mod

Enable **Hidden scene planning** in the profile editor to add a lightweight planning mod. When
enabled, the model can call the internal `update_scene_plan` tool to record a concise direction
plan (`intent`, `next_beat`, `threads`, optional `tone`). Plans are stored outside the vault in
the app state directory, injected only into the model's system prompt on later turns for the same
conversation, never shown in the chat UI, and never included in saved session logs. The internal
tool is not exposed in the normal Tools checklist and is removed from the allowlist when the mod
is off.

- **Import:** `.json` cards (TavernAI/SillyTavern V2-style, either wrapped in `data` or flat) and
  `.png` cards with embedded `chara` metadata.
- **Export:** JSON V2 card or native Markdown profile.
- Imported cards default to the `compact` model slot and the largest configured context when
  available. Native Markdown remains the canonical profile format.

The starter **Roleplay & Scene** profile uses the `roleplay-scene` skill, the `compact` model
slot, a larger context, and a character-card template. A character's opening message is shown
when a new conversation starts empty.

### Saving a conversation log

Use the **Save log** button in the composer to write the full conversation to
`sessions/YYYY-MM-DD-<profile>-<slug>.md` in the vault. Log saving is a manual UI action only;
it is not exposed as a model tool. The file is committed to the vault git repo when git is
available (the UI reports a warning if a commit fails).

## Manuscript Editor (append to a working document)

1. Tick **Append to document** in the composer and pick an existing `.md` working document.
2. Send the passage. On this first flagged turn the model may only use read-only tools. It gives
   a brief count/severity of pure spelling, grammar, and punctuation issues and asks whether to
   prepare edits or add the passage as-is. It does not rewrite your chat message.
3. Reply:
   - **Accept edits** — the model shows the cleaned version and creates a `propose_append`
     proposal.
   - **As-is / decline edits** — the model calls `propose_append` with `use_original=true`; the
     exact original flagged passage is proposed unchanged.
   - **Cancel** — no proposal is created and neither the file nor the chat message changes.

Every append is approval-only: target validation, protected-path checks, and a revision hash
guard prevent overwriting a document that changed after the proposal. Accepting snapshots and
commits the change; rejecting leaves the file byte-identical. The original chat message is never
modified.
