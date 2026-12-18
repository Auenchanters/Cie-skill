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
import struct
import subprocess
import sys
import tempfile
import unicodedata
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


def _import_olefile():
    try:
        import olefile
        return olefile
    except ImportError:
        deps = Path(__file__).resolve().parents[1] / "work" / "doc-deps"
        if deps.is_dir() and str(deps) not in sys.path:
            sys.path.insert(0, str(deps))
        import olefile
        return olefile


def has_corrupt_text(text):
    """Detect replacement chars, private-use/unassigned/control bytes, or binary-decoded CJK runs."""
    if not text:
        return False
    if "\ufffd" in text:
        return True
    exotic = 0
    latin = 0
    letters = 0
    for ch in text:
        code = ord(ch)
        if ch in ("\t", "\n", "\r"):
            continue
        cat = unicodedata.category(ch)
        if cat == "Co" and 0xF020 <= code <= 0xF0FF:
            # Standard Microsoft Word Symbol/Wingdings bullet points embedded in PDFs.
            continue
        if cat in ("Cs", "Co", "Cn") or cat == "Cc":
            return True
        if 0x3400 <= code <= 0x9FFF or 0xAC00 <= code <= 0xD7AF or 0xFF00 <= code <= 0xFFEF:
            exotic += 1
        elif cat.startswith("L"):
            letters += 1
            if code < 0x0250:
                latin += 1
    # Flag binary-decoded East Asian/fullwidth garbage inside a predominantly Latin/Indic document.
    if exotic >= 8 and (letters == 0 or latin / max(1, letters + exotic) >= 0.4):
        return True
    return False


def _strip_word_controls(text):
    """Strip Word97 field instructions (0x13..0x14) while keeping visible field results (0x14..0x15)."""
    out = []
    stack = []
    for ch in text:
        if ch == "\x13":
            stack.append("code")
        elif ch == "\x14":
            if stack:
                stack[-1] = "result"
        elif ch == "\x15":
            if stack:
                stack.pop()
        elif not stack or stack[-1] == "result":
            out.append(ch)
    cleaned = "".join(out)
    cleaned = cleaned.replace("\x1f", "").replace("\x1e", "-").replace("\xa0", " ")
    cleaned = re.sub(r"[\r\x07\x0b\x0c]+", "\n", cleaned)
    cleaned = re.sub(r"[\x00-\x08\x0e-\x1f]", " ", cleaned)
    return "\n".join(" ".join(line.split()) for line in cleaned.splitlines() if line.strip())


def _parse_word_fib(data, offset=0):
    """Validate and parse a Word 97-2003 FIB. Always reject encrypted documents."""
    if len(data) < offset + 154:
        raise ValueError("truncated Word FIB")
    w_ident, n_fib = struct.unpack_from("<HH", data, offset)
    if w_ident != 0xA5EC or not (0x00C0 <= n_fib <= 0x0300):
        raise ValueError(f"unsupported Word FIB (0x{w_ident:04x}/0x{n_fib:04x})")
    flags = struct.unpack_from("<H", data, offset + 10)[0]
    if flags & 0x0100:
        raise ValueError("encrypted Word document")
    table_stream = "1Table" if (flags & 0x0200) else "0Table"
    fc_min, fc_mac = struct.unpack_from("<II", data, offset + 24)
    csw = struct.unpack_from("<H", data, offset + 32)[0]
    pos = offset + 34 + 2 * csw
    if len(data) < pos + 2:
        raise ValueError("truncated Word FibRgW")
    cslw = struct.unpack_from("<H", data, pos)[0]
    pos += 2
    if cslw < 4 or len(data) < pos + 4 * cslw + 2:
        raise ValueError("truncated Word FibRgLw")
    ccp_text = struct.unpack_from("<I", data, pos + 12)[0]
    pos += 4 * cslw
    cb_rg_fc_lcb = struct.unpack_from("<H", data, pos)[0]
    pos += 2
    fc_clx = lcb_clx = 0
    if cb_rg_fc_lcb > 33 and len(data) >= pos + 34 * 8:
        fc_clx, lcb_clx = struct.unpack_from("<II", data, pos + 33 * 8)
    return {
        "n_fib": n_fib, "table": table_stream, "fc_min": fc_min, "fc_mac": fc_mac,
        "ccp_text": ccp_text, "fc_clx": fc_clx, "lcb_clx": lcb_clx,
    }


