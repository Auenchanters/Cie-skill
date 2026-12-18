"""Local search for the full archive, course sources and generated documents."""
import argparse
import csv
import hashlib
import json
import math
import os
import re
import sqlite3
import sys
import time
import unicodedata
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from contextlib import closing
from functools import lru_cache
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


def load_visual_reviews(root=ROOT):
    """Load digest- and location-keyed visually verified page notes, diagram captions and confirmed blanks."""
    ann_path = root / "data/ANNOTATIONS.json"
    if not ann_path.exists():
        return {}
    raw = json.loads(ann_path.read_text(encoding="utf-8-sig"))
    return raw.get("visual_reviews", {})


def _unit_status(units):
    gaps = []
    chars = 0
    for _, loc, method, body in units:
        chars += len(body)
        if method == "confirmed-blank":
            continue
        if method == "doc-salvage":
            gaps.append(f"{loc} (salvaged)")
        elif method == "low-ocr":
            gaps.append(f"{loc} (low-ocr)")
        elif method == "sparse" or not body or extract.has_corrupt_text(body):
            gaps.append(loc)
    if not chars:
        status = "ok" if units and all(m == "confirmed-blank" for _, _, m, _ in units) else "empty"
    elif gaps:
        status = "partial"
    else:
        status = "ok"
    return status, ", ".join(gaps)


def _format_review_unit(key, loc, review):
    kind = review.get("kind", "")
    if kind == "blank":
        return key, loc, "confirmed-blank", ""
    parts = [review.get("text", "")]
    if review.get("formulas"):
        parts.extend(review["formulas"])
    body = norm(" ".join(" ".join(parts).replace("\x00", " ").split()))
    if kind == "diagram":
        return key, loc, "visual-diagram", body
    if kind == "handwritten":
        return key, loc, "visual-review", body
    raise ValueError(f"Unsupported visual_reviews kind {kind!r} for {key} {loc}")


def apply_visual_reviews(db, root=ROOT):
    """Apply digest+location visual reviews directly to matching indexed units without touching other units."""
    reviews = load_visual_reviews(root)
    if not reviews:
        return {"docs": 0, "units": 0}
    updated_docs = 0
    updated_units = 0
    with db:
        for digest, locs in reviews.items():
            doc_rows = db.execute("SELECT DISTINCT doc FROM files WHERE digest=? AND doc IS NOT NULL", (digest,)).fetchall()
            for (doc_key,) in doc_rows:
                doc_meta = db.execute("SELECT language FROM documents WHERE doc=?", (doc_key,)).fetchone()
                if doc_meta is None:
                    continue
                existing = {
                    r["location"]: (r["id"], r["method"], r["body"])
                    for r in db.execute("SELECT id, location, method, body FROM units WHERE doc=?", (doc_key,))
                }
                changed = False
                for loc, rev in locs.items():
                    if loc not in existing:
                        continue
                    uid, old_method, old_body = existing[loc]
                    _, _, new_method, new_body = _format_review_unit(doc_key, loc, rev)
                    if (old_method, old_body) != (new_method, new_body):
                        db.execute("DELETE FROM units WHERE id=?", (uid,))
                        db.execute("INSERT INTO units(doc,location,method,body) VALUES(?,?,?,?)",
                                   (doc_key, loc, new_method, new_body))
                        updated_units += 1
                        changed = True
                if changed:
                    all_units = [
                        (doc_key, r["location"], r["method"], r["body"])
                        for r in db.execute("SELECT location, method, body FROM units WHERE doc=? ORDER BY id", (doc_key,))
                    ]
                    st, detail = _unit_status(all_units)
                    db.execute("UPDATE documents SET status=?, detail=? WHERE doc=?", (st, detail, doc_key))
                    updated_docs += 1
    return {"docs": updated_docs, "units": updated_units}


def parse_task(task):
    key, path, lang = task[:3]
    salvage_doc = bool(task[3]) if len(task) > 3 else False
    try:
        units = []
        chars = 0
        for loc, method, body in extract.decode(path, lang, salvage_doc=salvage_doc):
            body = norm(" ".join(body.replace("\x00", " ").split()))
            chars += len(body)
            if chars > extract.MAX_TEXT:
                raise ValueError("oversized decoded text")
            units.append((key, loc, method, body))
        status, detail = _unit_status(units)
        return (key, lang, status, detail), units
    except Exception as exc:
        return (key, lang, "error", f"{type(exc).__name__}: {exc}"[:500]), []


