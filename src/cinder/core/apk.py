"""Reads the package name and signers of an APK file.

This doesn't check the signature itself. Android does that when it installs the
file, and refuses it if the signing block was forged. What Cinder has to know is
whose signature Android will find, so every signer in every scheme counts.
"""

import hashlib
import struct
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

_BLOCK_MAGIC = b"APK Sig Block 42"
_SIGNATURE_SCHEMES = {
    0x7109871A: "v2",
    0xF05368C0: "v3",
    0x1B93AD61: "v3.1",
}
_MAX_BLOCK_BYTES = 16 * 1024 * 1024
_MAX_MANIFEST_BYTES = 8 * 1024 * 1024


class ApkError(Exception):
    """The file is not an APK that Cinder can check."""


@dataclass(frozen=True)
class Apk:
    path: Path
    package: str
    version: str
    signers: frozenset[str]  # SHA-256 of each certificate, in lower-case hex


def read_apk(path: Path) -> Apk:
    try:
        with zipfile.ZipFile(path) as archive:
            info = archive.getinfo("AndroidManifest.xml")
            if info.file_size > _MAX_MANIFEST_BYTES:
                raise ApkError(f"{path.name} has an oversized manifest")
            manifest = _manifest_attributes(archive.read(info))
        with path.open("rb") as file:
            signers = _signers(file)
    except KeyError as error:
        raise ApkError(f"{path.name} is not a single APK file") from error
    except (OSError, zipfile.BadZipFile) as error:
        raise ApkError(f"{path.name} is not an APK file") from error
    # RuntimeError covers a ZIP that is encrypted or needs a newer format.
    except (struct.error, zlib.error, LookupError, ValueError, RuntimeError) as error:
        raise ApkError(f"{path.name} is damaged") from error
    if not signers:
        raise ApkError(f"{path.name} has no modern Android signature")
    return Apk(
        path=path,
        package=manifest.get("package", ""),
        version=manifest.get("versionName", ""),
        signers=signers,
    )


class _Reader:
    """Reads the length-prefixed fields that signing blocks are made of."""

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.position = 0

    def __bool__(self) -> bool:
        return self.position < len(self.data)

    def take(self, length: int) -> bytes:
        end = self.position + length
        if length < 0 or end > len(self.data):
            raise ValueError("a field runs past the end")
        part = self.data[self.position : end]
        self.position = end
        return part

    def number(self, layout: str) -> int:
        return struct.unpack(layout, self.take(struct.calcsize(layout)))[0]

    def field(self) -> "_Reader":
        return _Reader(self.take(self.number("<I")))


def _signers(file: BinaryIO) -> frozenset[str]:
    directory = _central_directory_offset(file)
    if directory < 32:
        return frozenset()
    file.seek(directory - 24)
    footer = file.read(24)
    if footer[8:] != _BLOCK_MAGIC:
        return frozenset()
    size = struct.unpack("<Q", footer[:8])[0]
    if not 24 <= size <= min(_MAX_BLOCK_BYTES, directory - 8):
        raise ValueError("bad signing block size")
    file.seek(directory - size)
    pairs = _Reader(file.read(size - 24))

    found: set[str] = set()
    while pairs:
        pair = _Reader(pairs.take(pairs.number("<Q")))
        if pair.number("<I") in _SIGNATURE_SCHEMES:
            certificates = _certificates(pair)
            if not certificates:
                raise ValueError("a signature without a certificate")
            found |= certificates
    return frozenset(found)


def _certificates(scheme: _Reader) -> set[str]:
    found = set()
    signers = scheme.field()
    while signers:
        signed_data = signers.field().field()
        signed_data.field()  # digests
        certificates = signed_data.field()
        while certificates:
            certificate = certificates.take(certificates.number("<I"))
            found.add(hashlib.sha256(certificate).hexdigest())
    return found


def _central_directory_offset(file: BinaryIO) -> int:
    """Where the ZIP's index starts. The signing block is right before it."""
    file.seek(0, 2)
    size = file.tell()
    tail_size = min(size, 65535 + 22)
    file.seek(size - tail_size)
    tail = file.read(tail_size)
    for position in range(len(tail) - 22, -1, -1):
        if tail[position : position + 4] != b"PK\x05\x06":
            continue
        comment = struct.unpack_from("<H", tail, position + 20)[0]
        if position + 22 + comment == len(tail):
            return struct.unpack_from("<I", tail, position + 16)[0]
    raise ValueError("no end of central directory")


def _manifest_attributes(data: bytes) -> dict[str, str]:
    """The text attributes of <manifest>, from Android's binary XML."""
    kind, header, _ = struct.unpack_from("<HHI", data, 0)
    if kind != 0x0003:
        raise ValueError("not binary XML")
    position = header
    strings: list[str] = []
    while position < len(data):
        kind, header, size = struct.unpack_from("<HHI", data, position)
        if size < 8:
            raise ValueError("bad chunk size")
        if kind == 0x0001:
            strings = _string_pool(data[position : position + size])
        elif kind == 0x0102:  # the first element is <manifest>
            start, width, count = struct.unpack_from("<HHH", data, position + 24)
            attributes = {}
            for index in range(count):
                entry = position + 16 + start + index * width
                name, raw = struct.unpack_from("<iI", data, entry + 4)
                if raw != 0xFFFFFFFF:
                    attributes[strings[name]] = strings[raw]
            return attributes
        position += size
    raise ValueError("no <manifest>")


def _string_pool(chunk: bytes) -> list[str]:
    header = struct.unpack_from("<H", chunk, 2)[0]
    count, _, flags, start = struct.unpack_from("<IIII", chunk, 8)
    utf8 = bool(flags & 0x100)
    strings = []
    for index in range(count):
        offset = start + struct.unpack_from("<I", chunk, header + index * 4)[0]
        if utf8:
            offset += 2 if chunk[offset] & 0x80 else 1  # length in characters
            length = chunk[offset]
            offset += 1
            if length & 0x80:
                length = (length & 0x7F) << 8 | chunk[offset]
                offset += 1
            strings.append(chunk[offset : offset + length].decode("utf-8", "replace"))
        else:
            length = struct.unpack_from("<H", chunk, offset)[0]
            offset += 2
            if length & 0x8000:
                length = (length & 0x7FFF) << 16
                length |= struct.unpack_from("<H", chunk, offset)[0]
                offset += 2
            text = chunk[offset : offset + length * 2]
            strings.append(text.decode("utf-16-le", "replace"))
    return strings
