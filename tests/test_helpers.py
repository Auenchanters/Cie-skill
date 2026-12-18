"""Tests for packaging, helper scripts, shell tooling, and LaTeX assets (Round 5)."""
import builtins
import hashlib
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PKG_SCRIPT = ROOT / "tools" / "package.py"
FIG_SCRIPT = ROOT / "cie-skill" / "scripts" / "extract_figures.py"
CHECK_PDF_SH = ROOT / "cie-skill" / "scripts" / "check_pdf.sh"
RUN_C_SH = ROOT / "cie-skill" / "scripts" / "run_c.sh"
TEMPLATE_TEX = ROOT / "cie-skill" / "assets" / "template.tex"


def _load_mod(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pkg = _load_mod("package_tool", PKG_SCRIPT)
fig = _load_mod("extract_figures", FIG_SCRIPT)


def _tiny_png_bytes(color=(200, 30, 30)):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (20, 15), color).save(buf, format="PNG")
    return buf.getvalue()


def _find_git_bash():
    for cand in (r"C:\Program Files\Git\bin\bash.exe", r"C:\Program Files\Git\usr\bin\bash.exe"):
        if os.path.isfile(cand):
            return cand
    if sys.platform != "win32":
        return shutil.which("bash")
    return None


# ---------------------------------------------------------------- R5.1: tools/package.py & dist/

