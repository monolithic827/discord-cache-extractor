"""Content-based type detection for cache entries.

Cache files carry no extension and no trustworthy name, so every decision here
is made from the bytes: magic numbers first, then - for compressed HTTP bodies
- the type of whatever is inside them.
"""

import re
import zlib
from typing import Final

import brotli

#: Used when the content cannot be identified: no extension at all, since any
#: suffix would claim more than is actually known about the file.
UNKNOWN: Final = ""

#: Suffixes appended to a compressed body's payload type, e.g. ``js.br``.
COMPRESSION_SUFFIXES: Final = ("br", "gz")

OTHER_CATEGORY: Final = "other"
_CATEGORIES: Final[dict[str, tuple[str, ...]]] = {
    "images": ("png", "jpg", "gif", "webp", "svg", "bmp", "ico", "avif", "heic"),
    "video": ("webm", "mp4", "mkv", "mov", "ogv", "avi"),
    "audio": ("mp3", "opus", "ogg", "m4a", "flac", "wav"),
    "fonts": ("woff2", "woff", "ttf", "otf"),
    "code": ("js", "json", "css", "html", "xml", "txt", "wasm"),
}
_CATEGORY_BY_EXT: Final = {
    ext: category for category, exts in _CATEGORIES.items() for ext in exts
}

_PAYLOAD_SAMPLE: Final = 64 * 1024
_TEXT_SAMPLE: Final = 4096
_MAX_NESTING: Final = 3


class DecompressionError(Exception):
    """A compressed body could not be expanded."""


def is_compressed(extension: str) -> bool:
    """Whether ``extension`` names a compressed body, e.g. ``js.br``."""
    payload, _, suffix = extension.rpartition(".")
    return bool(payload) and suffix in COMPRESSION_SUFFIXES


def payload_extension(extension: str) -> str:
    """Strip any compression suffix: ``js.br`` -> ``js``, ``png`` -> ``png``."""
    return extension.rpartition(".")[0] if is_compressed(extension) else extension


def category_for(extension: str) -> str:
    """Name of the folder ``extension`` belongs in."""
    return _CATEGORY_BY_EXT.get(payload_extension(extension), OTHER_CATEGORY)


def decompress(data: bytes, extension: str, limit: int = 0) -> bytes:
    """Expand a compressed body, stopping after ``limit`` bytes if non-zero.

    ``extension`` may be a full type such as ``js.br`` or a bare suffix such as
    ``br``. Truncated input yields however much was decodable, which is what
    makes it possible to sniff a large file from a short prefix.
    """
    _, _, suffix = extension.rpartition(".")
    try:
        match suffix:
            case "gz":
                # wbits=31 selects gzip framing rather than raw zlib.
                return zlib.decompressobj(wbits=31).decompress(data, limit)
            case "br":
                expanded = brotli.Decompressor().process(data)
                return expanded[:limit] if limit else expanded
    except (zlib.error, brotli.error) as err:
        raise DecompressionError(str(err)) from err
    raise DecompressionError(f"not a compressed body: {extension}")


# Order matters only where one signature is a prefix of another, which is not
# the case here.
_PREFIX_MAGIC: Final[tuple[tuple[bytes, str], ...]] = (
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff", "jpg"),
    (b"GIF8", "gif"),
    (b"BM", "bmp"),
    (b"\x00\x00\x01\x00", "ico"),
    (b"ID3", "mp3"),
    (b"fLaC", "flac"),
    (b"wOF2", "woff2"),
    (b"wOFF", "woff"),
    (b"OTTO", "otf"),
    (b"ttcf", "ttf"),
    (b"true", "ttf"),
    (b"\x00\x01\x00\x00", "ttf"),
    (b"\x00asm", "wasm"),
    (b"%PDF", "pdf"),
    (b"PK\x03\x04", "zip"),
    (b"\x28\xb5\x2f\xfd", "zst"),
    (b"RIVE", "riv"),  # Rive animation, as used by Discord for stickers
)

_RIFF_FORMS: Final = {b"WEBP": "webp", b"WAVE": "wav", b"AVI ": "avi"}

_ISOBMFF_BRANDS: Final = {
    b"M4A ": "m4a",
    b"M4B ": "m4a",
    b"qt  ": "mov",
    b"avif": "avif",
    b"avis": "avif",
    b"heic": "heic",
    b"heix": "heic",
    b"mif1": "heic",
}


