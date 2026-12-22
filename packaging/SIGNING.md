# Release signing

Every release's `SHA256SUMS.txt` is signed with ZomBeatz Media's release key. **Update now** in HaRM installs a file only when its checksum is in that list and the list's signature checks out with the public key built into HaRM (`harm/signing.py`). Changing a release on GitHub isn't enough to get something else installed: that would also take the key, and only the release build has it.

The list also covers `source-commit.txt`, which names the exact commit the release was built from. The control panel moves a copy run from its source (a git folder) to that commit and no other.

The signature is `SHA256SUMS.txt.minisig`, in [minisign](https://jedisct1.github.io/minisign/)'s format, so anyone can check a download by hand.

## Checking a download by hand

Download `SHA256SUMS.txt`, `SHA256SUMS.txt.minisig` and the file you want from the release page, plus [`release-key.pub`](release-key.pub) from here. Then:

```bash
minisign -Vm SHA256SUMS.txt -p release-key.pub
sha256sum --ignore-missing -c SHA256SUMS.txt
```

The first line says `Signature and comment signature verified` and shows `Zom's HaRM <version>, SHA256SUMS.txt`. The second says `OK` for your file. The key is `44B0E38B2230005E`:

```
RWReADAii+OwRDCM4qq6LZxRs85cyL9wGT/WI4SGsf9QVwTL84qrnKuS
```

## The key (for whoever makes releases)

The key was made once, on 2026-12-21, with:

```bash
scripts/release-key.py new
```

That wrote the key to `~/.config/zombeatz/harm-release.key` (only its owner can read it) and the public half to `packaging/release-key.pub`. The key is never printed and never goes in git.

1. **On GitHub:** **Settings > Secrets and variables > Actions > New repository secret**. Name it `HARM_SIGNING_KEY`; the value is the one line in `harm-release.key` (it starts with `HARM-RELEASE-KEY-1:`).
2. **Keep a copy** of that line in a password manager.

The release job in `.github/workflows/build.yml` signs the checksums with it (`scripts/release-key.py sign`) and checks the signature against the key built into HaRM (`scripts/release-key.py verify`). Without the secret, or with the wrong key, the job stops and nothing is published. An unsigned release can't go out.

## If the key is lost or leaks

1. Make a new one: move the old file away, then run `scripts/release-key.py new`.
2. Put its public key first in `PUBLIC_KEYS` in `harm/signing.py`. A leaked key comes out of the list at once. A lost one can stay a while, so it doesn't matter.
3. Replace `HARM_SIGNING_KEY` on GitHub.

Copies of HaRM made before the change only know the old key. They can't use Update now for the first release signed with the new key: that one is downloaded by hand once, and after that Update now works again.

## What isn't signed

- **The Windows setup file** isn't signed with a code-signing certificate (those cost money or need an approved application, such as SignPath's free program for open-source projects). So Windows shows "Windows protected your PC" when someone downloads it in a browser. Update now isn't affected: it downloads the file itself and checks the signature above.
- **The .deb and .rpm files** aren't signed with a GPG key, and there's no package repository. That's why the rpm command uses `--allow-unsigned-rpm` on openSUSE.
- **The Docker image** is built and pushed by the same workflow, from the same code.
