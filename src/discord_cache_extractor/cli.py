"""Command line interface."""

import argparse
import sys
from collections import Counter
from pathlib import Path

from . import __version__, extract

_OUTPUT_SUFFIX = "_extracted"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="discord-cache-extractor",
        description="Identify the files in a Discord (Chromium) cache "
        "directory by content and write them out with the right extensions.",
    )
    parser.add_argument(
        "cache_dir",
        type=Path,
        metavar="CACHE_DIR",
        help="the cache directory to read, e.g. Discord/Cache/Cache_Data",
    )

    target = parser.add_mutually_exclusive_group()
    target.add_argument(
        "-o",
        "--output",
        type=Path,
        metavar="PATH",
        help=f"where to write the results (default: CACHE_DIR{_OUTPUT_SUFFIX}, "
        "next to the cache directory)",
    )
    target.add_argument(
        "--in-place",
        action="store_true",
        help="rename inside the cache directory instead of copying; this "
        "makes the cache unusable and the browser will rebuild it",
    )

    parser.add_argument(
        "-n",
        "--dry-run",
        action="store_true",
        help="report what would be written without touching the disk",
    )
    parser.add_argument(
        "--flat",
        action="store_true",
        help="write every file into one directory instead of sorting them "
        "into images/, video/, audio/, fonts/, code/ and other/",
    )
    parser.add_argument(
        "--decompress",
        action="store_true",
        help="expand gzip and brotli bodies, so that a file detected as "
        "js.br is written as plain .js",
    )
    parser.add_argument("--version", action="version", version=__version__)
    return parser


def main(argv: list[str] | None = None) -> int:
    # A path can hold characters the console encoding cannot represent, which
    # would otherwise abort the run when it is printed.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")

    parser = build_parser()
    args = parser.parse_args(argv)

    cache_dir = args.cache_dir.resolve()
    if not cache_dir.is_dir():
        parser.error(f"not a directory: {args.cache_dir}")

    output_dir = _output_dir(cache_dir, args.output, in_place=args.in_place)
    if output_dir.exists() and not output_dir.is_dir():
        parser.error(f"not a directory: {output_dir}")
    if not args.dry_run and not args.in_place and _has_contents(output_dir):
        parser.error(
            f"output directory is not empty: {output_dir}\n"
            "remove it or choose another one with --output"
        )

    if args.in_place and not args.dry_run:
        print(
            "warning: renaming in place makes this cache unusable; "
            "the browser will rebuild it on next launch",
            file=sys.stderr,
        )

    try:
        scan = extract.scan(cache_dir)
    except OSError as err:
        print(f"cannot read {cache_dir}: {err}", file=sys.stderr)
        return 1
    if not scan.entries:
        print(f"no cache entries found in {cache_dir}", file=sys.stderr)
        return 1

    _report(scan, output_dir, dry_run=args.dry_run, flat=args.flat)
    if args.dry_run:
        return 0

    errors = extract.write(
        scan.entries,
        output_dir,
        move=args.in_place,
        flat=args.flat,
        decompress=args.decompress,
    )
    if errors:
        print(f"\n{len(errors)} file(s) failed:", file=sys.stderr)
        for message in errors:
            print(f"  {message}", file=sys.stderr)
        return 1
    return 0


def _output_dir(cache_dir: Path, output: Path | None, *, in_place: bool) -> Path:
    if in_place:
        return cache_dir
    if output:
        return output.resolve()
    # Not with_name(), which rejects a root directory's empty name.
    return cache_dir.parent / (cache_dir.name + _OUTPUT_SUFFIX)


def _has_contents(path: Path) -> bool:
    return path.is_dir() and any(path.iterdir())


def _report(scan: extract.Scan, output_dir: Path, *, dry_run: bool, flat: bool) -> None:
    _print_counts(
        "extensions",
        Counter(_extension_label(entry.extension) for entry in scan.entries),
    )
    if not flat:
        _print_counts(
            "folders", Counter(f"{entry.category}/" for entry in scan.entries)
        )
    if scan.skipped:
        _print_counts("skipped", scan.skipped)

    verb = "would be written to" if dry_run else "->"
    print(f"{len(scan.entries)} files {verb} {output_dir}")


def _extension_label(extension: str) -> str:
    return f".{extension}" if extension else "(unidentified)"


def _print_counts(title: str, counts: Counter[str]) -> None:
    print(title)
    for name, count in sorted(counts.items(), key=lambda item: (-item[1], item[0])):
        print(f"{count:>7}  {name}")
    print()
