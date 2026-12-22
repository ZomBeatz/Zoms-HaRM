"""Release signatures, so Update now installs only what ZomBeatz Media released.

The release build (.github/workflows/build.yml) signs each release's SHA256SUMS.txt with ZomBeatz Media's
release key, kept as the HARM_SIGNING_KEY secret on GitHub (packaging/SIGNING.md). The signature,
SHA256SUMS.txt.minisig, is in minisign's format (Ed25519 over the file's BLAKE2b-512), so anyone can check a
download by hand:

    minisign -Vm SHA256SUMS.txt -p release-key.pub      (release-key.pub is in packaging/)

Update now checks it with the public key below before it trusts any checksum in the list. Changing a release
on GitHub isn't enough to get something else installed: it also takes the key, which only the build has.
"""

import base64
import hashlib
import os

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

# minisign public keys (packaging/release-key.pub), newest first. When the key changes, the old one stays
# here for a while, so a HaRM that's a few versions behind can still update.
PUBLIC_KEYS: tuple[str, ...] = (
    "RWReADAii+OwRDCM4qq6LZxRs85cyL9wGT/WI4SGsf9QVwTL84qrnKuS",  # 44B0E38B2230005E, made 2026-12-21
)

SECRET_PREFIX = "HARM-RELEASE-KEY-1:"  # what scripts/release-key.py makes; only it and the build read it
RAW = serialization.Encoding.Raw, serialization.PublicFormat.Raw


class SignatureError(Exception):
    pass


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def _public(text: str) -> tuple[bytes, Ed25519PublicKey]:
    raw = base64.b64decode(text.strip(), validate=True)
    if len(raw) != 42 or raw[:2] != b"Ed":
        raise ValueError("That isn't a minisign public key")
    return raw[2:10], Ed25519PublicKey.from_public_bytes(raw[10:])


def verify(data: bytes, signature: str, keys: tuple[str, ...] | None = None) -> str:
    """Check a .minisig signature of `data`. Returns its trusted comment; raises SignatureError."""
    keys = PUBLIC_KEYS if keys is None else keys
    lines = signature.splitlines()
    if len(lines) < 4 or not lines[0].startswith("untrusted comment:") or not lines[2].startswith("trusted comment: "):
        raise SignatureError("the signature file isn't in the expected format")
    try:
        raw = base64.b64decode(lines[1].strip(), validate=True)
        whole = base64.b64decode(lines[3].strip(), validate=True)
    except ValueError:
        raise SignatureError("the signature file isn't in the expected format") from None
    if len(raw) != 74 or raw[:2] != b"ED" or len(whole) != 64:
        raise SignatureError("the signature file isn't in the expected format")
    keynum, sig, trusted = raw[2:10], raw[10:], lines[2][len("trusted comment: "):]
    for k in keys:
        num, pub = _public(k)
        if num != keynum:
            continue
        try:
            pub.verify(sig, hashlib.blake2b(data, digest_size=64).digest())
            pub.verify(whole, sig + trusted.encode())  # the trusted comment is signed too
        except InvalidSignature:
            raise SignatureError("the signature doesn't match") from None
        return trusted
    raise SignatureError("it's signed with a key this HaRM doesn't know")


# ---------------------------------------------------------------- for scripts/release-key.py and the build

def new_key() -> tuple[str, str]:
    """A new release key: (the secret, for HARM_SIGNING_KEY; its minisign public key)."""
    keynum, key = os.urandom(8), Ed25519PrivateKey.generate()
    seed = key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    return SECRET_PREFIX + _b64(keynum + seed), _b64(b"Ed" + keynum + key.public_key().public_bytes(*RAW))


def _secret(text: str) -> tuple[bytes, Ed25519PrivateKey]:
    text = text.strip()
    if not text.startswith(SECRET_PREFIX):
        raise ValueError("That isn't a HaRM release key (it starts with " + SECRET_PREFIX + ")")
    raw = base64.b64decode(text[len(SECRET_PREFIX):], validate=True)
    if len(raw) != 40:
        raise ValueError("That HaRM release key is cut short")
    return raw[:8], Ed25519PrivateKey.from_private_bytes(raw[8:])


def public_of(secret: str) -> str:
    keynum, key = _secret(secret)
    return _b64(b"Ed" + keynum + key.public_key().public_bytes(*RAW))


def _key_id(keynum: bytes) -> str:
    return keynum[::-1].hex().upper()  # minisign prints the 8-byte key number as a little-endian hex number


def key_id(public: str) -> str:
    """How minisign names a key, like 4F1A0C2B9D3E5A77."""
    return _key_id(base64.b64decode(public)[2:10])


def sign(data: bytes, secret: str, trusted: str) -> str:
    """A .minisig signature of `data`, with `trusted` as its (signed) trusted comment."""
    if "\n" in trusted or "\r" in trusted:
        raise ValueError("The trusted comment is one line")
    keynum, key = _secret(secret)
    sig = key.sign(hashlib.blake2b(data, digest_size=64).digest())
    return (f"untrusted comment: signature from Zom's HaRM release key {_key_id(keynum)}\n"
            f"{_b64(b'ED' + keynum + sig)}\ntrusted comment: {trusted}\n{_b64(key.sign(sig + trusted.encode()))}\n")


def trusted_comment(version: str) -> str:
    """What the build puts in the signature's trusted comment, and Update now expects there."""
    return f"Zom's HaRM {version}, SHA256SUMS.txt"
