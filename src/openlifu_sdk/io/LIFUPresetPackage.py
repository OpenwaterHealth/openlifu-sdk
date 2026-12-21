# SPDX-License-Identifier: Apache-2.0
"""Signed preset packages (``PRS1``) for a board's preset flash page.

Presets live in their own flash page above the application slot, not in the
firmware image, so one firmware release serves bare-metal, research and
clinical units and a preset change needs no firmware rebuild. The page holds
one package:

    0x000  PRS1 header, the SFU1 header layout (320 bytes):
             magic "PRS1", protocol 1, FwVersion 0,
             FwSize = PartialFwSize = body size,
             FwTag = PartialFwTag = SHA-256 of the body,
             InitVector zero,
             Reserved = diathermy commit SHA (20 bytes) + context byte + 7 zeros,
           then the ECDSA P-256 signature of those 128 bytes (raw R||S), the
           image-state bytes (0xFF) and the fingerprint (0x00)
    0x140  body: the preset records (console: PRESET_HV_RECORD v2, back to back)

It is signed with the same key as the firmware for that board and domain
(research: the firmware repo's FW_SIGNING_KEY; clinical: the Cloud KMS key).
The magic is inside the signed bytes, so a preset header never passes as a
firmware header or the reverse. The bootloader (open-lifu-console-bl >=
1.1.0-rc.2) verifies the header before it lets page 61 be erased or written
over DFU, and the body's SHA-256 when the download completes.
"""

from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass
from typing import Iterable

from openlifu_sdk.io import LIFUCrypto
from openlifu_sdk.io.LIFUCrypto import (
    HEADER_AUTH_LEN, HEADER_FP_LEN, HEADER_SIGN_LEN, HEADER_STATE_LEN,
    HEADER_TOTAL_LEN, LIFUCryptoError, SigningKeys, _AUTH_STRUCT,
)

PRESET_MAGIC = b"PRS1"
PRESET_PROTOCOL = 1
PRESET_BODY_OFFSET = HEADER_TOTAL_LEN        # 0x140

#: Console preset page (open-lifu-console-bl memory_map.h MEM_PRESET_*).
CONSOLE_PRESET_BASE = 0x0801E800
CONSOLE_PRESET_SIZE = 0x800

#: Transmitter preset slots (open-lifu-transmitter-bl / openlifu-transmitter-fw
#: memory_map.h): 15 slots of 4 KB, pages 96-125, each one PRS1 header + one
#: preset blob.
TX_PRESET_BASE = 0x08030000
TX_PRESET_SLOT_SIZE = 0x1000
TX_PRESET_SLOTS = 15


def tx_preset_slot_address(slot: int) -> int:
    """Flash address of transmitter preset slot *slot* (0-based)."""
    if not 0 <= slot < TX_PRESET_SLOTS:
        raise ValueError(f"Transmitter preset slot must be 0..{TX_PRESET_SLOTS - 1}, got {slot}")
    return TX_PRESET_BASE + slot * TX_PRESET_SLOT_SIZE

#: The context byte: which released preset set the body is. The values are
#: unchanged from the first packages (1 was then named "fda", 2 "test").
PRESET_CONTEXTS = {"clinical": 1, "research": 2}
_CONTEXT_NAMES = {v: k for k, v in PRESET_CONTEXTS.items()}

_SHA_LEN = 20                                 # git commit SHA-1, as bytes


@dataclass(frozen=True)
class PresetHeader:
    """A parsed PRS1 header: what a device's preset page reports
    (HVController.get_preset_info) without its body."""

    header: bytes          # the 320-byte PRS1 header
    body_size: int
    body_sha256: bytes     # FwTag
    diathermy_sha: str     # 40 hex characters
    context: str           # "clinical" / "research", or "unknown(<n>)"

    def signed_by(self, public_key) -> bool:
        """True if the header's signature verifies with *public_key*
        (anything LIFUCrypto.load_public_key takes). The signature covers the
        body's hash, so this says who signed the whole preset set."""
        key = LIFUCrypto.load_public_key(public_key)
        return LIFUCrypto.verify_header_signature(
            self.header[:HEADER_AUTH_LEN + HEADER_SIGN_LEN], key)

    def domain(self, board: str):
        """Which of *board*'s trusted keys signed this preset set, as
        ``OWComponent.firmware_domain`` reports it for firmware:
        ``FirmwareDomain.CLINICAL`` or ``RESEARCH``, else ``UNKNOWN`` (an
        unsigned slot header, another key).

        Raises:
            ValueError: Unknown board.
        """
        from openlifu_sdk.io.component import FirmwareDomain

        for domain in (FirmwareDomain.CLINICAL, FirmwareDomain.RESEARCH):
            if self.signed_by(LIFUCrypto.trusted_public_key(board, domain.value)):
                return domain
        return FirmwareDomain.UNKNOWN