def _sniff_container(data: bytes) -> str | None:
    """Formats whose real type sits past the first few bytes."""
    if data.startswith(b"RIFF"):
        return _RIFF_FORMS.get(data[8:12])
    if data[4:8] == b"ftyp":
        return _ISOBMFF_BRANDS.get(data[8:12], "mp4")
    if data.startswith(b"OggS"):
        head = data[:256]
        if b"OpusHead" in head:
            return "opus"
        return "ogv" if b"theora" in head else "ogg"
    if data.startswith(b"\x1a\x45\xdf\xa3"):  # EBML
        return "mkv" if b"matroska" in data[:256] else "webm"
    return None


def _sniff_mp3_frame(data: bytes) -> str | None:
    """An MPEG audio frame with no ID3 tag in front of it."""
    if data[0] == 0xFF and data[1] & 0xE6 == 0xE2:
        return "mp3"
    return None


_SVG_RE: Final = re.compile(r"<svg[\s>]", re.IGNORECASE)
_HTML_RE: Final = re.compile(r"<(!doctype html|html[\s>])", re.IGNORECASE)
_CSS_AT_RULE_RE: Final = re.compile(
    r"^(@(charset|import|media|font-face|keyframes)\b|:root\b)", re.IGNORECASE
)
_CSS_SELECTOR_RE: Final = re.compile(r"^(\.[-\w]+|#[-\w]+|\*|html|body)[\s,]*[,{]")
# U+FFFD, substituted by decode(errors="replace") for undecodable bytes.
_REPLACEMENT_CHAR: Final = chr(0xFFFD)
# Written with \s rather than a literal space: re.VERBOSE strips whitespace.
_JS_RE: Final = re.compile(
    r"""^["']use\s+strict["']|^[!(;]|^//|^/\*|webpackChunk
        |\b(function|const|let|var|return|import|export|typeof|require)\b|=>""",
    re.VERBOSE,
)


def _looks_textual(sample: bytes) -> bool:
    """Whether a sample decodes to mostly readable UTF-8 text."""
    text = sample.decode("utf-8", "replace")
    if not text:
        return False
    unreadable = sum(
        char == _REPLACEMENT_CHAR or (char < " " and char not in "\t\n\r")
        for char in text
    )
    return unreadable / len(text) < 0.05


def _sniff_text(data: bytes) -> str | None:
    sample = data[:_TEXT_SAMPLE]
    if not _looks_textual(sample):
        return None
    head = sample.decode("utf-8-sig", "replace").lstrip()
    if _SVG_RE.match(head) or (head.startswith("<?xml") and _SVG_RE.search(head)):
        return "svg"
    if _HTML_RE.match(head):
        return "html"
    if head.startswith("<?xml"):
        return "xml"
    if head[:1] in "{[":
        return "json"
    if _CSS_AT_RULE_RE.match(head) or _CSS_SELECTOR_RE.match(head):
        return "css"
    if _JS_RE.search(head):
        return "js"
    return "txt"


def sniff(data: bytes) -> str:
    """Return the extension for ``data``, e.g. ``png`` or ``js.br``.

    Returns :data:`UNKNOWN` when nothing matches, so that unidentifiable files
    keep their original name. ``data`` may be a prefix of a larger file; only
    the head is ever needed.
    """
    return _sniff(data, nesting=0)


def _sniff(data: bytes, nesting: int) -> str:
    if len(data) < 4:
        return UNKNOWN
    if extension := _sniff_container(data):
        return extension
    for magic, extension in _PREFIX_MAGIC:
        if data.startswith(magic):
            return extension

    # Gzip's magic number is reliable, so the wrapper is reported even when the
    # payload inside it turns out to be unrecognisable.
    if data[:2] == b"\x1f\x8b":
        payload = _sniff_payload(data, "gz", nesting)
        return "gz" if payload == UNKNOWN else f"{payload}.gz"

    if extension := _sniff_mp3_frame(data):
        return extension
    if extension := _sniff_text(data):
        return extension

    # Brotli last: it has no magic number, so a clean decode is the only
    # evidence available - and that is only believable when the payload is
    # itself recognisable. Anything else stays unidentified.
    payload = _sniff_payload(data, "br", nesting)
    return f"{payload}.br" if payload != UNKNOWN else UNKNOWN


def _sniff_payload(data: bytes, suffix: str, nesting: int) -> str:
    if nesting >= _MAX_NESTING:
        return UNKNOWN
    try:
        expanded = decompress(data, suffix, limit=_PAYLOAD_SAMPLE)
    except DecompressionError:
        return UNKNOWN
    return _sniff(expanded, nesting + 1) if expanded else UNKNOWN