def test_package_frontmatter_unix_modes_lf_atomic_and_dist_sync(tmp_path, monkeypatch):
    """R5.1 & R6.2 (kills M6): line-1 YAML frontmatter (no empty block/quoted/comment/null descriptions),
    SKIP_DIRS/SKIP_FILES, symlink rejection, Unix 0o755/0o644 + create_system=3, LF scripts, bidirectional dist/ sync."""
    # Frontmatter validation accepts valid inline, quoted, and block-scalar descriptions
    for good in (
        "---\nname: cie-skill\ndescription: Real skill.\n---\n# Body\n",
        "---\r\nname: cie-skill\r\ndescription: CRLF skill.\r\n---\r\n",
        "---\nname: cie-skill\ndescription: >\n  Folded block description.\n---\n",
        "---\nname: cie-skill\ndescription: |\n  Literal block description.\n---\n",
        "---\nname: cie-skill\ndescription: >2-\n  Indented chomped description.\n---\n",
        '---\nname: cie-skill\ndescription: "Quoted \\"real\\" skill."\n---\n',
    ):
        pkg.validate_frontmatter(good)

    # Rejects missing/malformed frontmatter AND all empty YAML description variants (R6.2)
    for bad in (
        "# Heading\n---\nname: cie-skill\ndescription: Not on line 1.\n---\n",
        "---\nname: wrong-name\ndescription: Real.\n---\n",
        "---\nname: cie-skill\n---\n",
        "---\nname: cie-skill\ndescription:   \n---\n",
        "---\nname: cie-skill\ndescription: Missing close\n",
        "---\nname: cie-skill\ndescription: >\n---\n",
        "---\nname: cie-skill\ndescription: |\n  \n---\n",
        "---\nname: cie-skill\ndescription: >-\n---\n",
        "---\ndescription: >\nname: cie-skill\n---\n",
        '---\nname: cie-skill\ndescription: ""\n---\n',
        "---\nname: cie-skill\ndescription: ''\n---\n",
        '---\nname: cie-skill\ndescription: "   "\n---\n',
        "---\nname: cie-skill\ndescription: # just a comment\n---\n",
        "---\nname: cie-skill\ndescription:\n  # indented comment only\n---\n",
        "---\nname: cie-skill\ndescription: null\n---\n",
        "---\nname: cie-skill\ndescription: ~\n---\n",
    ):
        with pytest.raises(ValueError):
            pkg.validate_frontmatter(bad)

    # Build packages from a synthetic CRLF skill directory with skipped junk -> clean deterministic Unix-mode LF zips
    src = tmp_path / "cie-skill"
    (src / "scripts" / "__pycache__").mkdir(parents=True)
    (src / ".git").mkdir()
    (src / "SKILL.md").write_bytes(b"---\r\nname: cie-skill\r\ndescription: Test.\r\n---\r\n# Hi\r\n")
    (src / "scripts" / "tool.py").write_bytes(b"#!/usr/bin/env python3\r\nprint('ok')\r\n")
    (src / "scripts" / "run.sh").write_bytes(b"#!/bin/bash\r\necho ok\r\n")
    (src / "scripts" / "__pycache__" / "tool.cpython-310.pyc").write_bytes(b"\x00\x00")
    (src / "scripts" / "__pycache__" / "junk.txt").write_bytes(b"non-pyc file inside SKIP_DIRS")
    (src / ".git" / "config").write_bytes(b"[core]\n\trepositoryformatversion = 0\n")
    (src / "scripts" / "stale.pyc").write_bytes(b"\x00\x00")
    (src / "scripts" / "stale.pyo").write_bytes(b"\x00\x00")
    (src / ".DS_Store").write_bytes(b"junk")
    dist = tmp_path / "dist"
    outs1 = pkg.build_packages(str(src), str(dist), str(tmp_path))
    h1 = [hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in outs1]
    outs2 = pkg.build_packages(str(src), str(dist), str(tmp_path))
    h2 = [hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in outs2]
    assert h1 == h2 and h1[0] == h1[1]
    assert sorted(p.name for p in dist.iterdir()) == ["cie-skill.skill", "cie-skill.zip"]
    with zipfile.ZipFile(outs1[0]) as z:
        assert sorted(z.namelist()) == [
            "cie-skill/SKILL.md",
            "cie-skill/scripts/run.sh",
            "cie-skill/scripts/tool.py",
        ]
        for zi in z.infolist():
            assert zi.create_system == 3
            mode = zi.external_attr >> 16
            ext = Path(zi.filename).suffix
            assert mode == (0o100755 if ext in (".py", ".sh") else 0o100644)
            assert b"\r" not in z.read(zi.filename)

    # Symlink rejection (both symlink file and symlink directory) — prevents host file exfiltration (R6.2)
    real_islink = os.path.islink
    target_file = os.path.abspath(str(src / "scripts" / "tool.py"))
    monkeypatch.setattr(pkg.os.path, "islink", lambda p: os.path.abspath(str(p)) == target_file or real_islink(p))
    with pytest.raises(SystemExit) as e:
        pkg.build_packages(str(src), str(dist), str(tmp_path))
    assert "symlink file" in str(e.value)

    target_dir = os.path.abspath(str(src / "scripts"))
    monkeypatch.setattr(pkg.os.path, "islink", lambda p: os.path.abspath(str(p)) == target_dir or real_islink(p))
    with pytest.raises(SystemExit) as e:
        pkg.build_packages(str(src), str(dist), str(tmp_path))
    assert "symlink directory" in str(e.value)
    monkeypatch.setattr(pkg.os.path, "islink", real_islink)

    # Repo scripts/assets are pure LF on disk and dist/ packages match live cie-skill/ BIDIRECTIONALLY (kills M6)
    for rel in (
        "cie-skill/scripts/cie.py", "cie-skill/scripts/extract_figures.py",
        "cie-skill/scripts/run_c.sh", "cie-skill/scripts/check_pdf.sh",
        "cie-skill/assets/template.tex", "tools/package.py",
    ):
        assert b"\r" not in (ROOT / rel).read_bytes(), f"CR found in {rel}"

    expected_live = set()
    for d, dirs, files in os.walk(ROOT / "cie-skill", followlinks=False):
        dirs[:] = [x for x in dirs if x not in pkg.SKIP_DIRS]
        for fn in files:
            if fn in pkg.SKIP_FILES or fn.endswith((".pyc", ".pyo")):
                continue
            expected_live.add(os.path.relpath(os.path.join(d, fn), ROOT).replace(os.sep, "/"))

    z_zip = (ROOT / "dist" / "cie-skill.zip").read_bytes()
    z_skill = (ROOT / "dist" / "cie-skill.skill").read_bytes()
    assert z_zip == z_skill
    with zipfile.ZipFile(ROOT / "dist" / "cie-skill.zip") as z:
        assert set(z.namelist()) == expected_live
        for zi in z.infolist():
            assert zi.create_system == 3
            ext = Path(zi.filename).suffix.lower()
            assert (zi.external_attr >> 16) == (0o100755 if ext in (".py", ".sh") else 0o100644)
            live = (ROOT / zi.filename).read_bytes()
            if ext in pkg.TEXT_EXTS:
                live = live.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
            assert z.read(zi.filename) == live, f"dist/ stale for {zi.filename}"


