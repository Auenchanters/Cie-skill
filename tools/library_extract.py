"""Offline, read-only document decoders for the course library.

Return (location, method, text) per page/record. Empty pages remain visible in
the audit. Never run macros, follow external relationships or fetch URLs.
"""
import csv
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from functools import lru_cache
from pathlib import Path

IMAGES = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}
TEXT = {".md", ".txt", ".jsonl", ".srt", ".html", ".csv"}
SUPPORTED = TEXT | IMAGES | {".doc", ".docx", ".pptx", ".pdf"}
MAX_INPUT = 256 << 20
MAX_TEXT = 32 << 20


def binary(name, windows_path):
    program = shutil.which(name)
    if program:
        return program
    default = Path(os.getenv("ProgramFiles", "C:/Program Files")) / windows_path
    if default.is_file():
        return str(default)
    raise FileNotFoundError(f"Install {name} or add it to PATH")


def run_decoder(cmd, payload=None):
    env = dict(os.environ, HOME=str(Path.home()), OMP_THREAD_LIMIT="1")
    result = subprocess.run(cmd, input=payload, capture_output=True, timeout=100, env=env)
    if result.returncode:
        raise ValueError(result.stderr.decode("utf8", "replace").strip()[:300] or
                         f"decoder exit code {result.returncode}")
    # Antiword can emit UTF-16 surrogate pairs as two UTF-8 sequences (CESU-8).
    decoded = result.stdout.decode("utf8", "surrogatepass").strip()
    if re.search(r"[\ud800-\udfff]", decoded):
        decoded = decoded.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
    return decoded


def word(path):
    cmd = [binary("antiword", "Git/mingw64/bin/antiword.exe"), "-m", "UTF-8.txt", "-w", "0"]
    # Git for Windows' antiword uses narrow paths with a MAX_PATH limit.
    if os.name == "nt" and (not str(path).isascii() or len(str(path)) >= 255):
        with tempfile.TemporaryDirectory() as tmp:
            return run_decoder(cmd + [shutil.copyfile(path, Path(tmp) / "input.doc")])
    return run_decoder(cmd + [str(path)])


