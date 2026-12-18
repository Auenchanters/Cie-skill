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


def test_corrupt_text_detection_and_word_bullets():
    assert library_extract.has_corrupt_text("normal \ufffd broken")
    assert library_extract.has_corrupt_text("bad pua \ue001 text")
    assert library_extract.has_corrupt_text("ctrl \x07 bell")
    assert library_extract.has_corrupt_text("Question paper " + "萀" * 10)
    # Standard Word Symbol/Wingdings bullets (U+F020..U+F0FF), Kannada, math, and pure CJK are valid.
    assert not library_extract.has_corrupt_text("\uf0b7 Optical fibre \uf0d8 NA = √(n1² - n2²)")
    assert not library_extract.has_corrupt_text("ಕನ್ನಡ ಭಾಷೆ ಮತ್ತು ಸಂಸ್ಕೃತಿ αβγ")
    assert not library_extract.has_corrupt_text("日本語の文書テスト漢字仮名交じり文")


def _build_word_fib(ccp_text, *, fc_min=512, fc_mac=None, flags=0x0200, fc_clx=0, lcb_clx=0):
    import struct
    if fc_mac is None:
        fc_mac = fc_min + ccp_text
    buf = bytearray(max(fc_min, 512))
    struct.pack_into("<HH", buf, 0, 0xA5EC, 0x00C1)
    struct.pack_into("<H", buf, 10, flags)
    struct.pack_into("<II", buf, 24, fc_min, fc_mac)
    csw = 14
    struct.pack_into("<H", buf, 32, csw)
    pos = 34 + 2 * csw
    cslw = 22
    struct.pack_into("<H", buf, pos, cslw)
    pos += 2
    struct.pack_into("<I", buf, pos + 12, ccp_text)
    pos += 4 * cslw
    cb_rg = 34
    struct.pack_into("<H", buf, pos, cb_rg)
    pos += 2
    struct.pack_into("<II", buf, pos + 33 * 8, fc_clx, lcb_clx)
    return bytes(buf)


def test_word_fib_and_salvage_validation(tmp_path):
    import struct
    ole_hdr = bytearray(512)
    ole_hdr[:8] = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    struct.pack_into("<H", ole_hdr, 0x1E, 9)  # 512-byte sectors

    story = (b"MSRIT Exam Question 1: Explain \x13 HYPERLINK \"http://x\" \x14software testing\x15 "
             b"and verification methods in detail.")
    valid_doc = tmp_path / "damaged_dir.doc"
    valid_doc.write_bytes(bytes(ole_hdr) + _build_word_fib(len(story)) + story)

    # Default decode rejects damaged OLE directory unless salvage is opted in.
    with pytest.raises(ValueError, match="damaged OLE"):
        library_extract.word_decode(valid_doc, allow_salvage=False)
    method, text = library_extract.word_decode(valid_doc, allow_salvage=True)
    assert method == "doc-salvage"
    assert "software testing" in text and "HYPERLINK" not in text
    assert library._unit_status([("doc1", "document", method, text)]) == ("partial", "document (salvaged)")

    # Encrypted Word document is ALWAYS rejected even with salvage enabled.
    enc_doc = tmp_path / "encrypted.doc"
    enc_doc.write_bytes(bytes(ole_hdr) + _build_word_fib(len(story), flags=0x0300) + story)
    with pytest.raises(ValueError, match="encrypted"):
        library_extract.word_salvage(enc_doc)
    with pytest.raises(ValueError, match="encrypted"):
        library_extract.word_decode(enc_doc, allow_salvage=True)

    # Random binary garbage fails salvage byte-sanity check.
    garbage = bytes(range(1, 200))
    bad_doc = tmp_path / "garbage.doc"
    bad_doc.write_bytes(bytes(ole_hdr) + _build_word_fib(len(garbage)) + garbage)
    with pytest.raises(ValueError, match="byte-sanity"):
        library_extract.word_salvage(bad_doc)