def tasks(db, root, ocr, retry, windows=False, courses_only=False, salvage_doc=False):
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
        yield r["doc"], root / r["path"], lang or r["language"], salvage_doc


def extract_pending(db, root, jobs=6, ocr="sources", retry=False, windows=False, courses_only=False,
                    salvage_doc=False):
    queue = list(tasks(db, root, ocr, retry, windows, courses_only, salvage_doc=salvage_doc))
    return run_queue(db, queue, jobs)


def redecode_paths(db, root, paths, *, ocr="sources", windows=False, salvage_doc=False, jobs=1):
    """Targeted re-decode of selected indexed paths without dropping or re-OCRing the rest of the DB."""
    seen = set()
    queue = []
    for rel in paths:
        r = db.execute("""
            SELECT f.path,f.area,f.role,f.subject,f.doc,f.ext,d.language
            FROM files f LEFT JOIN documents d USING(doc)
            WHERE f.path=? AND f.doc IS NOT NULL""", (rel,)).fetchone()
        if not r or r["doc"] in seen:
            continue
        seen.add(r["doc"])
        lang = r["language"]
        if r["ext"] == ".pdf" or r["ext"] in extract.IMAGES:
            if ocr != "off":
                lang = "eng+kan" if r["subject"] in ("kannada", "HSCP16K") else "eng"
                if windows and lang == "eng" and (r["ext"] == ".pdf" or r["role"] != "source"):
                    lang = "win-en"
        queue.append((r["doc"], root / r["path"], lang, salvage_doc))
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
         courses_only=False, salvage_doc=False, use_visual_reviews=True):
    start = time.perf_counter()
    cat = catalog.build_catalog()
    entries = {e["path"]: e for e in cat["files"]}
    with closing(connect(write=True)) as db:
        stats = sync_files(db, ROOT, entries, jobs, deep, courses_only)
        print(f"Inventory {stats} in {time.perf_counter()-start:.2f}s", file=sys.stderr, flush=True)
        stats["decoded"] = extract_pending(db, ROOT, jobs, ocr, retry, windows_ocr, courses_only,
                                           salvage_doc=salvage_doc)
        if use_visual_reviews:
            stats["visual_reviews"] = apply_visual_reviews(db, ROOT)
        if optimize or stats["hashed"] > 1000:
            with db:
                db.execute("INSERT INTO names(names) VALUES('optimize')")
                db.execute("INSERT INTO content(content) VALUES('optimize')")
        stats["seconds"] = round(time.perf_counter()-start, 3)
        print(json.dumps(stats))


_IRREGULAR_PLURALS = {
    "matrix": "matrices", "matrices": "matrix",
    "index": "indices", "indices": "index",
    "vertex": "vertices", "vertices": "vertex",
    "axis": "axes", "axes": "axis",
    "basis": "bases", "bases": "basis",
    "radius": "radii", "radii": "radius",
    "formula": "formulae", "formulae": "formula",
    "focus": "foci", "foci": "focus",
}

_UK_US = {
    "centre": "center", "center": "centre",
    "fibre": "fiber", "fiber": "fibre",
    "metre": "meter", "meter": "metre",
    "vapour": "vapor", "vapor": "vapour",
    "colour": "color", "color": "colour",
    "behaviour": "behavior", "behavior": "behaviour",
    "initialize": "initialise", "initialise": "initialize",
    "initialized": "initialised", "initialised": "initialized",
    "polarize": "polarise", "polarise": "polarize",
    "modelling": "modeling", "modeling": "modelling",
    "labelled": "labeled", "labeled": "labelled",
}

_NUM_WORDS = {
    "zero": "0", "0": "zero", "one": "1", "1": "one",
    "two": "2", "2": "two", "three": "3", "3": "three",
    "four": "4", "4": "four", "five": "5", "5": "five",
    "six": "6", "6": "six", "seven": "7", "7": "seven",
    "eight": "8", "8": "eight", "nine": "9", "9": "nine",
    "ten": "10", "10": "ten",
    "first": "1st", "1st": "first", "second": "2nd", "2nd": "second", "third": "3rd", "3rd": "third",
}

