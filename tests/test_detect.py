import gzip

import brotli
import pytest

from discord_cache_extractor import detect

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JS = b'"use strict";(this.webpackChunkdiscord_app=[]).push([["1"],{}]);'


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (PNG, "png"),
        (b"\xff\xd8\xff\xe0" + b"\x00" * 16, "jpg"),
        (b"GIF89a" + b"\x00" * 16, "gif"),
        (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "webp"),
        (b"\x00\x00\x00\x18ftypisom" + b"\x00" * 8, "mp4"),
        (b"\x00\x00\x00\x18ftypavif" + b"\x00" * 8, "avif"),
        (b"\x1a\x45\xdf\xa3" + b"\x00" * 32, "webm"),
        (b"OggS" + b"\x00" * 24 + b"OpusHead", "opus"),
        (b"wOF2" + b"\x00" * 16, "woff2"),
        (b"RIVE\x07\x00" + b"\x00" * 16, "riv"),
        (JS, "js"),
        (b'{"a": 1}', "json"),
        (b".button{color:red}", "css"),
        (b'<svg width="10"></svg>', "svg"),
    ],
)
def test_recognises_format(data: bytes, expected: str) -> None:
    assert detect.sniff(data) == expected


def test_reports_payload_of_compressed_body() -> None:
    assert detect.sniff(brotli.compress(JS)) == "js.br"
    assert detect.sniff(gzip.compress(JS)) == "js.gz"
    assert detect.sniff(gzip.compress(PNG)) == "png.gz"


def test_sniffs_from_a_truncated_prefix() -> None:
    """Only the head of a file is ever read, including for compressed bodies.

    Brotli emits whole meta-blocks, so a prefix has to be long enough to
    contain one - which any real cache entry comfortably is.
    """
    body = brotli.compress(JS * 5000)
    assert detect.sniff(body[:65536]) == "js.br"
    assert detect.sniff(gzip.compress(JS * 5000)[:4096]) == "js.gz"


def test_unidentified_content_gets_no_extension() -> None:
    # High-entropy data must not be mistaken for a brotli body: brotli has no
    # magic number, so only a recognisable payload counts as evidence.
    noise = bytes(range(256)) * 16
    assert detect.sniff(noise) == detect.UNKNOWN
    assert detect.sniff(b"") == detect.UNKNOWN
    assert detect.UNKNOWN == "", "an invented suffix would claim too much"


def test_categories_ignore_compression_suffix() -> None:
    assert detect.category_for("png") == "images"
    assert detect.category_for("js.br") == "code"
    assert detect.category_for("riv") == detect.OTHER_CATEGORY


def test_payload_extension() -> None:
    assert detect.payload_extension("js.br") == "js"
    assert detect.payload_extension("png") == "png"
    # A gzip body whose payload was unrecognisable is not itself a payload.
    assert detect.is_compressed("gz") is False
