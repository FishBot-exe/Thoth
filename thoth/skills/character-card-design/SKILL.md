---
name: character-card-design
description: Top-down character-card authoring workflow covering positive wording, distinct prompt sections, naming, token compression, and spoiler-safe planning.
allowed-tools: search_vault list_files read_file outline_file search_library list_library_docs read_library_page
---
# Character Card Design (Top-Down)

Use this workflow when drafting, revising, or reviewing a character card, persona, or setting brief.

## 1. Build top-down before detail

Start with the spine and only then fill in surface detail:

1. **Premise and role** — who the character is in the story and what function they serve.
2. **Voice and personality tokens** — a few compact descriptors that reliably steer behavior.
3. **Goals, relationships, and tensions** — what they want, what complicates it, and who matters to them.
4. **Scene and writing rules** — POV, tense, tone, rating, prose style, pacing, and agency rules.
5. **Continuity, motifs, and private notes** — recurring symbols and hidden truths the model needs for consistency.
6. **Examples and greeting** — a short voice sample and an opening that invites play without spoiling reveals.

When building with a large remote model, draft the spine and test the voice there first, then move the finished card to the local setup. Keep unrevealed arcs and truths in **Private Notes** and use the **Hidden scene planning** mod so the model can steer toward payoffs without exposing them to the user.

## 2. Prefer positive wording

Tell the model what to do rather than only what to avoid. Names, constraints, and rules land better as clear positive actions:

- Instead of "Do not write the user's character," say "Leave the user's character's actions, dialogue, and choices to the user; end on an opening beat."
- Instead of "Don't be verbose," say "Write vivid, economical prose with one clear beat per reply."
- Instead of "No meta-commentary," say "Stay inside the scene and let the narrative carry the reply."
- Keep hard safety limits as simple, direct boundaries: "Fade or redirect when the agreed rating or boundary is reached."

## 3. Separate distinct sections

Well-separated sections reduce bleed and keep instructions legible to the model. Keep these parts distinct in the card:

- **Identity:** role, archetype/token tags, appearance, background.
- **Personality & Voice:** traits, speech style, goals, relationships, boundaries.
- **Scene & Writing Rules:** setting, POV, tense, tone, rating, prose style, writing rules, player agency.
- **Continuity, Motifs & Private Notes:** continuity notes, symbols, hidden truths, creator notes.
- **Examples & Greetings:** opening message and short example dialogue.

## 4. Naming characters and places

- Choose names with distinct first letters, sounds, and syllable shapes; avoid near-homophones (e.g., two names both ending in "-or").
- Keep names pronounceable and easy to skim; avoid dense apostrophe clusters and unpronounceable strings.
- Use descriptive or eponymous names when they reinforce theme without becoming generic labels.
- Keep place names consistent with the culture and language of the setting.
- For compact references, use archetypal or public-domain touchstones and your own eponymous descriptors; avoid leaning on protected characters unless the user owns or permits them.

## 5. Use token compression thoughtfully

Short, well-chosen tokens steer behavior with fewer context tokens than long prose:

- Use optional personality anchors such as MBTI or Enneagram tags as quick shorthand (e.g., "INTJ · 5w4") when they clarify patterns; pair them with plain descriptors so the model does not overfit the label.
- Use eponymous or archetypal phrases ("a reluctant cartographer", "a hearth-keeper with a soldier's calm") to compress role and tone.
- Prefer **descriptive token pools** — 3–6 concrete traits, mannerisms, and motifs — over long abstract paragraphs.
- Keep **example dialogue short and purposeful** (one or two exchanges). Use it to demonstrate cadence, not to script future scenes or dump lore.

## 6. Keep the reveal safe

Put secrets, twist direction, and future payoffs in private notes and the hidden planning mod. Greetings, tags, and example dialogue should invite the scene without spoiling the character's arc. If the user asks for a rewrite, preserve their wording and offer a structured card draft before saving changes.