def word_ole_clx(path):
    """Parse Word 97-2003 main story via OLE WordDocument + 0Table/1Table CLX piece table."""
    olefile = _import_olefile()
    with olefile.OleFileIO(path) as ole:
        if not ole.exists("WordDocument"):
            raise ValueError("missing WordDocument stream")
        wd = ole.openstream("WordDocument").read()
        if len(wd) > MAX_INPUT:
            raise ValueError("oversized WordDocument stream")
        fib = _parse_word_fib(wd, 0)
        ccp = fib["ccp_text"]
        if ccp == 0:
            return ""
        if ccp > MAX_TEXT:
            raise ValueError("oversized Word story")
        if not ole.exists(fib["table"]) or not fib["lcb_clx"]:
            raise ValueError(f"missing {fib['table']} CLX piece table")
        td = ole.openstream(fib["table"]).read()
        if fib["fc_clx"] + fib["lcb_clx"] > len(td):
            raise ValueError("CLX extends past table stream")
        clx = td[fib["fc_clx"]:fib["fc_clx"] + fib["lcb_clx"]]
        pos = 0
        while pos < len(clx) and clx[pos] == 0x01:
            if pos + 3 > len(clx):
                raise ValueError("truncated CLX Prc")
            cb = struct.unpack_from("<H", clx, pos + 1)[0]
            pos += 3 + cb
        if pos + 5 > len(clx) or clx[pos] != 0x02:
            raise ValueError("missing CLX Pcdt")
        lcb = struct.unpack_from("<I", clx, pos + 1)[0]
        if pos + 5 + lcb > len(clx) or lcb < 4 or (lcb - 4) % 12 != 0:
            raise ValueError("invalid CLX PlcPcd")
        plc = clx[pos + 5:pos + 5 + lcb]
        n = (lcb - 4) // 12
        cps = struct.unpack_from(f"<{n + 1}I", plc, 0)
        pieces = []
        total = 0
        for i in range(n):
            cp0, cp1 = cps[i], cps[i + 1]
            if cp1 < cp0:
                raise ValueError("non-monotonic CLX character positions")
            if cp0 >= ccp:
                break
            count = min(cp1, ccp) - cp0
            if count <= 0:
                continue
            fc_raw = struct.unpack_from("<I", plc, (n + 1) * 4 + i * 8 + 2)[0]
            compressed = bool(fc_raw & 0x40000000)
            fc = fc_raw & 0x3FFFFFFF
            if compressed:
                off = fc // 2
                if off + count > len(wd):
                    raise ValueError("compressed piece out of bounds")
                pieces.append(wd[off:off + count].decode("cp1252", "replace"))
            else:
                off = fc
                if off + count * 2 > len(wd):
                    raise ValueError("UTF-16 piece out of bounds")
                pieces.append(wd[off:off + count * 2].decode("utf-16-le", "replace"))
            total += count
            if total > MAX_TEXT:
                raise ValueError("oversized decoded Word story")
        return _strip_word_controls("".join(pieces))