_CHEM_SYMBOLS = {
    "silicon": "Si", "si": "silicon",
    "germanium": "Ge", "ge": "germanium",
    "copper": "Cu", "cu": "copper",
    "aluminium": "Al", "aluminum": "Al", "al": "aluminium",
    "iron": "Fe", "fe": "iron",
    "sodium": "Na", "na": "sodium",
    "magnesium": "Mg", "mg": "magnesium",
    "titanium": "Ti", "ti": "titanium",
    "zinc": "Zn", "zn": "zinc",
    "silver": "Ag", "ag": "silver",
    "gold": "Au", "au": "gold",
    "mercury": "Hg", "hg": "mercury",
    "gallium": "Ga", "ga": "gallium",
}

_COMPOUND_SPLITS = {
    "eigenvalue": "eigen value", "eigenvalues": "eigen values",
    "eigenvector": "eigen vector", "eigenvectors": "eigen vectors",
    "wavefunction": "wave function", "wavefunctions": "wave functions",
    "flowchart": "flow chart", "flowcharts": "flow charts",
    "macroprocessing": "macro processing",
    "photodiode": "photo diode", "photodiodes": "photo diodes",
    "superconductor": "super conductor", "superconductors": "super conductors",
    "semiconductor": "semi conductor", "semiconductors": "semi conductors",
    "subroutine": "sub routine", "subroutines": "sub routines",
    "datatype": "data type", "datatypes": "data types",
    "filename": "file name", "filenames": "file names",
}

_HYPHEN_PREFIXES = (
    "di", "bi", "tri", "co", "re", "pre", "non", "sub", "semi", "multi",
    "micro", "macro", "mono", "poly", "uni", "auto", "inter", "intra",
    "super", "anti", "over", "under", "post",
)

# Math notation equivalence: FTS trigger digit/letter verified strictly against exponent syntax.
_MATH_NOTATION = {
    "cube": ("3", re.compile(r"[A-Za-z)\]]\s*(?:\^\s*3|³)(?!\d)")),
    "cubed": ("3", re.compile(r"[A-Za-z)\]]\s*(?:\^\s*3|³)(?!\d)")),
    "squared": ("2", re.compile(r"[A-Za-z)\]]\s*(?:\^\s*2|²)(?!\d)")),
    "square": ("2", re.compile(r"[A-Za-z)\]]\s*(?:\^\s*2|²)(?!\d)")),
    "transpose": ("T", re.compile(r"[A-Za-z)\]]\s*\^\s*T\b")),
}

_FORMAT_DESCRIPTORS = {
    "diagram", "diagrams", "sketch", "sketches", "figure", "figures",
    "graph", "graphs", "table", "tables", "example", "examples",
    "formula", "formulas", "derivation", "proof", "notes", "note",
    "explain", "define", "derive", "write", "find", "calculate",
    "show", "prove", "draw", "discuss", "state", "briefly", "neat",
}

_NOMINALIZATIONS = {
    "compare": ("comparison", "comparisons"),
    "comparison": ("compare", "compares", "compared", "comparing"),
    "declare": ("declaration", "declarations"),
    "declaration": ("declare", "declares", "declared", "declaring"),
    "initialize": ("initialization", "initialisation"),
    "initialization": ("initialize", "initializes", "initialized"),
    "differentiate": ("differentiation",),
    "differentiation": ("differentiate", "differentiates", "differentiated"),
    "concatenate": ("concatenation",),
    "concatenation": ("concatenate", "concatenates", "concatenated", "concatenating"),
    "concatenating": ("concatenation", "concatenated", "concatenate"),
    "transform": ("transformation", "transformations"),
    "transformation": ("transform", "transforms", "transformed"),
    "combine": ("combination", "combinations"),
    "combination": ("combine", "combines", "combined"),
    "derive": ("derivation", "derivations"),
    "derivation": ("derive", "derives", "derived"),
    "compute": ("computation", "computations"),
    "computation": ("compute", "computes", "computed"),
    "reflect": ("reflection",),
    "reflection": ("reflect", "reflects", "reflected"),
    "transmit": ("transmission",),
    "transmission": ("transmit", "transmits", "transmitted"),
    "occur": ("occurrence", "occurrences"),
    "occurrence": ("occur", "occurs", "occurred"),
}

