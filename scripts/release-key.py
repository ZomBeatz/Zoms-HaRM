#!/usr/bin/env python3
"""ZomBeatz Media's release key for Zom's HaRM (see packaging/SIGNING.md and harm/signing.py).

    scripts/release-key.py new [FILE]           make the key once (default ~/.config/zombeatz/harm-release.key)
                                               and write its public key to packaging/release-key.pub
    scripts/release-key.py sign FILE VERSION    the build: sign FILE with the key in $HARM_SIGNING_KEY,
                                               making FILE.minisig
    scripts/release-key.py verify FILE VERSION  check FILE.minisig with the public key built into HaRM

The key itself is never printed. Keep a copy somewhere safe (a password manager): without it, the next
release can't be signed, and everyone has to download that one by hand once.
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from harm import signing  # noqa: E402

PUB = ROOT / "packaging" / "release-key.pub"


def new(path: Path) -> int:
    if path.exists():
        print(f"{path} is already there, so nothing was made. Its public key: {signing.public_of(path.read_text())}")
        return 1
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    secret, public = signing.new_key()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(secret + "\n")
    PUB.write_text(f"untrusted comment: Zom's HaRM release key {signing.key_id(public)} (minisign public key)\n{public}\n")
    print(f"Made the release key: {path} (only you can read it)")
    print(f"Public key {signing.key_id(public)}: {public}")
    print(f"Wrote {PUB.relative_to(ROOT)}. Put the public key in PUBLIC_KEYS in harm/signing.py.")
    return 0


def sign(path: Path, version: str) -> int:
    secret = os.environ.get("HARM_SIGNING_KEY", "")
    if not secret.strip():
        print("::error::The HARM_SIGNING_KEY secret isn't set (see packaging/SIGNING.md), so the release isn't signed")
        return 1
    out = Path(str(path) + ".minisig")
    out.write_text(signing.sign(path.read_bytes(), secret, signing.trusted_comment(version)))
    print(f"Signed {path.name} with key {signing.key_id(signing.public_of(secret))}: {out.name}")
    return 0


def verify(path: Path, version: str) -> int:
    if not signing.PUBLIC_KEYS:
        print("::error::harm/signing.py has no public key")
        return 1
    try:
        trusted = signing.verify(path.read_bytes(), Path(str(path) + ".minisig").read_text())
    except (OSError, signing.SignatureError) as e:
        print(f"::error::{path.name}.minisig doesn't check out with the key built into HaRM: {e}")
        return 1
    if trusted != signing.trusted_comment(version):
        print(f"::error::The signature is for something else: {trusted}")
        return 1
    print(f"{path.name}.minisig checks out: {trusted}")
    return 0


def main(args: list[str]) -> int:
    if args[:1] == ["new"] and len(args) <= 2:
        return new(Path(args[1]).expanduser() if len(args) == 2 else Path.home() / ".config" / "zombeatz" / "harm-release.key")
    if args[:1] in (["sign"], ["verify"]) and len(args) == 3:
        return (sign if args[0] == "sign" else verify)(Path(args[1]), args[2])
    print(__doc__.strip())
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