def office_xml(path, ext):
    from defusedxml.ElementTree import fromstring
    with zipfile.ZipFile(path) as z:
        names = ["word/document.xml"] if ext == ".docx" else sorted(
            (n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
            key=lambda n: int(re.search(r"\d+", n)[0]))
        if sum(z.getinfo(n).file_size for n in names) > MAX_TEXT:
            raise ValueError("oversized Office XML")
        for name in names:
            root = fromstring(z.read(name))
            lines = ["".join(t.text or "" for t in para.iter() if t.tag.endswith("}t"))
                     for para in root.iter() if para.tag.endswith("}p")]
            yield Path(name).stem, "xml", "\n".join(lines)


def plain(path, ext):
    if path.stat().st_size > MAX_TEXT:
        raise ValueError("oversized text input")
    raw = path.read_bytes()
    text = raw.decode("utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
    if ext == ".csv":
        rows = csv.DictReader(io.StringIO(text, newline=""), strict=True)
        for i, row in enumerate(rows, 2):
            if None in row or None in row.values():
                raise ValueError(f"malformed CSV record {i}")
            yield row.get("id") or f"record {i}", "csv", " ".join(row.values())
    elif ext == ".jsonl":
        for i, line in enumerate(text.splitlines(), 1):
            if line.strip():
                yield f"line {i}", "json", json.dumps(json.loads(line), ensure_ascii=False)
    else:
        if ext == ".html":
            from lxml import html
            tree = html.fromstring(text, parser=html.HTMLParser(no_network=True))
            for el in tree.xpath("//script|//style"):
                el.drop_tree()
            text = " ".join(tree.itertext())
        lines = text.splitlines()
        for n in range(0, len(lines), 50):
            yield f"line {n+1}", ext[1:], "\n".join(lines[n:n+50])


def ocr(png, lang):
    return run_decoder([binary("tesseract", "Tesseract-OCR/tesseract.exe"),
                        "stdin", "stdout", "-l", lang], png)


def rotated_text(pix, lang):
    """Retry an empty landscape scan only when orientation detection is confident."""
    command = [binary("tesseract", "Tesseract-OCR/tesseract.exe"), "stdin", "stdout",
               "--dpi", "150", "--psm", "0", "-l", "osd"]
    try:
        info = run_decoder(command, pix.tobytes("png"))
    except ValueError as exc:
        if "Too few characters" in str(exc):
            return ""
        raise
    angle = re.search(r"Rotate: (90|180|270)\b", info)
    confidence = re.search(r"Orientation confidence: ([\d.]+)", info)
    if not angle or not confidence or float(confidence[1]) < 4:
        return ""
    from PIL import Image
    gray = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    buf = io.BytesIO()
    gray.rotate(-int(angle[1]), expand=True).save(buf, format="PNG", compress_level=1)
    return ocr(buf.getvalue(), "eng" if lang == "win-en" else lang)


def photo(path, lang):
    import asyncio
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        if im.width * im.height > 50_000_000 or getattr(im, "n_frames", 1) != 1:
            raise ValueError("large or multi-frame image requires review")
        im.draft("L", (2400, 2400))
        im.thumbnail((2400, 2400))
        gray = ImageOps.exif_transpose(im).convert("L")
        if lang == "win-en":
            gray.thumbnail((1600, 1600))
            return asyncio.run(windows_text(gray.tobytes(), gray.width, gray.height))
        buf = io.BytesIO()
        gray.save(buf, format="PNG", compress_level=1)
        return ocr(buf.getvalue(), lang)


@lru_cache(maxsize=1)
def windows_engine():
    from winrt.windows.globalization import Language
    from winrt.windows.media.ocr import OcrEngine
    engine = OcrEngine.try_create_from_language(Language("en-US"))
    if engine is None:
        raise RuntimeError("Install the en-US OCR language pack")
    return engine


async def windows_text(samples, width, height):
    """Local Windows OCR for English archive scans. Pass gray pixels without PNG encoding."""
    from winrt.windows.graphics.imaging import SoftwareBitmap, BitmapPixelFormat
    from winrt.windows.storage.streams import DataWriter
    writer = DataWriter()
    writer.write_bytes(samples)
    with SoftwareBitmap.create_copy_from_buffer(
            writer.detach_buffer(), BitmapPixelFormat.GRAY8, width, height) as image:
        result = await windows_engine().recognize_async(image)
        return result.text.strip()


def pdf(path, lang):
    import asyncio
    import pymupdf
    with pymupdf.open(path) as doc:
        if doc.needs_pass:
            raise ValueError("encrypted PDF")
        for i, page in enumerate(doc, 1):
            text = page.get_text()
            method = "native"
            if sum(c.isalnum() for c in text) < 24 or text.count("\ufffd") > len(text) / 10:
                method = "sparse"
                if lang:
                    target = 1500 if lang == "win-en" else 2400
                    scale = min(2.5, target / max(1, page.rect.width, page.rect.height))
                    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale),
                                          colorspace=pymupdf.csGRAY, alpha=False)
                    scanned = (asyncio.run(windows_text(pix.samples, pix.width, pix.height)) if lang == "win-en"
                               else ocr(pix.tobytes("png"), lang))
                    rotated = ""
                    if pix.width > pix.height and sum(c.isalnum() for c in scanned) < 24:
                        rotated = rotated_text(pix, lang)
                    if rotated:
                        method = "rotated-ocr"
                        text = text + "\n" + rotated
                    elif scanned:
                        method = "windows-ocr" if lang == "win-en" else "ocr"
                        text = text + "\n" + scanned
            yield f"p{i}", method, text


def decode(path, lang=None):
    """Extraction failures are recorded by the caller, never treated as missing files."""
    path = Path(path)
    ext = path.suffix.lower()
    if path.stat().st_size > MAX_INPUT:
        raise ValueError("oversized document")
    if ext in TEXT:
        yield from plain(path, ext)
    elif ext in IMAGES:
        method = "windows-ocr" if lang == "win-en" else "ocr" if lang else "sparse"
        yield "image", method, photo(path, lang) if lang else ""
    elif ext == ".pdf":
        yield from pdf(path, lang)
    elif ext in (".doc", ".docx", ".pptx"):
        with path.open("rb") as f:
            sig = f.read(8)
        if sig.startswith(b"PK"):
            yield from office_xml(path, ext if ext == ".pptx" else ".docx")
        elif sig.startswith(b"\xd0\xcf\x11\xe0") and ext != ".pptx":
            yield "document", "antiword", word(path)
        elif sig.startswith(b"%PDF"):
            yield from pdf(path, lang)
        else:
            raise ValueError(f"unrecognized {ext} format ({sig.hex()})")
    else:
        raise ValueError(f"unsupported extension {ext}")
