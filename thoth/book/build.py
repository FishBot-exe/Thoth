#!/usr/bin/env python3
"""Build a PDF from a vault Markdown file using the Rulebook or General template.

Runs locally with pandoc and tectonic (or compatible CLI tools).
The Markdown file stays in the vault; LaTeX wrappers are generated in a temp
directory from the front matter, so there is no per-version .tex to maintain.

Templates:
  rulebook   — Rulebook house style (cover, parchment, callouts, ornaments)
  general — clean neutral document style for arbitrary Markdown (no cover/house-style ornaments)

Front matter (all optional; supported fields vary by template):
  title, subtitle, version, date, author, credits (multiline |), highlights (list),
  toc (bool), cover (bool; Rulebook only), type (book => toc/cover defaults true)

Output: <out>/<slug>.pdf (default slug = input filename stem).
Prints one JSON object to stdout.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path

FRONT_KEYS = ("title", "subtitle", "version", "date", "author", "credits",
              "highlights", "toc", "cover", "type")
TEMPLATES = ("rulebook", "general")
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".pdf"}


class BuildError(RuntimeError):
    pass


def normalize_template(template):
    name = str(template or "rulebook").strip().lower()
    if name not in TEMPLATES:
        raise BuildError(f"unknown template: {template} (choose one of: {', '.join(TEMPLATES)})")
    return name


def _bool_flag(value, default=False):
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() in ("true", "yes", "on", "1")
    return bool(value)


def _parse_scalar(raw):
    raw = raw.strip()
    if not raw:
        return ""
    if raw.startswith('"'):
        try:
            return json.loads(raw)
        except Exception:
            return raw.strip('"')
    if raw.startswith("'") and raw.endswith("'") and len(raw) >= 2:
        return raw[1:-1].replace("''", "'")
    low = raw.lower()
    if low in ("true", "yes", "on"):
        return True
    if low in ("false", "no", "off"):
        return False
    if low in ("null", "~"):
        return None
    if re.fullmatch(r"-?\d+", raw):
        return int(raw)
    if re.fullmatch(r"-?\d+\.\d+", raw):
        return float(raw)
    return raw


def parse_front_matter(text):
    """Parse a minimal YAML front matter block -> (dict, body)."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.startswith("---\n"):
        return {}, text
    lines = text.split("\n")
    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        return {}, text
    header = lines[1:end_idx]
    body = "\n".join(lines[end_idx + 1:])
    if body.startswith("\n"):
        body = body[1:]
    fm = {}
    i = 0
    while i < len(header):
        line = header[i]
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        if ":" not in line:
            i += 1
            continue
        key, rest = line.split(":", 1)
        key = key.strip()
        rest = rest.strip()
        if rest in ("|", "|-", ">", ">-"):
            style = rest[0]
            i += 1
            block = []
            while i < len(header):
                nxt = header[i]
                if nxt.strip() == "":
                    block.append("")
                    i += 1
                    continue
                if not (nxt.startswith(" ") or nxt.startswith("\t")):
                    break
                block.append(nxt)
                i += 1
            nonempty = [b for b in block if b.strip()]
            indent = min((len(b) - len(b.lstrip(" \t")) for b in nonempty), default=0)
            stripped = [b[indent:] if len(b) >= indent else "" for b in block]
            while stripped and stripped[-1] == "":
                stripped.pop()
            value = "\n".join(stripped) if style == "|" else " ".join(s.strip() for s in stripped if s.strip())
            fm[key] = value
            continue
        if rest == "":
            # maybe a list on following indented lines
            j = i + 1
            items = []
            while j < len(header):
                nxt = header[j]
                if nxt.strip() == "":
                    j += 1
                    continue
                m = re.match(r"^\s*-\s+(.*)$", nxt)
                if not m:
                    break
                items.append(_parse_scalar(m.group(1)))
                j += 1
            if items:
                fm[key] = items
                i = j
                continue
            fm[key] = ""
            i += 1
            continue
        if rest.startswith("[") and rest.endswith("]"):
            inner = rest[1:-1].strip()
            fm[key] = [_parse_scalar(p) for p in inner.split(",")] if inner else []
        else:
            fm[key] = _parse_scalar(rest)
        i += 1
    return fm, body


