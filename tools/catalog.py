#!/usr/bin/env python3
"""AI-Friendly Data Catalog, Inverted Index, Query CLI & Hygiene Tool.

Builds:
  - data/CATALOG.json  (machine-readable catalog + inverted index over all real files in data/)
  - data/INDEX.md      (compact <12 KB human+AI cold-start directory map)

Commands:
  python tools/catalog.py build
  python tools/catalog.py query [--subject S] [--exam E] [--role R] [--ext .pdf] [--tag T] [--text Q] [--canonical] [--archive-code CODE] [--json]
  python tools/catalog.py verify
  python tools/catalog.py clean [--dry-run | --apply]
"""
import argparse
import bisect
import tempfile
import unicodedata
import stat
import csv
import hashlib
import json
import os
import re
import shutil
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CATALOG_PATH = DATA / "CATALOG.json"
INDEX_MD_PATH = DATA / "INDEX.md"
ANNOTATIONS_PATH = DATA / "ANNOTATIONS.json"
OLD_PAPERS_CSV = DATA / "old-papers" / "index.csv"

DISPOSABLE_DIRS = {"edgeprof", "__pycache__", ".pytest_cache"}
CACHE_DIRS = {".hyperframes", ".waveform-cache", "frames", "chunks", "align"}
BACKUP_PREFIXES = ("backup",)

SUBJECT_META = {
    "maths": {"code": "26MAC11", "name": "Calculus & Linear Algebra"},
    "physics": {"code": "26PYC12", "name": "Quantum Physics & Applications"},
    "c": {"code": "26PSCCS14", "name": "Programming in C"},
    "mech": {"code": "26ESC134", "name": "Intro to Mechanical Engineering"},
    "kannada": {"code": "26HSCP16K", "name": "Kannada Kali"},
    "softskills": {"code": "26HSCP15", "name": "Soft Skills"},
    "design-thinking": {"code": "26AEC17", "name": "Innovation & Design Thinking"},
    "old-papers": {"code": "ARCHIVE", "name": "MSRIT Library Archive Index"},
    "sources": {"code": "SHARED", "name": "Shared Semester-1 Official Docs"},
}

TOKEN_RE = re.compile(r"[^\W_]+(?:[\u0300-\u036f\u0c80-\u0cff]*)")


def _norm(p: str) -> str:
    return p.replace("\\", "/").lstrip("./")


def _tokenize(text: str) -> set:
    return set(TOKEN_RE.findall(unicodedata.normalize("NFC", text).casefold()))


def _load_annotations():
    if not ANNOTATIONS_PATH.exists():
        return {}
    raw = json.loads(ANNOTATIONS_PATH.read_text(encoding="utf-8-sig"))
    return raw.get("files", {})


