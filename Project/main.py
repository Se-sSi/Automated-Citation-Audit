"""Audit the citations in one PDF.

Change PDF_FILE to the document you want to check, then run:

    python main.py

Everything else comes from config.toml.
"""

from __future__ import annotations

import sys

from citation_audit import CitationAuditError, audit_pdf

# Windows consoles default to a legacy encoding, which renders accented author names
# and paper titles as mojibake while the audit runs. The report file is always written
# as UTF-8 regardless of this.
for _stream in (sys.stdout, sys.stderr):
    _reconfigure = getattr(_stream, "reconfigure", None)
    if _reconfigure is not None:
        _reconfigure(encoding="utf-8", errors="replace")

# The PDF to audit, as a path relative to the folder this is run from. Forward slashes
# so one value works on Windows, macOS and Linux alike; Windows accepts them too, and a
# backslash here would be an invalid escape sequence rather than a path separator.
PDF_FILE = "Example material/Example papers/example-manuscript-1.pdf"

# Where to write the report, also relative to the folder this is run from.
# Leave empty to fall back to [output] path in config.toml, which itself falls back
# to writing the report next to the PDF. Missing folders are created automatically.
# The name is used exactly as written, so include the .txt extension.
OUTPUT_FILE = "Example material/Example papers output/output.txt"

# Print extra detail while the audit runs: the model priority order from config.toml,
# which model answered each chunk, and every model switch with its reason. The report
# always records any switch, so this affects the console output only.
DEBUG = True


def main() -> None:
    """Audit PDF_FILE and print where the report was written."""
    try:
        report = audit_pdf(
            PDF_FILE, output_path=OUTPUT_FILE or None, progress=True, debug=DEBUG
        )
    except CitationAuditError as exc:
        sys.exit(f"error: {exc}")
    print(f"\nReport written to: {report}")


if __name__ == "__main__":
    main()