def test_word_ole_clx_piece_table_and_fallback(tmp_path, monkeypatch):
    import struct
    piece1 = "Combinational logic \x13 PAGE \x141\x15 ".encode("cp1252")
    piece2 = "parity generator αβ".encode("utf-16-le")
    p1_off = 512
    p2_off = p1_off + len(piece1)
    ccp_text = len(piece1) + len(piece2) // 2

    # Build CLX with 1 Pcdt holding 2 pieces: piece 0 compressed CP1252, piece 1 UTF-16LE.
    plc = struct.pack("<3I", 0, len(piece1), ccp_text)
    pcd0 = struct.pack("<HIH", 0, (p1_off * 2) | 0x40000000, 0)
    pcd1 = struct.pack("<HIH", 0, p2_off, 0)
    clx = b"\x02" + struct.pack("<I", len(plc) + len(pcd0) + len(pcd1)) + plc + pcd0 + pcd1

    wd = _build_word_fib(ccp_text, fc_min=p1_off, fc_mac=p2_off + len(piece2),
                         flags=0x0200, fc_clx=0, lcb_clx=len(clx)) + piece1 + piece2

    class FakeOle:
        def __init__(self, _p):
            self.streams = {"WordDocument": wd, "1Table": clx}
        def __enter__(self):
            return self
        def __exit__(self, *a):
            pass
        def exists(self, name):
            return name in self.streams
        def openstream(self, name):
            import io
            return io.BytesIO(self.streams[name])

    fake_mod = type("FakeOleMod", (), {"OleFileIO": FakeOle})
    monkeypatch.setattr(library_extract, "_import_olefile", lambda: fake_mod)
    # Simulate corrupt antiword output -> word_decode must recover cleanly via ole-clx.
    monkeypatch.setattr(library_extract, "word", lambda _p: "corrupt \ufffd output")

    dummy = tmp_path / "paper.doc"
    dummy.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 32)
    method, text = library_extract.word_decode(dummy)
    assert method == "ole-clx"
    assert "Combinational logic 1 parity generator αβ" == text and "PAGE" not in text


def test_photo_decode_orientation_low_ocr_and_html_meta(tmp_path, monkeypatch):
    PIL = pytest.importorskip("PIL.Image")
    img_path = tmp_path / "small.png"
    PIL.new("L", (200, 100), color=255).save(img_path)

    # Upscaled small image rotates 90 deg when upright OCR is blank and 90 deg is readable.
    monkeypatch.setattr(library_extract, "_has_windows_ocr", lambda: True)
    seen_dims = []
    async def fake_win(samples, w, h):
        seen_dims.append((w, h))
        if w < h:  # rotated 90 degrees portrait
            return ("Explain Lorentz internal field in solid dielectric materials "
                    "with clear derivation and assumptions for cubic lattice crystals "
                    "and derive the Clausius Mossotti equation relating polarizability "
                    "to dielectric constant in linear isotropic media")
        return ""
    monkeypatch.setattr(library_extract, "windows_text", fake_win)
    method, text = library_extract.photo_decode(img_path, "eng")
    assert method == "rotated-ocr" and "Lorentz internal field" in text
    assert max(seen_dims[0]) >= 600  # small image was upscaled before OCR

    # Noisy low-confidence OCR is flagged as low-ocr (partial), not ok.
    async def weak_win(samples, w, h):
        return ""
    monkeypatch.setattr(library_extract, "windows_text", weak_win)
    monkeypatch.setattr(library_extract, "_pil_tess", lambda *a, **kw: "a1 b2 c3 %%% ### xyz123")
    monkeypatch.setattr(library_extract, "_remove_ruled_lines", lambda _im: None)
    method2, text2 = library_extract.photo_decode(img_path, "eng")
    assert method2 == "low-ocr" and "xyz123" in text2
    assert library._unit_status([("img1", "image", method2, text2)]) == ("partial", "image (low-ocr)")

    # Empty-body HTML shell uses safe local metadata attributes while skipping external URLs/scripts.
    pytest.importorskip("lxml")
    shell = put(tmp_path, "video.html",
                '<script>bad()</script><div data-composition-id="scene-1" '
                'data-composition-src="compositions/s01.html"><img src="https://evil.test/x" '
                'alt="vector spaces"></div>')
    rows = list(library_extract.decode(shell))
    assert rows[0][1] == "html-meta"
    assert "scene-1" in rows[0][2] and "vector spaces" in rows[0][2]
    assert "evil.test" not in rows[0][2] and "bad" not in rows[0][2]