def word_salvage(path):
    """Bounded, validated salvage of a contiguous Word97 main story when OLE directories are damaged."""
    raw = Path(path).read_bytes()
    if len(raw) < 1024 or not raw.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        raise ValueError("not an OLE compound file")
    shift = struct.unpack_from("<H", raw, 0x1E)[0]
    if shift not in (9, 12):
        raise ValueError(f"unsupported OLE sector shift {shift}")
    sec = 1 << shift
    fib = _parse_word_fib(raw, sec)
    ccp = fib["ccp_text"]
    fc_min, fc_mac = fib["fc_min"], fib["fc_mac"]
    if ccp <= 0 or ccp > MAX_TEXT or fc_min < 512 or fc_mac <= fc_min or ccp > fc_mac - fc_min:
        raise ValueError("invalid FIB main-story bounds for salvage")
    start = sec + fc_min
    if start + ccp > len(raw):
        raise ValueError("salvage story exceeds file size")
    # Support contiguous UTF-16LE when fcMac - fcMin >= 2*ccp and null-interleaved ASCII dominates.
    utf16_end = start + ccp * 2
    if fc_mac - fc_min >= ccp * 2 and utf16_end <= len(raw):
        sample = raw[start:min(utf16_end, start + 512)]
        zero_hi = sum(1 for b in sample[1::2] if b == 0)
        if len(sample) >= 64 and zero_hi / max(1, len(sample) // 2) > 0.75:
            cleaned = _strip_word_controls(raw[start:utf16_end].decode("utf-16-le", "replace"))
            if sum(c.isalnum() for c in cleaned) >= 32 and not has_corrupt_text(cleaned):
                return cleaned
    chunk = raw[start:start + ccp]
    allowed_ctrl = {0x01, 0x07, 0x08, 0x09, 0x0b, 0x0c, 0x0d, 0x13, 0x14, 0x15, 0x1e, 0x1f}
    ok_bytes = sum(1 for b in chunk if b in allowed_ctrl or b >= 0x20)
    if ok_bytes / len(chunk) < 0.92:
        raise ValueError("salvage slice failed byte-sanity check")
    cleaned = _strip_word_controls(chunk.decode("cp1252", "replace"))
    if sum(c.isalnum() for c in cleaned) < 32 or has_corrupt_text(cleaned):
        raise ValueError("salvage slice failed text-quality check")
    return cleaned


def word(path):
    cmd = [binary("antiword", "Git/mingw64/bin/antiword.exe"), "-m", "UTF-8.txt", "-w", "0"]
    # Git for Windows' antiword uses narrow paths with a MAX_PATH limit.
    if os.name == "nt" and (not str(path).isascii() or len(str(path)) >= 255):
        with tempfile.TemporaryDirectory() as tmp:
            return run_decoder(cmd + [shutil.copyfile(path, Path(tmp) / "input.doc")])
    return run_decoder(cmd + [str(path)])


def word_decode(path, *, allow_salvage=False):
    """Decode legacy .doc: validate OLE/encryption, use Antiword primary, OLE CLX on failure/corruption, optional salvage."""
    ole_has_word = None
    try:
        olefile = _import_olefile()
        with olefile.OleFileIO(path) as ole:
            ole_has_word = ole.exists("WordDocument")
            if ole_has_word:
                # Reject encrypted Word documents up front without crashing external binaries.
                head = ole.openstream("WordDocument").read(16)
                if len(head) >= 12 and struct.unpack_from("<H", head, 0)[0] == 0xA5EC:
                    if struct.unpack_from("<H", head, 10)[0] & 0x0100:
                        raise ValueError("encrypted Word document")
    except ValueError as exc:
        if "encrypted" in str(exc).lower():
            raise
        ole_has_word = False
    except ImportError:
        ole_has_word = None
    except Exception:
        ole_has_word = False

    if ole_has_word is False:
        if allow_salvage:
            return "doc-salvage", word_salvage(path)
        raise ValueError("damaged OLE Word directory (missing WordDocument stream)")

    antiword_text = None
    antiword_err = None
    try:
        antiword_text = word(path)
        if antiword_text and not has_corrupt_text(antiword_text):
            return "antiword", antiword_text
    except Exception as exc:
        antiword_err = exc
    try:
        clx_text = word_ole_clx(path)
        if clx_text and not has_corrupt_text(clx_text):
            return "ole-clx", clx_text
    except ValueError as exc:
        if "encrypted" in str(exc).lower():
            raise
    except Exception:
        pass
    if allow_salvage:
        try:
            return "doc-salvage", word_salvage(path)
        except ValueError as exc:
            if "encrypted" in str(exc).lower():
                raise
    if antiword_text is not None:
        return "antiword", antiword_text
    raise antiword_err or ValueError("unable to decode Word document")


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
            if not text.strip():
                meta = []
                for el in tree.iter():
                    for attr in ("alt", "title", "aria-label", "data-composition-id",
                                 "data-composition-src", "src", "href"):
                        val = (el.get(attr) or "").strip()
                        if val and not val.lower().startswith(("http://", "https://", "data:", "javascript:")):
                            meta.append(val)
                if meta:
                    yield "meta", "html-meta", " ".join(dict.fromkeys(meta))
                    return
        lines = text.splitlines()
        for n in range(0, len(lines), 50):
            yield f"line {n+1}", ext[1:], "\n".join(lines[n:n+50])


def _ensure_ocr_deps():
    deps = Path(__file__).resolve().parents[1] / "work" / "ocr-deps"
    if deps.is_dir() and str(deps) not in sys.path:
        sys.path.insert(0, str(deps))


@lru_cache(maxsize=1)
def _has_windows_ocr():
    try:
        windows_engine()
        return True
    except Exception:
        return False


def _ocr_word_score(text):
    """Score readable alphabetic word content while penalizing punctuation/symbol soup."""
    if not text or not text.strip():
        return 0
    tokens = re.findall(r"[A-Za-z\u0C80-\u0CFF]{3,}", text)
    good = 0.0
    for tok in tokens:
        low = tok.lower()
        if re.search(r"(.)\1\1", low):
            continue
        if low.isascii():
            # Require at least one vowel/y for lowercase/mixed words of 4+ chars; penalize short 3-letter noise.
            if len(low) >= 4:
                if not tok.isupper() and not re.search(r"[aeiouy]", low):
                    continue
                good += 1.0
            else:
                if re.search(r"[aeiouy]", low) or tok.isupper():
                    good += 0.4
        else:
            good += 1.0
    nonspace = sum(not c.isspace() for c in text)
    alnum = sum(c.isalnum() for c in text)
    ratio = alnum / max(1, nonspace)
    if ratio < 0.55:
        return int(good * (ratio / 0.65) ** 2)
    return int(good * min(1.0, ratio / 0.65))


def _remove_ruled_lines(gray_im):
    """Optional ruled-notebook horizontal line suppression when OpenCV is installed."""
    try:
        import cv2
        import numpy as np
    except ImportError:
        return None
    arr = np.asarray(gray_im)
    if arr.ndim != 2 or min(arr.shape) < 80:
        return None
    inv = cv2.adaptiveThreshold(arr, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                cv2.THRESH_BINARY_INV, 31, 12)
    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(40, arr.shape[1] // 12), 1))
    lines = cv2.morphologyEx(inv, cv2.MORPH_OPEN, h_kernel, iterations=1)
    cleaned = cv2.subtract(inv, lines)
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, 3))
    cleaned = cv2.morphologyEx(cleaned, cv2.MORPH_CLOSE, v_kernel, iterations=1)
    from PIL import Image
    return Image.fromarray(255 - cleaned)


