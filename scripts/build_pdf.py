"""Build docs/SETUP.pdf from SETUP.md + TROUBLESHOOTING.md (appendix) (needs Google Chrome and `pip install markdown`).

    .venv/bin/python scripts/build_pdf.py
"""
import re
import subprocess
import tempfile
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parent.parent
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

CSS = """
@page { size: Letter; margin: 18mm 16mm 18mm 16mm; }
body { font: 10.5pt/1.5 -apple-system, "Helvetica Neue", Arial, sans-serif; color: #1d2330; }
.cover { text-align: center; margin: 30mm 0 12mm; }
.cover img { width: 120px; border-radius: 24px; }
h1 { font-size: 20pt; color: #0e2a47; border-bottom: 2px solid #d4a72c; padding-bottom: 4px; margin-top: 26px; }
h1:first-of-type { text-align: center; border: none; font-size: 26pt; margin-top: 8px; }
h1:not(:first-of-type) { break-before: page; }
h2 { font-size: 13.5pt; color: #0e2a47; margin: 20px 0 6px; break-after: avoid; }
h3 { font-size: 11.5pt; color: #0e2a47; }
code { font: 9pt "SF Mono", Menlo, monospace; background: #f1f3f7; padding: 1px 4px; border-radius: 3px; }
pre { background: #0e2a47; color: #f5f7fa; padding: 9px 11px; border-radius: 6px; font-size: 8.6pt;
      white-space: pre-wrap; word-break: normal; overflow-wrap: anywhere; break-inside: avoid; }
pre code { background: none; color: inherit; padding: 0; }
table { border-collapse: collapse; width: 100%; font-size: 9.3pt; margin: 8px 0; break-inside: avoid; }
th, td { border: 1px solid #ccd3de; padding: 4px 7px; text-align: left; vertical-align: top; }
th { background: #e8edf5; }
blockquote { margin: 10px 0; padding: 7px 12px; border-left: 4px solid #d4a72c; background: #fbf6e6;
             border-radius: 0 6px 6px 0; break-inside: avoid; }
blockquote.ok { border-left-color: #2e9e5b; background: #eaf7ef; }
blockquote p { margin: 3px 0; }
a { color: #1559a8; text-decoration: none; }
hr { border: none; border-top: 1px solid #ccd3de; margin: 18px 0; }
li { margin: 2px 0; }
li.check { list-style: none; margin-left: -1.2em; }
.highlight pre { margin: 6px 0; }
"""


def build(src: Path = ROOT / "SETUP.md", out: Path = ROOT / "docs" / "SETUP.pdf") -> Path:
    text = src.read_text()
    extra = ROOT / "TROUBLESHOOTING.md"
    if extra.exists():
        text += "\n\n" + extra.read_text().replace("# ", "# Appendix: ", 1)
    text = re.sub(r"^(\s*)- \[ \] ", r"\1- ☐ ", text, flags=re.M)              # checklists
    text = re.sub(r"^   (?=\S)", "    ", text, flags=re.M)  # 3-space list continuation -> 4 (Python-Markdown)
    text = re.sub(r"\]\((?!https?:|#)([^)]+\.md)\)", r"](https://github.com/shoaibsr7/halifax-azan/blob/main/\1)", text)
    body = markdown.markdown(text, extensions=["tables", "pymdownx.superfences", "sane_lists"])
    body = body.replace("<blockquote>\n<p>✅", '<blockquote class="ok">\n<p>✅')
    body = body.replace("<li>☐", '<li class="check">☐')
    icon = (ROOT / "branding" / "icon-512.png").as_uri()
    html = (f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>Halifax Azan setup guide</title>"
            f"<style>{CSS}</style></head><body><div class='cover'><img src='{icon}'></div>{body}</body></html>")
    out.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "setup.html"
        page.write_text(html)
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                        "--allow-file-access-from-files", f"--print-to-pdf={out}", page.as_uri()],
                       check=True, capture_output=True, timeout=120)
    return out


if __name__ == "__main__":
    print(f"Wrote {build()}")