def tex_escape(value):
    text = "" if value is None else str(value)
    out = []
    for ch in text:
        if ch == "\\":
            out.append(r"\textbackslash{}")
        elif ch in "{}":
            out.append("\\" + ch)
        elif ch == "$":
            out.append(r"\$")
        elif ch == "&":
            out.append(r"\&")
        elif ch == "#":
            out.append(r"\#")
        elif ch == "^":
            out.append(r"\textasciicircum{}")
        elif ch == "_":
            out.append(r"\_")
        elif ch == "%":
            out.append(r"\%")
        elif ch == "~":
            out.append(r"\textasciitilde{}")
        else:
            out.append(ch)
    return "".join(out)


def text_to_paragraphs(value):
    """Escape a multiline plain-text field -> LaTeX paragraphs separated by \\par."""
    if not value:
        return ""
    lines = str(value).strip().splitlines()
    out = []
    for line in lines:
        s = line.strip()
        if not s:
            out.append("\\par")
        else:
            out.append(tex_escape(s) + "\\par")
    # collapse duplicate \\par
    cleaned = []
    for x in out:
        if x == "\\par" and cleaned and cleaned[-1] == "\\par":
            continue
        cleaned.append(x)
    return "\n".join(cleaned)


def compose_general_wrapper(fm, title_fallback="Document"):
    """Clean general-document wrapper: no cover page, parchment, or house-style ornaments."""
    title = str(fm.get("title") or "").strip()
    subtitle = str(fm.get("subtitle") or "").strip()
    version = str(fm.get("version") or "").strip()
    date = str(fm.get("date") or "").strip()
    author = str(fm.get("author") or "").strip()
    credits = fm.get("credits") or ""
    highlights = fm.get("highlights") or []
    if isinstance(highlights, str):
        highlights = [highlights] if highlights.strip() else []
    doc_type = str(fm.get("type") or "").strip().lower()
    toc = fm.get("toc")
    if toc is None:
        toc = doc_type == "book"
    toc = _bool_flag(toc, False)
    watermark = str(fm.get("watermark") or "").strip().lower()
    header_title = tex_escape(title or title_fallback)

    parts = []
    parts.append("\\documentclass[11pt]{article}")
    parts.append("\\usepackage{general}")
    parts.append(f"\\renewcommand{{\\generaltitle}}{{{header_title}}}")
    parts.append("\\begin{document}")
    parts.append("")
    if watermark == "thoth":
        parts.append("\\thothwatermark")
        parts.append("")

    bullet = " \\textbullet{} "
    if title:
        parts.append("\\begin{center}")
        parts.append(f"{{\\sffamily\\bfseries\\fontsize{{24}}{{28}}\\selectfont {tex_escape(title)}\\par}}")
        sub_bits = []
        if subtitle:
            sub_bits.append(tex_escape(subtitle))
        if version:
            sub_bits.append(tex_escape(version))
        if sub_bits:
            parts.append("\\vspace{4pt}")
            parts.append(f"{{\\sffamily\\large\\color{{generalaccent}}{bullet.join(sub_bits)}\\par}}")
        if author:
            parts.append("\\vspace{4pt}")
            parts.append(f"{{\\sffamily\\normalsize\\color{{generalink}}{tex_escape(author)}\\par}}")
        if date:
            parts.append("\\vspace{2pt}")
            parts.append(f"{{\\sffamily\\small\\color{{generalmuted}}{tex_escape(date)}\\par}}")
        parts.append("\\end{center}")
        parts.append("\\vspace{8pt}")
        parts.append("")

    if credits:
        parts.append("\\section*{Credits}")
        parts.append("{\\setlength{\\parskip}{0.2em}")
        parts.append(text_to_paragraphs(credits))
        parts.append("}")
        parts.append("")
    if highlights:
        parts.append("\\section*{Version highlights}")
        parts.append("{\\setlength{\\parskip}{0.2em}")
        parts.append("\\begin{itemize}")
        for item in highlights:
            parts.append(f"\\item {tex_escape(item)}")
        parts.append("\\end{itemize}")
        parts.append("}")
        parts.append("")

    if toc:
        if title or credits or highlights:
            parts.append("\\newpage")
        parts.append("\\tableofcontents")
        parts.append("\\newpage")

    parts.append("% ---- body")
    parts.append("\\input{body.tex}")
    parts.append("")
    parts.append("\\end{document}")
    return "\n".join(parts) + "\n"