def _load_old_papers_map():
    """Map copied_to relative paths -> old-papers archive metadata, plus summary stats."""
    by_copied = {}
    stats = {"rows": 0, "by_code": Counter()}
    if not OLD_PAPERS_CSV.exists():
        return by_copied, stats
    with open(OLD_PAPERS_CSV, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            stats["rows"] += 1
            code = (r.get("printed_code") or "").strip()
            if code:
                stats["by_code"][code] += 1
            copied = _norm((r.get("copied_to") or "").strip())
            if copied:
                by_copied[copied] = {
                    "archive_code": code,
                    "maps_to": (r.get("maps_to") or "").strip(),
                    "exam": (r.get("exam") or "").strip(),
                    "month_year": (r.get("month_year") or "").strip(),
                    "overlap": (r.get("overlap") or "").strip(),
                    "notes": (r.get("notes") or "").strip(),
                }
    return by_copied, stats


def _detect_exam(parts):
    """Infer exam bucket from data/<subject>/<sub...>/file."""
    if len(parts) < 3:
        return "root"
    sub = parts[2]
    if sub == "see" or re.fullmatch(r"(?:cie|quiz|viva|see)\d*-\d{4}|qniverse-lab-\d{4}|module\d+-.+", sub):
        return sub
    if sub == "sources":
        return "shared"
    if sub == "reports":
        return "cie1-2026"
    return "root"


def _classify(rel: str, parts, fn: str, old_meta: dict):
    """Return (role, canonical, tags, description)."""
    low = fn.lower()
    ext = os.path.splitext(fn)[1].lower()
    rel_low = rel.lower()
    in_build = "/build/" in rel_low
    in_sources = "/sources/" in rel_low or (len(parts) >= 2 and parts[1] == "sources")
    in_archive = "/practice-test-archive/" in rel_low
    tags = []

    if fn == "history.jsonl":
        canon = len(parts) == 3
        return "history", canon, ["canonical-history" if canon else "split-history"], "Per-course canonical scorecard history (JSONL)"

    if fn == "scorecard.md" or fn == "scorecard.json":
        return "scorecard", True, ["post-exam"], "Post-exam scorecard report"

    if fn == "handoff.md":
        return "handoff", True, ["notes"], "Subject/exam build handoff notes"

    if fn == "ranking.csv":
        is_bt = "backtest" in rel_low or "/bt_" in rel_low
        is_primary = (not is_bt) and (not in_build)
        if is_bt:
            tags.append("backtest")
        if (ROOT / (rel + ".freeze.json")).exists():
            tags.append("frozen")
        return "ranking", is_primary, tags, "Frozen engine ranking" if "frozen" in tags else "Engine ranking"

    if fn.endswith(".freeze.json"):
        return "freeze_hash", True, ["sha256"], "SHA-256 freeze verification file"

    if low.startswith("ledger") and ext == ".csv":
        is_snap = ".before-" in low or "_short" in low or "/slot2m/" in rel_low or "/slot2m_v2/" in rel_low or "/slot_ps_v2/" in rel_low or "ledger_full_v2" in low
        canon = (not is_snap) and (not in_build) and fn in ("ledger.csv", "ledger_2m_v2.csv")
        if is_snap:
            tags.append("snapshot")
        return "ledger", canon, tags, "Question ledger CSV"

    if fn == "course.json":
        return "course_config", (not in_build), [], "Engine course.json configuration"

    if fn == "gaps.md":
        return "gaps_report", True, [], "Engine gaps report"

    if in_sources:
        if old_meta:
            tags.extend(["see-archive", old_meta.get("archive_code", "").lower()])
            desc = f"{old_meta.get('archive_code', '')} {old_meta.get('exam', '')} {old_meta.get('month_year', '')}: {old_meta.get('notes', '')}".strip(": ")
            return "source", True, [t for t in tags if t], desc
        return "source", True, ["raw-source"], "Course source material (notes, QB, paper, syllabus, or photo)"

    if low.startswith("verify_") and ext == ".py":
        return "verification_script", True, ["sympy" if "math" in low else "python", "verification"], "Automated mathematical/numerical verification script"

    if ext in (".pdf", ".mp4", ".m4b", ".mp3") and "/vo/" not in rel_low and "/sections/" not in rel_low and "/audio_clips/" not in rel_low:
        is_dup = in_build or in_archive or "_v1." in low
        is_study = any(k in low for k in ("final_sheet", "cheat_sheet", "theory_in_c", "_qa.pdf"))
        is_mock = any(k in low for k in ("mock", "practice_test"))
        if is_study:
            tags.append("study-sheet")
        if is_mock:
            tags.append("practice-test")
        if ext == ".mp4":
            tags.append("video")
        elif ext in (".mp3", ".m4b"):
            tags.append("audio")
        return "deliverable", (not is_dup), tags, "Generated study deliverable"

    if ext == ".py":
        return "build_script", (not in_build), ["script"], "Build or helper Python script"

    return "other", False, [], ""


def scan_tree(folder, rel, skip=()):
    """Use dirent metadata once. A partial tree must never replace a good index."""
    def linked(st):
        return stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT

    if linked(os.lstat(folder)):
        raise ValueError(f"Refusing linked root {rel}")

    def visit(base, prefix):
        with os.scandir(base) as it:
            entries = sorted(it, key=lambda e: e.name)
        dirs = []
        for entry in entries:
            path = f"{prefix}/{entry.name}"
            st = entry.stat(follow_symlinks=False)
            if linked(st):
                raise ValueError(f"Refusing linked path {path}")
            if stat.S_ISDIR(st.st_mode):
                if entry.name not in skip:
                    dirs.append((entry.path, path))
            elif stat.S_ISREG(st.st_mode):
                yield path, st.st_size, st.st_mtime_ns
        for d, path in dirs:
            yield from visit(d, path)

    yield from visit(folder, rel)


def atomic_text(path, text):
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False,
                                         encoding="utf-8", newline="\n") as f:
            tmp = Path(f.name)
            f.write(text)
        os.replace(tmp, path)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def collect_catalog():
    t0 = time.perf_counter()
    annotations = _load_annotations()
    old_map, old_stats = _load_old_papers_map()

    files = []
    disposable_count = 0
    disposable_bytes = 0

    summaries = {}
    for rel, sz, modified in scan_tree(DATA, "data"):
        if rel in ("data/CATALOG.json", "data/INDEX.md", "data/ANNOTATIONS.json"):
            continue
        parts = rel.split("/")
        fn = parts[-1]
        dirs = parts[1:-1]
        if fn.lower().endswith(".exe") or DISPOSABLE_DIRS.intersection(dirs):
            disposable_count += 1
            disposable_bytes += sz
            continue
        cache = next((i for i, d in enumerate(dirs, 1)
                      if d in CACHE_DIRS or d.lower().startswith(BACKUP_PREFIXES)), None)
        if cache is not None:
            prefix = "/".join(parts[:cache+1])
            row = summaries.setdefault(prefix, {"path": prefix, "kind": parts[cache], "files": 0, "size_bytes": 0})
            row["files"] += 1
            row["size_bytes"] += sz
            continue

        subject = parts[1] if len(parts) > 1 else "root"
        exam = _detect_exam(parts)
        ext = os.path.splitext(fn)[1].lower()
        om = old_map.get(rel, {})
        role, canonical, tags, desc = _classify(rel, parts, fn, om)
        if rel == "data/IMPORTS.json":
            subject, role, canonical = "sources", "inventory", True
            desc = "Original input names, SHA-256 and verified local paths"

        ann = annotations.get(rel, {})
        if "exam" in ann:
            exam = ann["exam"]
        if "canonical" in ann:
            canonical = ann["canonical"]
        if "role" in ann:
            role = ann["role"]
        if "description" in ann:
            desc = ann["description"]
        if "tags" in ann:
            tags = sorted(set(tags) | set(ann["tags"]))
        else:
            tags = sorted(set(tags))

        entry = {
            "id": len(files),
            "path": rel,
            "subject": subject,
            "exam": exam,
            "role": role,
            "canonical": canonical,
            "ext": ext,
            "size_bytes": sz,
            "modified_ns": modified,
            "tags": tags,
            "description": desc,
        }
        if om.get("archive_code"):
            entry["archive_code"] = om["archive_code"]
        files.append(entry)

    cache_summaries = list(summaries.values())
    missing = (annotations.keys() | old_map.keys()) - {e["path"] for e in files}
    if missing:
        raise ValueError(f"Missing annotated or curated paths: {sorted(missing)[:5]}")

    # Build inverted indexes
    idx = {
        "by_subject": defaultdict(list),
        "by_exam": defaultdict(list),
        "by_role": defaultdict(list),
        "by_ext": defaultdict(list),
        "by_tag": defaultdict(list),
        "by_archive_code": defaultdict(list),
        "canonical_ids": [],
        "by_token": defaultdict(list),
    }
    for e in files:
        fid = e["id"]
        idx["by_subject"][e["subject"]].append(fid)
        idx["by_exam"][e["exam"]].append(fid)
        idx["by_role"][e["role"]].append(fid)
        idx["by_ext"][e["ext"]].append(fid)
        for t in e["tags"]:
            idx["by_tag"][t.lower()].append(fid)
        if e.get("archive_code"):
            idx["by_archive_code"][e["archive_code"].upper()].append(fid)
        if e["canonical"]:
            idx["canonical_ids"].append(fid)
        toks = _tokenize(" ".join([e["path"], e["subject"], e["exam"], e["role"], e["description"], " ".join(e["tags"]), e.get("archive_code", "")]))
        for tok in sorted(toks):
            idx["by_token"][tok].append(fid)

    catalog = {
        "schema_version": "1.1",
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "build_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "stats": {
            "indexed_files": len(files),
            "cache_dirs_summarized": len(cache_summaries),
            "cache_files_omitted": sum(c["files"] for c in cache_summaries),
            "disposable_junk_detected": disposable_count,
            "disposable_junk_mb": round(disposable_bytes / 1024 / 1024, 2),
            "old_papers_index_rows": old_stats["rows"],
            "by_role": dict(sorted(Counter(e["role"] for e in files).items())),
            "by_subject": dict(sorted(Counter(e["subject"] for e in files).items())),
        },
        "subjects": SUBJECT_META,
        "cache_dirs": cache_summaries,
        "files": files,
        "index": {k: (dict(v) if isinstance(v, defaultdict) else v) for k, v in idx.items()},
    }

    return catalog