# ---------------------------------------------------------------- R5.2 & R5.3: extract_figures.py

def test_extract_figures_ooxml_nested_textbox_contact_sheet_and_cp1252(tmp_path):
    """R5.2 & R5.3: backslash/percent-encoded targets, case-insensitive TargetMode, nested <w:p> single extraction,
    reserved contact_sheet.png, PPTX extraction, and cp1252 stdout safety."""
    members = {"word/media/fig 1.png", "word/media/100%25.png", "word/media/vml_fig.png", "ppt/media/slide_img.png"}
    assert fig.resolve_member("word", r"media\fig%201.png", members) == "word/media/fig 1.png"
    assert fig.resolve_member("word", "media/100%25.png", members) == "word/media/100%25.png"
    assert fig.resolve_member("word", "/word/media/vml_fig.png", members) == "word/media/vml_fig.png"
    assert fig.resolve_member("ppt/slides", r"..\media\slide_img.png", members) == "ppt/media/slide_img.png"
    assert fig.resolve_member("word", "../../etc/passwd", members) is None
    assert fig.resolve_member("word", "https://example.com/a.png", members) is None
    assert fig.resolve_member("word", r"C:\evil.png", members) is None

    # Build a synthetic .docx testing:
    # 1. Windows backslash + percent-encoded target (media\fig%201.png -> word/media/fig 1.png)
    # 2. Case-insensitive external TargetMode="external" (must be skipped!)
    # 3. Nested <w:p> inside a textbox (image extracted ONCE with innermost caption, NOT twice!)
    # 4. word/media/contact_sheet.png (must save as contact_sheet_2.png, NOT clobbered!)
    # 5. VML <v:imagedata r:id="..."/> with leading '/' target (/word/media/vml_fig.png)
    # 6. Unicode caption (λ → α) for cp1252 pipe safety
    png1 = _tiny_png_bytes((200, 0, 0))
    png2 = _tiny_png_bytes((0, 180, 0))
    png3 = _tiny_png_bytes((0, 0, 200))
    docx = tmp_path / "notes.docx"
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Target="media\\fig%201.png"/>'
        '<Relationship Id="rId2" Target="media/contact_sheet.png"/>'
        '<Relationship Id="rId3" Target="/word/media/vml_fig.png"/>'
        '<Relationship Id="rIdExt" Target="media/fig%201.png" TargetMode="external"/>'
        '</Relationships>'
    )
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
        ' xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
        ' xmlns:v="urn:schemas-microsoft-com:vml"'
        ' xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<w:body>'
        '<w:p>'
        '  <w:r><w:t>Outer heading</w:t></w:r>'
        '  <w:r><w:drawing><w:txbxContent>'
        '    <w:p><w:r><w:t>Inner caption \u03bb \u2192 \u03b1</w:t></w:r></w:p>'
        '    <w:p><w:r><a:blip r:embed="rId1"/><a:blip r:embed="rIdExt"/></w:r></w:p>'
        '  </w:txbxContent></w:drawing></w:r>'
        '</w:p>'
        '<w:p><w:r><w:t>Second diagram</w:t><a:blip r:embed="rId2"/></w:r></w:p>'
        '<w:p><w:r><w:t>Legacy VML</w:t><v:imagedata r:id="rId3"/></w:r></w:p>'
        '</w:body></w:document>'
    )
    with zipfile.ZipFile(docx, "w") as z:
        z.writestr("word/_rels/document.xml.rels", rels_xml)
        z.writestr("word/document.xml", doc_xml)
        z.writestr("word/media/fig 1.png", png1)
        z.writestr("word/media/contact_sheet.png", png2)
        z.writestr("word/media/vml_fig.png", png3)

    out_dir = tmp_path / "out_docx"
    env = dict(os.environ, PYTHONIOENCODING="cp1252")
    res = subprocess.run([sys.executable, str(FIG_SCRIPT), str(docx), str(out_dir)],
                         capture_output=True, text=True, env=env)
    assert res.returncode == 0, res.stderr
    # Exactly 3 extracted images (NOT 4 from nested textbox double-extraction, NOT 5 from lowercase external)
    lines = [ln for ln in res.stdout.splitlines() if "\t" in ln]
    assert len(lines) == 3
    assert lines[0].startswith("fig_1.png\t") and "Inner caption" in lines[0]
    assert lines[1].startswith("contact_sheet_2.png\t")
    assert lines[2].startswith("vml_fig.png\t") and "Legacy VML" in lines[2]
    assert (out_dir / "vml_fig.png").read_bytes() == png3
    # Archive's contact_sheet.png preserved intact at contact_sheet_2.png, and generated sheet is separate
    assert (out_dir / "contact_sheet_2.png").read_bytes() == png2
    assert (out_dir / "contact_sheet.png").exists() and (out_dir / "contact_sheet.png").read_bytes() != png2

    # PPTX extraction with backslash + percent-encoded target and uppercase EXTERNAL skipped
    pptx = tmp_path / "slides.pptx"
    with zipfile.ZipFile(pptx, "w") as z:
        z.writestr(
            "ppt/slides/_rels/slide1.xml.rels",
            '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Target="..\\media\\chart%201.png"/>'
            '<Relationship Id="rId2" Target="../media/chart%201.png" TargetMode="EXTERNAL"/>'
            '</Relationships>',
        )
        z.writestr(
            "ppt/slides/slide1.xml",
            '<?xml version="1.0"?><p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
            ' xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
            ' xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<a:t>Thermodynamics</a:t><a:blip r:embed="rId1"/><a:blip r:embed="rId2"/></p:sld>',
        )
        z.writestr("ppt/media/chart 1.png", png1)
    out_pptx = tmp_path / "out_pptx"
    assert fig.main([str(pptx), str(out_pptx)]) == 0
    assert (out_pptx / "s01_chart_1.png").read_bytes() == png1


