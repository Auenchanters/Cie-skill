#!/usr/bin/env python3
"""Rebuild the upload packages from the skill source (cross-platform deterministic zips).
Usage (from the repo root):  python3 tools/package.py
Writes dist/cie-skill.zip and dist/cie-skill.skill (identical zips; some uploaders want .zip)."""
import os
import re
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC, DIST = os.path.join(ROOT, "cie-skill"), os.path.join(ROOT, "dist")
FIXED_TIME = (2026, 1, 1, 0, 0, 0)
SKIP_DIRS = {"__pycache__", ".git"}
SKIP_FILES = {".DS_Store"}
TEXT_EXTS = {".py", ".sh", ".md", ".json", ".tex", ".txt"}
EXEC_EXTS = {".py", ".sh"}
FRONTMATTER_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)", re.DOTALL)


def _has_nonempty_description(fm):
    """Return True iff YAML frontmatter has a non-empty 'description:' value (inline or block scalar)."""
    lines = fm.splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"^description:(.*)$", line)
        if not m:
            continue
        rest = m.group(1).strip()
        if rest.startswith(('"', "'")):
            q = rest[0]
            end = rest.find(q, 1)
            while end != -1 and q == '"':
                bs = 0
                j = end - 1
                while j >= 1 and rest[j] == "\\":
                    bs += 1
                    j -= 1
                if bs % 2 == 0:
                    break
                end = rest.find(q, end + 1)
            inner = rest[1:end] if end != -1 else rest[1:]
            return bool(inner.strip())
        # Strip inline comment for unquoted values (empty / block scalar / plain scalar)
        uncommented = "" if rest.startswith("#") else re.sub(r"\s+#.*$", "", rest).strip()
        if not uncommented or re.fullmatch(r"[>|](?:[+-][1-9]?|[1-9][+-]?)?", uncommented):
            # Require at least one indented non-empty content line before the next top-level key
            for cont in lines[i + 1:]:
                if not cont.strip():
                    continue
                if cont[0] not in (" ", "\t"):
                    break
                if not uncommented and cont.lstrip().startswith("#"):
                    continue
                return True
            return False
        if uncommented.lower() in ("~", "null"):
            return False
        return True
    return False


def validate_frontmatter(text):
    """Validate line-1 YAML frontmatter containing 'name: cie-skill' and a non-empty 'description:'."""
    m = FRONTMATTER_RE.match(text)
    if not m:
        raise ValueError("SKILL.md must begin on line 1 with YAML frontmatter delimited by '---'.")
    fm = m.group(1)
    if not re.search(r"^name:\s*cie-skill\s*$", fm, re.MULTILINE):
        raise ValueError('SKILL.md frontmatter must contain "name: cie-skill".')
    if not _has_nonempty_description(fm):
        raise ValueError('SKILL.md frontmatter must contain a non-empty "description:".')


def _write_zip_atomic(out_path, src_dir, rel_root):
    out_dir = os.path.dirname(os.path.abspath(out_path))
    os.makedirs(out_dir, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=out_dir, prefix=f".{os.path.basename(out_path)}.", suffix=".tmp")
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as z:
            for d, dirs, files in os.walk(src_dir, followlinks=False):
                kept_dirs = []
                for x in sorted(dirs):
                    if x in SKIP_DIRS:
                        continue
                    dp = os.path.join(d, x)
                    if os.path.islink(dp):
                        raise ValueError(f"Refusing to package symlink directory: {dp}")
                    kept_dirs.append(x)
                dirs[:] = kept_dirs
                for fn in sorted(files):
                    if fn in SKIP_FILES or fn.endswith((".pyc", ".pyo")):
                        continue
                    full = os.path.join(d, fn)
                    if os.path.islink(full):
                        raise ValueError(f"Refusing to package symlink file: {full}")
                    arc = os.path.relpath(full, rel_root).replace(os.sep, "/")
                    ext = os.path.splitext(fn)[1].lower()
                    zi = zipfile.ZipInfo(arc, date_time=FIXED_TIME)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zi.create_system = 3  # Unix: preserve executable mode bits across platforms
                    mode = 0o100755 if ext in EXEC_EXTS else 0o100644
                    zi.external_attr = mode << 16
                    with open(full, "rb") as src_f:
                        data = src_f.read()
                    if ext in TEXT_EXTS:
                        data = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
                    z.writestr(zi, data)
        os.replace(tmp_path, out_path)
    except BaseException:
        try:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
        except OSError:
            pass
        raise


def build_packages(src_dir=SRC, dist_dir=DIST, rel_root=ROOT):
    skill_md = os.path.join(src_dir, "SKILL.md")
    try:
        with open(skill_md, encoding="utf-8-sig") as f:
            validate_frontmatter(f.read())
        outs = []
        for ext in ("zip", "skill"):
            out = os.path.join(dist_dir, f"cie-skill.{ext}")
            _write_zip_atomic(out, src_dir, rel_root)
            outs.append(out)
    except (OSError, UnicodeDecodeError, ValueError) as e:
        raise SystemExit(str(e))
    return outs


def main():
    for out in build_packages():
        print("wrote", os.path.relpath(out, ROOT), f"({os.path.getsize(out) // 1024} KB)")


if __name__ == "__main__":
    main()