def build_catalog():
    cat = collect_catalog()
    index = render_index(cat)
    atomic_text(CATALOG_PATH, json.dumps(cat, separators=(",", ":"), ensure_ascii=False) + "\n")
    atomic_text(INDEX_MD_PATH, index)
    return cat


def render_index(cat):
    """Write compact (<12 KB) cold-start AI map at data/INDEX.md."""
    st = cat["stats"]
    files = cat["files"]
    lines = [
        "# AI Data Index (`data/INDEX.md`)",
        "",
        f"> Auto-generated by `python tools/catalog.py build` ({cat['generated_utc']}). "
        f"Indexed **{st['indexed_files']}** real files (`data/CATALOG.json` + inverted index); "
        f"summarized **{st['cache_dirs_summarized']}** build-cache dirs ({st['cache_files_omitted']} files); "
        f"**{st['old_papers_index_rows']}** first-year papers in `data/old-papers/index.csv`.",
        "",
        "## Retrieval",
        "After inputs change, run python tools/library.py sync. For Old papers/ and document text use the library.",
        "It indexes each path locally, including preserved caches by filename. Check status for scans needing review.",
        "Use catalog queries for the compact course subset. See docs/library.md for scopes and benchmarks.",
        "For imported filenames and hashes see data/IMPORTS.json. Course notes and papers are in data/<subject>/sources/",
        "and data/<subject>/<exam>/sources/. Check data/sources/ for common syllabi, schedules and timetables.",
        "```powershell",
        "python tools/catalog.py query --subject maths --exam quiz-2026 --role deliverable --canonical",
        "python tools/catalog.py query --role ledger --exam cie2-2026 --canonical",
        "python tools/catalog.py query --text \"metals non-metals anions\"",
        "python tools/catalog.py query --archive-code 25MAC11",
        "python tools/library.py find MCIDE12 --area archive",
        'python tools/library.py find "drilling machine" --content --subject mech --role source',
        'python tools/library.py find "time independent wave" --content --role ledger --subject physics --distinct-questions',
        "python tools/library.py status --review",
        "python tools/library.py verify",
        "```",
        "",
        "## Subject Overview",
        "",
        "| Subject | Code | Name | Files | Sources | Canonical History | Active Ledgers |",
        "|---|---|---|---:|---:|---|---|",
    ]
    for subj, meta in SUBJECT_META.items():
        if subj in ("old-papers", "sources"):
            continue
        cnt = st["by_subject"].get(subj, 0)
        hists = [e["path"] for e in files if e["subject"] == subj and e["role"] == "history" and e["canonical"]]
        leds = [e["path"] for e in files if e["subject"] == subj and e["role"] == "ledger" and e["canonical"]]
        sources = sum(e["role"] == "source" and e["subject"] == subj for e in files)
        lines.append(f"| `{subj}` | `{meta['code']}` | {meta['name']} | {cnt} | {sources} | "
                     f"{', '.join(f'`{p}`' for p in hists) or '—'} | {', '.join(f'`{p}`' for p in leds) or '—'} |")

    lines += ["", "## Canonical Frozen Rankings (CIE-2, Quiz, SEE)", ""]
    for e in files:
        if e["role"] == "ranking" and e["canonical"]:
            lines.append(f"- `{e['subject']}` / `{e['exam']}`: `{e['path']}`")

    lines += ["", "## Post-Exam Scorecards", ""]
    for e in files:
        if e["role"] == "scorecard" and e["ext"] == ".md":
            lines.append(f"- `{e['subject']}` / `{e['exam']}`: `{e['path']}`")

    lines += ["", "## Canonical Study Deliverables (PDF / Audio / Video)", ""]
    for e in files:
        if e["role"] == "deliverable" and e["canonical"] and ("study-sheet" in e["tags"] or e["ext"] in (".mp4", ".m4b", ".mp3")):
            lines.append(f"- `{e['subject']}` / `{e['exam']}`: `{e['path']}`")

    lines += ["", "## Annotated Opaque & Shared Files (`data/ANNOTATIONS.json`)", ""]
    for rel, ann in sorted(_load_annotations().items()):
        if "description" in ann and any(k in rel for k in ("image_", "timetable")):
            lines.append(f"- `{rel}` — {ann['description']}")

    lines += [
        "",
        "## Excluded Build Caches & Disposable Paths",
        "- Disposable (clean via `python tools/catalog.py clean --apply`): `edgeprof/`, `__pycache__/`, `*.exe`.",
        f"- Preserved build caches (omitted from file index; {st['cache_files_omitted']} files): "
        "`frames/`, `chunks/`, `align/`, `.hyperframes/`, `.waveform-cache/`, `backup_*`.",
        "",
    ]
    return "\n".join(lines)


