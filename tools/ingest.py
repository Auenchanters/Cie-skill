"""Copy confirmed course inputs without overwriting originals or duplicating bytes."""
import argparse
import json
import os
import re
import shutil
import tempfile
from contextlib import closing
from pathlib import Path

import catalog
import library
import library_extract

KINDS = ("notes", "papers", "assignments", "syllabus", "textbooks", "lab", "question-bank",
         "prior-study", "schedule")


def add_files(records, db, root):
    """Records are (source, subject, kind, caption). Return a local provenance manifest."""
    data = root / "data"
    annotations = data / "ANNOTATIONS.json"
    manifest = data / "IMPORTS.json"
    if any(p.is_symlink() or not p.resolve().is_relative_to(root.resolve())
           for p in (data, annotations, manifest)):
        raise ValueError("Unsafe import destination")
    meta = json.loads(annotations.read_text(encoding="utf-8-sig")) if annotations.exists() else {}
    descriptions = meta.setdefault("files", {})
    imports = json.loads(manifest.read_text(encoding="utf-8-sig")) if manifest.exists() else []
    existing = {}
    for r in db.execute("""SELECT digest,path FROM files WHERE area IN ('data','archive')
                           ORDER BY area='archive',canonical DESC,path"""):
        existing.setdefault(r["digest"], r["path"])
    seen = set()
    for source, subject, kind, caption in records:
        source = Path(source)
        if (not re.fullmatch(r"[a-z0-9][a-z0-9-]*", subject) or kind not in KINDS
                or source.suffix.lower() not in library_extract.SUPPORTED
                or source.name.startswith("~$") or source.is_symlink() or not source.is_file()):
            raise ValueError(f"Invalid import: {source}, {subject}, {kind}")
        folder = data / subject
        if subject != "sources" and kind != "prior-study":
            folder /= "sources"
        target = folder / kind / source.name
        if not target.resolve().is_relative_to(data.resolve()) or target.is_symlink():
            raise ValueError("Unsafe import destination")
        digest = library.checksum(source)
        known = existing.get(digest)
        if known and digest not in seen:
            candidate = root / known
            if not candidate.resolve().is_relative_to(root.resolve()) or library.checksum(candidate) != digest:
                raise ValueError(f"Outdated library entry {known}. Sync first.")
        if not known:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists() and library.checksum(target) != digest:
                target = target.with_name(f"{target.stem}-{digest[:12]}{target.suffix}")
            if not target.resolve().is_relative_to(data.resolve()) or target.is_symlink():
                raise ValueError("Unsafe import destination")
            if not target.exists():
                with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
                    staged = Path(tmp) / "input"
                    shutil.copyfile(source, staged)
                    if library.checksum(staged) != digest:
                        raise ValueError(f"Source changed during copy: {source}")
                    os.link(staged, target)  # Atomic create, never replace an existing path.
            if library.checksum(target) != digest:
                raise FileExistsError(target)
            known = target.relative_to(root).as_posix()
            existing[digest] = known
            annotation = descriptions.setdefault(known, {})
            annotation["tags"] = sorted(set(annotation.get("tags", ())) | {kind})
            if caption:
                annotation["description"] = caption
            if kind == "prior-study":
                annotation.update(role="prior_study", canonical=False)
        seen.add(digest)
        row = {"original": source.name, "subject": subject, "kind": kind, "sha256": digest, "path": known}
        if row not in imports:
            imports.append(row)
    for path, obj in [(manifest, imports), (annotations, meta)]:
        text = json.dumps(obj, indent=2, ensure_ascii=False) + "\n"
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            catalog.atomic_text(path, text)
    return imports


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("files", type=Path, nargs="+")
    ap.add_argument("--subject", required=True, help="Course folder slug or sources for shared documents")
    ap.add_argument("--kind", choices=KINDS, required=True)
    ap.add_argument("--caption")
    args = ap.parse_args()
    with closing(library.connect()) as connection:
        add_files(((p, args.subject, args.kind, args.caption) for p in args.files),
                  connection, library.ROOT)
    library.sync(courses_only=True)