def test_search_inflections_notation_proximity_and_negative_controls(dataset):
    root, db = dataset
    put(root, "data/c/sources/prog.md",
        "String comparison using strcmp returns zero when strings are equal.\n"
        "Display a 2-D array in rows and columns. Declare four variables.\n")
    put(root, "data/physics/sources/solid.md",
        "Di-electrics in cubic crystal: intrinsic Si at 300 K with Schrödinger wave equation.\n"
        "With neat sketch explain RF SQUID magnetometer.\n")
    put(root, "data/maths/sources/calc.md",
        "Find second derivatives of log(x^2 + y^2 + z^2) and prove A^3 = I.\n")
    put(root, "data/maths/sources/scattered.md",
        "Find second part. " + ("padding words here " * 30) + "derivatives of log x y z and 3 marks.\n")
    put(root, "data/c/sources/asm.md",
        "Explain Assembler and Preprocessor passes in detail.\n")
    put(root, "data/maths/cie2-2026/Maths_CIE2_Final_Sheet.md",
        "Eigen values and eigen vectors of a symmetric matrix.\n")
    put(root, "data/maths/cie2-2026/Maths_CIE2_Practice_Test.md",
        "Eigen values and eigen vectors of a symmetric matrix.\n")
    refresh(root, db)
    library.extract_pending(db, root, 1)

    # Nominalization, orthographic hyphen/spacing/cardinal/diacritic, chemical symbol & math exponent.
    assert library.search(db, "compare strings strcmp equal", content=True)["hits"][0]["path"].endswith("prog.md")
    assert library.search(db, "display 2D array rows", content=True)["hits"][0]["path"].endswith("prog.md")
    assert library.search(db, "declared 4 variables", content=True)["hits"][0]["path"].endswith("prog.md")
    assert library.search(db, "dielectric silicon 300K Schrodinger", content=True)["hits"][0]["path"].endswith("solid.md")

    # Math exponent: "cube" matches A^3 in calc.md, NEVER "3 marks" in scattered.md.
    cube_hits = library.search(db, "prove cube", content=True)["hits"]
    assert [h["path"].split("/")[-1] for h in cube_hits] == ["calc.md"]

    # Tight proximity + preserved repeated-token bigrams outrank scattered mentions.
    deriv_hits = library.search(db, "second derivatives log x squared y squared z squared", content=True)["hits"]
    assert deriv_hits[0]["path"].endswith("calc.md")

    # Deliverable Final_Sheet outranks Practice_Test for identical content.
    eig_hits = library.search(db, "eigenvalues eigenvectors", content=True)["hits"]
    assert eig_hits[0]["path"].endswith("Final_Sheet.md")

    # Safe format-descriptor fallback in default mode vs strict mode.
    assert library.search(db, "SQUID RF diagram", content=True, strict=False)["hits"]
    assert not library.search(db, "SQUID RF diagram", content=True, strict=True)["hits"]

    # Negative control: missing content term ("loader") must NEVER produce false hits.
    assert not library.search(db, "assembler loader preprocessor", content=True)["hits"]


def test_visual_reviews_provenance_and_audit(dataset):
    root, db = dataset
    img = put(root, "data/c/sources/p01.png", "not-a-real-image")
    blank = put(root, "data/c/sources/blank.png", "blank-placeholder")
    refresh(root, db)
    library.extract_pending(db, root, 1, ocr="off")
    # Manually seed sparse units as produced by OCR on unreadable/blank images.
    with db:
        digests = {}
        for rel in ("data/c/sources/p01.png", "data/c/sources/blank.png"):
            row = db.execute("SELECT doc, digest FROM files WHERE path=?", (rel,)).fetchone()
            digests[rel] = row["digest"]
            db.execute("INSERT OR REPLACE INTO documents VALUES(?,'eng','empty','image')", (row["doc"],))
            db.execute("INSERT INTO units(doc,location,method,body) VALUES(?,'image','sparse','')", (row["doc"],))

    annotations = {
        "files": {},
        "visual_reviews": {
            digests["data/c/sources/p01.png"]: {
                "image": {
                    "kind": "handwritten",
                    "text": "Program to generate Fibonacci series using while loop",
                    "formulas": ["c = a + b"],
                    "reviewed_by": "test",
                }
            },
            digests["data/c/sources/blank.png"]: {
                "image": {"kind": "blank", "note": "Verified blank back page", "reviewed_by": "test"}
            },
        },
    }
    catalog.ANNOTATIONS_PATH.write_text(json.dumps(annotations), encoding="utf-8")
    res = library.apply_visual_reviews(db, root)
    assert res == {"docs": 2, "units": 2}
    hits = library.search(db, "Fibonacci series loop", content=True)["hits"]
    assert hits and hits[0]["method"] == "visual-review"
    blank_doc = db.execute("SELECT d.status, u.method FROM files f JOIN documents d USING(doc) "
                           "JOIN units u USING(doc) WHERE f.path='data/c/sources/blank.png'").fetchone()
    assert (blank_doc["status"], blank_doc["method"]) == ("ok", "confirmed-blank")
    assert not [k for k, _ in library.audit(db, root) if k == "orphaned visual review"]

    # Adding an orphaned review digest is caught by audit().
    orphan = "0" * 64
    annotations["visual_reviews"][orphan] = {"image": {"kind": "diagram", "text": "schematic"}}
    catalog.ANNOTATIONS_PATH.write_text(json.dumps(annotations), encoding="utf-8")
    assert ("orphaned visual review", orphan) in list(library.audit(db, root))