def compose_wrapper(fm, title_fallback="Document", template="rulebook"):
    template = normalize_template(template)
    if template == "general":
        return compose_general_wrapper(fm, title_fallback)
    rulebook_bullet = " \\textbullet{} "
    title = str(fm.get("title") or "").strip()
    subtitle = str(fm.get("subtitle") or "").strip()
    version = str(fm.get("version") or "").strip()
    date = str(fm.get("date") or "").strip()
    credits = fm.get("credits") or ""
    highlights = fm.get("highlights") or []
    if isinstance(highlights, str):
        highlights = [highlights] if highlights.strip() else []
    doc_type = str(fm.get("type") or "").strip().lower()
    cover = fm.get("cover")
    if cover is None:
        cover = doc_type == "book"
    cover = bool(cover) if not isinstance(cover, str) else cover.strip().lower() in ("true", "yes", "on", "1")
    toc = fm.get("toc")
    if toc is None:
        toc = doc_type == "book"
    toc = bool(toc) if not isinstance(toc, str) else toc.strip().lower() in ("true", "yes", "on", "1")
    header_title = tex_escape(title or title_fallback)

    parts = []
    parts.append("\\documentclass[11pt]{article}")
    parts.append("\\usepackage{rulebook}")
    parts.append(f"\\renewcommand{{\\rulebooktitle}}{{{header_title}}}")
    parts.append("\\begin{document}")
    parts.append("")

    if cover:
        parts.append("% ---- cover page")
        parts.append("\\begin{titlepage}")
        parts.append("  \\thispagestyle{empty}")
        parts.append("  \\centering")
        parts.append("  \\vspace*{\\fill}")
        cover_title = tex_escape(title or title_fallback)
        parts.append(f"  {{\\handfont\\fontsize{{96}}{{100}}\\selectfont\\color{{rulebookmargin}}{cover_title}}}")
        parts.append("  \\vspace{12pt}")
        sub_bits = []
        if subtitle:
            sub_bits.append(f"\\MakeUppercase{{{tex_escape(subtitle)}}}")
        if version:
            sub_bits.append(tex_escape(version))
        if sub_bits:
            parts.append(f"  {{\\sffamily\\large\\color{{rulebookmoss}}{rulebook_bullet.join(sub_bits)}}}")
        parts.append("  \\vspace*{\\fill}")
        if date:
            parts.append(f"  {{\\sffamily\\footnotesize\\color{{rulebookmargin}}{tex_escape(date)}}}")
        parts.append("\\end{titlepage}")
        parts.append("")

    if credits or highlights:
        if cover:
            parts.append("\\thispagestyle{plain}")
        if credits:
            parts.append("\\section*{Credits}")
            parts.append("{\\setlength{\\parskip}{0.2em}")
            parts.append(text_to_paragraphs(credits))
            parts.append("}")
            parts.append("")
        if highlights:
            parts.append("\\section*{Version highlights}")
            parts.append("{\\setlength{\\parskip}{0.2em}")
            parts.append("\\begin{itemize}[label={\\color{rulebookrust}\\tiny$\\blacklozenge$}]")
            for item in highlights:
                parts.append(f"\\item {tex_escape(item)}")
            parts.append("\\end{itemize}")
            parts.append("}")
            parts.append("")

    if toc:
        if cover or credits or highlights:
            parts.append("\\newpage")
        parts.append("\\tableofcontents")
        parts.append("\\newpage")
    elif cover:
        parts.append("\\newpage")

    if not cover and title:
        parts.append("\\begin{center}")
        parts.append(f"{{\\sffamily\\bfseries\\fontsize{{24}}{{28}}\\selectfont\\color{{rulebookrust}}{tex_escape(title)}\\par}}")
        sub_bits = []
        if subtitle:
            sub_bits.append(tex_escape(subtitle))
        if version:
            sub_bits.append(tex_escape(version))
        if sub_bits:
            parts.append("\\vspace{4pt}")
            parts.append(f"{{\\sffamily\\large\\color{{rulebookmoss}}{rulebook_bullet.join(sub_bits)}\\par}}")
        if date:
            parts.append("\\vspace{2pt}")
            parts.append(f"{{\\sffamily\\small\\color{{rulebookmargin}}{tex_escape(date)}\\par}}")
        parts.append("\\end{center}")
        parts.append("\\vspace{8pt}")
        parts.append("")

    parts.append("% ---- body")
    parts.append("\\input{body.tex}")
    parts.append("")
    parts.append("\\end{document}")
    return "\n".join(parts) + "\n"


