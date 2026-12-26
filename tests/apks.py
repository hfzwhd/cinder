"""Builds small APK-like files, signed only as far as Cinder looks."""

import hashlib
import struct
import zipfile

GOOGLE = b"pretend Google certificate"
ATTACKER = b"pretend attacker certificate"
V2, V3, V31 = 0x7109871A, 0xF05368C0, 0x1B93AD61


def fingerprint(certificate):
    return hashlib.sha256(certificate).hexdigest()


def field(data):
    return struct.pack("<I", len(data)) + data


def manifest(attributes, utf8=False):
    strings = ["manifest", *attributes, *attributes.values()]
    offsets, pool = b"", b""
    for text in strings:
        offsets += struct.pack("<I", len(pool))
        if utf8:
            pool += bytes([len(text), len(text)]) + text.encode() + b"\0"
        else:
            pool += struct.pack("<H", len(text)) + text.encode("utf-16-le") + b"\0\0"
    pool += b"\0" * (-len(pool) % 4)
    start = 28 + len(offsets)
    flags = 0x100 if utf8 else 0
    body = struct.pack("<IIIII", len(strings), 0, flags, start, 0) + offsets + pool
    string_pool = struct.pack("<HHI", 1, 28, 8 + len(body)) + body
    rows = b"".join(
        struct.pack("<iiIHBBI", -1, 1 + i, 1 + len(attributes) + i, 8, 0, 3, 0)
        for i in range(len(attributes))
    )
    element = struct.pack("<iiiiHHHHHH", 1, -1, -1, 0, 20, 20, len(attributes), 0, 0, 0)
    size = 8 + len(element) + len(rows)
    start_element = struct.pack("<HHI", 0x102, 16, size) + element + rows
    size = 8 + len(string_pool) + len(start_element)
    return struct.pack("<HHI", 3, 8, size) + string_pool + start_element


def signature(certificate):
    signed_data = field(b"") + field(field(certificate)) + field(b"")
    signer = field(signed_data) + field(b"") + field(b"")
    return field(field(signer))


def write_apk(path, package, schemes=((V2, GOOGLE),), utf8=False):
    with zipfile.ZipFile(path, "w") as archive:
        attributes = {"package": package, "versionName": "9.1"}
        archive.writestr("AndroidManifest.xml", manifest(attributes, utf8))
    if not schemes:
        return path
    data = path.read_bytes()
    directory = struct.unpack("<I", data[-6:-2])[0]
    pairs = b""
    for scheme, certificate in schemes:
        value = struct.pack("<I", scheme) + signature(certificate)
        pairs += struct.pack("<Q", len(value)) + value
    size = struct.pack("<Q", len(pairs) + 24)
    block = size + pairs + size + b"APK Sig Block 42"
    end = data[directory:-6] + struct.pack("<I", directory + len(block)) + data[-2:]
    path.write_bytes(data[:directory] + block + end)
    return path