_TOKEN_CORE_RE = re.compile(r"[^\W_]+(?:[\u0300-\u036f\u0c80-\u0cff]*)", re.UNICODE)
_LATIN_FOLD_TABLE = str.maketrans({
    cp: "".join(c for c in unicodedata.normalize("NFKD", chr(cp)) if not unicodedata.combining(c)).lower()
    for cp in range(0x00C0, 0x0250)
})


def _fold_latin(text):
    """Fold Latin diacritics (e.g. Schrödinger -> Schrodinger) in C-speed while keeping Indic/Kannada marks intact."""
    if text.isascii():
        return text.lower()
    return text.translate(_LATIN_FOLD_TABLE).lower()


@lru_cache(maxsize=1024)
def _expand_token(tok):
    """Return conservative inflection, nominalization, hyphen/compound, numeric and STEM symbol variants."""
    low = tok.lower()
    variants = [tok]
    ortho = {_fold_latin(tok)}
    verifier = None
    if not tok.isascii():
        return tuple(variants), None, frozenset(ortho)
    if low in _NUM_WORDS:
        variants.append(_NUM_WORDS[low])
        ortho.add(_NUM_WORDS[low].lower())
    unit_m = re.fullmatch(r"(\d+)([A-Za-z]{1,3})", tok)
    if unit_m:
        split_unit = f"{unit_m.group(1)} {unit_m.group(2)}"
        variants.append(split_unit)
        ortho.add(split_unit.lower())
    if low in _CHEM_SYMBOLS:
        variants.append(_CHEM_SYMBOLS[low])
    if low in _MATH_NOTATION:
        trig, rx = _MATH_NOTATION[low]
        variants.append(trig)
        verifier = (trig.lower(), rx)
    if not low.isalpha() or len(low) < 3:
        return tuple(dict.fromkeys(variants)), verifier, frozenset(ortho)
    if low in _IRREGULAR_PLURALS:
        variants.append(_IRREGULAR_PLURALS[low])
    if low in _UK_US:
        variants.append(_UK_US[low])
        ortho.add(_UK_US[low].lower())
    if low in _COMPOUND_SPLITS:
        variants.append(_COMPOUND_SPLITS[low])
        ortho.add(_COMPOUND_SPLITS[low].lower())
    if low in _NOMINALIZATIONS:
        variants.extend(_NOMINALIZATIONS[low])
    if len(low) >= 4:
        if low.endswith("ies") and len(low) >= 5:
            variants.append(low[:-3] + "y")
        elif low.endswith("y") and low[-2] not in "aeiou":
            variants.extend([low[:-1] + "ies", low[:-1] + "ied"])
        elif low.endswith(("s", "x", "z", "ch", "sh")):
            if not low.endswith("s"):
                variants.append(low + "es")
            elif low.endswith("es") and len(low) >= 5:
                variants.extend([low[:-2], low[:-1]])
            elif not low.endswith(("ss", "us", "is")):
                variants.append(low[:-1])
        else:
            variants.append(low + "s")
        if low.endswith("e") and len(low) >= 5:
            variants.extend([low + "d", low[:-1] + "ing"])
            if low.endswith("ize"):
                alt = low[:-3] + "ise"
                variants.extend([alt, alt + "d", alt + "s", alt[:-1] + "ing"])
            elif low.endswith("ise"):
                alt = low[:-3] + "ize"
                variants.extend([alt, alt + "d", alt + "s", alt[:-1] + "ing"])
        elif low.endswith("ed") and len(low) >= 5:
            variants.extend([low[:-1], low[:-2]])
        elif low.endswith("ing") and len(low) >= 6:
            stem = low[:-3]
            variants.extend([stem, stem + "e", stem + "ed", stem + "s"])
        elif not low.endswith(("s", "y", "ed", "ing")):
            variants.extend([low + "ed", low + "ing"])
    for pfx in _HYPHEN_PREFIXES:
        if low.startswith(pfx) and len(low) - len(pfx) >= 4:
            rest = low[len(pfx):]
            variants.append(f"{pfx} {rest}")
            ortho.add(f"{pfx} {rest}")
            variants.append(f"{pfx} {rest}s" if not rest.endswith("s") else f"{pfx} {rest[:-1]}")
            break
    return tuple(dict.fromkeys(variants)), verifier, frozenset(ortho)


