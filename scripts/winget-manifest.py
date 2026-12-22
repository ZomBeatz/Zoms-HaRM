#!/usr/bin/env python3
"""Make the winget files for a published release, to hand in HaRM to winget the first time.

    python3 scripts/winget-manifest.py 0.3.7      (see packaging/winget/README.md)

Writes dist/winget/ZomBeatz/ZomsHaRM/<version>/. Later versions don't need this: after-release.yml
opens winget's pull request for each one.
"""
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = "https://github.com/ZomBeatz/Zoms-HaRM"
ID, SCHEMA = "ZomBeatz.ZomsHaRM", "1.28.0"


def fetch(url: str) -> str:
    with urllib.request.urlopen(url, timeout=30) as r:
        return r.read().decode()


def main() -> int:
    if len(sys.argv) != 2 or not re.fullmatch(r"\d+\.\d+\.\d+", sys.argv[1]):
        sys.exit(__doc__)
    v = sys.argv[1]
    setup = f"Zoms-HaRM_{v}_x64-setup.exe"
    sums = dict(reversed(line.split(maxsplit=1)) for line in fetch(f"{REPO}/releases/download/v{v}/SHA256SUMS.txt").splitlines())
    head = lambda kind: f"# yaml-language-server: $schema=https://aka.ms/winget-manifest.{kind}.{SCHEMA}.schema.json\n\nPackageIdentifier: {ID}\nPackageVersion: {v}\n"  # noqa: E731
    tail = lambda kind: f"ManifestType: {kind}\nManifestVersion: {SCHEMA}\n"  # noqa: E731
    files = {
        f"{ID}.yaml": head("version") + "DefaultLocale: en-US\n" + tail("version"),
        f"{ID}.installer.yaml": head("installer") + f"""Platform:
- Windows.Desktop
MinimumOSVersion: 10.0.0.0
InstallerType: inno
Scope: user
InstallModes:
- interactive
- silent
- silentWithProgress
UpgradeBehavior: install
Installers:
- Architecture: x64
  InstallerUrl: {REPO}/releases/download/v{v}/{setup}
  InstallerSha256: {sums[setup].upper()}
""" + tail("installer"),
        f"{ID}.locale.en-US.yaml": head("defaultLocale") + f"""PackageLocale: en-US
Publisher: ZomBeatz Media
PublisherUrl: https://zombeatzmedia.com/
PublisherSupportUrl: https://docs.zombeatzmedia.com/harm/contact
PackageName: Zom's HaRM
PackageUrl: https://zombeatzmedia.com/harm/
License: MIT
LicenseUrl: {REPO}/blob/main/LICENSE
ShortDescription: A free hardware and rack manager for home labs.
Description: "Zom's HaRM (Hardware and Rack Manager) keeps track of your home lab: racks, devices and their specs, components, networks and IP maps, VMs, cables and encrypted logins, with SSH, RDP and VNC built in. It runs on your own computer or server, and your phone uses it over your Wi-Fi."
Tags:
- homelab
- inventory
- ipam
- network
- rack
- self-hosted
- ssh
- sysadmin
ReleaseNotesUrl: {REPO}/releases/tag/v{v}
""" + tail("defaultLocale"),
    }
    out = ROOT / "dist" / "winget" / "ZomBeatz" / "ZomsHaRM" / v
    out.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (out / name).write_text(text, encoding="utf-8")
    print(f"Made {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
