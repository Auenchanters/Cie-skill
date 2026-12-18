#!/bin/bash
# Usage: check_pdf.sh main.tex [montage_dir]
# Compiles twice into <tex_dir>, reports problems, renders 6-up page montages into montage_dir (default: <tex_dir>/montages).
set -u
if [ $# -lt 1 ] || [ $# -gt 2 ]; then
  echo "Usage: $0 main.tex [montage_dir]" >&2
  exit 2
fi
TEX="$1"
[[ "$TEX" == -* ]] && TEX="./$TEX"
if [ ! -f "$TEX" ]; then
  echo "TeX file not found: $TEX" >&2
  exit 2
fi
if [[ "$TEX" != *.tex ]]; then
  echo "Expected a .tex file, got: $TEX" >&2
  exit 2
fi
for tool in pdflatex pdfinfo pdffonts pdftoppm; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "Required tool not found in PATH: $tool" >&2
    exit 2
  fi
done
if command -v python3 >/dev/null 2>&1; then
  PYTHON="python3"
elif command -v python >/dev/null 2>&1; then
  PYTHON="python"
else
  echo "Required tool not found in PATH: python3 (or python)" >&2
  exit 2
fi
TEX_DIR="$(dirname "$TEX")"
TEX_NAME="$(basename "$TEX")"
BASE="$TEX_DIR/${TEX_NAME%.tex}"
OUT_DIR="${2:-$TEX_DIR/montages}"
[[ "$OUT_DIR" == -* ]] && OUT_DIR="./$OUT_DIR"
mkdir -p "$OUT_DIR" || exit 2
WORK="$(mktemp -d "${TMPDIR:-/tmp}/check_pdf.XXXXXX")" || exit 2
trap 'rm -rf "$WORK"' EXIT

rm -f "$BASE.pdf"
rc1=0
pdflatex -interaction=nonstopmode -output-directory "$TEX_DIR" "$TEX" > "$WORK/l1.txt" 2>&1 || rc1=$?
rc2=0
pdflatex -interaction=nonstopmode -output-directory "$TEX_DIR" "$TEX" > "$WORK/l2.txt" 2>&1 || rc2=$?
echo "Errors:"
grep -E "^!" -A2 "$WORK/l2.txt" | head -n 20 || true
overfull="$(grep -c 'Overfull' "$WORK/l2.txt" 2>/dev/null)" || overfull=0
echo "Overfull boxes: $overfull"
if [ "$rc1" -ne 0 ] || [ "$rc2" -ne 0 ]; then
  echo "pdflatex failed (pass 1 exit $rc1, pass 2 exit $rc2)" >&2
  exit 1
fi
if [ ! -f "$BASE.pdf" ]; then
  echo "PDF was not produced: $BASE.pdf" >&2
  exit 1
fi
echo "Pages: $(pdfinfo "$BASE.pdf" | awk '/Pages/{print $2}')"
type3="$(pdffonts "$BASE.pdf" | grep -c 'Type 3' 2>/dev/null)" || type3=0
echo "Type 3 (bitmap) fonts: $type3"
if ! pdftoppm -r 45 -png "$BASE.pdf" "$WORK/chk"; then
  echo "pdftoppm failed on $BASE.pdf" >&2
  exit 1
fi
rm -f "$OUT_DIR"/montage_*.png
"$PYTHON" - "$WORK" "$OUT_DIR" << 'PY'
import glob, os, sys
from PIL import Image
work, out_dir = sys.argv[1], sys.argv[2]
fs = sorted(glob.glob(os.path.join(work, "chk-*.png")))
if fs:
    ims = [Image.open(f) for f in fs]
    try:
        w, h = ims[0].size
        for k in range(0, len(ims), 6):
            sub = ims[k:k + 6]
            o = Image.new("RGB", (w * len(sub), h), "white")
            for i, im in enumerate(sub):
                o.paste(im, (i * w, 0))
            dest = os.path.join(out_dir, f"montage_{k // 6}.png")
            o.save(dest)
            print("montage:", dest)
    finally:
        for im in ims:
            im.close()
PY
