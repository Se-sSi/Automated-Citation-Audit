"""Audit the citations in one PDF.

Change PDF_FILE to the document you want to check, then run:

    python main.py

Everything else comes from config.toml.
"""

from __future__ import annotations

import sys

from citation_audit import CitationAuditError, audit_pdf

# Windows consoles default to a legacy encoding, which turns accented author names
# and paper titles into mojibake while the audit runs. The report file is always
# written as UTF-8 regardless.
for _stream in (sys.stdout, sys.stderr):
    _reconfigure = getattr(_stream, "reconfigure", None)
    if _reconfigure is not None:
        _reconfigure(encoding="utf-8", errors="replace")

# The PDF to audit, as a path relative to the folder you run this from.
PDF_FILE = "example-manuscript-1.pdf"

# Extra detail while the audit runs: the model priority order from config.toml,
# which model answered each chunk, and every model switch with the reason for it.
# The report itself always records any switch, so this only affects the console.
DEBUG = True


def main() -> None:
    """Audit PDF_FILE and print where the report was written."""
    try:
        report = audit_pdf(PDF_FILE, progress=True, debug=DEBUG)
    except CitationAuditError as exc:
        sys.exit(f"error: {exc}")
    print(f"\nReport written to: {report}")


if __name__ == "__main__":
    main()
