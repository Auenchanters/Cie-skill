#!/usr/bin/env python3
"""Extract images from teacher notes (.docx or .pptx), label each with the text around it, and make a contact sheet.
Usage: python3 extract_figures.py notes.docx|slides.pptx outdir
docx: each image is labelled with the paragraph text just before it (e.g. "Facing", "Thread cutting").
pptx: each image is labelled with its slide number and the slide's text (title first).
Old .ppt/.doc: convert first with  soffice --headless --convert-to pptx file.ppt  (or docx)."""
import os
import posixpath
import re
import sys
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
import zlib

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
V = "{urn:schemas-microsoft-com:vml}"

MAX_MEMBER_BYTES = 25 * 1024 * 1024   # 25 MB per zip member (zip-bomb guard)
MAX_TOTAL_BYTES = 100 * 1024 * 1024   # 100 MB total extracted per archive
MAX_CONTACT_THUMBS = 180              # bound contact_sheet.png size against RAM/pixel bombs (~32 MB max)
CHUNK_SIZE = 65536


class ZipBombError(ValueError):
    pass


def fail(msg, code=1):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def resolve_member(base_dir, target, members):
    """Resolve an OOXML relationship target safely inside the zip archive; returns None if external or missing."""
    if not target:
        return None
    norm_target = target.replace("\\", "/")
    if "://" in norm_target or re.match(r"^[A-Za-z]:/", norm_target):
        return None
    for cand in (norm_target, urllib.parse.unquote(norm_target)):
        if cand.startswith("/"):
            member = posixpath.normpath(cand.lstrip("/"))
        else:
            member = posixpath.normpath(posixpath.join(base_dir, cand))
        if member and not member.startswith("..") and member != "." and member in members:
            return member
    return None


def unique_name(raw_name, seen_lower):
    """Return a safe unique output filename (case-insensitive to prevent Windows/macOS collisions)."""
    base = re.sub(r"[^A-Za-z0-9._-]", "_", os.path.basename(raw_name)) or "image"
    if base.lower() not in seen_lower:
        seen_lower.add(base.lower())
        return base
    stem, ext = os.path.splitext(base)
    n = 2
    while f"{stem}_{n}{ext}".lower() in seen_lower:
        n += 1
    name = f"{stem}_{n}{ext}"
    seen_lower.add(name.lower())
    return name


def read_member_bounded(z, member, budget, max_member=MAX_MEMBER_BYTES):
    """Stream-read a zip member with strict per-member and total decompressed byte caps (ignores forged headers)."""
    info = z.getinfo(member)
    if info.file_size > max_member:
        raise ZipBombError(f"Archive member {member!r} exceeds {max_member} byte limit")
    chunks = []
    member_bytes = 0
    with z.open(info, "r") as src_f:
        while True:
            chunk = src_f.read(CHUNK_SIZE)
            if not chunk:
                break
            member_bytes += len(chunk)
            budget[0] += len(chunk)
            if member_bytes > max_member:
                raise ZipBombError(f"Archive member {member!r} exceeds {max_member} byte decompressed limit")
            if budget[0] > budget[1]:
                raise ZipBombError(f"Archive extraction exceeds total {budget[1]} byte decompressed limit")
            chunks.append(chunk)
    return b"".join(chunks)


def save_bytes(out_abs, name, data):
    dest = os.path.abspath(os.path.join(out_abs, name))
    if os.path.commonpath([out_abs, dest]) != out_abs:
        raise ValueError(f"Unsafe output path: {name}")
    with open(dest, "wb") as f:
        f.write(data)


def _walk_own(elem, stop_tag):
    """Yield descendants of elem without descending into nested stop_tag elements (e.g. textbox <w:p>)."""
    for child in elem:
        if child.tag == stop_tag:
            continue
        yield child
        yield from _walk_own(child, stop_tag)


def _parse_rels(z, rel_member, members, budget, max_member=MAX_MEMBER_BYTES):
    rels = {}
    if rel_member in members:
        root = ET.fromstring(read_member_bounded(z, rel_member, budget, max_member=max_member))
        for r in root:
            if (r.get("TargetMode") or "").strip().lower() != "external":
                rid, tgt = r.get("Id"), r.get("Target")
                if rid and tgt:
                    rels[rid] = tgt
    return rels