def _callout_marker(line):
    m = re.match(r"^:::\s*([A-Za-z0-9_-]*)\s*$", line)
    return m.group(1).lower() if m else None


def preprocess_callouts(text, template="rulebook"):
    """Handle ::: callout fences without breaking arbitrary Markdown.

    Rulebook maps callout/aside to rulebook.sty mdframed boxes; General turns fenced
    callouts into ordinary blockquotes and unknown directives into plain text.
    """
    lines = text.split("\n")
    if template == "general":
        out = []
        in_block = False
        for line in lines:
            name = _callout_marker(line)
            if name is not None:
                in_block = bool(name)
                continue
            if in_block:
                out.append("> " + line if line.strip() else ">")
            else:
                out.append(line)
        return "\n".join(out)
    out = []
    stack = []
    for line in lines:
        name = _callout_marker(line)
        if name is not None:
            if name:
                if name in ("callout", "aside"):
                    env = "rulebook" + name
                    out.append(f"\\begin{{{env}}}")
                    stack.append(env)
                else:
                    stack.append(None)
            else:
                env = stack.pop() if stack else None
                if env:
                    out.append(f"\\end{{{env}}}")
            continue
        out.append(line)
    while stack:
        env = stack.pop()
        if env:
            out.append(f"\\end{{{env}}}")
    return "\n".join(out)


def prepare_images(text, src_dir, vault_root, tmp_dir):
    r"""Copy vault-local images into the build dir; degrade missing/remote images to notes."""
    counter = [0]

    def repl(m):
        raw_alt = m.group(1) or ""
        alt = re.sub(r"\s+", " ", raw_alt).strip()
        alt = alt.replace("*", "").replace("[", "(").replace("]", ")")
        target = (m.group(2) or "").strip()
        if target.startswith("<") and target.endswith(">"):
            target = target[1:-1]
        if not target or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", target):
            return f"*[Image: {alt or 'external image'}]*"
        raw_path = urllib.parse.unquote(target.split("#", 1)[0].split("?", 1)[0])
        try:
            candidate = (Path(raw_path) if Path(raw_path).is_absolute() else (src_dir / raw_path)).resolve()
        except Exception:
            candidate = None
        if (candidate and candidate.is_file()
                and (candidate == vault_root or vault_root in candidate.parents)
                and candidate.suffix.lower() in IMAGE_EXTS
                and candidate.stat().st_size <= 20_000_000):
            counter[0] += 1
            name = f"image-{counter[0]}{candidate.suffix.lower()}"
            images_dir = tmp_dir / "images"
            images_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(candidate, images_dir / name)
            return f"![{m.group(1)}](images/{name})"
        return f"*[Image: {alt or 'image unavailable'}]*"

    return re.sub(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)", repl, text)


def prepare_general_markdown(body, src_dir, vault_root, tmp_dir):
    r"""Make arbitrary GFM safe for the general LaTeX wrapper.

    - ::: fenced blocks become blockquotes.
    - local vault images are copied into the temp build dir; missing/remote
      images become readable italic notes instead of fatal \includegraphics errors.
    """
    text = body.replace("\r\n", "\n").replace("\r", "\n")
    text = preprocess_callouts(text, "general")
    return prepare_images(text, src_dir, vault_root, tmp_dir)


def convert_markdown(body, template="rulebook", pandoc_bin=None):
    template = normalize_template(template)
    text = body.replace("\r\n", "\n").replace("\r", "\n")
    pandoc = pandoc_bin or os.environ.get("THOTH_PANDOC_BIN") or "pandoc"
    if template == "general":
        text = preprocess_callouts(text, "general")
        cmd = [pandoc, "-f", "gfm", "-t", "latex", "--no-highlight"]
    else:
        text = preprocess_callouts(text, "rulebook")
        cmd = [pandoc, "-f", "gfm", "-t", "latex", "--no-highlight"]
    try:
        res = subprocess.run(cmd, input=text, capture_output=True, text=True, timeout=120)
    except FileNotFoundError:
        raise BuildError("pandoc not found on PATH")
    except subprocess.TimeoutExpired:
        raise BuildError("pandoc timed out")
    if res.returncode != 0:
        tail = "\n".join((res.stderr or res.stdout or "").strip().splitlines()[-10:])
        raise BuildError("pandoc failed:\n" + tail)
    return res.stdout


