"""Import/export helpers for character cards (native Markdown + common JSON/PNG)."""
import base64
import binascii
import json
import struct
import zlib

MAX_CARD_META = 4 * 1024 * 1024


def _safe_decompress(data):
    d = zlib.decompressobj()
    out = d.decompress(data, MAX_CARD_META + 1)
    if len(out) > MAX_CARD_META or d.unconsumed_tail:
        raise ValueError("character card metadata is too large")
    out += d.flush()
    if len(out) > MAX_CARD_META:
        raise ValueError("character card metadata is too large")
    return out


def _as_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def _png_chunks(data):
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("not a PNG file")
    pos = 8
    while pos + 8 <= len(data):
        length, ctype = struct.unpack(">I4s", data[pos:pos + 8])
        pos += 8
        if length < 0 or pos + length + 4 > len(data):
            raise ValueError("truncated PNG chunk")
        chunk = data[pos:pos + length]
        pos += length + 4  # skip CRC
        yield ctype, chunk


def read_png_card(data):
    for ctype, chunk in _png_chunks(data):
        if ctype in (b"tEXt", b"iTXt", b"zTXt"):
            try:
                if ctype == b"tEXt":
                    key, value = chunk.split(b"\0", 1)
                    if key == b"chara":
                        return json.loads(base64.b64decode(value).decode("utf-8"))
                elif ctype == b"zTXt":
                    key, rest = chunk.split(b"\0", 1)
                    if key == b"chara":
                        raw = _safe_decompress(rest[1:])
                        return json.loads(base64.b64decode(raw).decode("utf-8"))
                elif ctype == b"iTXt":
                    key, rest = chunk.split(b"\0", 1)
                    if key == b"chara":
                        # key\0 compression_flag compression_method language\0 translated\0 text
                        if len(rest) < 2:
                            continue
                        comp_flag, comp_method = rest[0], rest[1]
                        rest = rest[2:]
                        if b"\0" in rest:
                            rest = rest.split(b"\0", 1)[1]
                        if b"\0" in rest:
                            rest = rest.split(b"\0", 1)[1]
                        if comp_flag == 1:
                            if comp_method != 0:
                                continue
                            rest = _safe_decompress(rest)
                        return json.loads(base64.b64decode(rest).decode("utf-8"))
            except Exception:
                continue
    raise ValueError("no embedded character card (chara) found in PNG")


def read_card_bytes(filename, data):
    name = str(filename or "").lower()
    if name.endswith(".png") or data.startswith(b"\x89PNG\r\n\x1a\n"):
        return read_png_card(data)
    try:
        return json.loads(data.decode("utf-8"))
    except Exception as e:
        raise ValueError(f"unsupported character card file: {e}")


def _data(card):
    if isinstance(card, dict) and isinstance(card.get("data"), dict):
        return card["data"]
    if isinstance(card, dict):
        return card
    raise ValueError("invalid character card JSON")


def card_to_profile(card, cfg):
    d = _data(card)
    name = str(d.get("name") or "Imported Character").strip()[:80] or "Imported Character"
    desc_src = str(d.get("description") or d.get("personality") or "").strip()
    profile_desc = "Imported character card" + (f" — {desc_src[:180]}" if desc_src else "")
    models = cfg.get("models") or {}
    slots = cfg.get("model_slots") or {}
    if slots.get("compact") in models:
        model = "compact"
    elif slots.get("default") in models:
        model = "default"
    else:
        model = next(iter(models), "")
    max_ctx = max((int(m.get("context", 16384)) for m in models.values()), default=16384)
    card = {
        "role": str(d.get("role") or "").strip(),
        "appearance": str(d.get("description") or "").strip(),
        "personality": str(d.get("personality") or "").strip(),
        "scenario": str(d.get("scenario") or "").strip(),
        "first_message": str(d.get("first_mes") or d.get("first_message") or "").strip(),
        "example_dialogue": str(d.get("mes_example") or d.get("example_dialogue") or "").strip(),
        "creator_notes": str(d.get("creator_notes") or "").strip(),
    }
    tags = d.get("tags") or []
    if isinstance(tags, list) and tags:
        card["tags"] = [str(x).strip() for x in tags if str(x).strip()]
    alt = d.get("alternate_greetings") or []
    if isinstance(alt, list) and alt:
        card["alternate_greetings"] = [str(x) for x in alt if str(x).strip()]
    if d.get("creator"):
        card["creator_notes"] = (card.get("creator_notes") or "").strip()
        if card["creator_notes"]:
            card["creator_notes"] += "\n"
        card["creator_notes"] += f"Creator: {d.get('creator')}"
    exts = d.get("extensions") if isinstance(d.get("extensions"), dict) else {}
    thoth_ext = exts.get("thoth") if isinstance(exts.get("thoth"), dict) else {}
    # map optional extended fields if present (flat fields or Thoth extension namespace)
    for src, dst in (("voice", "voice"), ("goals", "goals"), ("boundaries", "boundaries"),
                     ("pov", "pov"), ("tense", "tense"), ("tone", "tone"),
                     ("content_rating", "content_rating"), ("prose_style", "prose_style"),
                     ("agency_rules", "agency_rules"), ("continuity_notes", "continuity_notes"),
                     ("appearance", "appearance"), ("background", "background"),
                     ("archetype", "archetype"), ("motifs", "motifs"),
                     ("writing_rules", "writing_rules"), ("private_notes", "private_notes")):
        val = thoth_ext.get(src) if thoth_ext.get(src) is not None else d.get(src)
        if isinstance(val, str) and val.strip() and not card.get(dst):
            card[dst] = val.strip()
    planning = _as_bool(thoth_ext.get("planning", d.get("planning", False)))
    body = str(d.get("system_prompt") or "").strip()
    return {
        "name": name,
        "description": profile_desc[:300],
        "model": model,
        "temperature": 0.7,
        "top_p": 0.9,
        "max_tokens": 1200,
        "context": min(max_ctx, 32768),
        "enable_thinking": False,
        "kind": "character",
        "planning": planning,
        "skills": [],
        "tools": None,
        "card": card,
        "body": body,
        "extras": {"card_source": "imported"},
    }


def profile_to_card(profile):
    card = profile.get("card") or {}
    data = {
        "name": profile.get("name", ""),
        "description": card.get("appearance") or card.get("description") or "",
        "personality": card.get("personality", ""),
        "scenario": card.get("scenario", ""),
        "first_mes": card.get("first_message", ""),
        "mes_example": card.get("example_dialogue", ""),
        "creator_notes": card.get("creator_notes", ""),
        "system_prompt": profile.get("body", "").strip(),
        "post_history_instructions": "",
        "alternate_greetings": card.get("alternate_greetings") or [],
        "tags": card.get("tags") or [],
        "creator": "",
        "character_version": "1.0",
        "extensions": {"thoth": {"planning": bool(profile.get("planning", False))}},
    }
    for key in ("role", "appearance", "background", "voice", "goals", "relationships",
                "boundaries", "pov", "tense", "tone", "content_rating", "prose_style",
                "agency_rules", "continuity_notes", "archetype", "motifs",
                "writing_rules", "private_notes"):
        if card.get(key):
            data[key] = card[key]
    return {"spec": "chara_card_v2", "spec_version": "2.0", "data": data}


def export_card_json(profile):
    return json.dumps(profile_to_card(profile), ensure_ascii=False, indent=2)