def extract_archive(src, out_abs, max_member=MAX_MEMBER_BYTES, max_total=MAX_TOTAL_BYTES):
    rows = []
    budget = [0, max_total]
    seen_lower = {"contact_sheet.png"}  # reserved so archive figures never clobber contact_sheet.png
    lower_src = src.lower()
    if not lower_src.endswith((".docx", ".pptx")):
        fail("Give a .docx or .pptx file (convert .ppt/.doc with soffice first).", 2)
    try:
        with zipfile.ZipFile(src) as z:
            members = set(z.namelist())
            if lower_src.endswith(".docx"):
                rels = _parse_rels(z, "word/_rels/document.xml.rels", members, budget, max_member=max_member)
                doc = ET.fromstring(read_member_bounded(z, "word/document.xml", budget, max_member=max_member))
                last = ""
                seen_elems = set()
                for p in doc.iter(W + "p"):
                    own = list(_walk_own(p, W + "p"))
                    t = "".join(x.text or "" for x in own if x.tag == W + "t").strip()
                    if t:
                        last = t
                    ids = []
                    for node in own:
                        if node.tag == A + "blip" and id(node) not in seen_elems:
                            seen_elems.add(id(node))
                            ids.append(node.get(R + "embed"))
                        elif node.tag == V + "imagedata" and id(node) not in seen_elems:
                            seen_elems.add(id(node))
                            ids.append(node.get(R + "id"))
                    for rid in ids:
                        member = resolve_member("word", rels.get(rid), members)
                        if not member:
                            continue
                        data = read_member_bounded(z, member, budget, max_member=max_member)
                        name = unique_name(member, seen_lower)
                        save_bytes(out_abs, name, data)
                        rows.append((name, last[:80]))
            else:
                slides = sorted((n for n in members if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                                key=lambda n: int(re.findall(r"\d+", n)[-1]))
                for sl in slides:
                    k = int(re.findall(r"\d+", sl)[-1])
                    relp = f"ppt/slides/_rels/slide{k}.xml.rels"
                    rels = _parse_rels(z, relp, members, budget, max_member=max_member)
                    x = ET.fromstring(read_member_bounded(z, sl, budget, max_member=max_member))
                    text = " | ".join(t.text.strip() for t in x.iter(A + "t") if t.text and t.text.strip())
                    for b in x.iter(A + "blip"):
                        member = resolve_member("ppt/slides", rels.get(b.get(R + "embed")), members)
                        if not member:
                            continue
                        data = read_member_bounded(z, member, budget, max_member=max_member)
                        name = unique_name(f"s{k:02d}_" + os.path.basename(member), seen_lower)
                        save_bytes(out_abs, name, data)
                        rows.append((name, f"slide {k}: {text[:70]}"))
    except OSError as e:
        fail(f"I/O error processing {src}: {e}", 2)
    except (zipfile.BadZipFile, zipfile.LargeZipFile, zlib.error, EOFError, RuntimeError,
            NotImplementedError, KeyError, ET.ParseError, ZipBombError, ValueError) as e:
        fail(f"Invalid or unsafe archive {src}: {e}", 1)
    return rows


def make_contact_sheet(out, rows, max_thumbs=MAX_CONTACT_THUMBS):
    if not rows:
        return None
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        print("note: Pillow not installed; extracted raw figures but skipped contact_sheet.png", file=sys.stderr)
        return None
    thumbs = []
    skipped_cap = 0
    for n, _ in rows:
        if len(thumbs) >= max_thumbs:
            skipped_cap += 1
            continue
        path = os.path.join(out, n)
        try:
            with Image.open(path) as raw_im:
                im = raw_im.convert("RGB")
        except Image.DecompressionBombError as e:
            print(f"warning: skipping oversized image {n} in contact sheet ({e})", file=sys.stderr)
            continue
        except (OSError, ValueError):
            continue  # emf/wmf etc.: convert separately if needed
        sz = im.size
        im.thumbnail((260, 200))
        c = Image.new("RGB", (270, 225), "white")
        c.paste(im, (5, 20))
        ImageDraw.Draw(c).text((5, 3), f"{n} {sz}", fill="red")
        thumbs.append(c)
    if skipped_cap:
        print(f"warning: contact sheet capped at {max_thumbs} thumbnails "
              f"({skipped_cap} additional extracted image(s) omitted from sheet)", file=sys.stderr)
    if not thumbs:
        return None
    cols = 6
    rws = (len(thumbs) + cols - 1) // cols
    sheet = Image.new("RGB", (270 * cols, 225 * rws), "white")
    for k, t in enumerate(thumbs):
        sheet.paste(t, ((k % cols) * 270, (k // cols) * 225))
    dest = os.path.join(out, "contact_sheet.png")
    try:
        sheet.save(dest)
    except OSError as e:
        fail(f"Cannot write contact sheet {dest}: {e}", 2)
    return dest


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    args = sys.argv[1:] if argv is None else list(argv)
    if len(args) != 2:
        fail("Usage: python3 extract_figures.py notes.docx|slides.pptx outdir", 2)
    src, out = args[0], args[1]
    if not os.path.isfile(src):
        fail(f"Input file not found: {src}", 2)
    if not src.lower().endswith((".docx", ".pptx")):
        fail("Give a .docx or .pptx file (convert .ppt/.doc with soffice first).", 2)
    try:
        os.makedirs(out, exist_ok=True)
    except OSError as e:
        fail(f"Cannot create output directory {out}: {e}", 2)
    out_abs = os.path.abspath(out)
    rows = extract_archive(src, out_abs)
    for n, ctx in rows:
        print(f"{n}\t{ctx}")
    dest = make_contact_sheet(out, rows)
    if dest:
        print("contact sheet:", dest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