def _fts_clause(variants):
    parts = ['"' + v.replace('"', '""') + '"' for v in variants]
    return parts[0] if len(parts) == 1 else "(" + " OR ".join(parts) + ")"


@lru_cache(maxsize=512)
def _compile_matchers(tokens_tuple):
    matchers = []
    for tok in tokens_tuple:
        variants, verifier, ortho = _expand_token(tok)
        core_parts = _TOKEN_CORE_RE.findall(_fold_latin(tok))
        exact_term = " ".join(core_parts) if core_parts else _fold_latin(tok)
        ortho_terms = sorted(ortho | {exact_term}, key=len, reverse=True)

        def _mk_rx(terms):
            pat = "|".join(re.escape(t).replace(r"\ ", r"[\s\-]+") for t in terms)
            return re.compile(rf"(?<!\w)(?:{pat})(?!\w)")

        exact_rx = _mk_rx(ortho_terms)
        ortho_set = set(ortho_terms)
        var_terms = sorted(
            {_fold_latin(v) for v in variants
             if _fold_latin(v) not in ortho_set and not (verifier and v.lower() == verifier[0])},
            key=len, reverse=True,
        )
        var_rx = _mk_rx(var_terms) if var_terms else None
        matchers.append((exact_rx, var_rx, verifier))
    return tuple(matchers)


def _score_candidate(row, matchers, filters, bigram_pairs=None):
    """Score a content hit using exactness, tight-span proximity, ordered bigrams, lead position, TF, and structure."""
    body = row["body"]
    folded = _fold_latin(body)
    pos_lists = []
    exact_count = 0
    tf_sum = 0.0
    for exact_rx, var_rx, verifier in matchers:
        epos = [(m.start(), m.end()) for m in exact_rx.finditer(folded)]
        if epos:
            exact_count += 1
            pos_lists.append(epos)
            tf_sum += len(epos) / (len(epos) + 1.0)
            continue
        vpos = [(m.start(), m.end()) for m in var_rx.finditer(folded)] if var_rx else []
        if not vpos and verifier:
            vpos = [(m.start(), m.end()) for m in verifier[1].finditer(body)]
        if vpos:
            pos_lists.append(vpos)
            tf_sum += 0.85 * (len(vpos) / (len(vpos) + 1.0))

    matched = len(pos_lists)
    if matched == 0:
        return None

    min_span = len(folded)
    best_lo = pos_lists[0][0][0]
    if matched >= 2:
        ptrs = [0] * matched
        while True:
            starts = [pos_lists[i][ptrs[i]][0] for i in range(matched)]
            ends = [pos_lists[i][ptrs[i]][1] for i in range(matched)]
            lo = min(starts)
            hi = max(ends)
            span = hi - lo
            if span < min_span:
                min_span = span
                best_lo = lo
                if min_span <= 35:
                    break
            mi = starts.index(lo)
            ptrs[mi] += 1
            if ptrs[mi] >= len(pos_lists[mi]):
                break
    else:
        min_span = 0

    bigram_hits = 0
    pairs = bigram_pairs if bigram_pairs is not None else tuple((i, i + 1) for i in range(len(matchers) - 1))
    if matched >= 2 and matched == len(matchers) and pairs:
        for ia, ib in pairs:
            a_list, b_list = pos_lists[ia], pos_lists[ib]
            j = 0
            for _, a_e in a_list:
                while j < len(b_list) and b_list[j][0] < a_e:
                    j += 1
                if j < len(b_list) and (b_list[j][0] - a_e) <= 24:
                    bigram_hits += 1
                    break

    prox = 9.0 / math.log2(2.0 + min_span / 18.0)
    bigram_bonus = 4.0 * (bigram_hits / max(1, len(pairs))) if pairs else 0.0
    lead_bonus = 2.6 / math.log2(2.0 + best_lo / 140.0)
    bm25_capped = min(22.0, -row["bm25"])
    dl_focus = 1.0 / (0.72 + 0.28 * math.log1p(len(body) / 700.0))
    rel_signal = bm25_capped * 0.24 + tf_sum * 2.2 * dl_focus
    exact_bonus = 0.7 * exact_count + (2.0 if exact_count == len(matchers) else 0.0)

    meta = 0.0
    role = row["role"]
    if role == "ledger" and row["method"] == "csv":
        loc_norm = re.sub(r"[^a-z0-9]", "", row["location"].lower())
        exam_filter = filters.get("exam") or row["exam"] or ""
        exam_norm = re.sub(r"[^a-z0-9]", "", exam_filter.lower())
        if exam_norm and loc_norm.startswith(exam_norm):
            meta += 8.0
        elif " paper " in folded[:120]:
            meta += 1.5
    elif role == "deliverable":
        p_low = row["path"].lower()
        kw = (row["keywords"] or "").lower()
        if "final_sheet" in p_low:
            meta += 4.5
        elif "study-sheet" in kw:
            meta += 2.0
        elif "practice-test" in kw or "mock" in p_low:
            meta -= 0.5
    elif row["method"] in ("antiword", "ole-clx", "doc-salvage", "xml"):
        meta += 1.4

    return matched, rel_signal + prox + bigram_bonus + lead_bonus + exact_bonus + meta


