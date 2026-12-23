<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="branding/harm-logo-dark.png">
    <img src="branding/harm-logo.png" alt="Zom's HaRM by ZomBeatz Media" width="460">
  </picture>
</p>

<p align="center">
  <b>Know where every piece of hardware is.</b><br>
  A free hardware and rack manager for your home lab: racks, devices, spare parts, networks, VMs and logins in one place.<br>
  Runs on Windows, Linux or your own server with Docker, and on your phone over your Wi‑Fi.
</p>

<p align="center">
  <i>Most tools keep either the list of your hardware or the passwords to reach it. HaRM keeps both,<br>
  so the page that says where a server is also opens its terminal, its files and its screen.</i>
</p>

<p align="center">
  <a href="https://github.com/ZomBeatz/Zoms-HaRM/releases/latest"><img alt="Download for Windows" src="https://img.shields.io/badge/Windows-Download-2580c3?style=for-the-badge&logo=windows&logoColor=white"></a>
  <a href="https://github.com/ZomBeatz/Zoms-HaRM/releases/latest"><img alt="Download for Linux" src="https://img.shields.io/badge/Linux-Download-2580c3?style=for-the-badge&logo=linux&logoColor=white"></a>
  <a href="https://zombeatzmedia.com/harm/"><img alt="Website: zombeatzmedia.com" src="https://img.shields.io/badge/Website-zombeatzmedia.com-ec6a3f?style=for-the-badge&logo=googlechrome&logoColor=white"></a>
  <a href="https://docs.zombeatzmedia.com/harm/"><img alt="Read the guide" src="https://img.shields.io/badge/Read_the-Guide-5b6375?style=for-the-badge&logo=readthedocs&logoColor=white"></a>
  <a href="https://zombeatz.github.io/Zoms-HaRM/"><img alt="Try the online demo" src="https://img.shields.io/badge/Try_it-Online_demo-22c55e?style=for-the-badge&logo=googlechrome&logoColor=white"></a>
  <a href="https://discord.zombeatzmedia.com"><img alt="Discord" src="https://img.shields.io/discord/1582280083597426752?label=Discord&logo=discord&logoColor=white&color=5865F2&style=for-the-badge"></a>
  <a href="#running-on-a-server"><img alt="Server with Docker" src="https://img.shields.io/badge/Server-Docker-ec6a3f?style=for-the-badge&logo=docker&logoColor=white"></a>
</p>

<p align="center">
  <img src="docs/screenshots/home.png" alt="HaRM's Home page: what needs attention and open tasks" width="900">
</p>

## Quick start