def ocr(png, lang, extra=()):
    return run_decoder([binary("tesseract", "Tesseract-OCR/tesseract.exe"),
                        "stdin", "stdout", "-l", lang, *extra], png)


def _pil_tess(gray_im, lang, extra=()):
    buf = io.BytesIO()
    gray_im.save(buf, format="PNG", compress_level=1)
    return ocr(buf.getvalue(), lang, extra)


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


def photo_decode(path, lang):
    """Decode an image with EXIF transpose, small-image upscaling, and quality-gated auto-orientation."""
    import asyncio
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        if im.width * im.height > 50_000_000 or getattr(im, "n_frames", 1) != 1:
            raise ValueError("large or multi-frame image requires review")
        im = ImageOps.exif_transpose(im)
        gray = im.convert("L")
        if max(gray.width, gray.height) < 600:
            scale = min(3.0, 1200 / max(1, max(gray.width, gray.height)))
            gray = gray.resize((max(1, int(gray.width * scale)), max(1, int(gray.height * scale))),
                               Image.Resampling.BICUBIC)
        else:
            gray.thumbnail((2400, 2400))
        gray = ImageOps.autocontrast(gray, cutoff=1)

        use_win = lang in ("win-en", "eng") and _has_windows_ocr()
        tess_lang = "eng" if lang == "win-en" else lang

        def read_once(img, prefer_win=True, psm=None):
            if prefer_win and use_win:
                w = img
                if max(w.width, w.height) > 2200:
                    w = w.copy()
                    w.thumbnail((2200, 2200))
                return "windows-ocr", asyncio.run(windows_text(w.tobytes(), w.width, w.height))
            return "ocr", _pil_tess(img, tess_lang, ("--psm", str(psm)) if psm else ())

        m0, t0 = read_once(gray, prefer_win=use_win)
        s0 = _ocr_word_score(t0)
        if s0 >= 20:
            return m0, t0

        def _better(score, text, cur):
            return (score, sum(c.isalnum() for c in text)) > (cur[0], sum(c.isalnum() for c in cur[3]))

        best = (s0, 0, m0, t0)
        # Try 90/270/180 clockwise rotations whenever upright readability is weak.
        rot_order = (90, 270, 180) if gray.width >= gray.height else (270, 90, 180)
        if use_win:
            for deg in rot_order:
                rot = gray.rotate(-deg, expand=True)
                _, tr = read_once(rot, prefer_win=True)
                sr = _ocr_word_score(tr)
                if _better(sr, tr, best):
                    best = (sr, deg, "rotated-ocr", tr)
                if sr >= 20:
                    return "rotated-ocr", tr

        # Challenging handwriting / small diagrams: test Tesseract + ruled-line cleanup on top orientations.
        cand_degs = (best[1],) if best[0] >= 12 else ((0, 90, 270) if gray.width >= gray.height else (0, 270, 90, 180))
        for deg in dict.fromkeys(cand_degs):
            rot = gray if deg == 0 else gray.rotate(-deg, expand=True)
            for variant in (rot, _remove_ruled_lines(rot)):
                if variant is None:
                    continue
                if use_win and variant is not rot:
                    _, tw = read_once(variant, prefer_win=True)
                    sw = _ocr_word_score(tw)
                    if _better(sw, tw, best):
                        best = (sw, deg, "rotated-ocr" if deg else "windows-ocr", tw)
                _, tt = read_once(variant, prefer_win=False, psm=6)
                st = _ocr_word_score(tt)
                if _better(st, tt, best):
                    best = (st, deg, "rotated-ocr" if deg else "ocr", tt)

        score, deg, method, text = best
        if score >= 16:
            return method, text
        if sum(c.isalnum() for c in text) >= 12:
            return "low-ocr", text
        return "sparse", ""


