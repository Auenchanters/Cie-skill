"""Corpus-independent regression tests for full-library indexing and rendering."""
import json
import os
import sys
import zipfile
from contextlib import closing
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import catalog
import ingest
import library
import library_extract
import print_pdf


@pytest.fixture
def dataset(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    (tmp_path / "Old papers").mkdir()
    for key, value in {
        "ROOT": tmp_path, "DATA": data, "CATALOG_PATH": data / "CATALOG.json",
        "INDEX_MD_PATH": data / "INDEX.md", "ANNOTATIONS_PATH": data / "ANNOTATIONS.json",
        "OLD_PAPERS_CSV": data / "old-papers/index.csv"
    }.items():
        monkeypatch.setattr(catalog, key, value)
    with closing(library.connect(tmp_path / "db", write=True)) as db:
        yield tmp_path, db


def refresh(root, db):
    entries = {e["path"]: e for e in catalog.build_catalog()["files"]}
    return library.sync_files(db, root, entries, jobs=1)


def put(root, name, text):
    p = root / name
    p.parent.mkdir(exist_ok=True, parents=True)
    p.write_text(text, encoding="utf-8")
    return p


def test_added_changed_deleted_and_tampered_indexes(dataset):
    root, db = dataset
    refresh(root, db)
    f = put(root, "data/maths/cie1-2027/sources/input.txt", "curve")
    assert catalog.verify_catalog() == 1
    assert list(library.audit(db, root)) == [("unindexed", f.relative_to(root).as_posix())]
    assert refresh(root, db)["hashed"] == 1
    assert library.extract_pending(db, root, 1) == {"ok": 1}
    assert catalog.verify_catalog() == 0
    assert refresh(root, db)["hashed"] == 0
    assert not library.extract_pending(db, root, 1)
    stamp = f.stat().st_mtime_ns
    f.write_text("plane")
    os.utime(f, ns=(stamp, stamp))
    assert list(library.audit(db, root, True))[0][0] == "digest mismatch"
    library.sync_files(db, root, {e["path"]: e for e in catalog.collect_catalog()["files"]}, deep=True)
    library.extract_pending(db, root, 1)
    assert not library.search(db, "curve", content=True)["hits"]
    assert library.search(db, "plane", content=True, exam="cie1-2027")["hits"]
    f.write_text("longer")
    assert catalog.verify_catalog() == 1
    assert list(library.audit(db, root))[0][0] == "changed"
    f.unlink()
    assert list(library.audit(db, root))[0][0] == "missing"
    assert refresh(root, db)["removed"] == 1
    assert db.execute("SELECT count(*) FROM units").fetchone()[0] == 0
    saved = json.loads(catalog.CATALOG_PATH.read_text(encoding="utf8"))
    saved["index"]["by_token"]["fake"] = [99]
    catalog.CATALOG_PATH.write_text(json.dumps(saved))
    assert catalog.verify_catalog() == 1


def test_aliases_paginate_and_preserve_multiline_csv_ids(dataset):
    root, db = dataset
    body = 'id,text\nx2,"density of\nstates"\nx3,binary search\n'
    for name in ["data/c/ledger.csv", "Old papers/2023/c.csv"]:
        put(root, name, body)
    put(root, "Old papers/2023/~$lock.doc", "locked")
    put(root, "data/c/frames/slide.png", "opaque")
    refresh(root, db)
    assert library.extract_pending(db, root, 1) == {"ok": 1}
    assert db.execute("SELECT count(*) FROM units").fetchone()[0] == 2
    query = dict(content=True, phrase=True, limit=1)
    first = library.search(db, "density of states", **query)
    second = library.search(db, "density of states", offset=1, **query)
    assert first["more"] and not second["more"]
    assert first["hits"][0]["location"] == "x2"
    assert first["hits"][0]["path"] != second["hits"][0]["path"]
    assert library.search(db, "binary", role="ledger", canonical=True, **query)["hits"]
    assert not library.search(db, "density binary", content=True)["hits"]
    assert library.search(db, "lock", role="auxiliary")["hits"]
    assert library.search(db, "slide", area="cache")["hits"]
    assert not list(library.audit(db, root))


def test_literal_unicode_and_safe_queries(dataset):
    root, db = dataset
    put(root, "data/c/sources/ಕನ್ನಡ.md", "ಕನ್ನಡ ಭಾಷೆ\nαβγ\nC pointers")
    refresh(root, db)
    library.extract_pending(db, root, 1)
    for query in ("ಕನ್ನಡ", "αβγ", "C", '"pointers"'):
        assert library.search(db, query, content=True)["hits"]
    assert not library.search(db, "C OR missing", content=True)["hits"]
    assert catalog.query_catalog(catalog.collect_catalog(), {"text": "ಕನ್ನಡ"})[0]
    assert not catalog.query_catalog(catalog.collect_catalog(), {"text": "!!!"})[0]
    with pytest.raises(ValueError):
        library.search(db, "---", content=True)


def test_failed_decoding_is_visible_and_retryable(dataset):
    root, db = dataset
    put(root, "data/c/sources/bad.doc", "truncated")
    refresh(root, db)
    assert library.extract_pending(db, root, 1) == {"error": 1}
    assert library.summary(db)["statuses_by_path"] == {"error": 1}
    assert not list(library.tasks(db, root, "off", False))
    assert len(list(library.tasks(db, root, "off", True))) == 1
    assert library.search(db, "bad")["hits"]


def test_ingest_retains_originals_and_handles_duplicates_and_collisions(dataset):
    root, db = dataset
    refresh(root, db)
    a = put(root, "inbox/lesson.txt", "derivative")
    b = put(root, "other/lesson.txt", "integral")
    c = put(root, "inbox/renamed.txt", "derivative")
    records = [(p, "maths", "notes", "Calculus course notes") for p in (a, b, c)]
    manifest = ingest.add_files(records, db, root)
    assert len(manifest) == 3
    assert manifest[0]["path"] == manifest[2]["path"] != manifest[1]["path"]
    assert (root / manifest[1]["path"]).read_text() == "integral"
    assert a.read_text() == c.read_text() == "derivative"
    refresh(root, db)
    assert ingest.add_files(records, db, root) == manifest
    library.extract_pending(db, root, 1)
    assert not list(library.audit(db, root))
    with pytest.raises(ValueError):
        ingest.add_files([(a, "../outside", "notes", "")], db, root)
    (root / manifest[0]["path"]).write_text("modified")
    refresh(root, db)
    assert any(kind == "check imported source" for kind, _ in library.audit(db, root))


def test_group_questions_preserves_separate_subjects(dataset):
    root, db = dataset
    for path in ("data/c/ledger.csv", "data/c/see/ledger.csv", "data/maths/ledger.csv"):
        put(root, path, "id,text\nQ1,linear search\n")
    refresh(root, db)
    library.extract_pending(db, root, 1)
    opts = dict(content=True, role="ledger", limit=0)
    assert len(library.search(db, "linear", **opts)["hits"]) == 3
    rows = library.search(db, "linear", distinct_questions=True, **opts)["hits"]
    assert {row["path"].split("/")[1] for row in rows} == {"c", "maths"}
    with pytest.raises(ValueError):
        library.search(db, "linear", distinct_questions=True)


def test_course_refresh_never_drops_archive_alias(dataset, monkeypatch):
    root, db = dataset
    original = put(root, "Old papers/2026/paper.txt", "frozen text")
    copied = put(root, "data/c/sources/paper.txt", "frozen text")
    refresh(root, db)
    library.extract_pending(db, root, 1)
    copied.unlink()
    before = catalog.scan_tree

    def course_only(folder, rel, skip=()):
        assert rel != "Old papers"
        yield from before(folder, rel, skip)

    monkeypatch.setattr(catalog, "scan_tree", course_only)
    result = library.sync_files(db, root, {}, courses_only=True)
    assert result["removed"] == 1
    rows = library.search(db, "frozen", content=True)["hits"]
    assert [r["path"] for r in rows] == [original.relative_to(root).as_posix()]
    put(root, "data/old-papers/index.csv", "path,copied_to\n")
    with pytest.raises(ValueError, match="full sync"):
        library.sync_files(db, root, {}, courses_only=True)


def test_word_supplementary_symbols_and_damaged_surrogates(monkeypatch):
    payload = "𝛺".encode("utf-16-le")
    cesu = b"".join(payload[i:i+2].decode("utf-16-le", "surrogatepass")
                    .encode("utf-8", "surrogatepass") for i in (0, 2))
    monkeypatch.setattr(library_extract.subprocess, "run", lambda *a, **kw:
                        library_extract.subprocess.CompletedProcess([], 0, stdout=cesu + cesu[:3]))
    assert library_extract.run_decoder(["stub"]) == "𝛺\ufffd"


def test_office_and_html_strip_nontext(tmp_path):
    pytest.importorskip("defusedxml")
    doc = tmp_path / "notes.docx"
    with zipfile.ZipFile(doc, "w") as z:
        z.writestr("word/document.xml",
                   '<w:p xmlns:w="word"><w:t>tem</w:t><w:t>perature</w:t></w:p>')
    assert list(library_extract.decode(doc)) == [("document", "xml", "temperature")]
    pytest.importorskip("lxml")
    page = put(tmp_path, "local.html", "<style>.hidden{}</style><script>secret</script><b>formula</b>")
    assert list(library_extract.decode(page))[0][2].strip() == "formula"


def test_pdf_ocr_only_sparse_pages(tmp_path, monkeypatch):
    pdf = pytest.importorskip("pymupdf")
    source = tmp_path / "notes.pdf"
    with pdf.open() as doc:
        doc.new_page().insert_text((40, 40), "Information theory and communications engineering")
        doc.new_page()
        doc.save(source)
    seen = []
    def read(png, lang):
        seen.append(lang)
        return "image words"
    monkeypatch.setattr(library_extract, "ocr", read)
    rows = list(library_extract.decode(source, "eng"))
    assert seen == ["eng"] and rows[0][1] == "native"
    assert rows[1][0:2] == ("p2", "ocr") and "image words" in rows[1][2]
    assert list(library_extract.decode(source))[1][1] == "sparse"


def test_sideways_scan_retry_requires_orientation_evidence(tmp_path, monkeypatch):
    pdf = pytest.importorskip("pymupdf")
    pytest.importorskip("PIL")
    source = tmp_path / "sideways.pdf"
    with pdf.open() as doc:
        doc.new_page(width=120, height=90)
        doc.save(source)
    monkeypatch.setattr(library_extract, "binary", lambda *a: "stub")
    monkeypatch.setattr(library_extract, "run_decoder",
                        lambda *a: "Rotate: 270\nOrientation confidence: 6.87")
    reads = iter(["", "correctly oriented"])
    monkeypatch.setattr(library_extract, "ocr", lambda *a: next(reads))
    row = next(library_extract.decode(source, "eng"))
    assert row[1] == "rotated-ocr" and "correctly oriented" in row[2]
    monkeypatch.setattr(library_extract, "run_decoder",
                        lambda *a: "Rotate: 270\nOrientation confidence: 0.01")
    monkeypatch.setattr(library_extract, "ocr", lambda *a: "")
    assert next(library_extract.decode(source, "eng"))[1] == "sparse"


def test_pdf_cache_dependencies_and_failed_render_preserve_output(tmp_path, monkeypatch):
    pdf = pytest.importorskip("pymupdf")
    html = put(tmp_path, "book.html", '<img src="fig.png">')
    asset = put(tmp_path, "fig.png", "v1")
    result = tmp_path / "out.pdf"
    monkeypatch.setattr(print_pdf, "edge_path", lambda: Path(sys.executable))
    def render(cmd, **kwargs):
        target = next(x.split("=", 1)[1] for x in cmd if x.startswith("--print-to-pdf="))
        with pdf.open() as doc:
            doc.new_page().insert_text((40, 40), "valid PDF")
            doc.save(target)
        return print_pdf.subprocess.CompletedProcess(cmd, 0)
    monkeypatch.setattr(print_pdf.subprocess, "run", render)
    opts = {"cache": tmp_path / "cache"}
    assert not print_pdf.print_sheet(html, result, **opts)["cached"]
    assert print_pdf.print_sheet(html, result, **opts)["cached"]
    asset.write_text("v2")
    assert not print_pdf.print_sheet(html, result, **opts)["cached"]
    result.write_bytes(b"tampered")
    assert not print_pdf.print_sheet(html, result, **opts)["cached"]
    valid = result.read_bytes()
    html.write_text("changed")
    monkeypatch.setattr(print_pdf.subprocess, "run", lambda *a, **kw:
                        print_pdf.subprocess.CompletedProcess([], 1, stderr=b"failure"))
    with pytest.raises(RuntimeError):
        print_pdf.print_sheet(html, result, **opts)
    assert result.read_bytes() == valid
    html.write_text("<script>document.write(Date.now())</script>")
    assert print_pdf.signature(html, Path(sys.executable)) is None