def search(db, query, *, content=False, phrase=False, limit=20, offset=0,
           distinct_questions=False, strict=False, **filters):
    """Search metadata or content with exact-first matching, inflection/notation variants and proximity ranking."""
    raw_tokens = [t for t in norm(query).split() if any(c.isalnum() for c in t)]
    if not raw_tokens:
        raise ValueError("Supply at least one search term")

    if not content or phrase:
        tokens = [t.replace('"', '""') for t in raw_tokens]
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

    if distinct_questions and filters.get("role") != "ledger":
        raise ValueError("Grouping question IDs requires --content --role ledger")

    # Deduplicate repeated case-folded tokens while preserving original adjacent pairs for bigram proximity.
    seen_toks = {}
    uniq_tokens = []
    token_seq = []
    for t in raw_tokens:
        k = _fold_latin(t)
        if k not in seen_toks:
            seen_toks[k] = len(uniq_tokens)
            uniq_tokens.append(t)
        token_seq.append(seen_toks[k])
    bigram_pairs = tuple(
        (token_seq[i], token_seq[i + 1])
        for i in range(len(token_seq) - 1)
        if token_seq[i] != token_seq[i + 1]
    )

    expanded = [_expand_token(t) for t in uniq_tokens]
    matchers = _compile_matchers(tuple(uniq_tokens))

    filter_clauses = ["content MATCH ?"]
    filter_params = []
    for key in ("area", "subject", "exam", "role", "ext", "canonical"):
        value = filters.get(key)
        if value is not None:
            filter_clauses.append(f"f.{key} = ? COLLATE NOCASE")
            filter_params.append("." + value.lstrip(".") if key == "ext" else value)
    where_sql = " AND ".join(filter_clauses)
    join = "JOIN units u ON u.id=content.rowid JOIN files f ON f.doc=u.doc"
    projection = ("f.path,f.role,f.subject,f.exam,f.canonical,f.keywords,"
                  "u.location,u.method,u.body,content.rank AS bm25,"
                  "snippet(content,-1,'[',']',' … ',24) AS snippet,content.rowid AS ordinal")
    if distinct_questions:
        base_sql = f"""WITH matches AS (
                         SELECT {projection} FROM content {join} WHERE {where_sql}
                       ), grouped AS (
                         SELECT *, row_number() OVER (PARTITION BY subject, location
                                ORDER BY bm25, canonical DESC, path, ordinal) AS n FROM matches
                       ) SELECT path,role,subject,exam,canonical,keywords,location,method,body,bm25,snippet,ordinal
                         FROM grouped WHERE n=1 ORDER BY bm25, canonical DESC, path, ordinal LIMIT ?"""
    else:
        base_sql = f"""SELECT {projection} FROM content {join} WHERE {where_sql}
                       ORDER BY content.rank, f.canonical DESC, f.path, content.rowid LIMIT ?"""

    def run_fts(expr, fetch_limit):
        return db.execute(base_sql, (expr, *filter_params, fetch_limit)).fetchall()

    need = (limit + offset + 1) if limit else 0
    fetch_cap = -1 if limit == 0 else max(limit + offset + 40, 50)

    scored = []
    seen = set()

    def collect(rows, min_matched):
        for r in rows:
            key = (r["path"], r["location"])
            if key in seen:
                continue
            sc = _score_candidate(r, matchers, filters, bigram_pairs)
            if sc is None or sc[0] < min_matched:
                continue
            seen.add(key)
            scored.append((sc[0], sc[1], r["canonical"], r["path"], r["ordinal"], r))

    exact_expr = " AND ".join('"' + t.replace('"', '""') + '"' for t in uniq_tokens)
    collect(run_fts(exact_expr, fetch_cap), len(uniq_tokens))

    clauses_fts = [_fts_clause(v) for v, _, _ in expanded]
    exp_expr = " AND ".join(clauses_fts)
    if exp_expr != exact_expr and (limit == 0 or len(scored) < max(need, 12)):
        collect(run_fts(exp_expr, fetch_cap), len(uniq_tokens))

    # Safe ranked partial-match fallback: strictly ordered after all-term hits, never firing on
    # 1-2 term queries or 3-term non-format negative controls.
    if not strict and limit and len(scored) < need and len(uniq_tokens) >= 3:
        substantive_idx = [i for i, t in enumerate(uniq_tokens) if t.lower() not in _FORMAT_DESCRIPTORS]
        if 2 <= len(substantive_idx) < len(uniq_tokens):
            sub_expr = " AND ".join(clauses_fts[i] for i in substantive_idx)
            collect(run_fts(sub_expr, max(25, need * 4)), len(substantive_idx))
        if not scored and len(uniq_tokens) >= 5:
            loo_expr = " OR ".join(
                "(" + " AND ".join(clauses_fts[j] for j in range(len(uniq_tokens)) if j != drop_i) + ")"
                for drop_i in range(len(uniq_tokens))
            )
            collect(run_fts(loo_expr, max(35, need * 5)), len(uniq_tokens) - 1)

    scored.sort(key=lambda x: (-x[0], -x[1], -x[2], x[3], x[4]))
    page = scored[offset:offset + limit] if limit else scored[offset:]
    hits = [
        {"path": x[5]["path"], "role": x[5]["role"], "location": x[5]["location"],
         "method": x[5]["method"], "snippet": x[5]["snippet"]}
        for x in page
    ]
    return {"hits": hits, "more": bool(limit and len(scored) > offset + limit)}