_GENERAL_BREAK_CHARS = set("/-._:=?&;,|")


def _break_texttt_content(content):
    r"""Insert TeX break opportunities inside inline \texttt code."""
    out = []
    run = 0
    i = 0
    n = len(content)
    while i < n:
        ch = content[i]
        if ch == "\\":
            if i + 1 < n and content[i + 1].isalpha():
                j = i + 1
                while j < n and content[j].isalpha():
                    j += 1
                out.append(content[i:j])
                run = 0
                i = j
                continue
            if i + 1 < n:
                pair = content[i:i + 2]
                out.append(pair)
                if content[i + 1] in _GENERAL_BREAK_CHARS:
                    out.append("\\allowbreak{}")
                    run = 0
                i += 2
                continue
            out.append(ch)
            i += 1
            continue
        out.append(ch)
        if ch in _GENERAL_BREAK_CHARS:
            out.append("\\allowbreak{}")
            run = 0
        elif ch.isalnum():
            run += 1
            if run >= 14:
                out.append("\\allowbreak{}")
                run = 0
        else:
            run = 0
        i += 1
    return "".join(out)


def _break_inline_code(tex):
    r"""Make Pandoc's inline \texttt{...} spans breakable without touching macros."""
    marker = "\\texttt{"
    out = []
    i = 0
    while True:
        j = tex.find(marker, i)
        if j < 0:
            out.append(tex[i:])
            break
        out.append(tex[i:j + len(marker)])
        k = j + len(marker)
        depth = 1
        while k < len(tex) and depth:
            if tex[k] == "\\":
                k += 2
                continue
            if tex[k] == "{":
                depth += 1
            elif tex[k] == "}":
                depth -= 1
                if depth == 0:
                    break
            k += 1
        if k >= len(tex):
            out.append(tex[j + len(marker):])
            break
        out.append(_break_texttt_content(tex[j + len(marker):k]))
        out.append("}")
        i = k + 1
    return "".join(out)


def _wrap_general_tables(tex):
    """Give Pandoc longtables wrapping p-columns so wide cells stay in bounds."""
    def repl(m):
        n = len(m.group(1))
        gap = 0.027
        total = max(0.50, 0.94 - (n - 1) * gap)
        if n == 1:
            widths = [0.96]
        elif n == 2:
            widths = [total * 0.39, total * 0.61]
        elif n == 3:
            widths = [total * 0.28, total * 0.36, total * 0.36]
        elif n == 4:
            widths = [total * 0.22, total * 0.26, total * 0.26, total * 0.26]
        else:
            widths = [total / n] * n
        cols = "".join(
            f">{{\\raggedright\\arraybackslash}}p{{{w:.3f}\\linewidth}}" for w in widths
        )
        return "\\begin{longtable}[]{@{}" + cols + "@{}}"
    return re.sub(r"\\begin\{longtable\}\[\]\{@\{\}([lrc]+)@\{\}\}", repl, tex)


def harden_general_latex(tex):
    """Post-process General LaTeX so long paths, URLs, code and table cells wrap."""
    return _break_inline_code(_wrap_general_tables(tex))


def pdf_pages(path):
    try:
        res = subprocess.run(["pdfinfo", str(path)], capture_output=True, text=True, timeout=20)
        m = re.search(r"^Pages:\s+(\d+)", res.stdout, flags=re.M)
        return int(m.group(1)) if m else None
    except Exception:
        return None


def slugify(text):
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", str(text)).strip("-")
    return slug or "document"