def query_catalog(cat: dict, q: dict):
    """Execute a structured or full-text query against CATALOG.json using inverted index intersections."""
    idx = cat["index"]
    files = cat["files"]
    sets = []
    scanned = 0
    bytes_scanned = 0

    def _add(id_list):
        sets.append(id_list)

    if q.get("subject"):
        _add(idx["by_subject"].get(q["subject"], []))
    if q.get("exam"):
        _add(idx["by_exam"].get(q["exam"], []))
    if q.get("role"):
        _add(idx["by_role"].get(q["role"], []))
    if q.get("ext"):
        ext = q["ext"] if q["ext"].startswith(".") else "." + q["ext"]
        _add(idx["by_ext"].get(ext.lower(), []))
    if q.get("canonical") is True:
        _add(idx["canonical_ids"])
    for t in q.get("tags", []):
        _add(idx["by_tag"].get(t.lower(), []))
    if q.get("archive_code"):
        _add(idx["by_archive_code"].get(q["archive_code"].upper(), []))
    if q.get("text"):
        tokens = _tokenize(q["text"])
        if not tokens:
            return [], 0, 0
        for tok in tokens:
            _add(idx["by_token"].get(tok, []))

    if not sets:
        cand = set(range(len(files)))
        scanned = len(files)
    else:
        # Intersect smallest posting lists first for minimal work
        sets.sort(key=len)
        cand = set(sets[0])
        scanned = len(sets[0])
        for lst in sets[1:]:
            if not cand:
                break
            # Postings are sorted by file id. Avoid constructing a large set for rare hits.
            if len(cand) * 12 < len(lst):
                scanned += len(cand)
                cand = {i for i in cand if (k := bisect.bisect_left(lst, i)) < len(lst) and lst[k] == i}
            else:
                scanned += len(lst)
                cand.intersection_update(lst)

    paths = []
    for fid in sorted(cand):
        p = files[fid]["path"]
        bytes_scanned += len(p) + len(files[fid].get("description", ""))
        paths.append(p)
    return paths, scanned, bytes_scanned


