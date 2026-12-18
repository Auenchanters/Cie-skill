"""Local search for the full archive, course sources and generated documents."""
import argparse
import csv
import hashlib
import json
import os
import sqlite3
import sys
import time
import unicodedata
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import catalog
import library_extract as extract

ROOT = catalog.ROOT
DB = ROOT / "work" / "library.sqlite"
ARCHIVE = "Old papers/Previous Question Papers/"
VERSION = 1
# One path per physical file. Identical files share extracted text, even across roots.
SCHEMA = """
CREATE TABLE files(
 id INTEGER PRIMARY KEY, path TEXT UNIQUE, area TEXT, subject TEXT, exam TEXT, role TEXT,
 ext TEXT, canonical INTEGER, keywords TEXT, size INTEGER, modified INTEGER, digest TEXT, doc TEXT);
CREATE INDEX files_doc ON files(doc);
CREATE VIRTUAL TABLE names USING fts5(path,keywords, tokenize='unicode61 categories ''L* N* Co M*''');
CREATE TABLE documents(doc TEXT PRIMARY KEY, language TEXT, status TEXT, detail TEXT);
CREATE TABLE units(id INTEGER PRIMARY KEY, doc TEXT, location TEXT, method TEXT, body TEXT);
CREATE INDEX units_doc ON units(doc);
CREATE VIRTUAL TABLE content USING fts5(body, content='units', content_rowid='id',
 tokenize='unicode61 categories ''L* N* Co M*''');
CREATE TRIGGER add_unit AFTER INSERT ON units BEGIN
 INSERT INTO content(rowid,body) VALUES(new.id,new.body);
END;
CREATE TRIGGER remove_unit AFTER DELETE ON units BEGIN
 INSERT INTO content(content,rowid,body) VALUES('delete',old.id,old.body);
END;
"""


def connect(path=DB, write=False):
    if write:
        path.parent.mkdir(exist_ok=True, parents=True)
    db = sqlite3.connect(path.resolve().as_uri() + ("?mode=rwc" if write else "?mode=ro"),
                         uri=True, timeout=180 if write else 10)
    db.row_factory = sqlite3.Row
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version == 0 and write:
        db.executescript("BEGIN;\n" + SCHEMA + f"PRAGMA user_version={VERSION}; COMMIT;")
    elif version != VERSION:
        db.close()
        raise ValueError("Unexpected library schema. Use a new index file.")
    if write:
        db.execute("PRAGMA journal_mode=WAL")
    return db


def inventory(root, courses_only=False):
    for folder in (("data",) if courses_only else ("data", "Old papers")):
        for row in catalog.scan_tree(root / folder, folder, catalog.DISPOSABLE_DIRS):
            if row[0] not in ("data/CATALOG.json", "data/INDEX.md"):
                yield row
    # Deliberately opt in project guidance, never secrets or machine profiles.
    for folder in ("docs", "cie-skill/references"):
        if (root / folder).exists():
            for row in catalog.scan_tree(root / folder, folder):
                if row[0].endswith(".md") or row[0] == "cie-skill/references/priors.json":
                    yield row
    for name in ("README.md", "cie-skill/SKILL.md"):
        if (root / name).is_file():
            if (root / name).is_symlink():
                raise ValueError(f"Refusing linked path {name}")
            st = (root / name).stat()
            yield name, st.st_size, st.st_mtime_ns