def test_extract_figures_zip_bomb_errors_and_no_pillow_fallback(tmp_path, monkeypatch, capsys):
    """R5.2: bounded streaming zip-bomb guard, clean exit 1/2 on corrupt archives/bad paths, Pillow-absent fallback."""
    # Zip bomb: member exceeds max_member via streaming cap
    bomb = tmp_path / "bomb.docx"
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/_rels/document.xml.rels",
                   '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Target="media/big.bin"/></Relationships>')
        z.writestr("word/document.xml",
                   '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
                   ' xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
                   ' xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                   '<w:body><w:p><a:blip r:embed="rId1"/></w:p></w:body></w:document>')
        z.writestr("word/media/big.bin", b"A" * 200_000)
    out_b = tmp_path / "out_bomb"
    out_b.mkdir()
    with pytest.raises(SystemExit) as e:
        fig.extract_archive(str(bomb), str(out_b), max_member=10_000, max_total=50_000)
    assert e.value.code == 1
    assert "exceeds" in capsys.readouterr().err

    # R6.1 (kills M5): forged ZipInfo.file_size = 0 must STILL be stopped by streaming member_bytes cap
    class _ForgedZip:
        def getinfo(self, name):
            zi = zipfile.ZipInfo(name)
            zi.file_size = 0  # forged header claims 0 bytes
            return zi

        def open(self, info, mode="r"):
            return io.BytesIO(b"A" * 200_000)

    with pytest.raises(fig.ZipBombError, match="decompressed limit"):
        fig.read_member_bounded(_ForgedZip(), "word/media/big.bin", [0, 500_000], max_member=10_000)

    # R6.1 (kills M5): multi-member max_total archive cap catches aggregate payload when each member fits max_member
    tot_bomb = tmp_path / "tot_bomb.docx"
    with zipfile.ZipFile(tot_bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/_rels/document.xml.rels",
                   '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Target="media/a.bin"/>'
                   '<Relationship Id="rId2" Target="media/b.bin"/></Relationships>')
        z.writestr("word/document.xml",
                   '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
                   ' xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
                   ' xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                   '<w:body><w:p><a:blip r:embed="rId1"/><a:blip r:embed="rId2"/></w:p></w:body></w:document>')
        z.writestr("word/media/a.bin", b"A" * 8_000)
        z.writestr("word/media/b.bin", b"B" * 8_000)
    capsys.readouterr()
    with pytest.raises(SystemExit) as e:
        fig.extract_archive(str(tot_bomb), str(out_b), max_member=10_000, max_total=12_000)
    assert e.value.code == 1
    assert "exceeds total" in capsys.readouterr().err

    # R6.1: bit-corrupted deflate stream (zlib.error) and encrypted zip (RuntimeError) exit 1 cleanly
    bad_deflate = tmp_path / "bad_deflate.docx"
    with zipfile.ZipFile(bad_deflate, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", "<w:document>" + ("x" * 2000) + "</w:document>")
    raw_df = bytearray(bad_deflate.read_bytes())
    # Byte 0x06 in DEFLATE header has BTYPE=11 (reserved/invalid), forcing real zlib.error
    fname_len = int.from_bytes(raw_df[26:28], "little")
    extra_len = int.from_bytes(raw_df[28:30], "little")
    raw_df[30 + fname_len + extra_len] = 0x06
    bad_deflate.write_bytes(bytes(raw_df))
    with pytest.raises(SystemExit) as e:
        fig.main([str(bad_deflate), str(tmp_path / "o_df")])
    assert e.value.code == 1

    enc_zip = tmp_path / "encrypted.docx"
    with zipfile.ZipFile(enc_zip, "w") as z:
        z.writestr("word/document.xml", "<w:document/>")
    raw_enc = bytearray(enc_zip.read_bytes())
    # Set bit 0 (encrypted flag) in both local header (+6) and central directory header (+8)
    raw_enc[6] |= 0x01
    cd_pos = raw_enc.index(b"PK\x01\x02")
    raw_enc[cd_pos + 8] |= 0x01
    enc_zip.write_bytes(bytes(raw_enc))
    with pytest.raises(SystemExit) as e:
        fig.main([str(enc_zip), str(tmp_path / "o_enc")])
    assert e.value.code == 1

    # R6.1: corrupt image skip, DecompressionBombError skip, and contact-sheet max_thumbs RAM cap
    from PIL import Image
    out_cs = tmp_path / "out_cs"
    out_cs.mkdir()
    (out_cs / "bad.png").write_bytes(b"not a valid png")
    for i in range(5):
        (out_cs / f"ok{i}.png").write_bytes(_tiny_png_bytes((20 * i, 100, 150)))
    # Low MAX_IMAGE_PIXELS triggers real DecompressionBombError on 20x15=300px image
    orig_max_px = Image.MAX_IMAGE_PIXELS
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 10)
    capsys.readouterr()
    assert fig.make_contact_sheet(str(out_cs), [("bad.png", "b"), ("ok0.png", "big")]) is None
    assert "skipping oversized image ok0.png" in capsys.readouterr().err
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", orig_max_px)

    # Contact sheet returns None on empty rows, caps thumbnails at max_thumbs=3 and warns cleanly
    assert fig.make_contact_sheet(str(out_cs), []) is None
    capsys.readouterr()
    rows5 = [(f"ok{i}.png", f"cap {i}") for i in range(5)]
    sheet_path = fig.make_contact_sheet(str(out_cs), rows5, max_thumbs=3)
    assert sheet_path and Path(sheet_path).exists()
    assert "capped at 3 thumbnails (2 additional extracted image(s) omitted" in capsys.readouterr().err
    with Image.open(sheet_path) as sh_im:
        assert sh_im.size == (270 * 6, 225)  # 1 row (3 thumbs <= 6 cols), NOT multi-row bomb

    # Corrupt zip, missing document.xml, corrupt XML -> clean exit 1
    bad_zip = tmp_path / "corrupt.docx"
    bad_zip.write_bytes(b"not a zip file")
    with pytest.raises(SystemExit) as e:
        fig.main([str(bad_zip), str(tmp_path / "o1")])
    assert e.value.code == 1

    no_doc = tmp_path / "nodoc.docx"
    with zipfile.ZipFile(no_doc, "w") as z:
        z.writestr("empty.txt", "hi")
    with pytest.raises(SystemExit) as e:
        fig.main([str(no_doc), str(tmp_path / "o2")])
    assert e.value.code == 1

    bad_xml = tmp_path / "badxml.docx"
    with zipfile.ZipFile(bad_xml, "w") as z:
        z.writestr("word/document.xml", "<broken><xml")
    with pytest.raises(SystemExit) as e:
        fig.main([str(bad_xml), str(tmp_path / "o3")])
    assert e.value.code == 1

    # Missing file, wrong ext, outdir is existing file -> clean exit 2
    blocker = tmp_path / "file_blocker"
    blocker.write_text("x", encoding="utf-8")
    for argv in (
        [str(tmp_path / "missing.docx"), str(tmp_path / "o4")],
        [str(blocker), str(tmp_path / "o5")],
        [str(no_doc), str(blocker)],
    ):
        with pytest.raises(SystemExit) as e:
            fig.main(argv)
        assert e.value.code == 2

    # Deferred PIL ImportError still extracts raw figures cleanly
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "PIL" or name.startswith("PIL."):
            raise ImportError("no pillow")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    capsys.readouterr()
    assert fig.make_contact_sheet(str(tmp_path), [("a.png", "cap")]) is None
    assert "Pillow not installed" in capsys.readouterr().err


# ---------------------------------------------------------------- R5.4 & R5.5: shell scripts

def test_shell_scripts_lf_syntax_and_behavior(tmp_path):
    """R5.4 & R5.5: LF endings, bash -n syntax check, proper Bash arrays, linker errors/exit codes, output-dir safety."""
    chk_text = CHECK_PDF_SH.read_text(encoding="utf-8")
    runc_text = RUN_C_SH.read_text(encoding="utf-8")
    assert b"\r" not in CHECK_PDF_SH.read_bytes()
    assert b"\r" not in RUN_C_SH.read_bytes()

    # Static contract assertions
    assert "default: <tex_dir>/montages" in chk_text
    assert "-output-directory" in chk_text and 'rm -f "$BASE.pdf"' in chk_text
    assert 'rm -f "$OUT_DIR"/montage_*.png' in chk_text
    assert 'FLAGS=(-Wall -Wextra -std=c11 -pedantic -fno-dollars-in-identifiers)' in runc_text
    assert '"${FLAGS[@]}"' in runc_text
    assert 'grep -E "error|warning"' not in runc_text

    bash = _find_git_bash()
    if not bash:
        pytest.skip("bash not available for live shell execution tests")

    # Syntax checks (bash -n)
    for sh in (CHECK_PDF_SH, RUN_C_SH):
        res = subprocess.run([bash, "-n", str(sh)], capture_output=True, text=True)
        assert res.returncode == 0, res.stderr

    # Live stubbed test of run_c.sh: clang-only PATH, -prog.c filename, linker error must be shown AND exit 1!
    stub_bin = tmp_path / "stub_bin"
    stub_bin.mkdir()
    clang_stub = stub_bin / "clang"
    clang_stub.write_text(
        "#!/bin/bash\n"
        "echo \"CALLED:$*\" >&2\n"
        "echo \"undefined reference to 'sin'\" >&2\n"
        "echo \"note: link math library\" >&2\n"
        "exit 1\n",
        encoding="utf-8",
        newline="\n",
    )
    os.chmod(clang_stub, 0o755)
    dash_c = tmp_path / "-weird.c"
    dash_c.write_text("int main(void){return 0;}\n", encoding="utf-8")
    # Build minimal PATH containing stub_bin + bash's own /usr/bin (for mktemp, rm, cat)
    bash_dir = str(Path(bash).parent)
    usr_bin = str(Path(bash).parent.parent / "usr" / "bin")
    env_c = dict(os.environ, PATH=os.pathsep.join([str(stub_bin), usr_bin, bash_dir]))
    res_c = subprocess.run([bash, str(RUN_C_SH), "-weird.c"], cwd=tmp_path, capture_output=True, text=True, env=env_c)
    assert res_c.returncode == 1
    assert "-fno-dollars-in-identifiers" in res_c.stdout
    assert "./-weird.c" in res_c.stdout
    assert "undefined reference to 'sin'" in res_c.stdout
    assert "note: link math library" in res_c.stdout

    # Live stubbed test of check_pdf.sh on sub/main.tex: removes stale PDF, passes -output-directory, exits 1 on fail
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "main.tex").write_text("\\documentclass{article}\\begin{document}Hi\\end{document}\n", encoding="utf-8")
    stale_pdf = sub / "main.pdf"
    stale_pdf.write_text("STALE", encoding="utf-8")
    for tool, body in (
        ("pdflatex", "#!/bin/bash\necho '! Undefined control sequence.'\nexit 1\n"),
        ("pdfinfo", "#!/bin/bash\necho 'Pages: 1'\n"),
        ("pdffonts", "#!/bin/bash\necho 'name type'\n"),
        ("pdftoppm", "#!/bin/bash\nexit 0\n"),
    ):
        p = stub_bin / tool
        p.write_text(body, encoding="utf-8", newline="\n")
        os.chmod(p, 0o755)
    # Missing python3/python in minimal PATH -> exits 2 cleanly with diagnostic
    res_nopy = subprocess.run([bash, str(CHECK_PDF_SH), "sub/main.tex"], cwd=tmp_path,
                              capture_output=True, text=True, env=env_c)
    assert res_nopy.returncode == 2 and "python3" in res_nopy.stderr

    # With python in PATH: removes stale PDF, passes -output-directory, exits 1 on pdflatex failure, 0 CWD pollution
    env_p = dict(os.environ, PATH=os.pathsep.join([str(stub_bin), str(Path(sys.executable).parent), usr_bin, bash_dir]))
    res_p = subprocess.run([bash, str(CHECK_PDF_SH), "sub/main.tex"], cwd=tmp_path,
                           capture_output=True, text=True, env=env_p)
    assert res_p.returncode == 1
    assert not stale_pdf.exists()
    assert not (tmp_path / "main.pdf").exists()
    assert "Overfull boxes: 0" in res_p.stdout

    # Succeeding pdflatex + pdftoppm cleans old montage_*.png and writes fresh montage_0.png into sub/montages
    (sub / "montages").mkdir(exist_ok=True)
    old_montage = sub / "montages" / "montage_99.png"
    old_montage.write_bytes(b"OLD")
    tiny_png_path = tmp_path / "sample.png"
    tiny_png_path.write_bytes(_tiny_png_bytes((0, 90, 200)))
    (stub_bin / "pdflatex").write_text(
        "#!/bin/bash\n"
        "outdir='.'\n"
        "while [ $# -gt 0 ]; do\n"
        "  if [ \"$1\" = '-output-directory' ]; then outdir=\"$2\"; shift 2; continue; fi\n"
        "  last=\"$1\"; shift\n"
        "done\n"
        "name=\"$(basename \"$last\" .tex)\"\n"
        "echo '%PDF-1.4' > \"$outdir/$name.pdf\"\n"
        "exit 0\n",
        encoding="utf-8",
        newline="\n",
    )
    os.chmod(stub_bin / "pdflatex", 0o755)
    (stub_bin / "pdftoppm").write_text(
        f"#!/bin/bash\ncp '{tiny_png_path.as_posix()}' \"$5-1.png\"\nexit 0\n",
        encoding="utf-8",
        newline="\n",
    )
    os.chmod(stub_bin / "pdftoppm", 0o755)
    res_ok = subprocess.run([bash, str(CHECK_PDF_SH), "sub/main.tex"], cwd=tmp_path,
                            capture_output=True, text=True, env=env_p)
    assert res_ok.returncode == 0, res_ok.stderr + res_ok.stdout
    assert (sub / "main.pdf").exists() and not (tmp_path / "main.pdf").exists()
    assert not old_montage.exists()
    assert (sub / "montages" / "montage_0.png").exists()
    assert "Type 3 (bitmap) fonts: 0" in res_ok.stdout


# ---------------------------------------------------------------- R5.6: template.tex

def test_template_tex_lf_fonts_load_order_fans_and_stars():
    """R5.6: LF endings, T1/lmodern vector fonts, headheight 14pt, listings before hyperref, exact \\fans width, \\stars."""
    raw = TEMPLATE_TEX.read_bytes()
    assert b"\r" not in raw
    txt = raw.decode("utf-8")
    assert r"\usepackage[T1]{fontenc}" in txt
    assert r"\usepackage{lmodern}" in txt
    assert r"\setlength{\headheight}{14pt}" in txt
    assert r"\dimexpr\linewidth-2\fboxsep-2\fboxrule\relax" in txt
    assert r"\newcommand{\stars}[1]" in txt
    assert txt.index(r"\usepackage{listings}") < txt.index(r"\usepackage[hidelinks]{hyperref}")