def verify_catalog():
    if not CATALOG_PATH.exists():
        print("FAIL: data/CATALOG.json missing", file=sys.stderr)
        return 1
    try:
        cat = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        live = collect_catalog()
        issues = []
        for key in ("schema_version", "files", "stats", "subjects", "index", "cache_dirs"):
            if cat.get(key) != live[key]:
                issues.append("OUTDATED " + key)
        if INDEX_MD_PATH.read_text(encoding="utf-8") != render_index(cat):
            issues.append("OUTDATED INDEX.md")
        saved = {e["path"]: e for e in cat["files"]}
        disk = {e["path"]: e for e in live["files"]}
        for p in sorted(saved.keys() ^ disk.keys()):
            issues.append(("MISSING " if p in saved else "UNINDEXED ") + p)
        for p, e in disk.items():
            if p in saved and saved[p]["modified_ns"] != e["modified_ns"]:
                issues.append("MODIFIED " + p)
            if p.endswith(".freeze.json"):
                rec = json.loads((ROOT / p).read_text(encoding="utf-8-sig"))
                target = ROOT / p.removesuffix(".freeze.json")
                if hashlib.sha256(target.read_bytes()).hexdigest() != rec.get("sha256"):
                    issues.append("FREEZE_FAIL " + p)
            if p.endswith("/history.jsonl") and len(p.split("/")) != 3:
                issues.append("SPLIT_HISTORY " + p)
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"FAIL: {e}", file=sys.stderr)
        return 1
    print(f"Catalog files: {len(disk)} | issues: {len(issues)}")
    for issue in issues[:20]:
        print(issue)
    return int(bool(issues))


