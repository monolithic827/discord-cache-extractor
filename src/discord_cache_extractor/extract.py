"""Scanning a cache directory and writing out the renamed entries."""

import shutil
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from . import detect

# Chromium's block-file database rather than cached responses; renaming these
# corrupts the cache.
_METADATA_NAMES: frozenset[str] = frozenset({"index", "the-real-index", "journal"})
_METADATA_PREFIXES: tuple[str, ...] = ("data_", "todelete_")
_BLOCKFILE_MAGIC = b"\xc3\xca"  # then a version byte, then 0xc1

# Enough to cover every magic number and to expand a useful prefix of a
# compressed body, without reading whole multi-megabyte videos.
_SNIFF_BYTES = 256 * 1024


@dataclass(frozen=True, slots=True)
class Entry:
    source: Path
    extension: str

    @property
    def category(self) -> str:
        return detect.category_for(self.extension)


@dataclass(frozen=True, slots=True)
class Scan:
    entries: list[Entry] = field(default_factory=list)
    #: Reason -> number of files left untouched.
    skipped: Counter[str] = field(default_factory=Counter)


def scan(cache_dir: Path) -> Scan:
    """Identify every cache entry in ``cache_dir`` (non-recursively)."""
    result = Scan()
    for path in sorted(cache_dir.iterdir()):
        if not path.is_file():
            continue
        try:
            with path.open("rb") as handle:
                head = handle.read(_SNIFF_BYTES)
        except OSError:
            # Browsers keep parts of a live cache open, so this is expected.
            result.skipped["unreadable"] += 1
            continue
        if _is_cache_metadata(path.name, head):
            result.skipped["cache metadata"] += 1
        elif path.suffix:
            result.skipped["already has an extension"] += 1
        else:
            result.entries.append(Entry(path, detect.sniff(head)))
    return result


def _is_cache_metadata(name: str, head: bytes) -> bool:
    if name in _METADATA_NAMES or name.startswith(_METADATA_PREFIXES):
        return True
    return head[:2] == _BLOCKFILE_MAGIC and head[3:4] == b"\xc1"


def destination(
    entry: Entry,
    output_dir: Path,
    *,
    flat: bool = False,
    decompress: bool = False,
) -> Path:
    """Where ``entry`` ends up under ``output_dir``.

    Unidentified entries keep their original name, so the destination can be
    the source itself when renaming in place without category folders.
    """
    extension = entry.extension
    if decompress and detect.is_compressed(extension):
        extension = detect.payload_extension(extension)
    folder = output_dir if flat else output_dir / entry.category
    name = f"{entry.source.name}.{extension}" if extension else entry.source.name
    return folder / name


def write(
    entries: list[Entry],
    output_dir: Path,
    *,
    move: bool = False,
    flat: bool = False,
    decompress: bool = False,
) -> list[str]:
    """Copy (or move) entries to ``output_dir``, returning any error messages.

    Existing files are never overwritten, and a source file is only removed
    once its replacement has been written.
    """
    errors = []
    for entry in entries:
        target = destination(entry, output_dir, flat=flat, decompress=decompress)
        if target == entry.source:
            continue  # an unidentified entry already has the name it should
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                raise FileExistsError(f"{target} already exists")
            _transfer(entry, target, move=move, decompress=decompress)
        except (OSError, detect.DecompressionError) as err:
            errors.append(f"{entry.source.name}: {err}")
    return errors


def _transfer(entry: Entry, target: Path, *, move: bool, decompress: bool) -> None:
    if decompress and detect.is_compressed(entry.extension):
        expanded = detect.decompress(entry.source.read_bytes(), entry.extension)
        target.write_bytes(expanded)
        if move:
            entry.source.unlink()
    elif move:
        entry.source.rename(target)
    else:
        shutil.copy2(entry.source, target)