def find(args):
    with closing(connect()) as db:
        result = search(db, args.query, content=args.content, phrase=args.phrase, limit=args.limit,
                        offset=args.offset, area=args.area, subject=args.subject, role=args.role,
                        exam=args.exam, ext=args.ext, canonical=args.canonical,
                        distinct_questions=args.distinct_questions, strict=args.strict)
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
    indexed_digests = {r[0] for r in db.execute("SELECT DISTINCT digest FROM files")}
    for digest in sorted(load_visual_reviews(root)):
        if digest not in indexed_digests:
            yield "orphaned visual review", digest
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
    build.add_argument("--salvage-doc", action="store_true",
                       help="Opt-in bounded Word97 story salvage when OLE directories are damaged")
    build.add_argument("--no-visual-reviews", action="store_true",
                       help="Skip digest-keyed visual_reviews from data/ANNOTATIONS.json")
    build.set_defaults(func=lambda a: sync(jobs=a.jobs, deep=a.deep, ocr=a.ocr,
                                           retry=a.retry, windows_ocr=a.windows_ocr, optimize=a.optimize,
                                           courses_only=a.courses_only, salvage_doc=a.salvage_doc,
                                           use_visual_reviews=not a.no_visual_reviews))
    query = commands.add_parser("find")
    query.add_argument("query")
    query.add_argument("--content", action="store_true", help="Search document text instead of names")
    query.add_argument("--phrase", action="store_true")
    query.add_argument("--strict", action="store_true",
                       help="Require all query terms (disable safe ranked partial-match fallback)")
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