def checksum(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def norm(text):
    return unicodedata.normalize("NFC", text)


def archive_metadata(root):
    csv_path = root / "data/old-papers/index.csv"
    if not csv_path.exists():
        return {}
    rows = {}
    with csv_path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            path = ARCHIVE + row["path"].replace("\\", "/")
            rows[path] = row
    return rows


def metadata(path, entries, archive):
    ext = os.path.splitext(path)[1].lower()
    if path.startswith("Old papers/"):
        row = archive.get(path, {})
        subject = row.get("maps_to", "")
        exam = row.get("exam", "").lower()
        name = path.rsplit("/", 1)[-1]
        if name.startswith("~$") or ext in {".db", ".tmp", ".lnk"}:
            role = "auxiliary"
        else:
            role = "paper" if ext in {".doc", ".docx", ".pdf"} else "archive"
        words = " ".join(row.get(k, "") for k in
                         ("printed_code", "title", "month_year", "maps_to", "notes"))
        return "archive", subject, exam, role, ext, 0, norm(words)
    if not path.startswith("data/"):
        return "reference", "", "", "reference", ext, 1, ""
    entry = entries.get(path)
    if path == "data/ANNOTATIONS.json":
        return "data", "", "", "annotations", ext, 1, ""
    if not entry:
        return "cache", path.split("/")[1], "", "cache", ext, 0, ""
    subject = entry["subject"]
    words = " ".join([subject, catalog.SUBJECT_META.get(subject, {}).get("code", ""),
                      entry["description"], *entry["tags"]])
    return "data", subject, entry["exam"], entry["role"], ext, int(entry["canonical"]), norm(words)


def sync_files(db, root, entries, jobs=6, deep=False, courses_only=False):
    disk = {p: (s, t) for p, s, t in inventory(root, courses_only)}
    archive = {} if courses_only else archive_metadata(root)
    missing = archive.keys() - disk.keys()
    if missing:
        raise ValueError(f"{len(missing)} missing archive references, including {min(missing)}")
    sql = "SELECT * FROM files" + (" WHERE area!='archive'" if courses_only else "")
    old = {r["path"]: r for r in db.execute(sql)}
    if courses_only:
        index = "data/old-papers/index.csv"
        previous = (old[index]["size"], old[index]["modified"]) if index in old else None
        if disk.get(index) != previous:
            raise ValueError("Archive mapping changed. Run a full sync.")
    changed = [p for p, stamp in disk.items()
               if deep or p not in old or stamp != (old[p]["size"], old[p]["modified"])]
    hashes = {}
    if changed:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            for path, digest in zip(changed, pool.map(checksum, (root / p for p in changed))):
                st = (root / path).stat()
                if disk[path] != (st.st_size, st.st_mtime_ns):
                    raise ValueError(f"Changed during hashing: {path}. Retry sync.")
                hashes[path] = digest
    removed = old.keys() - disk.keys()
    retired = {old[p]["doc"] for p in removed if old[p]["doc"]}
    with db:
        for p in removed:
            db.execute("DELETE FROM names WHERE rowid=?", (old[p]["id"],))
            db.execute("DELETE FROM files WHERE path=?", (p,))
        for p, stamp in disk.items():
            meta = metadata(p, entries, archive)
            digest = hashes[p] if p in hashes else old[p]["digest"]
            ext = meta[4]
            key = digest + ext if ext in extract.SUPPORTED and meta[3] not in ("cache", "auxiliary") else None
            fields = (p, *meta, *stamp, digest, key)
            if p in old:
                if tuple(old[p])[1:] == fields:
                    continue
                if old[p]["doc"] and key != old[p]["doc"]:
                    retired.add(old[p]["doc"])
                db.execute("DELETE FROM names WHERE rowid=?", (old[p]["id"],))
            cursor = db.execute("INSERT OR REPLACE INTO files VALUES(NULL,?,?,?,?,?,?,?,?,?,?,?,?)", fields)
            db.execute("INSERT INTO names(rowid,path,keywords) VALUES(?,?,?)",
                       (cursor.lastrowid, norm(p), meta[-1]))
        for key in retired:
            if db.execute("SELECT 1 FROM files WHERE doc=? LIMIT 1", (key,)).fetchone():
                continue
            db.execute("DELETE FROM units WHERE doc=?", (key,))
            db.execute("DELETE FROM documents WHERE doc=?", (key,))
    return {"scope": "courses" if courses_only else "full", "files": len(disk),
            "hashed": len(changed), "removed": len(removed)}


def parse_task(task):
    key, path, lang = task
    try:
        units = []
        chars = 0
        for loc, method, body in extract.decode(path, lang):
            body = norm(" ".join(body.replace("\x00", " ").split()))
            chars += len(body)
            if chars > extract.MAX_TEXT:
                raise ValueError("oversized decoded text")
            units.append((key, loc, method, body))
        gaps = [loc for _, loc, method, body in units
                if method == "sparse" or not body or "\ufffd" in body]
        status = "empty" if not chars else "partial" if gaps else "ok"
        return (key, lang, status, ", ".join(gaps)), units
    except Exception as exc:
        return (key, lang, "error", f"{type(exc).__name__}: {exc}"[:500]), []


def tasks(db, root, ocr, retry, windows=False, courses_only=False):
    seen = set()
    for r in db.execute("""
        SELECT f.path,f.area,f.role,f.subject,f.doc,f.ext,d.status,d.language
        FROM files f LEFT JOIN documents d USING(doc)
        WHERE f.doc IS NOT NULL AND (?=0 OR area!='archive')
        ORDER BY area='archive', role!='source', path""", (courses_only,)):
        if r["doc"] in seen:
            continue
        seen.add(r["doc"])
        lang = None
        pdf = r["ext"] == ".pdf"
        source = r["role"] == "source" or (r["area"] == "data" and pdf)
        if (pdf or r["ext"] in extract.IMAGES) and (
                ocr == "all" or (ocr == "papers" and pdf) or (ocr != "off" and source)):
            lang = "eng+kan" if r["subject"] in ("kannada", "HSCP16K") else "eng"
            if windows and lang == "eng" and (pdf or r["role"] != "source"):
                lang = "win-en"
        if r["status"] and not (retry and r["status"] != "ok") and not (
                lang and not r["language"] and r["status"] in ("empty", "partial")):
            continue
        if not lang and r["ext"] in extract.IMAGES:
            continue
        yield r["doc"], root / r["path"], lang or r["language"]


def extract_pending(db, root, jobs=6, ocr="sources", retry=False, windows=False, courses_only=False):
    queue = list(tasks(db, root, ocr, retry, windows, courses_only))
    return run_queue(db, queue, jobs)


def run_queue(db, queue, jobs):
    counts = Counter()
    if not queue:
        return {}
    jobs = min(jobs, len(queue))
    print(f"Decoding {len(queue)} distinct inputs with {jobs} workers", file=sys.stderr, flush=True)
    # Publish in batches. Interruptions leave the pending queue resumable.
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        batch_size = max(16, jobs * 6)
        for start in range(0, len(queue), batch_size):
            batch = queue[start:start + batch_size]
            results = list(pool.map(parse_task, batch) if jobs > 1 else map(parse_task, batch))
            with db:
                for doc, units in results:
                    db.execute("DELETE FROM units WHERE doc=?", (doc[0],))
                    db.execute("INSERT OR REPLACE INTO documents VALUES(?,?,?,?)", doc)
                    db.executemany("INSERT INTO units(doc,location,method,body) VALUES(?,?,?,?)", units)
                    counts[doc[2]] += 1
            print(f"{start + len(batch)}/{len(queue)}: {dict(counts)}", file=sys.stderr, flush=True)
    return dict(counts)


def sync(*, jobs=6, deep=False, ocr="sources", retry=False, windows_ocr=False, optimize=False,
         courses_only=False):
    start = time.perf_counter()
    cat = catalog.build_catalog()
    entries = {e["path"]: e for e in cat["files"]}
    with closing(connect(write=True)) as db:
        stats = sync_files(db, ROOT, entries, jobs, deep, courses_only)
        print(f"Inventory {stats} in {time.perf_counter()-start:.2f}s", file=sys.stderr, flush=True)
        stats["decoded"] = extract_pending(db, ROOT, jobs, ocr, retry, windows_ocr, courses_only)
        if optimize or stats["hashed"] > 1000:
            with db:
                db.execute("INSERT INTO names(names) VALUES('optimize')")
                db.execute("INSERT INTO content(content) VALUES('optimize')")
        stats["seconds"] = round(time.perf_counter()-start, 3)
        print(json.dumps(stats))


def search(db, query, *, content=False, phrase=False, limit=20, offset=0,
           distinct_questions=False, **filters):
    """Literal FTS tokens only. Resolve to physical paths, retaining every alias."""
    tokens = [t.replace('"', '""') for t in norm(query).split() if any(c.isalnum() for c in t)]
    if not tokens:
        raise ValueError("Supply at least one search term")
    expression = '"' + (' ' if phrase else '" AND "').join(tokens) + '"'
    table = "content" if content else "names"
    if content:
        join = "JOIN units u ON u.id=content.rowid JOIN files f ON f.doc=u.doc"
        fields = "u.location,u.method"
    else:
        join = "JOIN files f ON f.id=names.rowid"
        fields = "'path' AS location,'metadata' AS method"
    params = [expression]
    clauses = [f"{table} MATCH ?"]
    for key in ("area", "subject", "exam", "role", "ext", "canonical"):
        value = filters.get(key)
        if value is not None:
            clauses.append(f"f.{key} = ? COLLATE NOCASE")
            params.append("." + value.lstrip(".") if key == "ext" else value)
    # Metadata hits already include the matching path. Avoid highlighting
    # long archive paths or scoring repeated directory names as relevance.
    if content:
        order = "content.rank,f.canonical DESC,f.path,content.rowid"
        excerpt = "snippet(content,-1,'[',']',' … ',24)"
    else:
        order = "f.canonical DESC, f.path"
        excerpt = "substr(f.keywords,1,200)"
    projection = f"f.path,f.role,{fields},{excerpt} AS snippet"
    if distinct_questions:
        if not content or filters.get("role") != "ledger":
            raise ValueError("Grouping question IDs requires --content --role ledger")
        # The same syllabus/model/actual question often occurs in several ledgers.
        # Keep provenance for the highest ranked copy; never merge across subjects.
        sql = f"""WITH matches AS (
                    SELECT {projection}, f.subject, content.rank AS score,
                           f.canonical, content.rowid AS ordinal
                    FROM content {join} WHERE {' AND '.join(clauses)}
                  ), grouped AS (
                    SELECT *,row_number() OVER (PARTITION BY subject,location
                       ORDER BY score,canonical DESC,path,ordinal) AS n FROM matches
                  ) SELECT path,role,location,method,snippet FROM grouped WHERE n=1
                    ORDER BY score,canonical DESC,path,ordinal LIMIT ? OFFSET ?"""
    else:
        sql = f"""SELECT {projection} FROM {table} {join}
                  WHERE {' AND '.join(clauses)} ORDER BY {order} LIMIT ? OFFSET ?"""
    rows = db.execute(sql, (*params, limit + 1 if limit else -1, offset)).fetchall()
    return {"hits": [dict(r) for r in rows[:limit or None]], "more": bool(limit and len(rows) > limit)}


def find(args):
    with closing(connect()) as db:
        result = search(db, args.query, content=args.content, phrase=args.phrase, limit=args.limit,
                        offset=args.offset, area=args.area, subject=args.subject, role=args.role,
                        exam=args.exam, ext=args.ext, canonical=args.canonical,
                        distinct_questions=args.distinct_questions)
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        for row in result["hits"]:
            print(f"{row['path']} [{row['location']} / {row['method']}]")
            if args.content:
                print(" ", row["snippet"])
        print(f"{len(result['hits'])} hits shown" +
              (f", more at --offset {args.offset + args.limit}" if result["more"] else ""))


def summary(db):
    return {
        "paths": dict(db.execute("SELECT area,count(*) FROM files GROUP BY area")),
        "unique_hashes": db.execute("SELECT count(DISTINCT digest) FROM files").fetchone()[0],
        "statuses_by_path": dict(db.execute("""
            SELECT CASE WHEN f.doc IS NULL THEN 'metadata' WHEN d.doc IS NULL THEN 'pending'
                   ELSE d.status END AS state,count(*)
            FROM files f LEFT JOIN documents d USING(doc) GROUP BY state""")),
        "units_by_method": dict(db.execute("SELECT method,count(*) FROM units GROUP BY method")),
    }


def status(args):
    with closing(connect()) as db:
        print(json.dumps(summary(db), indent=2))
        if args.review:
            for r in db.execute("""
                SELECT path,COALESCE(status,'pending'),detail FROM files f
                LEFT JOIN documents d USING(doc) WHERE f.doc IS NOT NULL
                AND (status IS NULL OR status!='ok') ORDER BY path"""):
                print(*r, sep="\t")


def audit(db, root, deep=False):
    disk = {p: (s, t) for p, s, t in inventory(root)}
    saved = {r["path"]: r for r in db.execute("SELECT * FROM files")}
    for p in sorted(disk.keys() ^ saved.keys()):
        yield ("unindexed" if p in disk else "missing"), p
    for p in disk.keys() & saved.keys():
        row = saved[p]
        if disk[p] != (row["size"], row["modified"]):
            yield "changed", p
        elif deep and checksum(root / p) != row["digest"]:
            yield "digest mismatch", p
    for p, meta in archive_metadata(root).items():
        copy = meta.get("copied_to", "").replace("\\", "/")
        if p not in disk:
            yield "missing reference", p
        if copy and (copy not in saved or p not in saved or saved[copy]["digest"] != saved[p]["digest"]):
            yield "check archive copy", copy
    manifest = root / "data/IMPORTS.json"
    if manifest.exists():
        for item in json.loads(manifest.read_text(encoding="utf-8")):
            p = item["path"]
            if p not in saved or saved[p]["digest"] != item["sha256"]:
                yield "check imported source", p
    for row in db.execute("""SELECT f.path FROM files f LEFT JOIN names n ON n.rowid=f.id
                             WHERE n.rowid IS NULL OR n.keywords!=f.keywords"""):
        yield "unindexed name", row[0]
    for row in db.execute("""SELECT path,ext FROM files LEFT JOIN documents USING(doc)
                             WHERE files.doc IS NOT NULL AND status IS NULL"""):
        if row["ext"] not in extract.IMAGES:
            yield "not yet decoded", row["path"]
    if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
        yield "SQLite quick check failed", ""


def verify(args):
    failure = catalog.verify_catalog()
    with closing(connect()) as db:
        issues = list(audit(db, ROOT, args.deep))
        print(json.dumps(summary(db), indent=2))
    print(f"Library integrity issues: {len(issues)}")
    for issue, path in issues[:30]:
        print(issue, path)
    raise SystemExit(int(bool(failure or issues)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("sync")
    build.add_argument("--jobs", type=int, default=min(6, os.cpu_count() or 1))
    build.add_argument("--ocr", choices=["off", "sources", "papers", "all"], default="sources")
    build.add_argument("--windows-ocr", action="store_true", help="Use Windows OCR on English PDFs and generated images")
    build.add_argument("--retry", action="store_true")
    build.add_argument("--deep", action="store_true", help="Rehash even unchanged paths")
    build.add_argument("--courses-only", action="store_true",
                       help="Refresh courses and references without rescanning Old papers")
    build.add_argument("--optimize", action="store_true", help="Merge full-text index segments after bulk imports")
    build.set_defaults(func=lambda a: sync(jobs=a.jobs, deep=a.deep, ocr=a.ocr,
                                           retry=a.retry, windows_ocr=a.windows_ocr, optimize=a.optimize,
                                           courses_only=a.courses_only))
    query = commands.add_parser("find")
    query.add_argument("query")
    query.add_argument("--content", action="store_true", help="Search document text instead of names")
    query.add_argument("--phrase", action="store_true")
    query.add_argument("--distinct-questions", action="store_true",
                       help="Group repeated ledger hits by subject and question ID")
    query.add_argument("--area", choices=["data", "archive", "cache", "reference"])
    for name in ("subject", "exam", "role", "ext"):
        query.add_argument("--" + name)
    query.add_argument("--canonical", action="store_true", default=None)
    query.add_argument("--limit", type=int, default=20, help="0 returns all matches")
    query.add_argument("--offset", type=int, default=0)
    query.add_argument("--json", action="store_true")
    query.set_defaults(func=find)
    report = commands.add_parser("status")
    report.add_argument("--review", action="store_true")
    report.set_defaults(func=status)
    check = commands.add_parser("verify")
    check.add_argument("--deep", action="store_true")
    check.set_defaults(func=verify)
    args = parser.parse_args()
    if getattr(args, "jobs", 1) < 1 or getattr(args, "limit", 0) < 0 or getattr(args, "offset", 0) < 0:
        parser.error("jobs must be positive, limit and offset nonnegative")
    try:
        args.func(args)
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
