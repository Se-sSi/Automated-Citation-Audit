"""Read a PDF, list the works it cites, and write verified links for each one.

    python main.py papers/thesis.pdf

Settings and the API key come from config.toml, next to this file. The report is
written next to the PDF as <name>_citations.txt.

To use it as a library instead:

    from citation_audit import audit_pdf

    report = audit_pdf("papers/thesis.pdf")
"""

from __future__ import annotations

import argparse
import sys

from citation_audit import CitationAuditError, audit_pdf, config


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="main.py",
        description="Find every work a PDF cites and where to download each one.",
    )
    parser.add_argument("pdf", help="Path to the PDF.")
    parser.add_argument(
        "-o",
        "--output",
        default=None,
        help="Where to write the report. Default: next to the PDF.",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=None,
        help="Only read the first N pages. Default: the whole document.",
    )
    parser.add_argument(
        "-q", "--quiet", action="store_true", help="Only print the report path."
    )
    args = parser.parse_args(argv)

    try:
        settings = config.load()
        report = audit_pdf(
            args.pdf,
            settings=settings,
            output_path=args.output,
            max_pages=args.max_pages,
            progress=not args.quiet,
        )
    except CitationAuditError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
