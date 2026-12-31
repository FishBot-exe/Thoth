#!/usr/bin/env python3
"""Generate Thoth companion pixel sprites and labelled contact sheets.

Outputs:
  web/companions/<candidate>.png        32x32 frames, 4 columns x 7 states
  web/companions/sheets/<candidate>.png labelled 4x preview contact sheet

States (rows, top to bottom): idle, listening, thinking, speaking, happy, error, tap.
Run from thoth/:  python3 companions/generate.py
"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
WEB = HERE.parent / "web"
OUT = WEB / "companions"
SHEETS = OUT / "sheets"
FONTS = WEB / "fonts"
TILE = 32
FRAMES = 4
STATES = ["idle", "listening", "thinking", "speaking", "happy", "error", "tap"]
SHEET_SCALE = 3
BG = (3, 8, 6, 255)
FG = (201, 255, 216, 255)
MUTED = (124, 152, 137, 255)


def rgba(hexcolor, alpha=255):
    h = hexcolor.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


def new_canvas():
    return Image.new("RGBA", (TILE, TILE), (0, 0, 0, 0))


def outline_ellipse(d, bbox, fill, outline, width=1):
    x0, y0, x1, y1 = bbox
    d.ellipse((x0 - width, y0 - width, x1 + width, y1 + width), fill=outline)
    d.ellipse(bbox, fill=fill)


def outline_rect(d, bbox, fill, outline, width=1):
    x0, y0, x1, y1 = bbox
    d.rectangle((x0 - width, y0 - width, x1 + width, y1 + width), fill=outline)
    d.rectangle(bbox, fill=fill)


def outline_poly(d, pts, fill, outline):
    d.polygon(pts, fill=fill, outline=outline)


def shifted(pts, dx=0, dy=0):
    return [(x + dx, y + dy) for x, y in pts]


# ---------------------------------------------------------------------------
# Shared palettes
# ---------------------------------------------------------------------------
LAPIS_D = rgba("#0B1B2E")
IVORY = rgba("#F5F0E4")
IVORY_SH = rgba("#CFD8DB")
GOLD = rgba("#D4AF5A")
GOLD_LT = rgba("#F0D58E")
GOLD_DK = rgba("#9C7A3C")
BLUE = rgba("#2E6698")
BLUE_LT = rgba("#5D9FD4")
BLUE_DK = rgba("#1B3A5C")
PAPER = rgba("#EADAB8")
PAPER_SH = rgba("#C9B58D")
INK = rgba("#1E456B")

HS_BLACK = rgba("#070C0B")
HS_CASE = rgba("#1A2A24")
HS_CASE_LT = rgba("#31483E")
HS_STEEL = rgba("#7C8A82")
HS_SCREEN = rgba("#03170F")
HS_GREEN = rgba("#7CFF9B")
HS_GREEN_DK = rgba("#2C6B48")
HS_GREEN_PALE = rgba("#C9FFD8")
HS_GRAY = rgba("#DFE7E1")
HS_GRAY_LT = rgba("#F5F7F4")
HS_GRAY_DK = rgba("#93A39A")
HS_AMBER = rgba("#F5B84A")
HS_RED = rgba("#FF5F56")
HS_RED_DK = rgba("#7A2B28")

RUST_OUT = rgba("#2E1B12")
RUST = rgba("#A9532E")
RUST_LT = rgba("#CC7B4D")
RUST_DK = rgba("#7D3B22")
MOSS = rgba("#4A5D3F")
MOSS_LT = rgba("#75905E")
MOSS_DK = rgba("#34442E")
EMBER = rgba("#F0B450")
EMBER_LT = rgba("#FFE0A0")
MOTH_CREAM = rgba("#EAD8B4")
RUST_RED = rgba("#C4503B")
MOSS_DARK = rgba("#3B4A33")
FLAME = rgba("#F07E3E")
FLAME_LT = rgba("#FFB45C")
MOTH_BODY = rgba("#6F7568")
MOTH_BODY_LT = rgba("#93998A")
MOTH_BODY_DK = rgba("#4C5249")
MOTH_BONE = rgba("#D8D3C0")
MOTH_BONE_SH = rgba("#A9A592")
GRANITE_OUT = rgba("#161011")
GRANITE = rgba("#3E3433")
GRANITE_LT = rgba("#EDE5DA")
GRANITE_DK = rgba("#241D1D")
GRANITE_MID = rgba("#6B5B59")
GRANITE_RED = rgba("#C94E47")
GRANITE_RED_DK = rgba("#8E302D")
GEAR_DARK = rgba("#303532")
GEAR = rgba("#69716C")
STEEL_LT = rgba("#B9C1BA")


# ---------------------------------------------------------------------------
# Thoth: Scribe Ibis
# ---------------------------------------------------------------------------
def draw_ibis(frame, state):
    im = new_canvas()
    d = ImageDraw.Draw(im)
    # frame offsets
    if state == "idle":
        dy = [0, 1, 0, -1][frame]
    elif state == "listening":
        dy = [-1, -2, -1, 0][frame]
    elif state == "thinking":
        dy = [0, -1, 0, 1][frame]
    elif state == "speaking":
        dy = [0, 1, 0, 1][frame]
    elif state == "happy":
        dy = [0, -3, -2, -1][frame]
    elif state == "error":
        dy = [2, 3, 3, 2][frame]
    else:  # tap
        dy = [0, -2, -1, 0][frame]

    # gold lunar disk crest behind head
    outline_ellipse(d, (9, 3 + dy, 15, 9 + dy), GOLD, LAPIS_D)
    d.rectangle((10, 4 + dy, 12, 4 + dy), fill=GOLD_LT)
    # shadow crescent on crest
    d.rectangle((13, 5 + dy, 14, 7 + dy), fill=GOLD_DK)

    # legs (fixed to ground)
    leg_col = GOLD if state != "error" else GOLD_DK
    d.line([(14, 25), (13, 29)], fill=LAPIS_D, width=2)
    d.line([(19, 25), (20, 29)], fill=LAPIS_D, width=2)
    d.line([(14, 26), (13, 29)], fill=leg_col, width=1)
    d.line([(19, 26), (20, 29)], fill=leg_col, width=1)
    d.point((12, 29), fill=LAPIS_D); d.point((13, 29), fill=leg_col)
    d.point((20, 29), fill=leg_col); d.point((21, 29), fill=LAPIS_D)

    # tail feathers
    d.polygon([(23, 21 + dy), (28, 19 + dy), (26, 23 + dy), (23, 24 + dy)], fill=LAPIS_D)
    d.polygon([(23, 21 + dy), (27, 20 + dy), (25, 22 + dy), (23, 23 + dy)], fill=IVORY_SH)

    # body
    outline_ellipse(d, (10, 16 + dy, 24, 26 + dy), IVORY, LAPIS_D)
    # shade underside
    d.rectangle((12, 24 + dy, 22, 25 + dy), fill=IVORY_SH)
    # lapis wing
    d.ellipse((13, 18 + dy, 23, 23 + dy), fill=BLUE, outline=LAPIS_D)
    d.line([(15, 20 + dy), (21, 20 + dy)], fill=BLUE_LT, width=1)
    d.line([(16, 22 + dy), (20, 22 + dy)], fill=BLUE_DK, width=1)
    if state in ("happy", "listening"):
        # raised wing tips
        d.polygon([(21, 17 + dy), (26, 13 + dy), (25, 18 + dy), (22, 20 + dy)], fill=LAPIS_D)
        d.polygon([(22, 17 + dy), (25, 15 + dy), (24, 18 + dy)], fill=BLUE_LT)

    # neck + head (facing left)
    hx = 0
    if state == "listening": hx = -1
    if state == "thinking": hx = 1
    if state == "speaking": hx = [0, -1, 0, -1][frame]
    # neck outline/fill
    d.polygon([(10 + hx, 16 + dy), (14 + hx, 15 + dy), (17, 19 + dy), (12, 18 + dy)], fill=IVORY, outline=LAPIS_D)
    outline_ellipse(d, (5 + hx, 8 + dy, 13 + hx, 16 + dy), IVORY, LAPIS_D)
    # crown feather / gold collar
    d.point((10 + hx, 7 + dy), fill=GOLD)
    d.point((11 + hx, 7 + dy), fill=GOLD_LT)
    # beak: long curved, opens for speaking
    beak_pts = [(5 + hx, 11 + dy), (2 + hx, 13 + dy), (0, 17 + dy), (1, 18 + dy), (4 + hx, 14 + dy), (6 + hx, 13 + dy)]
    if state == "speaking" and frame in (1, 3):
        d.polygon(shifted(beak_pts, 0, 0), fill=GOLD, outline=LAPIS_D)
        d.polygon([(3 + hx, 13 + dy), (0, 16 + dy), (1, 18 + dy), (5 + hx, 14 + dy)], fill=GOLD_DK, outline=LAPIS_D)
        d.point((2 + hx, 14 + dy), fill=LAPIS_D)
    else:
        d.polygon(beak_pts, fill=GOLD, outline=LAPIS_D)
        d.line([(4 + hx, 13 + dy), (1, 16 + dy)], fill=GOLD_DK, width=1)
    # eye
    if state == "error" or (state == "idle" and frame == 2):
        d.line([(8 + hx, 10 + dy), (10 + hx, 12 + dy)], fill=LAPIS_D, width=1)
        d.line([(10 + hx, 10 + dy), (8 + hx, 12 + dy)], fill=LAPIS_D, width=1)
    elif state == "happy":
        d.line([(8 + hx, 11 + dy), (9 + hx, 10 + dy), (10 + hx, 11 + dy)], fill=LAPIS_D, width=1)
    elif state == "listening":
        d.rectangle((8 + hx, 10 + dy, 10 + hx, 12 + dy), fill=IVORY)
        d.rectangle((9 + hx, 10 + dy, 10 + hx, 11 + dy), fill=LAPIS_D)
    else:
        d.rectangle((8 + hx, 10 + dy, 9 + hx, 11 + dy), fill=LAPIS_D)
        d.point((9 + hx, 10 + dy), fill=IVORY)

    # accents / state props
    if state == "thinking":
        cols = [(24, 6), (26, 8), (24, 10), (27, 12)]
        for i, (px, py) in enumerate(cols):
            if (i + frame) % 3 == 0:
                d.point((px, py + dy), fill=GOLD)
                d.point((px - 1, py + dy), fill=GOLD_LT)
    elif state == "speaking":
        arc = [(1, 9), (0, 11), (0, 14), (2, 16)]
        for i, (px, py) in enumerate(arc):
            if (i + frame) % 2 == 0:
                d.point((px, py + dy), fill=GOLD_LT)
        d.point((3, 8 + dy), fill=GOLD)
    elif state == "happy":
        stars = [(5, 4), (25, 9), (27, 15), (7, 20)]
        for i, (px, py) in enumerate(stars):
            if (i + frame) % 2 == 0:
                d.point((px, py + dy), fill=GOLD_LT)
                d.point((px + 1, py + dy), fill=GOLD)
    elif state == "error":
        # sweat drop
        d.point((24, 10 + dy), fill=BLUE_LT)
        d.point((24, 11 + dy), fill=BLUE_LT)
        d.point((23, 12 + dy), fill=BLUE_LT)
    return im


# ---------------------------------------------------------------------------
# Thoth: Reed & Papyrus
# ---------------------------------------------------------------------------
def draw_reed_papyrus(frame, state):
    im = new_canvas()
    d = ImageDraw.Draw(im)
    if state == "idle": dy = [0, 0, 1, 0][frame]
    elif state == "listening": dy = [-1, -2, -1, 0][frame]
    elif state == "thinking": dy = [0, 0, 0, 0][frame]
    elif state == "speaking": dy = [0, 1, 0, -1][frame]
    elif state == "happy": dy = [0, -3, -2, -1][frame]
    elif state == "error": dy = [2, 2, 2, 2][frame]
    else: dy = [0, -2, -1, 0][frame]

    # papyrus sheet (with rolled top/bottom)
    x0, y0, x1, y1 = 6, 8 + dy, 26, 27 + dy
    outline_rect(d, (x0, y0, x1, y1), PAPER, LAPIS_D)
    # rolled ends
    d.rectangle((x0 - 1, y0 - 1, x1 + 1, y0 + 1), fill=PAPER_SH, outline=LAPIS_D)
    d.rectangle((x0 - 1, y1 - 1, x1 + 1, y1 + 1), fill=PAPER_SH, outline=LAPIS_D)
    d.line([(x0 + 1, y0), (x1 - 1, y0)], fill=GOLD, width=1)
    # torn / aged edges
    for yy in range(y0 + 3, y1 - 2, 4):
        d.point((x0, yy), fill=PAPER_SH)
        d.point((x1, yy + 1), fill=PAPER_SH)
    # ink glyphs on sheet: lines / wedges
    ink_col = INK if state != "error" else BLUE_DK
    lines_y = [y0 + 4, y0 + 7, y0 + 10, y0 + 13]
    visible_lines = 4
    if state == "idle":
        visible_lines = [2, 3, 4, 3][frame]
    elif state == "listening":
        visible_lines = 1
    elif state == "thinking":
        visible_lines = 1 + (frame % 2)
    elif state == "speaking":
        visible_lines = 4
    elif state == "happy":
        visible_lines = 4
    elif state == "error":
        visible_lines = 4
    else:
        visible_lines = 4
    for li, yy in enumerate(lines_y[:visible_lines]):
        d.line([(x0 + 3, yy), (x1 - 3, yy)], fill=ink_col if li % 2 == 0 else BLUE, width=1)
        # small wedge/pictogram highlights
        for k in range(2):
            px = x0 + 5 + k * 7
            if (li + k + frame) % 4 == 0 or state in ("speaking", "happy"):
                d.point((px, yy - 1), fill=GOLD_DK)
    if state == "speaking":
        # glyphs light up in gold / blue
        for k in range(3):
            yy = lines_y[(k + frame) % 4]
            d.line([(x0 + 5 + k * 5, yy), (x0 + 8 + k * 5, yy)], fill=BLUE_LT, width=1)
    if state == "error":
        # ink blot
        d.ellipse((11, 14 + dy, 21, 22 + dy), fill=BLUE_DK)
        d.ellipse((13, 16 + dy, 19, 21 + dy), fill=LAPIS_D)
        d.point((10, 17 + dy), fill=BLUE_DK)
        d.point((22, 20 + dy), fill=BLUE_DK)
        d.point((12, 23 + dy), fill=BLUE_DK)

    # reed pen (diagonal, gold/blue shaft with nib)
    if state == "thinking":
        # tapping pen tip near upper right / dots
        px = [22, 21, 23, 21][frame]
        py = [8, 10, 11, 9][frame]
        pen_pts = [(px, py), (px - 3, py + 6), (px - 4, py + 9)]
        d.line(pen_pts, fill=LAPIS_D, width=3)
        d.line([(px, py), (px - 3, py + 6)], fill=GOLD, width=1)
        d.point((px - 4, py + 9), fill=LAPIS_D)
        d.point((25, 5 + (frame % 2)), fill=GOLD_LT)
    elif state == "error":
        # pen lying drooped at lower-right
        d.line([(23, 25 + dy), (29, 22 + dy)], fill=LAPIS_D, width=3)
        d.line([(23, 25 + dy), (28, 22 + dy)], fill=GOLD_DK, width=1)
    else:
        # writing along current line / flourish
        if state == "happy":
            px = [22, 24, 22, 19][frame]
            py = [10, 8, 12, 12][frame]
        elif state == "listening":
            px = 23; py = 6 + (frame % 2)
        elif state == "speaking":
            px = [22, 23, 22, 24][frame]; py = [12, 11, 13, 10][frame]
        elif state == "tap":
            px = 22; py = 8 - (1 if frame == 1 else 0)
        else:
            px = [8, 13, 18, 22][frame]
            py = [16, 16, 16, 16][frame]
        pen_tip = (px, py + dy)
        top = (px + 5, py - 7 + dy)
        d.line([top, pen_tip], fill=LAPIS_D, width=3)
        d.line([top, (pen_tip[0] + 1, pen_tip[1] - 3)], fill=GOLD, width=1)
        d.point((top[0], top[1]), fill=GOLD_LT)
        d.point(pen_tip, fill=LAPIS_D)
        # ink dot at tip when writing
        if state in ("idle", "tap"):
            d.point((pen_tip[0] - 1, pen_tip[1]), fill=INK)

    # state accents
    if state == "listening":
        d.point((4, 6), fill=GOLD_LT); d.point((4, 7), fill=GOLD_LT)
        d.point((27, 6), fill=GOLD)
    elif state == "thinking":
        for i, (px, py) in enumerate([(27, 7), (29, 10), (27, 13)]):
            if (i + frame) % 2 == 0: d.point((px, py), fill=GOLD)
    elif state == "speaking":
        for i, (px, py) in enumerate([(2, 10), (1, 13), (2, 16)]):
            if (i + frame) % 2 == 0: d.point((px, py), fill=GOLD_LT)
    elif state == "happy":
        for i, (px, py) in enumerate([(4, 6), (28, 8), (27, 20), (4, 23)]):
            if (i + frame) % 2 == 0:
                d.point((px, py), fill=GOLD_LT); d.point((px + 1, py), fill=GOLD)
    elif state == "tap":
        d.point((2, 12), fill=GOLD_LT); d.point((29, 13), fill=GOLD)
    return im


# ---------------------------------------------------------------------------
# High Speed: Blip (living radar scope)
# ---------------------------------------------------------------------------
def draw_blip(frame, state):
    im = new_canvas()
    d = ImageDraw.Draw(im)
    if state == "idle": dy = [0, 0, 1, 0][frame]
    elif state == "listening": dy = [-1, -1, 0, 0][frame]
    elif state == "thinking": dy = [0, -1, 0, 1][frame]
    elif state == "speaking": dy = [0, 1, 0, -1][frame]
    elif state == "happy": dy = [0, -2, -1, 0][frame]
    elif state == "error": dy = [1, 2, 2, 1][frame]
    else: dy = [0, -2, -1, 0][frame]

    accent = HS_RED if state == "error" else HS_GREEN
    accent_dk = HS_RED_DK if state == "error" else HS_GREEN_DK

    # small antenna / top stud (above bezel)
    if state != "error":
        d.line([(16, 2 + dy), (16, 4 + dy)], fill=HS_GRAY_DK, width=1)
        d.rectangle((15, 1 + dy, 17, 2 + dy), fill=accent)

    # outer housing bezel
    outline_ellipse(d, (2, 3 + dy, 29, 29 + dy), HS_CASE, HS_BLACK, width=1)
    d.arc((3, 4 + dy, 28, 28 + dy), 200, 320, fill=HS_CASE_LT, width=2)
    # bezel rivets / screws
    for rx, ry in [(5, 13), (25, 13), (6, 24), (25, 24)]:
        d.point((rx, ry + dy), fill=HS_STEEL)
    # screen ring
    d.ellipse((5, 6 + dy, 26, 27 + dy), fill=accent_dk)
    d.ellipse((6, 7 + dy, 25, 26 + dy), fill=HS_SCREEN)
    d.arc((6, 7 + dy, 25, 26 + dy), 180, 330, fill=accent, width=1)

    # inner radar rings
    d.ellipse((10, 11 + dy, 21, 22 + dy), outline=accent_dk)
    # sweep angle based on state & frame
    base_angles = {
        "idle": [20, 110, 200, 290],
        "listening": [0, 90, 180, 270],
        "thinking": [45, 135, 225, 315],
        "speaking": [0, 180, 0, 180],
        "happy": [45, 135, 225, 315],
        "error": [200, 220, 200, 220],
        "tap": [0, 120, 240, 60],
    }[state]
    ang = base_angles[frame]
    # draw dotted sweep line from center to edge (scaled radius)
    import math
    cx, cy = 15.5, 16.5 + dy
    for r in range(2, 10):
        x = int(round(cx + math.cos(math.radians(ang)) * r))
        y = int(round(cy + math.sin(math.radians(ang)) * r))
        if (x - 16) ** 2 + (y - (16 + dy)) ** 2 <= 100:
            d.point((x, y), fill=accent)
    # blip dot rotating slightly opposite
    bang = (ang + 140) % 360
    for r in (6, 7):
        x = int(round(cx + math.cos(math.radians(bang)) * r))
        y = int(round(cy + math.sin(math.radians(bang)) * r))
        if 8 <= x <= 23 and (y - dy) >= 9 and (y - dy) <= 24:
            d.point((x, y), fill=accent)

    # cute face
    eye_col = accent if state != "error" else HS_RED
    if state == "error":
        d.line([(10, 14 + dy), (12, 16 + dy)], fill=eye_col, width=1)
        d.line([(12, 14 + dy), (10, 16 + dy)], fill=eye_col, width=1)
        d.line([(19, 14 + dy), (21, 16 + dy)], fill=eye_col, width=1)
        d.line([(19, 16 + dy), (21, 14 + dy)], fill=eye_col, width=1)
        d.line([(13, 21 + dy), (16, 19 + dy), (19, 21 + dy)], fill=eye_col, width=1)
    elif state == "happy":
        d.line([(10, 15 + dy), (11, 13 + dy), (12, 15 + dy)], fill=eye_col, width=1)
        d.line([(19, 15 + dy), (20, 13 + dy), (21, 15 + dy)], fill=eye_col, width=1)
        d.line([(13, 19 + dy), (15, 21 + dy), (17, 21 + dy), (19, 19 + dy)], fill=eye_col, width=1)
    elif state == "speaking" or (state == "idle" and frame == 2):
        d.rectangle((10, 14 + dy, 11, 15 + dy), fill=eye_col)
        d.rectangle((20, 14 + dy, 21, 15 + dy), fill=eye_col)
        if state == "speaking":
            mouth_h = [1, 2, 3, 2][frame]
            d.rectangle((14, 19 + dy, 17, 19 + mouth_h + dy), fill=accent_dk)
            d.line([(14, 19 + mouth_h + dy), (17, 19 + mouth_h + dy)], fill=eye_col)
        else:
            d.line([(15, 20 + dy), (16, 20 + dy)], fill=eye_col)
    else:
        d.rectangle((10, 14 + dy, 11, 15 + dy), fill=eye_col)
        d.rectangle((20, 14 + dy, 21, 15 + dy), fill=eye_col)
        d.line([(14, 20 + dy), (17, 20 + dy)], fill=accent_dk)
        d.point((14, 19 + dy), fill=eye_col)

    # state accents
    if state == "listening":
        # brighter outer arcs
        d.point((2, 8 + dy), fill=accent); d.point((29, 8 + dy), fill=accent)
        d.point((1, 16 + dy), fill=accent)
    elif state == "thinking":
        for i, (px, py) in enumerate([(27, 5), (29, 9), (27, 13)]):
            if (i + frame) % 2 == 0: d.point((px, py), fill=accent)
    elif state == "speaking":
        for i, (px, py) in enumerate([(1, 10), (0, 13), (1, 16)]):
            if (i + frame) % 2 == 0: d.point((px, py), fill=accent)
    elif state == "happy":
        for i, (px, py) in enumerate([(3, 5), (29, 6), (28, 25), (4, 24)]):
            if (i + frame) % 2 == 0:
                d.point((px, py), fill=HS_GREEN_PALE); d.point((px + (1 if px < 16 else -1), py), fill=accent)
    elif state == "error":
        d.point((4, 6 + dy), fill=HS_RED); d.point((28, 6 + dy), fill=HS_RED)
        d.point((3, 18 + dy), fill=HS_RED)
    return im


# ---------------------------------------------------------------------------
# High Speed: Target Lock reticle companion
# ---------------------------------------------------------------------------
def draw_target_lock(frame, state):
    im = new_canvas()
    d = ImageDraw.Draw(im)
    if state == "idle": dy = [0, 0, 1, 0][frame]
    elif state == "listening": dy = [-1, -1, 0, 0][frame]
    elif state == "thinking": dy = [0, -1, 0, 1][frame]
    elif state == "speaking": dy = [0, 1, 0, -1][frame]
    elif state == "happy": dy = [0, -2, -1, 0][frame]
    elif state == "error": dy = [1, 2, 2, 1][frame]
    else: dy = [0, -2, -1, 0][frame]

    accent = HS_RED if state == "error" else HS_GREEN
    secondary = HS_AMBER if state in ("listening", "happy") else accent

    # corner brackets (contract / expand by state)
    if state == "happy":
        inset = [4, 0, 0, 4][frame]
    elif state == "listening":
        inset = [0, 1, 2, 1][frame]
    elif state == "thinking":
        inset = [2, 3, 2, 3][frame]
    elif state == "error":
        inset = [5, 6, 5, 6][frame]
    else:
        inset = [1, 2, 1, 2][frame]
    c = 2 + inset
    # brackets
    for (x0, y0, dx, dy_) in [(c, c, 1, 1), (31 - c, c, -1, 1), (c, 31 - c, 1, -1), (31 - c, 31 - c, -1, -1)]:
        for k in range(7):
            d.point((x0 + dx * k, y0 + dy * 0), fill=accent)
            d.point((x0, y0 + dy_ * k), fill=accent)
    # crosshair ticks
    for k in range(6):
        if k % 2 == 0:
            d.point((16, 2 + k + dy), fill=accent)
            d.point((16, 30 - k + dy), fill=accent)
            d.point((2 + k, 16 + dy), fill=accent)
            d.point((30 - k, 16 + dy), fill=accent)
    # scanning diagonal line when thinking
    if state == "thinking":
        off = [0, 3, 6, 9][frame]
        for k in range(8):
            x = 7 + k + off; y = 8 + k
            if x < 25 and y < 25:
                d.point((x, y + dy), fill=secondary)
    # center target diamond & face
    cx, cy = 16, 16 + dy
    if state == "happy":
        # diamond expands/snaps
        rr = [5, 7, 6, 5][frame]
    elif state == "error":
        rr = 4 + (frame % 2)
    else:
        rr = 5 + (1 if frame == 2 else 0)
    diamond = [(cx, cy - rr), (cx + rr, cy), (cx, cy + rr), (cx - rr, cy)]
    d.polygon(diamond, outline=secondary)
    d.polygon([(cx, cy - rr + 2), (cx + rr - 2, cy), (cx, cy + rr - 2), (cx - rr + 2, cy)], outline=accent)
    # tiny glow / blip core
    d.rectangle((cx - 1, cy - 1, cx + 1, cy + 1), fill=accent)
    # cute eye pair on either side or inside (keep center readable)
    if state == "error":
        d.line([(12, 13 + dy), (14, 15 + dy)], fill=HS_RED, width=1)
        d.line([(14, 13 + dy), (12, 15 + dy)], fill=HS_RED, width=1)
        d.line([(18, 13 + dy), (20, 15 + dy)], fill=HS_RED, width=1)
        d.line([(18, 15 + dy), (20, 13 + dy)], fill=HS_RED, width=1)
    elif state == "happy":
        d.point((12, 13 + dy), fill=HS_GREEN_PALE); d.point((13, 12 + dy), fill=HS_GREEN_PALE)
        d.point((19, 12 + dy), fill=HS_GREEN_PALE); d.point((20, 13 + dy), fill=HS_GREEN_PALE)
    elif state == "speaking":
        d.point((12, 13 + dy), fill=HS_GREEN_PALE); d.point((20, 13 + dy), fill=HS_GREEN_PALE)
        if frame in (1, 3):
            d.point((15, 20 + dy), fill=HS_GREEN_PALE); d.point((16, 20 + dy), fill=HS_GREEN_PALE)
            d.point((17, 20 + dy), fill=HS_GREEN_PALE)
    else:
        d.point((12, 13 + dy), fill=HS_GREEN_PALE); d.point((13, 13 + dy), fill=accent)
        d.point((20, 13 + dy), fill=accent); d.point((19, 13 + dy), fill=HS_GREEN_PALE)

    # state accents outside reticle
    if state == "listening":
        d.point((1, 12 + dy), fill=secondary); d.point((30, 12 + dy), fill=secondary)
    elif state == "thinking":
        for i, (px, py) in enumerate([(4, 4), (27, 5), (28, 26)]):
            if (i + frame) % 2 == 0: d.point((px, py), fill=accent)
    elif state == "speaking":
        for i, (px, py) in enumerate([(1, 10), (0, 14), (1, 18)]):
            if (i + frame) % 2 == 0: d.point((px, py), fill=accent)
    elif state == "happy":
        for i, (px, py) in enumerate([(4, 4), (28, 5), (27, 27), (5, 27)]):
            if (i + frame) % 2 == 0: d.point((px, py), fill=HS_AMBER)
    elif state == "error":
        d.line([(5, 5), (8, 8)], fill=HS_RED, width=1)
        d.line([(26, 5), (23, 8)], fill=HS_RED, width=1)
    return im


# ---------------------------------------------------------------------------
# High Speed: Missile
# ---------------------------------------------------------------------------
def draw_missile(frame, state):
    im = new_canvas()
    d = ImageDraw.Draw(im)
    if state == "idle": dy = [0, -1, 0, 1][frame]
    elif state == "listening": dy = [-1, -2, -1, 0][frame]
    elif state == "thinking": dy = [0, -1, 0, 0][frame]
    elif state == "speaking": dy = [0, 1, 0, -1][frame]
    elif state == "happy": dy = [0, -3, -2, -1][frame]
    elif state == "error": dy = [3, 4, 4, 3][frame]
    else: dy = [0, -2, -1, 0][frame]

    accent = HS_RED if state == "error" else HS_GREEN
    flame_on = state != "error"
    # exhaust flame (behind body)
    if flame_on:
        flen = [4, 6, 5, 7][frame]
        if state == "thinking": flen = [2, 2, 3, 2][frame]
        if state == "listening": flen = [3, 4, 3, 4][frame]
        if state == "happy": flen = [6, 8, 7, 9][frame]
        if state == "tap": flen = [5, 8, 5, 4][frame]
        fx = 16
        top = 24 + dy
        for k in range(flen):
            w = max(1, 3 - k // 2)
            col = HS_GRAY_LT if k == 0 else (HS_AMBER if k < 2 else (accent if k % 2 == 1 else HS_GREEN_DK))
            d.rectangle((fx - w // 2, top + k, fx + w // 2, top + k + 1), fill=col)
        d.point((fx - 2, top + 2), fill=HS_AMBER)
        d.point((fx + 2, top + 3), fill=HS_AMBER)
    else:
        # smoke puffs
        for i, (px, py) in enumerate([(13, 28), (16, 29), (19, 28)]):
            if (i + frame) % 2 == 0:
                d.rectangle((px - 1, py, px + 1, py + 1), fill=HS_GRAY_DK)

    # fins (behind body)
    fin_tilt = 1 if state in ("speaking", "tap") and frame % 2 else 0
    outline_poly(d, [(9, 18 + dy), (4, 24 + dy), (5, 27 + dy), (10, 24 + dy)], HS_GREEN_DK, HS_BLACK)
    outline_poly(d, [(23, 18 + dy), (28, 24 + dy), (27, 27 + dy), (22, 24 + dy)], HS_GREEN_DK, HS_BLACK)
    d.line([(8, 20 + dy), (6, 24 + dy)], fill=accent, width=1)
    d.line([(24, 20 + dy), (26, 24 + dy)], fill=accent, width=1)

    # body
    outline_poly(d, [(16, 2 + dy), (21, 7 + dy), (21, 24 + dy), (11, 24 + dy), (11, 7 + dy)], HS_GRAY, HS_BLACK)
    # nose highlight / shading
    d.polygon([(16, 3 + dy), (18, 6 + dy), (14, 6 + dy)], fill=HS_GRAY_LT)
    d.rectangle((12, 13 + dy, 12, 22 + dy), fill=HS_GRAY_DK)
    # green bands
    d.rectangle((12, 10 + dy, 20, 11 + dy), fill=HS_GREEN_DK)
    d.rectangle((12, 22 + dy, 20, 23 + dy), fill=HS_GREEN_DK)
    d.line([(12, 10 + dy), (20, 10 + dy)], fill=accent, width=1)
    # nose sensor / tip
    d.rectangle((15, 2 + dy, 17, 3 + dy), fill=accent)
    if state in ("thinking", "speaking"):
        # antenna/spark
        d.line([(16, 2 + dy), (16, 0 + dy)], fill=accent, width=1)
        d.point((16, 0 + dy), fill=accent)

    # face
    if state == "error":
        d.line([(14, 14 + dy), (15, 15 + dy)], fill=HS_RED, width=1)
        d.line([(14, 15 + dy), (15, 14 + dy)], fill=HS_RED, width=1)
        d.line([(19, 14 + dy), (20, 15 + dy)], fill=HS_RED, width=1)
        d.line([(19, 15 + dy), (20, 14 + dy)], fill=HS_RED, width=1)
        d.line([(15, 18 + dy), (16, 17 + dy), (17, 18 + dy), (18, 18 + dy)], fill=HS_GRAY_DK, width=1)
    elif state == "happy":
        d.line([(13, 15 + dy), (14, 14 + dy)], fill=HS_BLACK, width=1)
        d.line([(19, 15 + dy), (20, 14 + dy)], fill=HS_BLACK, width=1)
        d.line([(15, 18 + dy), (16, 19 + dy), (17, 18 + dy)], fill=HS_BLACK, width=1)
    elif state == "speaking":
        d.rectangle((13, 14 + dy, 13, 15 + dy), fill=HS_BLACK)
        d.rectangle((19, 14 + dy, 19, 15 + dy), fill=HS_BLACK)
        mouth_h = [1, 2, 3, 2][frame]
        d.rectangle((15, 18 + dy, 17, 18 + mouth_h + dy), fill=HS_BLACK)
    elif state == "idle" and frame == 2:
        d.line([(13, 15 + dy), (14, 15 + dy)], fill=HS_BLACK, width=1)
        d.line([(18, 15 + dy), (19, 15 + dy)], fill=HS_BLACK, width=1)
    else:
        d.rectangle((13, 14 + dy, 13, 15 + dy), fill=HS_BLACK)
        d.rectangle((19, 14 + dy, 19, 15 + dy), fill=HS_BLACK)
        d.line([(15, 18 + dy), (16, 18 + dy), (17, 18 + dy)], fill=HS_BLACK, width=1)

    # side light / highlighting
    d.point((12, 9 + dy), fill=HS_GRAY_LT)
    if state == "listening":
        # small radar ping arcs on sides
        for k in (1, 3):
            d.point((8 - k + 1, 14 + dy), fill=accent)
            d.point((24 + k - 1, 14 + dy), fill=accent)

    # state accents
    if state == "thinking":
        for i, (px, py) in enumerate([(25, 6), (28, 10), (25, 14)]):
            if (i + frame) % 2 == 0: d.point((px, py), fill=accent)
    elif state == "speaking":
        for i, (px, py) in enumerate([(4, 10), (2, 13), (4, 16)]):
            if (i + frame) % 2 == 0: d.point((px, py), fill=accent)
    elif state == "happy":
        for i, (px, py) in enumerate([(4, 6), (27, 7), (28, 17), (5, 18)]):
            if (i + frame) % 2 == 0:
                d.point((px, py), fill=HS_AMBER)
                d.point((px + 1, py), fill=accent)
    elif state == "error":
        d.point((16, 21 + dy), fill=HS_RED)  # warning light
    return im


# ---------------------------------------------------------------------------
# Rust: Cinder Moth
# ---------------------------------------------------------------------------
def draw_cinder_moth(frame, state):
    im = new_canvas()
    d = ImageDraw.Draw(im)
    if state == "idle": dy = [0, 0, 1, 0][frame]
    elif state == "listening": dy = [-1, -1, 0, 0][frame]
    elif state == "thinking": dy = [0, -1, 0, 1][frame]
    elif state == "speaking": dy = [0, 1, 0, -1][frame]
    elif state == "happy": dy = [0, -3, -2, -1][frame]
    elif state == "error": dy = [2, 2, 2, 2][frame]
    else: dy = [0, -2, -1, 0][frame]

    if state == "idle": flap = [0, 1, 2, 1][frame]
    elif state == "listening": flap = [1, 0, 1, 0][frame]
    elif state == "thinking": flap = [0, 1, 0, 1][frame]
    elif state == "speaking": flap = [0, 1, 2, 1][frame]
    elif state == "happy": flap = [0, 1, 2, 1][frame]
    elif state == "error": flap = [2, 2, 2, 2][frame]
    else: flap = [0, 1, 0, 1][frame]
    lift = [0, -1, -2, -1][flap]
    drop = [0, 1, 2, 1][flap]

    def wp(x, y, side=1):
        yy = y + dy
        if y <= 11: yy += lift
        elif y >= 14: yy += drop
        xx = x if side == 1 else 32 - x
        return (int(round(xx)), int(round(yy)))

    def pts_warp(pts, side=1):
        return [wp(x, y, side) for x, y in pts]

    # organic wing silhouettes
    lower_outer = [(14, 18), (11, 19), (8, 18), (5, 19), (4, 22), (6, 25), (9, 26), (12, 24), (14, 21)]
    lower_inner = [(13, 20), (10, 21), (8, 20), (6, 21), (6, 23), (8, 24), (10, 24), (12, 22)]
    lower_flame = [(11, 24), (10, 22), (9, 21), (8, 22), (9, 24), (10, 25)]
    upper_outer = [(14, 13), (12, 9), (9, 6), (5, 4), (2, 6), (1, 10), (2, 14), (5, 17), (9, 18), (13, 17), (14, 16)]
    upper_inner = [(13, 14), (11, 10), (8, 8), (5, 7), (4, 10), (5, 14), (8, 16), (11, 16), (13, 16)]
    upper_flame = [(11, 15), (10, 12), (9, 9), (7, 8), (7, 11), (5, 10), (5, 13), (7, 16), (9, 16)]
    upper_flame_inner = [(9, 14), (8, 12), (8, 10), (8, 13), (9, 15)]

    for side in (1, -1):
        # lower wing lobe with ember wisp
        outline_poly(d, pts_warp(lower_outer, side), RUST_DK, RUST_OUT)
        d.polygon(pts_warp(lower_inner, side), fill=RUST)
        d.polygon(pts_warp(lower_flame, side), fill=FLAME)
        d.point(wp(9, 23, side), fill=EMBER)
        # upper flame-shaped wing
        outline_poly(d, pts_warp(upper_outer, side), RUST, RUST_OUT)
        d.polygon(pts_warp(upper_inner, side), fill=RUST_LT)
        d.polygon(pts_warp(upper_flame, side), fill=FLAME)
        d.polygon(pts_warp(upper_flame_inner, side), fill=EMBER)
        d.point(wp(8, 11, side), fill=EMBER_LT)
        d.point(wp(3, 9, side), fill=MOTH_CREAM)
        d.point(wp(4, 10, side), fill=MOTH_CREAM)
        d.point(wp(10, 7, side), fill=MOTH_CREAM)
        d.point(wp(6, 14, side), fill=EMBER)
        d.point(wp(3, 13, side), fill=FLAME_LT)

    # antennae
    if state == "error":
        d.line([(12, 8 + dy), (9, 6 + dy), (7, 7 + dy)], fill=RUST_OUT, width=1)
        d.line([(20, 8 + dy), (23, 6 + dy), (25, 7 + dy)], fill=RUST_OUT, width=1)
        d.point((7, 7 + dy), fill=GOLD_DK); d.point((25, 7 + dy), fill=GOLD_DK)
    else:
        if state == "thinking": sway = [-1, 0, 1, 0][frame]
        elif state == "happy": sway = [1, 0, -1, 0][frame]
        else: sway = 0
        d.line([(12, 8 + dy), (10 + sway, 4 + dy), (9 + sway, 2 + dy)], fill=RUST_OUT, width=2)
        d.line([(12, 8 + dy), (10 + sway, 4 + dy), (9 + sway, 2 + dy)], fill=MOTH_BODY_DK, width=1)
        d.line([(20, 8 + dy), (22 + sway, 4 + dy), (23 + sway, 2 + dy)], fill=RUST_OUT, width=2)
        d.line([(20, 8 + dy), (22 + sway, 4 + dy), (23 + sway, 2 + dy)], fill=MOTH_BODY_DK, width=1)
        d.point((9 + sway, 1 + dy), fill=EMBER); d.point((23 + sway, 1 + dy), fill=EMBER)
        if state in ("thinking", "speaking", "happy") and frame % 2 == 0:
            d.point((8 + sway, 1 + dy), fill=EMBER_LT); d.point((24 + sway, 1 + dy), fill=EMBER_LT)

    # desaturated moss-gray fuzzy body
    outline_ellipse(d, (13, 12 + dy, 19, 23 + dy), MOTH_BODY, RUST_OUT)
    for yy in (15, 18, 21):
        d.line([(14, yy + dy), (18, yy + dy)], fill=MOTH_BODY_DK, width=1)
    for fx, fy, col in [(13, 14, MOTH_BODY_LT), (19, 16, MOTH_BODY_LT), (13, 20, MOTH_BODY_DK),
                        (19, 21, MOTH_BODY_DK), (14, 23, MOTH_BODY_LT), (18, 23, MOTH_BODY_LT)]:
        d.point((fx, fy + dy), fill=col)
    if state in ("thinking", "happy") and frame % 2 == 0:
        d.point((16, 16 + dy), fill=EMBER); d.point((15, 19 + dy), fill=EMBER_LT)
    elif state != "error":
        d.point((16, 17 + dy), fill=MOTH_BODY_DK)

    # skull-shaped head
    outline_ellipse(d, (10, 6 + dy, 22, 16 + dy), MOTH_BONE, RUST_OUT)
    jaw = [(12, 12 + dy), (20, 12 + dy), (19, 15 + dy), (18, 17 + dy), (16, 18 + dy), (14, 17 + dy), (13, 15 + dy)]
    outline_poly(d, jaw, MOTH_BONE, RUST_OUT)
    d.line([(13, 15 + dy), (18, 15 + dy)], fill=MOTH_BONE_SH, width=1)
    # hollow eye sockets
    d.ellipse((11, 9 + dy, 15, 13 + dy), fill=RUST_OUT)
    d.ellipse((17, 9 + dy, 21, 13 + dy), fill=RUST_OUT)
    # nasal cavity
    d.point((15, 13 + dy), fill=RUST_OUT); d.point((16, 13 + dy), fill=RUST_OUT)
    d.point((16, 14 + dy), fill=RUST_OUT)
    # skull highlight / crack
    d.point((12, 7 + dy), fill=MOTH_BONE_SH); d.point((13, 7 + dy), fill=MOTH_BONE_SH)
    if state == "error":
        d.line([(16, 6 + dy), (15, 8 + dy), (16, 10 + dy), (15, 12 + dy)], fill=RUST_OUT, width=1)
    # glowing sockets
    if state == "error":
        d.point((13, 12 + dy), fill=GOLD_DK); d.point((19, 12 + dy), fill=GOLD_DK)
    elif state == "happy":
        for px, py in [(12, 11), (13, 10), (14, 11), (18, 11), (19, 10), (20, 11)]:
            d.point((px, py + dy), fill=EMBER_LT)
        d.point((13, 11 + dy), fill=EMBER); d.point((19, 11 + dy), fill=EMBER)
    elif state == "speaking":
        if frame in (1, 3):
            d.rectangle((13, 11 + dy, 14, 12 + dy), fill=EMBER)
            d.rectangle((18, 11 + dy, 19, 12 + dy), fill=EMBER)
            d.point((13, 11 + dy), fill=EMBER_LT); d.point((18, 11 + dy), fill=EMBER_LT)
        else:
            d.point((13, 12 + dy), fill=EMBER); d.point((19, 12 + dy), fill=EMBER)
    elif state == "idle" and frame == 2:
        d.point((13, 13 + dy), fill=GOLD_DK); d.point((19, 13 + dy), fill=GOLD_DK)
    elif state == "thinking":
        d.rectangle((13, 11 + dy, 14, 12 + dy), fill=EMBER_LT)
        d.rectangle((18, 11 + dy, 19, 12 + dy), fill=EMBER_LT)
        d.point((14, 11 + dy), fill=EMBER); d.point((19, 11 + dy), fill=EMBER)
    elif state == "listening":
        d.rectangle((12, 11 + dy, 14, 13 + dy), fill=EMBER)
        d.rectangle((18, 11 + dy, 20, 13 + dy), fill=EMBER)
        d.point((13, 11 + dy), fill=EMBER_LT); d.point((19, 11 + dy), fill=EMBER_LT)
    else:
        d.rectangle((13, 11 + dy, 14, 12 + dy), fill=EMBER)
        d.rectangle((18, 11 + dy, 19, 12 + dy), fill=EMBER)
        d.point((13, 11 + dy), fill=EMBER_LT); d.point((18, 11 + dy), fill=EMBER_LT)
    # jaw / teeth
    if state == "speaking" and frame in (1, 3):
        d.rectangle((14, 15 + dy, 18, 16 + dy), fill=RUST_OUT)
        d.point((15, 16 + dy), fill=MOTH_BONE); d.point((17, 16 + dy), fill=MOTH_BONE)
    elif state == "error":
        d.line([(14, 16 + dy), (16, 15 + dy), (18, 16 + dy)], fill=RUST_OUT, width=1)
    else:
        for tx in (14, 16, 18):
            d.point((tx, 17 + dy), fill=RUST_OUT)
        d.line([(15, 16 + dy), (17, 16 + dy)], fill=MOTH_BONE_SH, width=1)

    # state accents
    if state == "thinking":
        for i, (px, py) in enumerate([(22, 5), (25, 8), (22, 11)]):
            if (i + frame) % 2 == 0: d.point((px, py + dy), fill=EMBER)
    elif state == "speaking":
        for i, (px, py) in enumerate([(3, 8), (2, 12), (3, 15)]):
            if (i + frame) % 2 == 0: d.point((px, py + dy), fill=EMBER_LT)
    elif state == "happy":
        for i, (px, py) in enumerate([(4, 5), (27, 6), (28, 14), (4, 19)]):
            if (i + frame) % 2 == 0:
                d.point((px, py + dy), fill=EMBER_LT); d.point((px + 1, py + dy), fill=EMBER)
    elif state == "error":
        d.point((23, 13 + dy), fill=GOLD_DK); d.point((24, 14 + dy), fill=GOLD_DK)
        d.point((6, 24 + dy), fill=MOTH_BONE_SH); d.point((8, 26 + dy), fill=MOTH_BONE_SH)
    return im


# ---------------------------------------------------------------------------
# Rust: Granite Golem
# ---------------------------------------------------------------------------
def draw_granite_golem(frame, state):
    im = new_canvas()
    d = ImageDraw.Draw(im)
    if state == "idle": dy = [0, 0, 1, 0][frame]
    elif state == "listening": dy = [-1, -1, 0, 0][frame]
    elif state == "thinking": dy = [0, -1, 0, 1][frame]
    elif state == "speaking": dy = [0, 1, 0, -1][frame]
    elif state == "happy": dy = [0, -3, -2, -1][frame]
    elif state == "error": dy = [2, 3, 3, 2][frame]
    else: dy = [0, -2, -1, 0][frame]

    # legs (fixed ground) — black base with white/red granite flecks
    for lx in (9, 18):
        outline_rect(d, (lx, 23, lx + 4, 29), GRANITE, GRANITE_OUT)
        d.rectangle((lx, 28, lx + 4, 29), fill=GRANITE_OUT)
        d.point((lx + 1, 25), fill=GRANITE_LT)
        d.point((lx + 3, 26), fill=GRANITE_RED)
        d.point((lx + 2, 27), fill=GRANITE_MID)

    arm_dy = 0
    if state == "thinking":
        arm_dy = [-2, -1, -2, -1][frame]
        left_hand_up = True
    elif state == "happy":
        arm_dy = [-3, -4, -3, -2][frame]
        left_hand_up = True
    elif state == "speaking":
        arm_dy = [0, 1, 0, -1][frame]
        left_hand_up = False
    elif state == "listening":
        arm_dy = [-1, -2, -1, -1][frame]
        left_hand_up = False
    elif state == "error":
        arm_dy = [2, 3, 3, 2][frame]
        left_hand_up = False
    else:
        arm_dy = [0, 1, 0, -1][frame]
        left_hand_up = False

    # right arm — black base with white and red mineral patches
    outline_poly(d, [(22, 12 + arm_dy), (28, 11 + arm_dy), (29, 20 + arm_dy), (25, 25 + arm_dy), (22, 22 + arm_dy)], GRANITE, GRANITE_OUT)
    d.polygon([(24, 14 + arm_dy), (27, 14 + arm_dy), (27, 20 + arm_dy), (25, 22 + arm_dy)], fill=GRANITE_MID)
    d.polygon([(24, 15 + arm_dy), (26, 15 + arm_dy), (27, 18 + arm_dy), (25, 19 + arm_dy)], fill=GRANITE_LT)
    d.polygon([(25, 20 + arm_dy), (27, 20 + arm_dy), (26, 23 + arm_dy)], fill=GRANITE_RED)
    d.point((25, 14 + arm_dy), fill=GRANITE_OUT)
    d.point((24, 21 + arm_dy), fill=GRANITE_RED_DK)
    d.point((26, 17 + arm_dy), fill=GRANITE_RED)
    d.point((26, 16 + arm_dy), fill=MOSS)
    # left arm
    if left_hand_up:
        outline_poly(d, [(9, 12 + arm_dy), (3, 9 + arm_dy), (1, 15 + arm_dy), (4, 22 + arm_dy), (8, 21 + arm_dy)], GRANITE, GRANITE_OUT)
        d.polygon([(7, 14 + arm_dy), (4, 12 + arm_dy), (3, 16 + arm_dy), (5, 19 + arm_dy)], fill=GRANITE_MID)
        d.polygon([(6, 14 + arm_dy), (4, 13 + arm_dy), (3, 16 + arm_dy), (5, 17 + arm_dy)], fill=GRANITE_LT)
        d.point((4, 18 + arm_dy), fill=GRANITE_RED)
        d.point((3, 19 + arm_dy), fill=GRANITE_OUT)
        d.point((6, 20 + arm_dy), fill=GRANITE_RED_DK)
    else:
        outline_poly(d, [(9, 12 + arm_dy), (3, 13 + arm_dy), (2, 21 + arm_dy), (6, 25 + arm_dy), (9, 22 + arm_dy)], GRANITE, GRANITE_OUT)
        d.polygon([(8, 14 + arm_dy), (5, 15 + arm_dy), (4, 20 + arm_dy), (6, 22 + arm_dy)], fill=GRANITE_MID)
        d.polygon([(7, 15 + arm_dy), (5, 16 + arm_dy), (5, 19 + arm_dy), (6, 20 + arm_dy)], fill=GRANITE_LT)
        d.point((4, 21 + arm_dy), fill=GRANITE_RED)
        d.point((4, 18 + arm_dy), fill=GRANITE_OUT)
        d.point((3, 22 + arm_dy), fill=GRANITE_RED_DK)
    # moss on left shoulder
    d.rectangle((4, 13 + arm_dy, 6, 15 + arm_dy), fill=MOSS)
    d.point((5, 12 + arm_dy), fill=MOSS_LT)

    # torso/head block — black granite base with white/red crystal clusters
    bod = [(9, 8 + dy), (12, 6 + dy), (20, 6 + dy), (23, 9 + dy), (24, 16 + dy), (22, 22 + dy), (18, 23 + dy), (14, 23 + dy), (9, 21 + dy), (8, 14 + dy)]
    outline_poly(d, bod, GRANITE, GRANITE_OUT)
    # mid-tone rock facet
    d.polygon([(10, 10 + dy), (13, 8 + dy), (19, 8 + dy), (22, 10 + dy), (21, 15 + dy), (17, 16 + dy), (12, 15 + dy)], fill=GRANITE_MID)
    # white quartz/feldspar crystal patches
    d.polygon([(11, 7 + dy), (15, 6 + dy), (17, 8 + dy), (14, 9 + dy), (11, 9 + dy)], fill=GRANITE_LT)
    d.polygon([(18, 7 + dy), (21, 8 + dy), (22, 10 + dy), (19, 10 + dy)], fill=GRANITE_LT)
    d.polygon([(12, 15 + dy), (15, 14 + dy), (16, 17 + dy), (14, 19 + dy), (11, 18 + dy)], fill=GRANITE_LT)
    d.polygon([(11, 20 + dy), (13, 19 + dy), (14, 21 + dy), (12, 21 + dy)], fill=GRANITE_LT)
    # red feldspar patches
    d.polygon([(9, 13 + dy), (12, 13 + dy), (13, 16 + dy), (10, 16 + dy)], fill=GRANITE_RED)
    d.polygon([(19, 14 + dy), (22, 15 + dy), (22, 19 + dy), (20, 20 + dy)], fill=GRANITE_RED)
    d.polygon([(20, 15 + dy), (21, 16 + dy), (21, 18 + dy), (20, 18 + dy)], fill=GRANITE_RED_DK)
    # black shadow facets + crystal flecks
    d.polygon([(10, 19 + dy), (14, 21 + dy), (18, 21 + dy), (22, 19 + dy), (21, 21 + dy), (17, 22 + dy), (12, 22 + dy)], fill=GRANITE_DK)
    for fx, fy, col in [
        (15, 10, GRANITE_LT), (20, 11, GRANITE_LT), (11, 12, GRANITE_RED),
        (18, 13, GRANITE_RED), (14, 16, GRANITE_RED), (21, 12, GRANITE_RED),
        (17, 15, GRANITE_OUT), (10, 18, GRANITE_OUT), (22, 21, GRANITE_OUT),
        (15, 21, GRANITE_RED), (18, 19, GRANITE_LT), (16, 19, GRANITE_RED_DK),
        (19, 16, GRANITE_RED), (12, 20, GRANITE_OUT), (19, 21, GRANITE_LT),
    ]:
        d.point((fx, fy + dy), fill=col)
    # cracks + moss patches
    d.line([(20, 10 + dy), (18, 13 + dy), (19, 15 + dy)], fill=GRANITE_OUT, width=1)
    d.line([(12, 17 + dy), (14, 19 + dy)], fill=GRANITE_RED_DK, width=1)
    d.rectangle((11, 19 + dy, 13, 20 + dy), fill=MOSS)
    d.point((12, 18 + dy), fill=MOSS_LT)
    d.rectangle((20, 16 + dy, 22, 17 + dy), fill=MOSS_DK)
    # brow ridge
    d.line([(11, 10 + dy), (15, 10 + dy)], fill=GRANITE_OUT, width=1)
    d.line([(18, 10 + dy), (22, 10 + dy)], fill=GRANITE_OUT, width=1)
    # eyes
    if state == "error":
        d.line([(12, 12 + dy), (14, 13 + dy)], fill=GRANITE_OUT, width=1)
        d.line([(20, 12 + dy), (18, 13 + dy)], fill=GRANITE_OUT, width=1)
        d.point((16, 12 + dy), fill=MOSS_LT)
    elif state == "happy":
        d.point((13, 12 + dy), fill=EMBER); d.point((14, 11 + dy), fill=EMBER_LT)
        d.point((19, 11 + dy), fill=EMBER_LT); d.point((20, 12 + dy), fill=EMBER)
    elif state == "idle" and frame == 2:
        d.line([(13, 12 + dy), (14, 12 + dy)], fill=GRANITE_OUT, width=1)
        d.line([(18, 12 + dy), (19, 12 + dy)], fill=GRANITE_OUT, width=1)
    elif state in ("thinking", "listening"):
        d.rectangle((12, 11 + dy, 14, 13 + dy), fill=GRANITE_OUT)
        d.rectangle((18, 11 + dy, 20, 13 + dy), fill=GRANITE_OUT)
        d.point((13, 12 + dy), fill=EMBER_LT if state == "thinking" else EMBER)
        d.point((19, 12 + dy), fill=EMBER_LT if state == "thinking" else EMBER)
    else:
        d.rectangle((13, 11 + dy, 14, 13 + dy), fill=EMBER)
        d.rectangle((19, 11 + dy, 20, 13 + dy), fill=EMBER)
        d.point((14, 12 + dy), fill=EMBER_LT)
    # mouth / jaw
    if state == "speaking":
        mh = [1, 2, 2, 1][frame]
        d.rectangle((14, 16 + dy, 18, 16 + mh + dy), fill=GRANITE_OUT)
        d.line([(15, 17 + dy), (17, 17 + dy)], fill=RUST_DK)
    elif state == "error":
        d.line([(13, 17 + dy), (16, 15 + dy), (19, 17 + dy)], fill=GRANITE_OUT, width=1)
    elif state == "happy":
        d.line([(13, 15 + dy), (16, 17 + dy), (19, 15 + dy)], fill=GRANITE_OUT, width=1)
    else:
        d.line([(14, 16 + dy), (18, 16 + dy)], fill=GRANITE_OUT, width=1)
        d.point((16, 17 + dy), fill=GRANITE_OUT)

    # state accents
    if state == "thinking":
        for i, (px, py) in enumerate([(25, 6), (27, 10), (24, 14)]):
            if (i + frame) % 2 == 0: d.point((px, py), fill=EMBER)
        d.point((6, 6 + dy), fill=GRANITE_LT)
    elif state == "speaking":
        for i, (px, py) in enumerate([(3, 11), (1, 14), (3, 17)]):
            if (i + frame) % 2 == 0: d.point((px, py), fill=GRANITE_LT)
    elif state == "happy":
        for i, (px, py) in enumerate([(4, 4), (27, 5), (28, 15), (4, 20)]):
            if (i + frame) % 2 == 0:
                d.point((px, py), fill=EMBER_LT); d.point((px + 1, py), fill=EMBER)
    elif state == "error":
        if frame % 2 == 0:
            d.point((25, 26), fill=GRANITE_LT); d.point((27, 23), fill=GRANITE_RED)
            d.point((5, 27), fill=GRANITE_LT)
    return im


# ---------------------------------------------------------------------------
# Rust: Rusty Spider Robot
# ---------------------------------------------------------------------------
def draw_rusty_spider(frame, state):
    im = new_canvas()
    d = ImageDraw.Draw(im)
    if state == "idle": dy = [0, 0, 1, 0][frame]
    elif state == "listening": dy = [-1, -1, 0, 0][frame]
    elif state == "thinking": dy = [0, -1, 0, 1][frame]
    elif state == "speaking": dy = [0, 1, 0, -1][frame]
    elif state == "happy": dy = [0, -2, -1, 0][frame]
    elif state == "error": dy = [1, 2, 2, 1][frame]
    else: dy = [0, -2, -1, 0][frame]

    # legs: 3 per side; phase per frame/state
    phase = frame
    if state == "thinking": phase = (frame * 2) % 4
    if state == "happy": phase = (frame + 1) % 4
    if state == "error": phase = 0

    def leg_pts(side, idx):
        # attachment near body sides
        ax = 16 + side * 6
        ay = 15 + dy + idx * 3
        # rest positions plus step offsets
        step = 0
        if state != "error":
            step = -1 if (phase + idx + (0 if side < 0 else 1)) % 2 == 0 else 1
        else:
            # curl legs inward/down
            return [(ax, ay), (ax + side * 4, ay + 5), (ax + side * 2, ay + 9)]
        if state == "happy" and idx == 1:
            return [(ax, ay), (ax + side * 5, ay - 4), (ax + side * 7, ay - 7)]
        if state == "listening" and idx == 0:
            return [(ax, ay), (ax + side * 5, ay - 3), (ax + side * 8, ay - 4)]
        p1 = (ax + side * 4, ay + 1 + step)
        p2 = (ax + side * 6, ay + 5 + step * 2)
        p3 = (ax + side * 6, ay + 8 + (0 if step > 0 else 1))
        return [(ax, ay), p1, p2, p3]

    for side in (-1, 1):
        for idx in range(3):
            pts = leg_pts(side, idx)
            # outline then inner color
            for w, col in ((3, RUST_OUT), (1, GEAR)):
                d.line(pts, fill=col, width=w)
            # highlight joint
            jx, jy = pts[1]
            d.point((jx, jy), fill=STEEL_LT if state != "error" else GEAR)
            # rust tip at foot
            fx, fy = pts[-1]
            d.rectangle((fx - (1 if side < 0 else 0), fy, fx + (1 if side > 0 else 0), fy + 1), fill=RUST)

    # small moss patch / leaf on back
    d.rectangle((19, 12 + dy, 22, 14 + dy), fill=MOSS)
    d.point((21, 11 + dy), fill=MOSS_LT)

    # round rust body / head
    outline_ellipse(d, (8, 9 + dy, 24, 24 + dy), RUST, RUST_OUT)
    # panel plates / rust shading
    d.arc((9, 10 + dy, 23, 23 + dy), 200, 340, fill=RUST_LT, width=2)
    d.line([(10, 21 + dy), (22, 21 + dy)], fill=RUST_DK, width=1)
    d.line([(16, 10 + dy), (16, 22 + dy)], fill=RUST_DK, width=1)
    # rivets
    for rx, ry in [(11, 12), (21, 12), (11, 20), (21, 20)]:
        d.point((rx, ry + dy), fill=STEEL_LT)
    # gear/bolt center
    d.ellipse((14, 14 + dy, 18, 18 + dy), fill=GEAR, outline=GEAR_DARK)
    d.point((16, 16 + dy), fill=STEEL_LT)

    # face eyes (front lower center)
    if state == "error":
        d.line([(11, 16 + dy), (13, 18 + dy)], fill=EMBER_LT, width=1)
        d.line([(13, 16 + dy), (11, 18 + dy)], fill=EMBER_LT, width=1)
        d.line([(19, 16 + dy), (21, 18 + dy)], fill=EMBER_LT, width=1)
        d.line([(21, 16 + dy), (19, 18 + dy)], fill=EMBER_LT, width=1)
    elif state == "happy":
        d.line([(10, 17 + dy), (12, 15 + dy)], fill=EMBER, width=1)
        d.line([(20, 17 + dy), (22, 15 + dy)], fill=EMBER, width=1)
    elif state == "idle" and frame == 2:
        d.line([(11, 17 + dy), (13, 17 + dy)], fill=EMBER_LT, width=1)
        d.line([(19, 17 + dy), (21, 17 + dy)], fill=EMBER_LT, width=1)
    elif state in ("listening", "thinking"):
        # big attentive lenses
        d.rectangle((10, 15 + dy, 12, 17 + dy), fill=GEAR_DARK)
        d.rectangle((20, 15 + dy, 22, 17 + dy), fill=GEAR_DARK)
        d.point((11, 16 + dy), fill=EMBER_LT); d.point((21, 16 + dy), fill=EMBER_LT)
        if state == "thinking" and frame % 2 == 0:
            d.point((12, 15 + dy), fill=EMBER); d.point((22, 15 + dy), fill=EMBER)
    else:
        d.rectangle((11, 16 + dy, 11, 17 + dy), fill=EMBER_LT)
        d.rectangle((21, 16 + dy, 21, 17 + dy), fill=EMBER_LT)
    # little mouth vent
    if state == "speaking":
        if frame % 2: d.rectangle((15, 19 + dy, 17, 20 + dy), fill=GEAR_DARK)
        else: d.line([(15, 20 + dy), (17, 20 + dy)], fill=GEAR_DARK, width=1)
    elif state == "error":
        d.line([(14, 21 + dy), (18, 21 + dy)], fill=GEAR_DARK, width=1)
    else:
        d.line([(15, 20 + dy), (17, 20 + dy)], fill=GEAR_DARK, width=1)

    # antennae on top
    if state != "error":
        sway = [0, 1, 0, -1][frame] if state == "thinking" else [0, 0, 0, 0][frame]
        d.line([(12, 9 + dy), (10 + sway, 5 + dy), (9 + sway, 4 + dy)], fill=GEAR_DARK, width=2)
        d.line([(12, 9 + dy), (10 + sway, 5 + dy), (9 + sway, 4 + dy)], fill=GEAR, width=1)
        d.line([(20, 9 + dy), (22 + sway, 5 + dy), (23 + sway, 4 + dy)], fill=GEAR_DARK, width=2)
        d.line([(20, 9 + dy), (22 + sway, 5 + dy), (23 + sway, 4 + dy)], fill=GEAR, width=1)
        d.point((9 + sway, 3 + dy), fill=EMBER)
        d.point((23 + sway, 3 + dy), fill=EMBER)
    else:
        d.line([(12, 9 + dy), (8, 7 + dy)], fill=GEAR_DARK, width=2)
        d.line([(20, 9 + dy), (24, 7 + dy)], fill=GEAR_DARK, width=2)

    # state accents
    if state == "thinking":
        for i, (px, py) in enumerate([(26, 5), (29, 9), (26, 13)]):
            if (i + frame) % 2 == 0: d.point((px, py), fill=EMBER)
    elif state == "speaking":
        for i, (px, py) in enumerate([(2, 9), (0, 13), (2, 17)]):
            if (i + frame) % 2 == 0: d.point((px, py), fill=EMBER_LT)
    elif state == "happy":
        for i, (px, py) in enumerate([(3, 5), (28, 6), (28, 22), (3, 23)]):
            if (i + frame) % 2 == 0:
                d.point((px, py), fill=EMBER_LT); d.point((px + 1, py), fill=EMBER)
    elif state == "error":
        d.point((25, 25 + dy), fill=GEAR); d.point((5, 26 + dy), fill=GEAR)
    return im


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------
CANDIDATES = {
    "scribe-ibis": {
        "name": "Scribe Ibis", "theme": "thoth", "draw": draw_ibis,
        "bg": (11, 27, 46, 255), "fg": (245, 240, 228, 255), "accent": (212, 175, 90, 255),
        "muted": (167, 188, 208, 255), "font": "Spectral-Bold.ttf",
    },
    "reed-papyrus": {
        "name": "Reed & Papyrus", "theme": "thoth", "draw": draw_reed_papyrus,
        "bg": (11, 27, 46, 255), "fg": (245, 240, 228, 255), "accent": (212, 175, 90, 255),
        "muted": (167, 188, 208, 255), "font": "Spectral-Bold.ttf",
    },
    "blip": {
        "name": "Blip", "theme": "high-speed", "draw": draw_blip,
        "bg": (3, 8, 6, 255), "fg": (201, 255, 216, 255), "accent": (124, 255, 155, 255),
        "muted": (147, 163, 154, 255), "font": "Archivo-VF.ttf",
    },
    "target-lock": {
        "name": "Target Lock", "theme": "high-speed", "draw": draw_target_lock,
        "bg": (3, 8, 6, 255), "fg": (201, 255, 216, 255), "accent": (124, 255, 155, 255),
        "muted": (147, 163, 154, 255), "font": "Archivo-VF.ttf",
    },
    "missile": {
        "name": "Missile", "theme": "high-speed", "draw": draw_missile,
        "bg": (3, 8, 6, 255), "fg": (201, 255, 216, 255), "accent": (124, 255, 155, 255),
        "muted": (147, 163, 154, 255), "font": "Archivo-VF.ttf",
    },
    "cinder-moth": {
        "name": "Cinder Moth", "theme": "rust", "draw": draw_cinder_moth,
        "bg": (246, 240, 227, 255), "fg": (28, 26, 23, 255), "accent": (156, 74, 43, 255),
        "muted": (95, 83, 69, 255), "font": "EBGaramond-VF.ttf",
    },
    "granite-golem": {
        "name": "Granite Golem", "theme": "rust", "draw": draw_granite_golem,
        "bg": (246, 240, 227, 255), "fg": (28, 26, 23, 255), "accent": (156, 74, 43, 255),
        "muted": (95, 83, 69, 255), "font": "EBGaramond-VF.ttf",
    },
    "rusty-spider": {
        "name": "Rusty Spider Robot", "theme": "rust", "draw": draw_rusty_spider,
        "bg": (246, 240, 227, 255), "fg": (28, 26, 23, 255), "accent": (156, 74, 43, 255),
        "muted": (95, 83, 69, 255), "font": "EBGaramond-VF.ttf",
    },
}


def make_sheet(meta):
    sheet = Image.new("RGBA", (TILE * FRAMES, TILE * len(STATES)), (0, 0, 0, 0))
    for r, state in enumerate(STATES):
        for c in range(FRAMES):
            clean_state = state
            tile = meta["draw"](c, clean_state)
            sheet.alpha_composite(tile, (c * TILE, r * TILE))
    return sheet


def make_contact_sheet(cid, meta, sheet):
    scale = SHEET_SCALE
    tile_s = TILE * scale
    label_w = 150
    pad = 18
    head_h = 64
    # grid with labels + row names
    width = pad * 2 + label_w + FRAMES * (tile_s + 6)
    height = pad * 2 + head_h + len(STATES) * (tile_s + 6)
    img = Image.new("RGBA", (width, height), meta["bg"])
    d = ImageDraw.Draw(img)
    try:
        title_font = ImageFont.truetype(str(FONTS / meta["font"]), 26)
        state_font = ImageFont.truetype(str(FONTS / "FiraMono-Regular.otf"), 13)
        sub_font = ImageFont.truetype(str(FONTS / "FiraMono-Regular.otf"), 12)
    except Exception:
        title_font = state_font = sub_font = ImageFont.load_default()
    d.text((pad, pad - 2), meta["name"], font=title_font, fill=meta["fg"])
    d.text((pad, pad + 32), f"{cid}.png  ·  32×32  ·  4 frames  ·  theme: {meta['theme']}",
           font=sub_font, fill=meta["muted"])
    # subtle panel outline per row
    for r, state in enumerate(STATES):
        y = pad + head_h + r * (tile_s + 6)
        d.text((pad, y + tile_s // 2 - 8), state, font=state_font, fill=meta["accent"])
        for c in range(FRAMES):
            x = pad + label_w + c * (tile_s + 6)
            # checkerboard / cell background
            d.rectangle((x, y, x + tile_s, y + tile_s), outline=meta["muted"])
            frame = sheet.crop((c * TILE, r * TILE, (c + 1) * TILE, (r + 1) * TILE))
            frame = frame.resize((tile_s, tile_s), Image.Resampling.NEAREST)
            img.alpha_composite(frame, (x, y))
    return img


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    SHEETS.mkdir(parents=True, exist_ok=True)
    for cid, meta in CANDIDATES.items():
        sheet = make_sheet(meta)
        sheet.save(OUT / f"{cid}.png", optimize=True)
        contact = make_contact_sheet(cid, meta, sheet)
        contact.convert("RGB").save(SHEETS / f"{cid}.png", optimize=True)
        print(f"wrote {cid}.png + sheets/{cid}.png")


if __name__ == "__main__":
    main()