def photo(path, lang):
    _, text = photo_decode(path, lang)
    return text


@lru_cache(maxsize=1)
def windows_engine():
    _ensure_ocr_deps()
    from winrt.windows.globalization import Language
    from winrt.windows.media.ocr import OcrEngine
    engine = OcrEngine.try_create_from_language(Language("en-US"))
    if engine is None:
        raise RuntimeError("Install the en-US OCR language pack")
    return engine


async def windows_text(samples, width, height):
    """Local Windows OCR for English archive scans. Pass gray pixels without PNG encoding."""
    _ensure_ocr_deps()
    from winrt.windows.graphics.imaging import SoftwareBitmap, BitmapPixelFormat
    from winrt.windows.storage.streams import DataWriter
    writer = DataWriter()
    writer.write_bytes(samples)
    with SoftwareBitmap.create_copy_from_buffer(
            writer.detach_buffer(), BitmapPixelFormat.GRAY8, width, height) as image:
        result = await windows_engine().recognize_async(image)
        return result.text.strip()


def _pdf_spread_fallback(page, lang):
    """Higher-resolution spread-splitting and Tesseract fallback for sparse handwritten PDF pages."""
    import asyncio
    import pymupdf
    from PIL import Image, ImageOps
    scale = min(3.0, 2800 / max(1, page.rect.width, page.rect.height))
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csGRAY, alpha=False)
    im = ImageOps.autocontrast(Image.frombytes("L", (pix.width, pix.height), pix.samples), cutoff=1)
    if im.width > im.height * 1.2:
        mid = im.width // 2
        pad = int(im.width * 0.02)
        halves = [im.crop((0, 0, min(im.width, mid + pad), im.height)),
                  im.crop((max(0, mid - pad), 0, im.width, im.height))]
    else:
        halves = [im]
    if lang == "win-en" and _has_windows_ocr():
        w_parts = [asyncio.run(windows_text(h.tobytes(), h.width, h.height)) for h in halves]
        w_txt = "\n".join(p for p in w_parts if p).strip()
        if _ocr_word_score(w_txt) >= 16:
            return "windows-ocr", w_txt
    tess_lang = "eng" if lang == "win-en" else lang
    t_parts = [_pil_tess(h, tess_lang, ("--psm", "6")) for h in halves]
    t_txt = "\n".join(p for p in t_parts if p).strip()
    if _ocr_word_score(t_txt) >= 16:
        return "ocr", t_txt
    if sum(c.isalnum() for c in t_txt) >= 12:
        return "low-ocr", t_txt
    return "sparse", ""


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
                    elif lang == "win-en":
                        fb_method, fb_text = _pdf_spread_fallback(page, lang)
                        if fb_text:
                            method = fb_method
                            text = text + "\n" + fb_text
            yield f"p{i}", method, text


def decode(path, lang=None, *, salvage_doc=False):
    """Extraction failures are recorded by the caller, never treated as missing files."""
    path = Path(path)
    ext = path.suffix.lower()
    if path.stat().st_size > MAX_INPUT:
        raise ValueError("oversized document")
    if ext in TEXT:
        yield from plain(path, ext)
    elif ext in IMAGES:
        if lang:
            method, text = photo_decode(path, lang)
            yield "image", method, text
        else:
            yield "image", "sparse", ""
    elif ext == ".pdf":
        yield from pdf(path, lang)
    elif ext in (".doc", ".docx", ".pptx"):
        with path.open("rb") as f:
            sig = f.read(8)
        if sig.startswith(b"PK"):
            yield from office_xml(path, ext if ext == ".pptx" else ".docx")
        elif sig.startswith(b"\xd0\xcf\x11\xe0") and ext != ".pptx":
            method, text = word_decode(path, allow_salvage=salvage_doc)
            yield "document", method, text
        elif sig.startswith(b"%PDF"):
            yield from pdf(path, lang)
        else:
            raise ValueError(f"unrecognized {ext} format ({sig.hex()})")
    else:
        raise ValueError(f"unsupported extension {ext}")