@dataclass(frozen=True)
class PresetPackage:
    """A parsed preset package. Parsing does not check the signature."""

    header: bytes          # the 320-byte PRS1 header
    body: bytes            # the preset records
    diathermy_sha: str     # 40 hex characters
    context: str           # "clinical" / "research", or "unknown(<n>)"
    body_sha256: bytes     # FwTag from the header

    @property
    def body_ok(self) -> bool:
        """The body's SHA-256 matches the header."""
        return hashlib.sha256(self.body).digest() == self.body_sha256


def console_preset_body(machine_configs: Iterable[dict]) -> bytes:
    """The console preset page body for a released preset set: one
    PRESET_HV_RECORD v2 per preset, back to back, in the order the host
    indexes them (the same records the firmware used to link in)."""
    from openlifu_sdk.io.LIFUTXPresets import console_preset_record

    return b"".join(console_preset_record(mc, version=2) for mc in machine_configs)


def build_preset_package(body: bytes, *, diathermy_sha: str, context: str,
                         keys: SigningKeys | None,
                         page_size: int = CONSOLE_PRESET_SIZE) -> bytes:
    """Sign *body* (the preset records) into a preset package.

    Args:
        body: The preset records.
        diathermy_sha: The diathermy application commit the presets come from
            (40 hex characters).
        context: ``"clinical"`` or ``"research"``.
        keys: Keys holding the private key for the board and domain, or a
            :class:`LIFUCrypto.KmsSigner` (the clinical key). ``None`` writes
            a zero signature and keeps the commit and context: research and
            bare-metal firmware store it (they check integrity, not the
            signature), the bootloader never. Its
            :meth:`PresetHeader.domain` is ``UNKNOWN``.
        page_size: The preset page size; the package must fit it.

    Raises:
        ValueError: Empty or oversized body, bad SHA or context.
        LIFUCryptoError: No private key.
    """
    if not body:
        raise ValueError("A preset package needs at least one record")
    if PRESET_BODY_OFFSET + len(body) > page_size:
        raise ValueError(f"Preset body is {len(body)} bytes; the page holds "
                         f"{page_size - PRESET_BODY_OFFSET}")
    if context not in PRESET_CONTEXTS:
        raise ValueError(f"Unknown preset context {context!r}; expected one of "
                         f"{sorted(PRESET_CONTEXTS)}")
    try:
        sha = bytes.fromhex(diathermy_sha)
    except ValueError:
        sha = b""
    if len(sha) != _SHA_LEN:
        raise ValueError(f"diathermy_sha must be a 40-character commit SHA, "
                         f"got {diathermy_sha!r}")

    tag = hashlib.sha256(body).digest()
    reserved = sha + bytes([PRESET_CONTEXTS[context]]) + bytes(28 - _SHA_LEN - 1)
    auth = struct.pack(_AUTH_STRUCT, PRESET_MAGIC, PRESET_PROTOCOL, 0, len(body),
                       0, len(body), tag, tag, bytes(16), reserved)
    signature = bytes(HEADER_SIGN_LEN) if keys is None else LIFUCrypto.sign_auth_header(auth, keys)
    header = auth + signature + b"\xFF" * HEADER_STATE_LEN + b"\x00" * HEADER_FP_LEN
    return header + body


