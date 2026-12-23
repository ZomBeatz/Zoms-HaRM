# Zom's HaRM: setup and user guide

HaRM (Hardware and Rack Manager) keeps track of your hardware: where every device lives, what's inside it, how it's networked, how to log into it, and what still needs doing. It runs on your own computer. Your phone connects to it over your home Wi-Fi, and nothing is sent to the internet.

To look around first, the **[live demo](https://zombeatz.github.io/Zoms-HaRM/)** runs HaRM in your browser with made-up data (password `demo-password`), or run `python3 scripts/demo.py` for the same demo on your computer. It offers a guided tour, or a *What to try* list to explore on your own, and its machines are pretend, so everything that reaches a machine (the terminal, Files, the screen, Docker, updates, Discover, AI Assist) answers there too, with made-up results.

The full guide, with pictures and a page for every feature, is online at https://docs.zombeatzmedia.com/harm/. This copy covers the essentials for offline use.

**Contents:** [Install on Windows](#install-on-windows) · [Install on Linux](#install-on-linux) · [Updating](#updating) · [Run on a server (Docker / service)](#run-on-a-server-docker-or-linux-service) · [First start](#first-start) · [Connect your phone](#connect-your-phone) · [Everyday use](#everyday-use) · [Backups and moving to a new PC](#backups-and-moving-to-a-new-pc) · [Updating](#updating) · [Uninstalling](#uninstalling) · [Troubleshooting](#troubleshooting) · [Security](#security)

---

## Install on Windows

You need Windows 10 or 11 (64-bit) and about 400 MB of disk space. No administrator rights are needed, and nothing else has to be installed first.

1. From the [latest release](https://github.com/ZomBeatz/Zoms-HaRM/releases/latest), download **`Zoms-HaRM_(version)_x64-setup.exe`**.
2. Open it. If Windows shows *"Windows protected your PC"*, click **More info > Run anyway**. The warning appears because the file isn't signed with a paid certificate yet; it's built by GitHub from HaRM's public code.
3. Click **Install**, then **Finish** with **Run Zom's HaRM** ticked.

HaRM is now in the Start Menu, and in **Settings > Apps** like any other app.

**Updating:** press **Update now** in HaRM (see [Updating](#updating)), or open the newer setup file.

## Install on Linux

Download the file for your system from the [latest release](https://github.com/ZomBeatz/Zoms-HaRM/releases/latest):

| Your system | File | How |
|---|---|---|
| Ubuntu, Mint, Debian | `zoms-harm_(version)_amd64.deb` | Open it in your software installer and click **Install**. |
| Fedora, openSUSE | `zoms-harm-(version)-1.x86_64.rpm` | Open it in your software installer and click **Install**. |
| Any other | `Zoms-HaRM_(version)_amd64.AppImage` | Right-click > **Properties** > allow running it as a program, then double-click it. |

**Zom's HaRM** is then in your app menu. Optional extras: `tesseract` (reads printed text on labels), `zbar` (barcode reading on the server) and `qrencode`. Install them with your package manager if you want them; HaRM says where they help.

**Running HaRM from its source code instead** (developers, or a headless machine): extract the source archive and run `./install.sh` (Linux) or **Install HaRM.cmd** (Windows). Those keep data in the `data` folder next to the code.

## Updating

The first time you open **Home**, HaRM asks whether to tell you about new versions (or tick **Settings > About > Check for new versions** later). It asks GitHub about twice a day, and nothing about you or your gear is sent. **Check now** in Settings asks straight away.

When a newer version is out, **Home** and **Settings > About** show **Update now** and **What's new** (that version's changes, inside HaRM):

- **Windows and the AppImage:** HaRM downloads the new version from GitHub, checks it, installs it and starts again. It's away for about a minute, then you unlock it as usual.
- **.deb and .rpm, on a desktop:** the same, except your computer asks for its own password (the one you sign in to it with) to install the package. If you're on your phone, the question is on the computer's screen.
- **Docker, the Linux service, and a .deb or .rpm without a desktop:** it shows the one command to run, with a **Copy** button.
- **A copy run from its source code** (a git folder on Linux): press **Update now** in the control panel. It moves the folder to the exact code the release was built from, after trying it first. If you changed HaRM's own files, it leaves everything as it is and says so.

**Checked twice:** HaRM installs a file only when its checksum matches the release's list, and that list is signed with ZomBeatz Media's release key. If anything doesn't match, or anything else goes wrong, it says so and keeps the version you have. You can check a download by hand too: see [packaging/SIGNING.md](packaging/SIGNING.md).

Your data is kept. Before Update now installs anything, HaRM saves its database as `before-update.db` in the `backups` folder. The AppImage keeps its file name, so shortcuts still work. After an update, Home says **Zom's HaRM was updated** once, with what's new since the version you had.

**From the control panel:** the **Zom's HaRM** app has the same thing, also while the server is stopped. Press **Check for updates** at the top. When a newer version is out, a card shows **What's new** and **Update now**: the server restarts on the new version if it was running, and the panel opens again saying **Updated to** that version. Tick **Tell me when a new version is out** and it checks by itself when it opens and twice a day after that, and the tray icon tells you once. It's the same setting as in **Settings > About**. If the server still runs an older version than the one installed, the panel says to press **Restart**.

You can also download the newer installer and open it, the same way you installed HaRM. It replaces the app and keeps your data and settings. Open browser tabs and the phone app show a **⟳ Reload** banner.

## Run on a server (Docker or Linux service)

Want HaRM always on, on a home server, NAS or mini PC? There are two ways. Both keep everything in a `data` folder you can back up, and both set up HTTPS by themselves.

### Docker (any OS with Docker: Linux servers, Unraid, TrueNAS SCALE, Synology with Container Manager…)

1. Make a folder for HaRM on the server and download [`docker-compose.yml`](https://github.com/ZomBeatz/Zoms-HaRM/raw/main/docker-compose.yml) into it.
2. Open `docker-compose.yml` and set `HARM_CERT_NAMES` to the address phones will use: the server's LAN IP and/or hostname, e.g. `"192.168.1.50 harm.lan"`. Set `TZ` to your time zone.
3. Start it:
   ```bash
   docker compose up -d
   ```
   Docker downloads HaRM's image (built by GitHub, for PCs and Raspberry Pis).
4. Open `https://<that address>:8077` and create your master password.

- **Data** (database, certificates, daily backups) is in `./data` next to the compose file.
- **Changing the address** later: edit `HARM_CERT_NAMES` and run `docker compose up -d`. The certificate is re-issued, and phones keep trusting it.
- **Updating:** `docker compose pull && docker compose up -d`. Your `data` folder is kept. `latest` is always the newest published release; pin a version with `:0.3.9`, or use `:edge` for code that isn't released yet.
- **🌐 Web page through SSH** uses ports 8078 to 8087: the `docker-compose.yml` publishes them. With an older one, add `- "8078-8087:8078-8087"` under `ports:`.
- **Network discovery** (scan / MAC addresses) needs host networking. In `docker-compose.yml`, remove `ports:` and uncomment `network_mode: host`. The UniFi, Proxmox and router-list imports work either way.
- **Behind your own reverse proxy** (Caddy, Traefik, Nginx Proxy Manager)? Set `HARM_TLS: "0"` and let the proxy handle HTTPS.

### Linux service (no Docker)

```bash
./scripts/install-server.sh --names "192.168.1.50 harm.lan"
```

This sets HaRM up in its folder, creates the certificate, and installs a system service that starts at boot and restarts if it stops. It asks for your sudo password once.

- **Logs:** `journalctl -u zoms-harm -f`
- **Stop / start:** `sudo systemctl stop zoms-harm` / `sudo systemctl start zoms-harm`
- **Remove:** `./scripts/install-server.sh --uninstall` (your data stays)

Then connect your phone as below: open `https://<address>:8077/harm-ca.crt` on the phone to get the certificate, and follow **Help & Guide > Troubleshooting** in HaRM for the exact steps per phone.

## First start

1. Open **Zom's HaRM** from the Start Menu or app menu. The control panel opens.
2. Leave the two settings ticked if you want to use a phone:
   - **Let phones and other devices connect**
   - **Use HTTPS** (phones need it for the camera and for installing HaRM as an app)
3. Press **▶ Start**. The first time, HaRM offers to create its HTTPS certificate: choose **Yes**.
   - **Windows:** a firewall prompt appears. Tick **Private networks** and choose **Allow**.
4. Press **Open HaRM ↗**. Your browser warns once about the certificate, because it doesn't know HaRM's private certificate authority yet. On *this* computer it's safe to continue (Advanced > Proceed), or you can set up trust properly with the phone steps below.
5. **Create your master password** (10+ characters). It encrypts your stored logins.
6. **Write down the recovery code** HaRM shows you and keep it somewhere safe. It's the only way back in if you forget the password.
7. Follow the **setup guide**. It first asks what you'll use HaRM for (**Everything**, **Monitoring and admin**, or **Inventory**), then goes through locations → racks, shelves and bins → networks → devices. It takes about 10 minutes, and you can skip any step.

Closing the control panel window keeps HaRM running in the system tray. Right-click the tray icon to open HaRM, stop it, check for updates, or quit. Tick **Start HaRM when I log in** if you want it running all the time.

## Connect your phone

In the control panel, press **📱 Phone setup**. (It appears once HaRM is running and shared on your network.) The setup window has:

- **QR codes**, so you never type an address: one downloads HaRM's certificate, the other opens HaRM.
- **Exact steps for Android, Samsung Galaxy and iPhone/iPad** to trust the certificate (once per phone).
- **A checklist that ticks itself off** as your phone connects, downloads the certificate, trusts it, signs in and installs the app. If something isn't working, the checklist says which step and offers a fix button where it can.

When it's done, HaRM sits on your phone's home screen like an app. Long-press the icon for **Scan**, **Devices** and **Tasks** shortcuts.

**When the phone is the better tool:** wherever the hardware is. At the rack, search finds a device by name, IP, serial or MAC, and its **Network** tab lists every port. At a console, a device's **Logins > Open** copies the password. When parts arrive or you sort a bin, **+ New > New part from label** opens the camera on the label. **AI Assist** turns photos of a whole shelf into inventory. While you work, tick off tasks and note what you did on the device. Setup, Discover and other bulk imports, the PC builder, exports and settings are quicker on a computer.

## Everyday use

**Only what you use:** **Settings > Features** turns whole parts of HaRM on or off for everyone using it: online checks, services, admin over SSH, virtual machines, networks and discovery, racks and places, spare parts, the PC builder, and prices and warranty. **Monitoring and admin** turns off spare parts, racks, PC builds and prices in one click; **Inventory** turns off online checks, services and SSH. A feature that's off leaves the menu, Home, **+ New**, search and the help, and its background checks stop. Nothing is deleted: turn it back on and everything is where you left it.

**Home** lists what needs attention (devices that went offline, IP conflicts, broken gear, warranties ending, things not hooked up, old passwords) next to your open tasks.

**Status** shows which devices are answering right now: every device with an IP address, grouped by where it is, with **Online**, **Offline**, **Not checked** or **Not hooked up**, how fast it answered, and a bar for each of the last 24 hours.
- HaRM knocks on a few ports of each address (the device's own services, then SSH, the web and so on). Any answer counts. If none answers, it tries one ping.
- Hooked-up devices are checked every 5 minutes, and every minute while the page is open. Change it in **Settings > Status and actions**. To leave one device out, edit it and untick **Check if it's online**.
- A server's iLO, iDRAC or IPMI port is checked too and shown under it.
- Its **services** (Network tab) are checked once it answers: a web address must reply (anything below a 500 error), and a port must accept the connection. Each says **Answering** or **Not answering**.
- In the rack drawing, a device that isn't answering is outlined in red and says **Offline**.
- **📊 Uptime** shows how much of the last day, week or month each device and service answered, worst first. Docker containers count as the services (ports) they publish: **⋯ > Watch its web page** on the host's **Containers** tab adds one.
- **New devices:** **⋯ > Watch for new devices** scans the networks you tick (leave the guest Wi-Fi out) and lists anything HaRM doesn't know at the top of the Status page, with **+ Add…** and **Ignore**. The first scan only learns what's there.
- **Certificates:** for https services, HaRM notes when the certificate runs out and warns on **Home** 30 days before.
- **Alerts** (**Settings > Status and actions > Alerts**): a message by ntfy (a free phone app), email or a webhook when a device or service stops answering, and when it's back. Choose how long to wait first, so a restart doesn't wake you. Press **Send a test** after setting it up. **Quiet hours** hold them overnight and send them together in the morning, and a certificate alert comes 14 days before one runs out. They also tell you when HaRM's own backups stop working. Their passwords are kept encrypted in `alerts.key` in the data folder (not in backups), because alerts are sent while HaRM is locked too.
- **Wake** sends a Wake-on-LAN packet to an offline device that has a MAC address (Wake-on-LAN must be on in its BIOS). In Docker this needs `network_mode: host`.
- **⋯ > Full screen** makes it a wall display that keeps itself up to date.

**Actions** are commands you save once and send to a device over SSH with one click, like quieting a server's fans after a reboot:
1. Open **Actions** (or a device's **Actions** tab) and press **+ New action**. **Start from an example** fills in the form.
2. Pick the device. Leave **Send to** empty for its main address, or enter its iLO or iDRAC address, or several addresses, one per line.
3. Pick a saved **Login** (or none, to use the computer's SSH key).
4. **How to send it:** as one shell script (Linux, Proxmox, NAS boxes), or one command per line (iLO, iDRAC, switches, Windows).
5. Old management ports often refuse modern SSH: tick **Older SSH**, or paste the `-o` settings from an ssh command that works into **Other SSH settings**.

Actions only run when you press the button; nothing runs on a schedule. Press **▶ Run** on the Actions page, the device's tab, or its tile on **Status**. A message says whether it worked, with **Show output**. Tick **Ask before running** for anything that restarts or shuts down.

**Search** (top bar, or press `/`): type a name, IP, MAC, serial, part number or login. Results appear as you type, and picking one opens that exact item: an IP opens its network entry, a login opens its reveal window.

**+ New** (top right) adds anything, or **scans a label** with the camera: barcodes, QR codes and printed text go straight into the right fields.

**Devices:** each device page starts with a summary (whether it's online, where it is, its IP to copy, the management page, one-tap logins) and has these tabs:
- **Overview:** notes and tasks (type one and press Enter), details, location and purchase info.
- **Hardware:** CPU, memory, drives and drive bays (tap an empty bay to fill it), all installed parts, and expansion slots. Spare parts that fit are suggested.
- **Network:** interfaces (IP, MAC, VLAN), services, and cables.
- **Logins:** **Open ↗** opens the iDRAC/iLO/web page and copies the password in one click. SSH logins give a ready-to-paste command.
- **Actions:** its one-click commands, and whether each of its addresses answers.

The **⋯** button holds the less common actions: Import specs, check if it's online, wake it up, new action, export/PDF, print a QR label, clone, and delete.

**Import specs** fills in a device's hardware for you. Pick one of three ways:
- **Over SSH** with a saved login.
- **This computer**, for the machine HaRM runs on.
- **Run it yourself:** copy a one-line command, run it on the machine, and paste the result.

**Racks & storage:** racks show a front/rear picture. Click an empty U to put a device there. Shelves, bins, totes and piles work too.

**Power:** give a UPS or PDU what it **Can supply** (in watts, not VA) and each device its **Typical draw** and what it's **Plugged into** (both under **More details**), and give a rack its **Power available**. The rack and UPS pages show how close they are to the limit, and **Home** warns at 80%.

**🤖 AI Assist** (in **+ New**, Components, and on location and rack pages) logs a pile of hardware from photos:
1. Copy HaRM's prompt and paste it into any AI app (ChatGPT, Claude, Gemini) with your photos. Turn on web search so it can look up prices.
2. Paste the reply back into HaRM and check the preview.
3. Add. Each item gets its original price, current value, the AI's sources, and its to-dos as tasks.

Don't want AI in HaRM at all? Untick **Settings > AI Assist > Use AI features**: every AI button disappears, and HaRM refuses AI requests until you tick it again.

**Docker containers:** a device's **Containers** tab reads its containers over SSH with a saved login: running or stopped, healthy, image, ports and whether a newer image is out. **Update** (pull and re-create with Docker Compose), **Restart**, **Stop**/**Start** and **Logs** are one click each; the **Status** page shows them on the server's tile.

**Services:** every web page and port on your devices as cards or a list (**⊞ Cards** / **☰ List**), with whether each answers. Filter, show only **★ Favorites** or one list, and use **⚙ Layout** for card size, grouping, sorting and what's shown (kept on each device). Star favorites (they're also on **Home**), and put services in **lists** like "Media". **⋯ > Edit card…** sets an icon, a color and up to 8 buttons: open a link or app (`ssh://`, `smb://`, `rdp://`, `vnc://`), copy text, or run a saved action, which keeps its own **Ask before running**. An action button can show its last result on the card, and **⚙ Layout > Save this layout as…** keeps a layout under a name for other devices.

**Maintenance:** a machine's **Health** tab (**⋯ > Health and updates…**) reads its disk space, drive health (SMART), ZFS pools and RAID, memory, waiting updates and whether it needs a restart, over SSH with a saved login (tick **Use sudo** for drive health). Press ✎ on a RAID card's virtual drive to say what it really is ("12 × 4 TB in RAID 6"). **⋯ > Backups to watch** warns when a backup folder or ZFS snapshots stop coming. The **Maintenance** page gathers every machine: problems, system updates (**Install**, **Restart**), container updates with versions, backups, and Proxmox VMs (**Start**, **Shut down**, **Reboot**, **Snapshot**; the token needs `VM.PowerMgmt` and `VM.Snapshot`). Each change leaves a **Did** note on the device.

**Background checks** (off at first, **Settings > Status and actions > Maintenance**) read the machines you choose every few hours, also while HaRM is locked, and alert about new problems. They only read. They need a login of their own, kept encrypted in `background.key` in the data folder (not in backups), so give them a limited account: a user like `harm-check`, allowed to run only `smartctl` and `apt-get update -qq` with sudo (in `/etc/sudoers.d/harm-check`), then **sudo: Only for drive health and the update list** when you turn it on.

**Connect** (🔌 on a device's page): a terminal in HaRM signed in with the saved login, your own SSH app, a copied `ssh` command, a Remote Desktop file for Windows, the machine's screen over VNC (in HaRM, through SSH so it's encrypted, or your VNC app), the Proxmox console, or the management page. The terminal and screen only work while HaRM is unlocked and close when it locks; turn them off in **Settings > Locking and security**.

**Files** (📁 in **🔌 Connect**): browse the machine's folders, upload (or drop files), download (a folder as a **.zip**), copy to another machine (**⇄**), compare a file with the one on another machine (**≠**), edit text files (you see what changed before it saves), make folders, rename and delete, with **Use sudo** for system files, and a box that runs a command in the folder. Tick several to zip, copy or delete them together. It works on Windows machines with OpenSSH Server too (PowerShell in the command box).

**Screens:** **🔍 Find screens** lists the VNC servers a machine runs, and **Set up screen sharing** adds one with its password in the vault: x11vnc on X11 desktops and wayvnc on Sway or Hyprland (both shared only through SSH), or GNOME's own. KDE on Wayland, Macs and machines without a desktop get directions. **📋 Clipboard** on the screen sends text to the machine's clipboard or types it.

**🌐 Web page through SSH** (in **🔌 Connect**) opens a page that only answers on the machine itself, like Cockpit on port 9090, in a new tab. HaRM opens one of its own ports (8078 to 8087) for it, only for your browser, until it locks or you close it. A service card with an address like `http://localhost:9000` opens that way by itself.

**⌨ Run on machines** (on **Devices** and **Actions**) runs one command on many machines at once and shows each one's output; **⚡ Save as action…** keeps it as an action on each. **★ Saved** next to any command box keeps the commands you use often, encrypted.

**HaRM's SSH key:** make one in **Settings > Locking and security**, then **🗝 Add to my machines…** there puts it on every device with a saved SSH login at once (or **🗝 Add HaRM's SSH key** in one device's **🔌 Connect**), in that login's `authorized_keys`. HaRM then signs in with the key, and background checks can use it instead of a stored password. The private key is encrypted with your master password; **Take it out** removes it from a machine. **⟳ New key… > Swap on my machines** replaces it everywhere without anything stopping working.

**Bitwarden:** the vault's **⋯** menu has **Import from Bitwarden…** (the plain .json export; you see each login and its device before saving, then delete the file) and **Export for Bitwarden…** (asks for your master password again). **🔑 Change on machine…** on a Linux login sets a new password over SSH with `chpasswd`, saves it, keeps the old one in its secret notes, and checks the new one works. **Maintenance** lists old passwords (a year, or what you pick in **Settings > Status and actions**) with the same button, and **🔑 Change them all…** to do them one after another.

**Components:** everything on the shelf or inside devices. Install parts into devices and take them out again (**To spares**); quantities split automatically. A part added by mistake, by hand or by a scan, has **Delete** (with **Undo**), so it doesn't land in Components. Re-running **Import specs** can **Replace with this scan**, and every import can be undone.

**Virtual & clusters:** track VMs and containers as devices that **run on** a host (VM ID, vCPUs, memory, disk). A host's **VMs** tab shows what's running on it and how much of its CPU and memory is claimed. Group hosts into **clusters** (Proxmox, Kubernetes, vSphere…). **Discover > Proxmox** imports a whole Proxmox cluster with all its VMs and containers.

**Main address:** if a device has several IPs (OS plus iDRAC, for example), tap the 🌐 address on its page and pick **☆ Main**. That one is used for quick links, logins and lists. Management ports are never picked automatically.

**Networks & IPs** keeps subnets and VLANs, with an IP map showing who uses what and the next free addresses. **Discover** brings in what's on your network from **any router** (paste its client or DHCP list: pfSense, OPNsense, OpenWrt, Pi-hole, MikroTik, Omada, ordinary home routers), a **UniFi** console (API key), **Proxmox**, or a **network scan**. Phones, tablets, TVs, consoles and smart-home gear are recognised by name. You review everything before it's saved.

**PC builder:** plan builds from about 30,000 library parts or your own spares, with compatibility checks. **Create device** turns a finished build into a real device.

**Export & share:** copy devices as text for a person or an AI assistant, download CSV/JSON, or print a spec sheet or sell sheet to PDF.

**Settings:** appearance (match your computer, light or dark), text size and spacing, how dates, times and lengths read, less motion, high contrast, notes order, a sound when something goes offline, a shorter menu, a wall display mode, currency, the page HaRM starts on, a name for this HaRM, where new items start, when it locks, master password, two-factor login, recovery code, phones and tablets, how often to check what's online, AI Assist, backups (and how many to keep), keyboard shortcuts, and About with **Report a bug or get help** (Discord, GitHub or email, with your version and how HaRM runs ready to copy) and **Check for new versions**. **Find a setting…** at the top filters the page.

## Backups and moving to a new PC

**Where your data is:** in your own data folder, never next to the app, so updating or reinstalling can't touch it.

- Windows: `%APPDATA%\com.zombeatz.zoms-harm` (paste that into File Explorer's address bar)
- Linux: `~/.local/share/com.zombeatz.zoms-harm`
- A server, Docker, or a copy run from source: the `data` folder next to HaRM

It holds the database, the daily backups (`backups`), HaRM's certificates (`tls`) and its log.

- HaRM **backs itself up daily** and keeps the last 14 (or 7, 30 or 90: **Settings > Data & backups**). Each backup is opened and checked before it counts. **Back up now** makes today's again, with everything in HaRM at that moment.
- **Download backup** in the same place saves a copy to your browser's downloads whenever you want one.
- If a backup doesn't work (a full disk, for example), **Home** says so, and your alerts do too if they're on.
- **To move HaRM to a new computer**, install it there, press **Stop** in its control panel, and copy the whole data folder over the new one. That brings your devices, logins, certificates (so phones keep trusting it) and backups. Your master password stays the same.
- **Used an older HaRM from a folder?** The first time the installed app opens, **Bring in data from an older HaRM…** copies that folder's data in for you.

### Restoring a backup

1. Open **Settings > Data & backups**. Press **Restore…** next to a backup, or **Restore from a file…** for one you kept somewhere else.
2. HaRM shows what's in the backup next to what's in HaRM now.
3. Enter the master password the backup was made with (usually the one you use now), and a 2FA code if it had 2FA on. Only have its recovery code? **Use the recovery code instead**.
4. Press **Restore this backup**.

HaRM first saves how it is now, as a backup called **Before a restore**, so you can go back the same way. Backups from older versions work too. Other phones and tabs have to unlock again.

**On a new computer** (the old one died, for example): install HaRM, open it, and on its first screen choose **Used HaRM before? Restore a backup** instead of making a master password. A few things aren't in backups, and HaRM lists the ones you need to do again: phones have to trust the new computer's certificate, and alert passwords and background logins have to be entered again.

**A damaged database** (a failing disk, a power cut): HaRM still starts. It puts the damaged file aside in the data folder and offers your newest backups on its first screen.

### Copying backups to a second place

**Settings > Data & backups > Copy to a second place** copies each day's backup to another disk, like a NAS share or a USB drive, and keeps the last 7 to 90 there. Each copy is compared with the original. HaRM notices when the share or drive isn't connected (even if its empty folder is still there), warns when the folder is on HaRM's own disk, and says so on **Home** when no copy arrived for two days. Give each HaRM a folder of its own. The folder must be on (or mounted on) the computer HaRM runs on; in Docker, add it under `volumes:` (see `docker-compose.yml`). Logins stay encrypted in the copies.

## Uninstalling

- **Windows:** **Settings > Apps > Zom's HaRM > Uninstall**. It asks whether to remove your data too; the answer is no unless you choose otherwise.
- **Linux:** remove **zoms-harm** in your software center (or `sudo apt remove zoms-harm` / `sudo dnf remove zoms-harm`). For the AppImage, delete the file. Your data folder is kept; delete it yourself if you want it gone.

## Troubleshooting

HaRM has these steps built in too: **Help & Guide > Troubleshooting**, the **Show troubleshooting steps** button when HaRM can't start on a device, and **Still not working?** in the desktop app's Phone setup.

| Problem | Fix |
|---|---|
| The phone shows "Your connection is not private" | The certificate isn't trusted on the phone yet. Open **Phone setup**, do step 2, then fully close and reopen Chrome. |
| The phone can't connect at all | Same Wi-Fi as the computer? **Phone setup**'s checklist checks sharing, HTTPS, the certificate and the firewall. On Windows, allow Python in *Windows Security > Firewall > Allow an app*. |
| iPhone/iPad: works in Safari but the home-screen app says "Cannot reach the HaRM server" | The certificate isn't fully trusted. Check **Settings > General > About > Certificate Trust Settings** and turn on *Zom's HaRM local CA*. If it isn't listed, redo **Phone setup** step 2. Then delete the home-screen icon and add it again from Safari. |
| iPhone/iPad home-screen icon is just a letter ("H") | iOS couldn't fetch the icon because it doesn't trust HaRM's certificate yet. Do **Phone setup** step 2 (iPhone / iPad), remove the home-screen icon, then open HaRM in Safari and Add to Home Screen again. |
| The computer's IP address changed | The control panel shows **Fix certificate**. Click it. Phones keep trusting HaRM. Better still, give the computer a fixed IP in your router. |
| "Port in use" | Another program uses port 8077. Change **Port** in the control panel's settings. |
| HaRM won't start | Open **Server log** at the bottom of the control panel. It shows the reason. |
| Forgot the master password | On the unlock screen choose **Use the recovery code**. |
| Deleted or changed something by mistake | Restore a backup from before: **Settings > Data & backups > Restore…**. How HaRM is now is saved first. |
| HaRM says its database was damaged | A failing disk or a power cut can do that. Press **Restore…** next to the newest backup on that screen. The damaged file is kept in the data folder. Check the disk too. |
| "The second place" gets no copies | Is the NAS share or drive connected on the computer HaRM runs on? **Copy now** in **Settings > Data & backups** tries again and says what's wrong. |
| Status says Offline, but the device is on | Its firewall blocks every port HaRM tries, and ping. Add a service with an open port on its **Network** tab (HaRM tries those first), or allow ping. |
| Alerts don't arrive | Press **Send a test** in **Settings > Status and actions > Alerts**; the list under it shows why each one failed. For Gmail or Outlook, use an app password. ntfy: check the phone is subscribed to exactly the same topic. |
| An action says the machine "only speaks an older kind of SSH" | Edit the action and tick **Older SSH**. If it still fails, paste the `-o …` settings from an ssh command that works into **Other SSH settings**. |
| An action says the machine's key changed | Normal after reinstalling it or replacing its iLO or iDRAC card: choose **Trust the new key and run**. If nothing changed, find out why first. |
| Lost the password *and* the recovery code | Stored logins can't be recovered; that's what keeps them safe. Everything else is still readable from a backup. |

Still stuck? Tell us in **#harm-feedback** on the [ZomBeatz Discord](https://discord.zombeatzmedia.com) (or type `/bug` there). Say what you did, what happened and what you expected, your HaRM version and how you run it (both in **Settings > About**, with a **Copy** button), and add a screenshot and any error message (on Docker: `docker logs zoms-harm`). No Discord? Use **Report on GitHub** or email [info@zombeatzmedia.com](mailto:info@zombeatzmedia.com).

## Security

- Logins are encrypted (AES-256-GCM) with a key that only your master password or recovery code unlocks. Nobody can read them from a copied database.
- HaRM locks itself after 30 minutes idle (change it in **Settings > Locking and security**). Optional two-factor login is in **Settings**.
- Every change, sign-in, password reveal, action run, terminal, file change, command and export is recorded in the **Audit log**.
- A **web page through SSH** only lets in the browser that opened it (by its address), and closes when HaRM locks. Computers that reach HaRM from the same address (like several behind one VPN or router) could reach it too while it's open.
- The **terminal in HaRM** only works while HaRM is unlocked and never stores what you type. Logins leave HaRM only in an **Export for Bitwarden**, which asks for the master password again.
- **Actions** run commands on your machines with your saved logins, so they only work while HaRM is unlocked. Their results are encrypted like your logins. HaRM never allows SSH settings that could run a program on its own computer.
- Proxmox and UniFi certificates are remembered the first time HaRM connects. If one changes, HaRM asks before sending its token again.
- **Background checks** and **alerts** work while HaRM is locked, so their logins and passwords are encrypted with key files in the data folder (`background.key`, `alerts.key`), not your master password. Anyone with the data folder can use them: give them limited accounts.
- Only install HaRM's certificate on **your own** devices. Keep `data/tls/harm-ca.key` private: anyone with that file could impersonate websites to phones that trust it.
- **Update now** installs only what ZomBeatz Media released: each release's checksums are signed with a key that only the release build has, and HaRM checks the signature first.
- HaRM is meant for your home network. Don't expose it directly to the internet. For access away from home, use a VPN into your home network (for example your router's VPN).