def build(vault_root, assets_dir, out_dir, source, slug=None, template="rulebook",
          pandoc_bin=None, tectonic_bin=None):
    t0 = time.time()
    template = normalize_template(template)
    vault_root = Path(vault_root).expanduser().resolve()
    assets_dir = Path(assets_dir).expanduser().resolve()
    out_dir = Path(out_dir).expanduser().resolve()
    src = Path(source)
    if not src.is_absolute():
        src = vault_root / src
    src = src.resolve()
    if vault_root not in src.parents:
        raise BuildError("source file must be inside the vault")
    if not src.is_file():
        raise BuildError(f"source file not found: {source}")
    if src.suffix.lower() not in (".md", ".markdown"):
        raise BuildError("only .md files can be built")
    if not assets_dir.is_dir():
        raise BuildError(f"book assets missing: {assets_dir}")
    out_dir.mkdir(parents=True, exist_ok=True)

    raw = src.read_text(encoding="utf-8", errors="replace")
    fm, body_md = parse_front_matter(raw)
    slug = slugify(slug or src.stem)
    style_name = "rulebook.sty" if template == "rulebook" else "general.sty"
    if not (assets_dir / style_name).is_file():
        raise BuildError(f"book style missing: {assets_dir / style_name}")

    with tempfile.TemporaryDirectory(prefix="thoth-book-") as tmpname:
        tmp = Path(tmpname)
        (tmp / "fonts").mkdir()
        for font in (assets_dir / "fonts").glob("*"):
            if font.is_file():
                shutil.copyfile(font, tmp / "fonts" / font.name)
        shutil.copyfile(assets_dir / style_name, tmp / style_name)
        watermark_png = assets_dir / "watermark-thoth.png"
        if watermark_png.is_file():
            shutil.copyfile(watermark_png, tmp / "watermark-thoth.png")
        if template == "rulebook":
            texture = assets_dir / "texture-c2.png"
            if texture.is_file():
                shutil.copyfile(texture, tmp / "texture-c2.png")
            body_md = prepare_images(body_md, src.parent, vault_root, tmp)
        else:
            body_md = prepare_general_markdown(body_md, src.parent, vault_root, tmp)
        wrapper = compose_wrapper(fm, title_fallback=src.stem, template=template)
        body_tex = convert_markdown(body_md, template, pandoc_bin=pandoc_bin)
        if template == "general":
            body_tex = harden_general_latex(body_tex)
        (tmp / "body.tex").write_text(body_tex, encoding="utf-8")
        (tmp / "wrapper.tex").write_text(wrapper, encoding="utf-8")

        tectonic = tectonic_bin or os.environ.get("THOTH_TECTONIC_BIN") or shutil.which("tectonic") or "tectonic"
        cmd = [tectonic, "-X", "compile", "wrapper.tex"]
        try:
            res = subprocess.run(cmd, cwd=str(tmp), capture_output=True, text=True, timeout=240)
        except FileNotFoundError:
            raise BuildError("tectonic not found on PATH")
        except subprocess.TimeoutExpired:
            raise BuildError("tectonic timed out after 4 minutes")
        log = (res.stdout + "\n" + res.stderr).strip()
        pdf = tmp / "wrapper.pdf"
        if res.returncode != 0 or not pdf.is_file():
            tail = "\n".join(log.splitlines()[-25:])
            raise BuildError("LaTeX build failed:\n" + tail)
        target = out_dir / f"{slug}.pdf"
        if target.is_symlink():
            raise BuildError("refusing to overwrite a symlinked PDF output")
        try:
            if target.resolve().parent != out_dir:
                raise BuildError("output path escapes output directory")
        except OSError:
            pass
        tmp_target = target.with_name(target.name + ".tmp")
        shutil.copyfile(pdf, tmp_target)
        os.replace(tmp_target, target)
        pages = pdf_pages(target)

    rel_out = str(target)
    try:
        rel_out = target.relative_to(vault_root).as_posix()
    except ValueError:
        pass
    return {
        "ok": True,
        "source": src.relative_to(vault_root).as_posix(),
        "filename": target.name,
        "output_path": str(target),
        "rel_output": rel_out,
        "slug": slug,
        "template": template,
        "pages": pages,
        "size_bytes": target.stat().st_size,
        "elapsed_s": round(time.time() - t0, 2),
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vault", required=True)
    ap.add_argument("--assets", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--input", required=True)
    ap.add_argument("--slug", default=None)
    ap.add_argument("--template", default="rulebook")
    ap.add_argument("--pandoc-bin", default=None)
    ap.add_argument("--tectonic-bin", default=None)
    args = ap.parse_args()
    try:
        result = build(args.vault, args.assets, args.out, args.input, args.slug, args.template,
                       pandoc_bin=args.pandoc_bin, tectonic_bin=args.tectonic_bin)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except BuildError as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
        return 1
    except Exception as e:
        print(json.dumps({"ok": False, "error": f"{type(e).__name__}: {e}"}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main())