def tx_slot_image(blob: bytes, *, keys: SigningKeys | None = None,
                  diathermy_sha: str | None = None, context: str | None = None) -> bytes:
    """The image of one transmitter preset slot for *blob*: a PRS1 header,
    then the blob.

    With *diathermy_sha* and *context* the header is :func:`build_tx_preset`'s:
    signed with *keys* (what a released preset is, and what the bootloader
    takes), or with a zero signature if *keys* is ``None``. With neither, the
    header carries the blob's size and hash and a zero signature, context and
    commit. A research or bare-metal image stores either unsigned header (it
    checks integrity, not the signature), the bootloader never.

    Raises:
        ValueError: The blob does not fit a slot.
    """
    if keys is not None or diathermy_sha is not None or context is not None:
        return build_tx_preset(blob, diathermy_sha=diathermy_sha, context=context, keys=keys)
    if not blob:
        raise ValueError("A preset slot needs a blob")
    if PRESET_BODY_OFFSET + len(blob) > TX_PRESET_SLOT_SIZE:
        raise ValueError(f"Preset blob is {len(blob)} bytes; a slot holds "
                         f"{TX_PRESET_SLOT_SIZE - PRESET_BODY_OFFSET}")
    tag = hashlib.sha256(blob).digest()
    auth = struct.pack(_AUTH_STRUCT, PRESET_MAGIC, PRESET_PROTOCOL, 0, len(blob),
                       0, len(blob), tag, tag, bytes(16), bytes(28))
    header = auth + bytes(HEADER_SIGN_LEN) + b"\xFF" * HEADER_STATE_LEN + b"\x00" * HEADER_FP_LEN
    return header + blob


def build_tx_preset(blob: bytes, *, diathermy_sha: str, context: str,
                    keys: SigningKeys | None) -> bytes:
    """Sign one transmitter preset blob (``LIFUTXPresets.preset_blob``) into
    the image of one 4 KB preset slot: the PRS1 header, then the blob.
    ``keys=None`` writes a zero signature (see :func:`build_preset_package`).

    Raises:
        ValueError: The blob does not fit a slot, or a bad SHA or context.
        LIFUCryptoError: No private key.
    """
    return build_preset_package(blob, diathermy_sha=diathermy_sha, context=context,
                                keys=keys, page_size=TX_PRESET_SLOT_SIZE)


def parse_preset_header(data: bytes) -> PresetHeader:
    """Parse the PRS1 header at the start of *data* (a header, a package or
    a page dump). Does not check the signature.

    Raises:
        LIFUCryptoError: Not a PRS1 header, or malformed.
    """
    if len(data) < PRESET_BODY_OFFSET:
        raise LIFUCryptoError(f"Preset package shorter than its header ({len(data)} bytes)")
    (magic, protocol, _version, size, _poff, psize, tag, ptag, _iv,
     reserved) = struct.unpack_from(_AUTH_STRUCT, data, 0)
    if magic != PRESET_MAGIC:
        raise LIFUCryptoError(f"Not a preset package (magic {magic!r})")
    if protocol != PRESET_PROTOCOL or psize != size or ptag != tag or size == 0:
        raise LIFUCryptoError("Malformed preset package header")
    ctx = reserved[_SHA_LEN]
    return PresetHeader(header=bytes(data[:PRESET_BODY_OFFSET]), body_size=size,
                        body_sha256=tag, diathermy_sha=reserved[:_SHA_LEN].hex(),
                        context=_CONTEXT_NAMES.get(ctx, f"unknown({ctx})"))


def parse_preset_package(data: bytes) -> PresetPackage:
    """Split a preset package (or a dump of the preset page) into its parts.
    Bytes past the body (erased flash in a page dump) are ignored.

    Raises:
        LIFUCryptoError: Not a preset package, or truncated.
    """
    hdr = parse_preset_header(data)
    if len(data) < PRESET_BODY_OFFSET + hdr.body_size:
        raise LIFUCryptoError(f"Preset package truncated: body is {hdr.body_size} bytes, "
                              f"{len(data) - PRESET_BODY_OFFSET} present")
    return PresetPackage(
        header=hdr.header,
        body=bytes(data[PRESET_BODY_OFFSET:PRESET_BODY_OFFSET + hdr.body_size]),
        diathermy_sha=hdr.diathermy_sha,
        context=hdr.context,
        body_sha256=hdr.body_sha256,
    )