**Just want to look around?** Try the [online demo](https://zombeatz.github.io/Zoms-HaRM/) in your browser, with a made-up home lab. Nothing to install, and your changes only stay in your own browser. The first visit downloads about 12 MB.

1. **Download** the file for your computer from the [latest release](https://github.com/ZomBeatz/Zoms-HaRM/releases/latest) (under **Assets** at the bottom), and open it:

   | Your computer | File to download | Then |
   |---|---|---|
   | **Windows 10/11** | `Zoms-HaRM_(version)_x64-setup.exe` | Open it and click **Install**. No administrator rights needed. If Windows says *"Windows protected your PC"*, click **More info > Run anyway** (the file is built by GitHub from this code). |
   | **Ubuntu, Mint, Debian** | `zoms-harm_(version)_amd64.deb` | Open it in your software installer and click **Install**. |
   | **Fedora, openSUSE** | `zoms-harm-(version)-1.x86_64.rpm` | Open it in your software installer and click **Install**. |
   | **Any Linux** | `Zoms-HaRM_(version)_amd64.AppImage` | Right-click > **Properties** > allow running it as a program, then double-click it. |
   | **Home server or NAS** | | See [Running on a server](#running-on-a-server). |

2. **Open Zom's HaRM** (the installer offers to, or find it in the Start Menu or app menu), press **Start**, then **Open HaRM**.
3. **Create your master password** (it encrypts your stored logins) and follow the short setup guide.
4. **Connect your phone:** **Phone setup** in the desktop app shows QR codes and a checklist that follows your phone's progress.

The full guide, with pictures, is at **[docs.zombeatzmedia.com/harm](https://docs.zombeatzmedia.com/harm/)**.

## What it does

| | |
|---|---|
| **Places and racks** | Locations, racks with front and rear views, shelves, bins, totes and piles. Click an empty U to put a device there. |
| **Devices** | Serial, status, specs, purchase, warranty and value, with a summary row (where it is, its address, one-tap logins) and tabs for hardware, network and logins. |
| **Parts and storage** | Spare drives, memory, cards and cables; drive bays with a tap-to-fill map, RAID math, and which spares fit which device. |
| **Networks** | Subnets and VLANs with an IP map (who uses what, conflicts, next free addresses), interfaces, services and cables. |
| **Virtual machines** | VMs and containers on their hosts, CPU and memory overcommit, clusters, and a one-click Proxmox import. |
| **Vault** | Encrypted passwords and 2FA codes. **Open** goes straight to the iDRAC, iLO or web page and copies the password. Import from Bitwarden or Vaultwarden, flag old passwords, and change them on the machines in one go. |
| **Connect** | A terminal and a VNC screen (with the clipboard) right in HaRM, a Remote Desktop file for Windows, your own SSH app, and the Proxmox console. **Files** on Linux and Windows machines: upload, download, edit, compare across machines and copy between them. A machine's own web pages through SSH. One command on many machines at once, and HaRM's own SSH key on all of them. |
| **Upkeep** | Disk space, drive health and pending updates over SSH, Docker containers with image updates, and one list of what needs attention across all your machines. |
| **Fill it in fast** | Import specs over SSH, Discover from any router, UniFi or a network scan, label scanning with the phone camera, and AI Assist from photos. |
| **Status and actions** | A live page of what's online and which services answer, grouped by place, with 24-hour history, management ports and Wake-on-LAN. Alerts by ntfy, email or webhook, with quiet hours. An uptime report, certificate warnings, a power budget, and a watch for new devices on the networks you pick. Saved SSH commands run with one click, even on old iLO and iDRAC ports. |
| **Notes and tasks** | A journal on every device, rack and room. Home shows what needs attention. |
| **Share and plan** | Copy as text for a person or an AI, CSV and JSON, spec sheets and sell sheets, QR labels, and a PC builder with compatibility checks. |
| **Privacy** | Runs on your own computer. No account, no cloud, no tracking. Daily backups. |

<table>
  <tr>
    <td width="66%"><img src="docs/screenshots/device.png" alt="A device page with its summary, tabs and notes"></td>
    <td rowspan="2" width="34%"><img src="docs/screenshots/phone-home.png" alt="HaRM on a phone"></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/rack.png" alt="A rack, front and rear"></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/virtual.png" alt="Virtual machines and clusters"></td>
    <td><img src="docs/screenshots/device-hardware.png" alt="Drive bays, memory and CPUs"></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/status.png" alt="The Status page: which devices are online, by room"></td>
    <td><img src="docs/screenshots/phone-status.png" alt="The Status page on a phone"></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/files.png" alt="Files on a machine: folders, sizes and permissions, with a command box"></td>
    <td><img src="docs/screenshots/terminal.png" alt="A terminal on a machine, in HaRM"></td>
  </tr>
</table>

## What people use it for

| | |
|---|---|
| **Home lab** | what's in each rack, which VM runs on which host, iDRAC and iLO logins in one tap, IP and VLAN plans, cable runs |
| **Components** | drives, memory, cards and cables in bins and totes, what fits which server, RAID planning, warranty dates |
| **The whole house** | every device on the network from the NAS to the TV, router client lists, Wi-Fi gear, smart home hubs |
| **Small business and IT** | office closets and server rooms, asset tags and QR labels, purchase and warranty records, handover notes |
| **Building and selling** | PC builds with compatibility checks, spec sheets, sell sheets with asking prices |

## Try it with demo data

**[Open the online demo](https://zombeatz.github.io/Zoms-HaRM/)**: the real app with a made-up home lab, running entirely in your browser. Nothing is installed and nothing you type leaves your device.

- **Show me around** takes a 3-minute guided tour of the main pages. **Let me explore** puts a *What to try* list on Home that ticks itself off. **🧭 Tour** at the top starts the tour again any time.
- The machines are pretend, so everything that reaches a machine works too: the terminal, Files, Run on machines, actions, Docker, updates, the screen, web pages through SSH, Import specs, Discover, Proxmox, AI Assist and label photos. They answer with made-up results, and nothing leaves your browser. Type `help` in a terminal to see what it knows.
- Your changes stay in that browser until you press **Reset demo** (or a newer demo is published). The password, if you lock it, is `demo-password`.
- Only downloading the parts library needs the internet (the demo already has it).

<p align="center"><img src="docs/screenshots/demo-tour.png" alt="The demo's guided tour, on the rack page" width="800"></p>

Or run the same demo on your computer, in a separate copy that never touches your data:

```bash
python3 scripts/demo.py
```

Open http://127.0.0.1:8099 and unlock with `demo-password`. Press Ctrl+C to stop; the demo data is deleted.

## Running on a server

**With Docker** (home servers, NAS, Unraid, TrueNAS, Synology, Raspberry Pi): download [`docker-compose.yml`](docker-compose.yml), set `HARM_CERT_NAMES` in it to the address your phones will use, then:

```bash
docker compose up -d
```

The image (`ghcr.io/zombeatz/zoms-harm`) is built by GitHub for amd64 and arm64. To update: `docker compose pull && docker compose up -d`.

**As a Linux service** (starts at boot):

```bash
./scripts/install-server.sh --names "192.168.1.50 harm.lan"
```

Both set up HTTPS by themselves and keep everything in a `data` folder. Details: [Running on a server](https://docs.zombeatzmedia.com/harm/server).

## Questions

<details>
<summary><b>Does it send my data anywhere?</b></summary>

No. It runs on your own computer. Only optional things reach the internet: AI Assist with an online service (just the photos you add), the parts library download, and the check for new versions.
</details>

<details>
<summary><b>Can I use it on my phone or iPad?</b></summary>

Yes, as a home-screen app over your Wi‑Fi, once the device trusts HaRM's own certificate. See [Phones and tablets](https://docs.zombeatzmedia.com/harm/phones-and-tablets).
</details>

<details>
<summary><b>I forgot the master password. Now what?</b></summary>

The recovery code you wrote down at the start gets you back in. Without either, stored logins can't be recovered; that's what keeps them safe. Your hardware list is not affected.
</details>

<details>
<summary><b>Windows says "Windows protected your PC". Is it safe?</b></summary>

That warning appears for apps that aren't signed with a paid certificate yet. Click **More info > Run anyway**. The release files are built from the code in this repository, and each release's checksums are signed with ZomBeatz Media's release key, so you can check a download by hand ([how](packaging/SIGNING.md)). **Update now** in HaRM checks that signature by itself.
</details>

<details>
<summary><b>Where is my data saved?</b></summary>

In your own data folder, never next to the app, so updating or reinstalling can't touch it:

- **Windows:** `%APPDATA%\com.zombeatz.zoms-harm`
- **Linux:** `~/.local/share/com.zombeatz.zoms-harm`
- **Server or a copy run from source:** the `data` folder next to HaRM.

It holds the database, its daily backups and HaRM's certificates. **Settings > Data & backups** downloads a copy, copies them to a second disk, and restores one. Details: [Data and backups](https://docs.zombeatzmedia.com/harm/data-and-backups) (on a server: [Server backups](https://docs.zombeatzmedia.com/harm/server-backups)).
</details>

<details>
<summary><b>Something isn't working</b></summary>

See [Troubleshooting](https://docs.zombeatzmedia.com/harm/troubleshooting), or tell us in **#harm-feedback** on the [ZomBeatz Discord](https://discord.zombeatzmedia.com) (in HaRM: Settings > About > Report a bug). No Discord? [Open an issue](https://github.com/ZomBeatz/Zoms-HaRM/issues/new) or email [info@zombeatzmedia.com](mailto:info@zombeatzmedia.com).
</details>

## For developers

<details>
<summary><b>Running from source, tests and project layout</b></summary>

Python 3.10+ (FastAPI, SQLite) on the server, and a TypeScript + React interface (Vite, the same tools as Zomello) in `ui/`. The interface is built into `harm/static/app/` and committed, so HaRM itself runs with Python only; you only need Node 22+ to change the interface. Releases: set the version in `harm/__init__.py`, add its section to `CHANGELOG.md`, and push a tag like `v0.3.2`. GitHub builds the installers into a draft release with those notes.

```bash
./install.sh --no-menu                 # .venv with the requirements
./run.sh                               # http://127.0.0.1:8077
.venv/bin/python tests/smoke.py        # quick end-to-end check
.venv/bin/python tests/full_test.py    # every feature
python3 scripts/demo.py                # demo data on :8099
python3 web-demo/build.py              # the online demo in demo-site/ (GitHub publishes it on every push)
python3 scripts/package.py             # source archives in dist/ (with Install HaRM.cmd and install.sh)
pyinstaller packaging/zoms-harm.spec   # the frozen app the installers carry (see packaging/)
python3 scripts/build-icons.py         # Lucide icons for the desktop control panel
```

Working on the interface (`ui/`):

```bash
cd ui && npm install
npm run dev                            # http://127.0.0.1:5177 with live reload; /api goes to ./run.sh on :8077
npm run check && npm test              # types and unit tests
node ../tests/pages_test.mjs           # every page, tab, menu and dialog in Chromium, on demo data (about 4 minutes)
npm run build                          # writes harm/static/app/: commit it with your change (CI checks it's current)
python3 scripts/gen-ui-types.py        # after changing fields in harm/models.py: the interface's record types
python3 branding/make-logos.py         # icons and wordmarks
```

```
harm/
  main.py         FastAPI app: auth, sessions, security middleware, CRUD, racks, slots, imports
  models.py       Entity definitions (fields, joins, search) and suggestion lists
  db.py           SQLite schema and migrations
  crypto.py       scrypt key derivation, AES-GCM, key wrapping, recovery codes
  certs.py        Local certificate authority and HTTPS certificates
  discover.py     Router lists, UniFi import, network scan
  proxmox.py      Proxmox import
  remote.py       Import specs over SSH or locally, and run saved actions
  terminal.py     A terminal in the page: an SSH session with a saved login
  files.py        Files on a machine over SSH (sh on Linux and Macs, PowerShell on Windows)
  vnc.py, screens.py   VNC in the page, and finding or setting up a machine's screen sharing
  tunnels.py      A machine's web page through SSH
  sshkey.py       HaRM's own SSH key
  vaultio.py      Bitwarden import and export, changing passwords on machines
  tlspin.py       Pinned HTTPS to self-signed boxes (Proxmox, UniFi)
  monitor.py, netwatch.py   Online checks, Wake-on-LAN, and the watch for new devices
  alerts.py       Alerts by ntfy, email or webhook
  machine.py, docker.py, upkeep.py   Machine health, Docker containers, and what needs attention
  power.py, units.py   Power budgets, and storage and memory sizes
  ai.py, aiproviders.py   AI Assist prompt, parser and services
  pcbuild.py      Parts library (OpenDB) and build compatibility checks
  collect.py      Parser for the spec collector's output
  updater.py, signing.py   Update now, and checking a release's signature
  static/         Files the server sends: app/ (the built interface), icons, manifest, sw.js, theme.js, vendor/, collect/
ui/               The interface: TypeScript + React, built with Vite into harm/static/app/
  src/app/        The shell: sidebar, top bar, router, lock screen, keyboard shortcuts
  src/pages/      One file per page (Devices, Device, Racks, Status…)
  src/dialogs/    Dialogs (scanning, import specs, AI Assist, printing…)
  src/ui/         Shared pieces: forms, tables, cards, menus, dialogs and toasts
  src/lib/        Logic without an interface of its own, with unit tests beside it
  src/api/        The API client and the record types (entities.ts is generated from harm/models.py)
  src/styles/     style.css and zb-tokens.css (ZomBeatz design tokens)
launcher/         Desktop control panel (Qt / PySide6)
docker/, Dockerfile, docker-compose.yml   Server image
scripts/          Installers, demo, packaging, certificates, screenshots
web-demo/         Online demo: runs harm/ in the browser with Pyodide (built by .github/workflows/demo.yml)
packaging/        Installers: PyInstaller, Inno Setup (Windows), nfpm and AppImage (Linux)
.github/workflows build.yml makes the installers on a version tag (a draft release); demo.yml publishes the demo
tests/            smoke.py, full_test.py, unit_test.py, backups_test.py, panel_test.py (the control panel), and pages_test.mjs (every page in a browser)
```

</details>

<details>
<summary><b>Security model</b></summary>

- **Encryption at rest.** A random 256-bit data key encrypts every password,
  TOTP secret and secret note with AES-256-GCM. Each field is bound to its
  field name as associated data.
- **The data key is never stored in plaintext.** It is wrapped by a key derived
  from your master password (scrypt, N=2^16, r=8), and a second copy is
  wrapped by a key derived from your recovery code. The master password itself
  is not stored, only a hash of a separate derived verifier.
- **The server needs your password.** After a restart, nothing can be decrypted
  until you unlock again. The unwrapped key lives only in server memory, tied
  to your session.
- **Optional 2FA (TOTP) for unlocking.** Its secret is also encrypted with the
  data key. Used codes can't be replayed.
- **Recovery.** The recovery code resets the master password, turns off 2FA,
  rotates the recovery code, and ends all sessions.
- **Sessions.** Random 256-bit token in an `HttpOnly`, `SameSite=Strict` cookie
  (`Secure` over HTTPS). Sessions lock after the idle timeout or the hard
  limit, both server-side and in the browser.
- **Brute-force protection.** After 5 failures, login, recovery and password
  confirmation back off exponentially per IP, up to 15 minutes.
- **Scanning.** Uploaded photos go to a private temp file, are read by zbar and
  tesseract, and are deleted. Only JPEG, PNG and WebP up to 15 MB are accepted.
  Drafts of unsaved forms live in the browser's local storage on that device
  and never include passwords, 2FA secrets or secret notes.
- **Web hardening.** Strict CSP with no inline scripts or styles, so the
  frontend never uses `innerHTML`. Every write needs a custom header (CSRF).
  `X-Frame-Options: DENY`, `no-referrer`, and `no-store` on API responses. API
  docs are disabled.
- **Actions.** Saved commands run through the system `ssh` with the password
  passed to a one-process helper, never on a command line. Only connection
  settings (algorithms, ciphers, timeouts) are accepted as extra SSH options, so
  nothing like `ProxyCommand` can run a program on the HaRM computer. Results
  are encrypted with the data key. Online checks only contact the addresses you
  recorded.
- **Alerts.** They're sent while HaRM is locked, so their secrets (email
  password, ntfy token, webhook address) are encrypted with a separate key in
  `alerts.key` in the data folder, which isn't part of backups.
- **Backups.** Settings > Data & backups downloads a consistent SQLite snapshot and restores one. Restoring needs the
  backup's own master password (and 2FA code) or recovery code.
  Secrets stay encrypted inside it and only your master password or recovery
  code opens them. CSV exports never include secrets, and cells are escaped
  against spreadsheet formula injection.

**If you lose both the master password and the recovery code, the stored
logins are unrecoverable.** Your hardware inventory is unaffected because only
secrets are encrypted.

To report a security problem privately, see [SECURITY.md](SECURITY.md).
</details>

## License

[MIT](LICENSE). The optional parts library HaRM downloads comes from [BuildCores OpenDB](https://github.com/buildcores/buildcores-open-db) and is for non-commercial use. Icons are [Lucide](https://lucide.dev) (ISC); the barcode reader is [ZXing](https://github.com/zxing-js/library) (Apache-2.0).

## Contact

Made by **ZomBeatz Media** · Bugs and ideas: **#harm-feedback** on the [ZomBeatz Discord](https://discord.zombeatzmedia.com) · [info@zombeatzmedia.com](mailto:info@zombeatzmedia.com)
