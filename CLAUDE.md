# CLAUDE.md

This file provides guidance to AI coding agents when working with code in this repository.

## Commands

```sh
uv run pytest                                          # all tests
uv run pytest tests/test_detect.py::test_recognises_format   # one test
uv run pytest -k truncated                             # by name

uvx ruff check .                                       # lint (ruff is not a project dependency)
uvx ruff format .                                      # format

uv run discord-cache-extractor CACHE_DIR --dry-run     # run without writing
uv build                                               # wheel + sdist
```

A local `Cache_Data/` directory may be present: a real, gitignored Discord cache
used for manual verification. It is not a fixture and will not exist in a fresh
clone.

## Architecture

Three modules with a one-way dependency chain: `cli` -> `extract` -> `detect`.

- `detect.py` is pure functions over `bytes`, with no filesystem access. That is
  what makes it directly testable; keep it that way.
- `extract.py` owns all disk I/O.
- `cli.py` owns argument parsing and report printing.

### The extension string is the central data type

A detected type is a string such as `png` or `js.br`, where a compression suffix
is appended to the payload type. `is_compressed`, `payload_extension` and
`category_for` all understand that suffix, so a `js.br` still files under `code/`.

`UNKNOWN` is the empty string, not a placeholder like `bin`. An unidentified file
therefore has nothing appended and keeps its original name. Code that builds a
filename must handle the empty case rather than blindly inserting a dot.

### Detection order in `_sniff` is load-bearing

Containers, then prefix magic, then gzip, then MP3 frame sync, then text, and
**brotli last**. Brotli has no magic number, so a clean decode is the only
available evidence, and it is believed only when the decompressed payload is
itself recognisable. Moving that branch earlier would let it claim arbitrary
high-entropy data. Gzip is deliberately asymmetric: its magic *is* reliable, so
the wrapper is reported as `gz` even when the payload inside is unrecognisable.

### Everything operates on a prefix

`scan()` reads only the first 256 KiB of each file (`_SNIFF_BYTES`), so
decompression must tolerate truncated input. Brotli emits whole meta-blocks of
roughly 32 KiB, so a prefix has to contain at least one before anything can be
sniffed from it. Synthetic test payloads that are too small decode to nothing and
look like a detection bug; see `test_sniffs_from_a_truncated_prefix`.

### A destination can equal its source

With `--in-place --flat`, an unidentified entry's destination is its own path.
`write()` treats that as a no-op. Any change to naming or to flat mode must
preserve it, or every unidentified file becomes a `FileExistsError`.

### Cache metadata is never touched

`index`, `data_N`, `the-real-index`, `journal` and `todelete_*` are Chromium's
block-file database, not cached responses; renaming them corrupts the cache. They
are excluded both by name and by the `\xc3\xca..\xc1` blockfile magic.

`extract.write(move=True)` is reached only via `--in-place`, so `rename()` always
stays within one directory and never crosses a filesystem boundary.

## Conventions

Markdown files and all code comments and docstrings are ASCII only; use `-`
rather than an em dash. Non-ASCII belongs in code only where it is functionally
required, and prefer an explicit form over an invisible literal: `chr(0xFFFD)`
for the replacement character, `decode("utf-8-sig")` to drop a BOM.

Comments explain why something is the way it is. Anything inferrable from the
code itself has been deliberately removed.

## Verifying detection changes

There is no fixture corpus, so detection work is validated against a real cache:

- Compare every result against `file(1)` and expect zero mismatches.
- Round-trip `--decompress` output against `gzip.decompress` / `brotli.decompress`
  and expect byte-identical results.
- Confirm copy mode leaves the source cache byte-identical, and that in-place mode
  preserves the total file count.