def verify_preset_package(data: bytes, public_key) -> bool:
    """True if *data* is a preset package signed by the private key matching
    *public_key* and its body matches the signed hash: what the bootloader
    checks before and after writing the preset page.

    Args:
        data: The package (or a dump of the preset page).
        public_key: Anything :func:`LIFUCrypto.load_public_key` takes.

    Raises:
        LIFUCryptoError: Not a preset package, or the key cannot be loaded.
    """
    pkg = parse_preset_package(data)
    key = LIFUCrypto.load_public_key(public_key)
    return pkg.body_ok and LIFUCrypto.verify_header_signature(
        pkg.header[:HEADER_AUTH_LEN + HEADER_SIGN_LEN], key)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    """Build or verify a signed preset package:

        python -m openlifu_sdk.io.LIFUPresetPackage build --board console|transmitter
            --body BODY.bin --diathermy-sha SHA --context clinical|research
            (--keys DIR | --kms-key VERSION | --unsigned) --output PACKAGE.bin
        python -m openlifu_sdk.io.LIFUPresetPackage verify PACKAGE.bin --public-key PEM

    *BODY* is the console's preset records (:func:`console_preset_body`) or
    one transmitter preset blob (``LIFUTXPresets.preset_blob``): a console
    package fills the preset page, a transmitter one a preset slot.
    """
    import argparse

    parser = argparse.ArgumentParser(prog="python -m openlifu_sdk.io.LIFUPresetPackage",
                                     description="Build or verify a signed preset package.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_build = sub.add_parser("build", help="Sign a preset body into a package")
    p_build.add_argument("--board", required=True, choices=("console", "transmitter"))
    p_build.add_argument("--body", required=True, help="The preset records or blob (.bin)")
    p_build.add_argument("--diathermy-sha", required=True, help="Diathermy commit (40 hex)")
    p_build.add_argument("--context", required=True, choices=sorted(PRESET_CONTEXTS))
    signer_group = p_build.add_mutually_exclusive_group(required=True)
    signer_group.add_argument("--keys", help="Keys directory (ecdsa_private.pem)")
    signer_group.add_argument("--kms-key", help="Cloud KMS key version (the clinical key)")
    signer_group.add_argument("--unsigned", action="store_true",
                              help="Zero signature: research or bare-metal firmware only")
    p_build.add_argument("--output", required=True)
    p_verify = sub.add_parser("verify", help="Check a package's body and signature")
    p_verify.add_argument("package")
    p_verify.add_argument("--public-key", required=True, help="Public key PEM file")

    args = parser.parse_args(argv)
    try:
        if args.cmd == "build":
            from pathlib import Path

            signer = (None if args.unsigned
                      else LIFUCrypto.KmsSigner(args.kms_key) if args.kms_key
                      else LIFUCrypto.SigningKeys.from_directory(args.keys))
            body = Path(args.body).read_bytes()
            page = TX_PRESET_SLOT_SIZE if args.board == "transmitter" else CONSOLE_PRESET_SIZE
            data = build_preset_package(body, diathermy_sha=args.diathermy_sha,
                                        context=args.context, keys=signer, page_size=page)
            Path(args.output).write_bytes(data)
            print(f"Preset package written: {args.output} ({len(data)} bytes, "
                  f"{args.board}, context {args.context}, diathermy {args.diathermy_sha})")
            print("Unsigned (zero signature)" if signer is None else
                  f"Signer key: sha256:{LIFUCrypto.public_key_fingerprint(signer.public_key)}")
            return 0
        with open(args.package, "rb") as f:
            data = f.read()
        ok = verify_preset_package(data, args.public_key)
        pkg = parse_preset_package(data)
        print(f"Context {pkg.context}, diathermy {pkg.diathermy_sha}, body {len(pkg.body)} bytes: "
              f"{'VERIFIED' if ok else 'NOT VERIFIED'}")
        return 0 if ok else 1
    except (LIFUCryptoError, ValueError, OSError) as e:
        print(f"ERROR: {e}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
