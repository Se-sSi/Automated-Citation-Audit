"""Command line entry point for the citation audit.

Library use:

    from citation_audit import audit_pdf

    report = audit_pdf("papers/thesis.pdf", prompt, api_key)

Command line use:

    python main.py papers/thesis.pdf --api-key sk-... --prompt "Find all citations"
"""

from __future__ import annotations

import argparse
import os
import sys

from citation_audit import DEFAULT_CITATION_PROMPT, CitationAuditError, audit_pdf


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="main.py",
        description=(
            "Read a PDF, ask a model to list the works it cites, then find verified "
            "links for each one and write the result to a text file."
        ),
    )
    parser.add_argument("pdf", help="Path to the PDF, relative or absolute.")
    parser.add_argument(
        "-k",
        "--api-key",
        default=os.environ.get("OPENAI_API_KEY"),
        help="Model API key. Defaults to the OPENAI_API_KEY environment variable.",
    )
    parser.add_argument(
        "-p",
        "--prompt",
        default=DEFAULT_CITATION_PROMPT,
        help="Instruction for the model. Defaults to the built-in citation prompt.",
    )
    parser.add_argument("-m", "--model", default=None, help="Model identifier.")
    parser.add_argument(
        "--base-url",
        default=None,
        help="Override for OpenAI-compatible endpoints, e.g. http://localhost:11434/v1",
    )
    parser.add_argument("-o", "--output", default=None, help="Where to write the report.")
    parser.add_argument(
        "--max-pages", type=int, default=None, help="Only read this many pages."
    )
    parser.add_argument(
        "--mailto",
        default=None,
        help="Contact email, which unlocks the Crossref polite pool.",
    )
    parser.add_argument(
        "--openalex-api-key",
        default=None,
        help="Optional OpenAlex key. Adds open-access PDF links.",
    )
    parser.add_argument(
        "--token-budget",
        type=int,
        default=None,
        help="Maximum tokens per model request.",
    )
    parser.add_argument(
        "--match-threshold",
        type=float,
        default=None,
        help="Confidence required before a link counts as verified.",
    )
    parser.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Suppress progress output.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if not args.api_key:
        print(
            "error: no API key. Pass --api-key or set OPENAI_API_KEY.",
            file=sys.stderr,
        )
        return 2

    try:
        report = audit_pdf(
            args.pdf,
            args.prompt,
            args.api_key,
            model=args.model,
            base_url=args.base_url,
            output_path=args.output,
            max_pages=args.max_pages,
            mailto=args.mailto,
            openalex_api_key=args.openalex_api_key,
            token_budget=args.token_budget,
            match_threshold=args.match_threshold,
            progress=not args.quiet,
        )
    except CitationAuditError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.quiet:
        print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())