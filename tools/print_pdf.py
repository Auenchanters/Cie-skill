"""Render trusted study HTML with Edge. Keep a known-good PDF until QA succeeds."""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

from catalog import ROOT, atomic_text

CACHE = ROOT / "work" / "print"
FLAGS = ["--headless=new", "--disable-gpu", "--no-pdf-header-footer"]


def edge_path():
    paths = [shutil.which("msedge"), shutil.which("microsoft-edge")]
    for var in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        if var in os.environ:
            paths.append(Path(os.environ[var]) / "Microsoft/Edge/Application/msedge.exe")
    for path in paths:
        if path and Path(path).is_file():
            return Path(path).resolve()
    raise FileNotFoundError("Microsoft Edge not found")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class StaticSheet(HTMLParser):
    """Cache only simple static sheets with embedded CSS and local raster images."""
    def __init__(self):
        super().__init__()
        self.images = set()
        self.cacheable = True

    def handle_starttag(self, tag, attrs):
        if tag in {"base", "link", "script", "object", "video", "audio", "iframe", "embed"}:
            self.cacheable = False
        for name, value in attrs:
            if name.startswith("on") or name in ("srcset", "http-equiv"):
                self.cacheable = False
            if name in ("src", "href", "xlink:href") and value:
                if value.startswith(("#", "data:")):
                    continue
                url = urlsplit(value)
                if tag == "img" and not url.scheme and not url.netloc:
                    self.images.add(unquote(url.path))
                else:
                    self.cacheable = False


def signature(html, edge, previous=None):
    environment = {"version": 1, "edge": str(edge), "mtime": edge.stat().st_mtime_ns, "flags": FLAGS}
    if previous and all(previous.get(k) == v for k, v in environment.items()):
        inputs = previous["inputs"]
        if inputs.get(str(html)) == digest(html):
            # Identical HTML has the same dependency graph. Check the individual bytes.
            return {**environment, "inputs": {p: digest(Path(p)) for p in inputs}}
    source = html.read_text(encoding="utf-8-sig")
    sheet = StaticSheet()
    sheet.feed(source)
    sheet.close()
    if not sheet.cacheable or re.search(r"@import|\burl\s*\((?!\s*#)|@font-face|@keyframes", source, re.I):
        return None
    files = [html, *sorted(html.parent / n for n in sheet.images)]
    if any(p.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"} for p in files[1:]):
        return None
    return {**environment, "inputs": {str(p): digest(p) for p in files}}


def validate(pdf, max_pages=None):
    import pymupdf
    with pymupdf.open(pdf) as doc:
        if not doc.is_pdf or doc.needs_pass or doc.is_repaired or not len(doc):
            raise ValueError("Invalid or empty output PDF")
        if max_pages and len(doc) > max_pages:
            raise ValueError(f"{len(doc)} pages exceeds budget of {max_pages}")
        counts = []
        for i, page in enumerate(doc, 1):
            words = len(page.get_text().split())
            if not words and not (page.get_image_info() or page.get_drawings()):
                raise ValueError(f"Blank page {i}")
            counts.append(words)
        return {"pages": len(counts), "words": sum(counts), "min_words": min(counts)}


def print_sheet(html, output, *, force=False, max_pages=None, cache=CACHE):
    html, output = Path(html).resolve(), Path(output).resolve()
    if html.suffix.lower() not in (".htm", ".html") or output.suffix.lower() != ".pdf":
        raise ValueError("Expected an HTML input and a PDF destination")
    edge = edge_path()
    record = cache / (hashlib.sha256(str(output).encode()).hexdigest() + ".json")
    if not force and record.exists() and output.exists():
        try:
            saved = json.loads(record.read_text(encoding="utf-8"))
            key = signature(html, edge, saved["signature"])
            if (key and saved["signature"] == key and saved["pdf"] == digest(output)
                    and (not max_pages or saved["qa"]["pages"] <= max_pages)):
                return {"cached": True, **saved["qa"]}
        except (KeyError, AttributeError, TypeError, ValueError):
            pass  # Discard an invalid cache record by rendering again.
    key = signature(html, edge)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as staging:
        pdf = Path(staging) / "new.pdf"
        with tempfile.TemporaryDirectory(prefix="cie-edge-") as profile:
            cmd = [str(edge), *FLAGS, f"--user-data-dir={profile}", f"--print-to-pdf={pdf}", html.as_uri()]
            proc = subprocess.run(cmd, capture_output=True, timeout=120)
            if proc.returncode or not pdf.is_file():
                raise RuntimeError(f"Edge failed ({proc.returncode}): {proc.stderr.decode('utf8','replace')[-800:]}")
        qa = validate(pdf, max_pages)
        if key and key != signature(html, edge):
            raise ValueError("Input changed during render. Retry.")
        fingerprint = digest(pdf)
        os.replace(pdf, output)
    if key:
        cache.mkdir(parents=True, exist_ok=True)
        atomic_text(record, json.dumps({"signature": key, "pdf": fingerprint, "qa": qa}))
    return {"cached": False, **qa}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("html", type=Path)
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--max-pages", type=int)
    ap.add_argument("--force", action="store_true", help="Reprint after font or system changes")
    args = ap.parse_args()
    print(json.dumps(print_sheet(args.html, args.pdf, force=args.force, max_pages=args.max_pages)))
