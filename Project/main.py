"""Read a PDF, list the works it cites, and write verified links for each one.

    python main.py papers/thesis.pdf

Set OPENAI_API_KEY first, or pass --api-key. The report is written next to the
PDF as <name>_citations.txt.

To use it as a library instead:

    from citation_audit import audit_pdf, DEFAULT_CITATION_PROMPT

    report = audit_pdf("papers/thesis.pdf", DEFAULT_CITATION_PROMPT, api_key)
"""

from __future__ import annotations

import argparse
import sys

from citation_audit import (
    DEFAULT_CITATION_PROMPT,
    CitationAuditError,
    audit_pdf,
    config,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="main.py",
        description="Find every work a PDF cites and where to download each one.",
    )
    parser.add_argument("pdf", help="Path to the PDF.")
    parser.add_argument(
        "-k",
        "--api-key",
        default=None,
        help=(
            "Model API key. Defaults to OPENAI_API_KEY, GEMINI_API_KEY or "
            "GOOGLE_API_KEY, or a .env file."
        ),
    )
    parser.add_argument(
        "-m",
        "--model",
        default=None,
        help=f"Model identifier. Default: {config.default_model()}.",
    )
    parser.add_argument("-o", "--output", default=None, help="Where to write the report.")
    parser.add_argument(
        "--max-pages", type=int, default=None, help="Only read the first N pages."
    )
    parser.add_argument(
        "-q", "--quiet", action="store_true", help="Only print the report path."
    )
    args = parser.parse_args(argv)

    try:
        api_key = args.api_key or config.api_key()
    except CitationAuditError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if not api_key:
        print(
            "error: no API key. Set one in .env, pass --api-key, or export "
            "OPENAI_API_KEY or GEMINI_API_KEY.",
            file=sys.stderr,
        )
        return 2

    try:
        report = audit_pdf(
            args.pdf,
            DEFAULT_CITATION_PROMPT,
            api_key,
            model=args.model,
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
