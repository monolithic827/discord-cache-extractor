import gzip
from pathlib import Path

import pytest

from discord_cache_extractor import extract

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JS = b'"use strict";(this.webpackChunkdiscord_app=[]).push([["1"],{}]);'


@pytest.fixture
def cache(tmp_path: Path) -> Path:
    """A cache directory holding three entries and Chromium's own bookkeeping."""
    directory = tmp_path / "Cache_Data"
    directory.mkdir()
    (directory / "f_000001").write_bytes(PNG)
    (directory / "f_000002").write_bytes(gzip.compress(JS))
    (directory / "f_000003").write_bytes(bytes(range(256)) * 8)  # unidentifiable
    (directory / "index").write_bytes(b"\xc3\xca\x03\xc1" + b"\x00" * 32)
    (directory / "data_0").write_bytes(b"\xc3\xca\x04\xc1" + b"\x00" * 32)
    return directory


def test_scan_skips_cache_metadata(cache: Path) -> None:
    scan = extract.scan(cache)
    assert {entry.extension for entry in scan.entries} == {"png", "js.gz", ""}
    assert scan.skipped["cache metadata"] == 2


def test_write_copies_into_category_folders(cache: Path, tmp_path: Path) -> None:
    output = tmp_path / "out"
    scan = extract.scan(cache)

    assert extract.write(scan.entries, output) == []

    assert (output / "images" / "f_000001.png").read_bytes() == PNG
    assert (output / "code" / "f_000002.js.gz").exists()
    assert (output / "other" / "f_000003").exists(), "no invented extension"
    assert (cache / "f_000001").exists(), "the cache must be left untouched"


def test_write_can_move_and_decompress(cache: Path) -> None:
    scan = extract.scan(cache)

    assert extract.write(scan.entries, cache, move=True, decompress=True) == []

    assert (cache / "code" / "f_000002.js").read_bytes() == JS
    assert not (cache / "f_000002").exists()


def test_write_never_overwrites(cache: Path, tmp_path: Path) -> None:
    output = tmp_path / "out"
    scan = extract.scan(cache)
    extract.write(scan.entries, output)

    errors = extract.write(scan.entries, output)

    assert len(errors) == len(scan.entries)
    assert all("already exists" in message for message in errors)


def test_scan_skips_files_it_cannot_open(cache: Path, monkeypatch) -> None:
    """A live cache can hold files open, which must not abort the whole scan."""
    real_open = Path.open

    def refuse_one(self: Path, *args, **kwargs):
        if self.name == "f_000001":
            raise PermissionError("in use")
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", refuse_one)
    scan = extract.scan(cache)

    assert scan.skipped["unreadable"] == 1
    assert {entry.extension for entry in scan.entries} == {"js.gz", ""}


def test_write_reports_a_corrupt_body_without_stopping(
    cache: Path, tmp_path: Path
) -> None:
    """Corruption past the sniffed prefix only surfaces on full expansion."""
    body = gzip.compress(b"\n".join(b"var x%d = %d;" % (i, i) for i in range(20000)))
    (cache / "f_000004").write_bytes(body[:20000] + b"\xff" * 64 + body[20064:])
    scan = extract.scan(cache)
    assert any(entry.extension == "js.gz" for entry in scan.entries)

    errors = extract.write(scan.entries, tmp_path / "out", decompress=True)

    assert len(errors) == 1 and errors[0].startswith("f_000004:")
    assert (tmp_path / "out" / "images" / "f_000001.png").exists()


def test_unidentified_entry_stays_put_when_renaming_flat_in_place(
    cache: Path,
) -> None:
    """Its destination is its own path, which must be a no-op, not an error."""
    scan = extract.scan(cache)

    assert extract.write(scan.entries, cache, move=True, flat=True) == []

    assert (cache / "f_000003").exists()
    assert (cache / "f_000001.png").exists()