def clean_disposable(apply: bool):
    dirs_to_rm = []
    exes_to_rm = []
    for dp, dns, fns in os.walk(DATA):
        for d in list(dns):
            if d in DISPOSABLE_DIRS:
                dirs_to_rm.append(os.path.join(dp, d))
                dns.remove(d)
        for fn in fns:
            if fn.endswith(".exe"):
                exes_to_rm.append(os.path.join(dp, fn))

    n_files = len(exes_to_rm)
    n_bytes = sum(os.path.getsize(p) for p in exes_to_rm)
    for d in dirs_to_rm:
        for dd, _, fs in os.walk(d):
            n_files += len(fs)
            n_bytes += sum(os.path.getsize(os.path.join(dd, fn)) for fn in fs)

    action = "REMOVING" if apply else "DRY-RUN WOULD REMOVE"
    print(f"{action}: {len(dirs_to_rm)} disposable dirs + {len(exes_to_rm)} .exe binaries = {n_files} files ({n_bytes/1024/1024:.2f} MB)")
    if apply:
        for d in dirs_to_rm:
            shutil.rmtree(d, ignore_errors=False)
        for p in exes_to_rm:
            os.remove(p)
        print("CLEAN COMPLETE.")


def main():
    ap = argparse.ArgumentParser(description="AI-Friendly Data Catalog & Query CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build", help="Build data/CATALOG.json and data/INDEX.md")
    sub.add_parser("verify", help="Verify catalog freshness, freeze hashes, and canonical history")
    cl = sub.add_parser("clean", help="Clean disposable edgeprof/, __pycache__/, and *.exe inside data/")
    cl.add_argument("--apply", action="store_true", help="Actually delete disposable files (default is dry-run)")
    qr = sub.add_parser("query", help="Fast indexed query over data/CATALOG.json")
    qr.add_argument("--subject")
    qr.add_argument("--exam")
    qr.add_argument("--role")
    qr.add_argument("--ext")
    qr.add_argument("--tag", action="append", default=[])
    qr.add_argument("--text")
    qr.add_argument("--archive-code")
    qr.add_argument("--canonical", action="store_true")
    qr.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if args.cmd == "build":
        start = time.perf_counter()
        cat = build_catalog()
        st = cat["stats"]
        print(f"Built data/CATALOG.json ({CATALOG_PATH.stat().st_size/1024:.1f} KB) and data/INDEX.md "
              f"({INDEX_MD_PATH.stat().st_size/1024:.1f} KB) in {(time.perf_counter()-start)*1000:.1f} ms")
        print(f"  Indexed: {st['indexed_files']} real files | Cache dirs omitted: {st['cache_dirs_summarized']} "
              f"({st['cache_files_omitted']} files) | Disposable junk detected: {st['disposable_junk_detected']} files ({st['disposable_junk_mb']} MB)")
    elif args.cmd == "verify":
        raise SystemExit(verify_catalog())
    elif args.cmd == "clean":
        clean_disposable(apply=args.apply)
    elif args.cmd == "query":
        cat = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        q = {"subject": args.subject, "exam": args.exam, "role": args.role, "ext": args.ext,
             "tags": args.tag, "text": args.text, "archive_code": args.archive_code,
             "canonical": True if args.canonical else None}
        t0 = time.perf_counter()
        paths, scanned, _ = query_catalog(cat, q)
        dt = (time.perf_counter() - t0) * 1000.0
        if args.json:
            print(json.dumps({"count": len(paths), "latency_ms": round(dt, 3), "paths": paths}, indent=2))
        else:
            print(f"{len(paths)} match(es) in {dt:.3f} ms (index ops: {scanned}):")
            for p in paths:
                print(" ", p)


if __name__ == "__main__":
    main()
