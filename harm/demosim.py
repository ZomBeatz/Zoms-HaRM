"""Made-up machines for the demo (HARM_DEMO=1), so the terminal, Files, Run on machines and actions
show what they do without reaching anything real.

Each demo device with an address gets a small pretend machine: a file system in memory (shared by
its terminal and Files) and a shell that knows the everyday commands (ls, cd, cat, df, uptime,
docker ps, qm list…). Nothing here opens a connection or runs a program. The file systems start
fresh whenever the demo server starts.
"""

import io
import posixpath
import secrets
import sys
import tarfile
import time
from datetime import datetime

# The online demo runs in the browser (Pyodide), where nothing may wait: answers come at once.
IN_BROWSER = sys.platform == "emscripten"

try:
    import threading
    _Cond = threading.Condition
except ImportError:  # pragma: no cover
    _Cond = None

NOW = time.time()
DAY = 86400


# ---------------------------------------------------------------------------
# The machines
# ---------------------------------------------------------------------------

class Node:
    __slots__ = ("kind", "data", "kids", "mode", "mtime", "owner", "fake")

    def __init__(self, kind: str, data: bytes = b"", mode: str = "", mtime: float | None = None, owner: str = "root", fake: int = 0):
        self.kind = kind  # "d" or "f"
        self.data = data
        self.fake = fake  # a made-up size, for big files that only pretend to hold something
        self.kids: dict[str, "Node"] = {}
        self.mode = mode or ("755" if kind == "d" else "644")
        self.mtime = mtime or NOW - 3 * DAY
        self.owner = owner


def size_of(n: "Node") -> int:
    return n.fake or len(n.data)


class Machine:
    def __init__(self, name: str, kind: str, user: str, windows: bool = False):
        self.name, self.kind, self.user, self.windows = name, kind, user, windows
        self.root = Node("d")
        self.home = f"/C:/Users/{user}" if windows else ("/root" if user == "root" else f"/home/{user}")
        self.containers: list[dict] = []

    def put(self, path: str, text: str = "", *, ago: float = 3, mode: str = "", size: int = 0, owner: str = "") -> None:
        """A file (or, with a trailing /, a folder) and the folders above it."""
        parts = [p for p in path.split("/") if p]
        node = self.root
        for p in parts[:-1]:
            node = node.kids.setdefault(p, Node("d", owner=owner or "root"))
        last = parts[-1]
        if path.endswith("/"):
            node.kids.setdefault(last, Node("d", mode=mode, mtime=NOW - ago * DAY, owner=owner or "root"))
        else:
            node.kids[last] = Node("f", text.encode(), mode, NOW - ago * DAY, owner or "root", fake=size)

    def find(self, path: str) -> Node | None:
        node = self.root
        for p in [p for p in path.split("/") if p]:
            if node.kind != "d" or p not in node.kids:
                return None
            node = node.kids[p]
        return node


def _linux_base(m: Machine, os_line: str) -> None:
    u = m.user
    own = "" if u == "root" else u
    m.put("/etc/hostname", m.name + "\n")
    m.put("/etc/os-release", f'PRETTY_NAME="{os_line}"\nNAME="{os_line.split()[0]}"\n')
    m.put("/etc/hosts", "127.0.0.1 localhost\n10.20.0.10 pve1.home.lan pve1\n10.20.0.11 pve2.home.lan pve2\n"
                        "10.20.0.20 vault.home.lan vault\n192.168.10.53 pi-dns.home.lan pi-dns\n")
    m.put("/etc/ssh/sshd_config", "Port 22\nPermitRootLogin prohibit-password\nPasswordAuthentication yes\n", ago=40)
    m.put("/var/log/syslog", "\n".join(f"Nov {20 + i % 4} 0{i % 10}:1{i % 6}:0{i % 9} {m.name} systemd[1]: Started daily apt upgrade and clean activities."
                                       for i in range(30)) + "\n", ago=0.01)
    m.put("/tmp/")
    m.put(f"{m.home}/.bashrc", "# ~/.bashrc\nalias ll='ls -l'\n", ago=200, owner=own)
    m.put(f"{m.home}/NOTES.txt", "Things to remember on this machine.\n", ago=12, owner=own)


def _build(name: str, os_name: str, dtype: str, user: str) -> Machine:
    low = f"{name} {os_name} {dtype}".lower()
    if "windows" in low:
        m = Machine(name, "windows", user, windows=True)
        h = m.home
        for f, size in (("Documents/budget-2026.xlsx", 48211), ("Documents/router-backup.cfg", 0), ("Downloads/VirtualBox-7.1.4.exe", 118_000_000),
                        ("Downloads/ubuntu-24.04.3-desktop-amd64.iso", 6_200_000_000), ("Pictures/rack-photo.jpg", 2_400_000)):
            m.put(f"{h}/{f}", "" if size else "hostname gateway\ninterface lan 192.168.10.1/24\n", size=size, ago=9)
        m.put(f"{h}/Desktop/todo.txt", "Back up the game saves to the NAS\r\nUpdate the GPU driver\r\n", ago=1)
        m.put("/C:/Windows/System32/drivers/etc/hosts", "# Copyright (c) Microsoft Corp.\r\n127.0.0.1 localhost\r\n", ago=300)
        m.put("/D:/Games/")
        m.put("/D:/Backups/alex-pc-2026-11-01.vhdx", size=80_000_000_000, ago=23)
        return m
    m = Machine(name, "linux", user)
    if "proxmox" in low or "hypervisor" in low:
        m.kind = "pve"
        _linux_base(m, "Debian GNU/Linux 13 (trixie)")
        m.put("/etc/pve/qemu-server/100.conf", "cores: 4\nmemory: 8192\nname: plex\nnet0: virtio,bridge=vmbr0\nscsi0: local-lvm:vm-100-disk-0,size=64G\n")
        m.put("/etc/pve/qemu-server/101.conf", "cores: 2\nmemory: 4096\nname: home-assistant\nnet0: virtio,bridge=vmbr0\n")
        m.put("/etc/network/interfaces", "auto vmbr0\niface vmbr0 inet static\n    address 10.20.0.10/24\n    gateway 10.20.0.1\n"
                                         "    bridge-ports eno1\n", ago=90)
        m.put("/var/lib/vz/template/iso/debian-13.2.0-amd64-netinst.iso", size=754_974_720, ago=20)
        m.put("/var/lib/vz/template/iso/ubuntu-24.04.3-live-server-amd64.iso", size=3_213_000_000, ago=45)
        m.put("/var/lib/vz/dump/vzdump-qemu-100-2026_11_22-02_00_04.vma.zst", size=21_400_000_000, ago=2)
        m.put("/var/lib/vz/dump/vzdump-qemu-101-2026_11_22-02_14_51.vma.zst", size=3_900_000_000, ago=2)
        m.put("/root/scripts/nightly-backup.sh", "#!/bin/sh\n# Every VM to the NAS at 2:00\nvzdump --all --storage vault --mode snapshot --compress zstd\n", mode="755", ago=30)
        m.put("/root/scripts/update.sh", "#!/bin/sh\napt update && apt full-upgrade -y\n", mode="755", ago=60)
    elif "docker" in low or name in ("plex",):
        m.kind = "docker"
        _linux_base(m, "Debian GNU/Linux 13 (trixie)" if "debian" in low else "Ubuntu 24.04.3 LTS")
        stacks = {"docker": {"nextcloud": "services:\n  app:\n    image: nextcloud:29-apache\n    ports: [\"8080:80\"]\n    restart: unless-stopped\n  db:\n    image: mariadb:11.4\n",
                             "monitoring": "services:\n  uptime-kuma:\n    image: louislam/uptime-kuma:1\n    ports: [\"3001:3001\"]\n",
                             "portainer": "services:\n  portainer:\n    image: portainer/portainer-ce:2.21.4\n    ports: [\"9443:9443\"]\n",
                             "paperless": "services:\n  paperless:\n    image: ghcr.io/paperless-ngx/paperless-ngx:2.13\n    ports: [\"8000:8000\"]\n"},
                  "plex": {"media": "services:\n  plex:\n    image: lscr.io/linuxserver/plex:latest\n    network_mode: host\n"
                                    "  tautulli:\n    image: lscr.io/linuxserver/tautulli:latest\n    ports: [\"8181:8181\"]\n"}}
        for proj, text in stacks.get(name, stacks["docker"]).items():
            m.put(f"/srv/{proj}/compose.yml", text, ago=14)
            m.put(f"/srv/{proj}/.env", "TZ=America/Chicago\n", mode="600", ago=14)
        if name == "docker":
            m.put("/srv/nextcloud/data/", ago=0.2)
    elif "pi" in low or "raspberry" in low:
        m.kind = "pi"
        _linux_base(m, "Raspberry Pi OS (Debian 12 bookworm)")
        m.put("/etc/pihole/pihole.toml", "[dns]\n  upstreams = [\"9.9.9.9\", \"1.1.1.1\"]\n  domain = \"home.lan\"\n", ago=8)
        m.put("/etc/pihole/custom.list", "10.20.0.10 pve1.home.lan\n10.20.0.11 pve2.home.lan\n10.20.0.20 vault.home.lan\n", ago=8)
    elif "dsm" in low or "nas" in low or "synology" in low:
        m.kind = "nas"
        _linux_base(m, "Synology DSM 7.2.2")
        for share, files_ in (("media", [("Movies/", 0), ("Music/", 0)]), ("backups", [("pve/", 0), ("alex-pc/", 0)]),
                              ("homes", [("alex/", 0)])):
            for f, _ in files_:
                m.put(f"/volume1/{share}/{f}")
    else:
        _linux_base(m, os_name or "Debian GNU/Linux 13 (trixie)")
    return m


_machines: dict[str, Machine] = {}
resolve = None  # set by main: host -> {"name", "os", "device_type"} or None


def machine(host: str, user: str = "root") -> Machine:
    key = f"{host}|{user}"
    if key not in _machines:
        d = (resolve(host) if resolve else None) or {}
        _machines[key] = _build(d.get("name") or host, d.get("os") or "", d.get("device_type") or "", user or "root")
        _machines[key].containers = d.get("containers") or []
    return _machines[key]


# ---------------------------------------------------------------------------
# The shell
# ---------------------------------------------------------------------------

def _human(n: int) -> str:
    for unit in ("", "K", "M", "G", "T"):
        if n < 1024 or unit == "T":
            return f"{n:.0f}{unit}" if unit == "" or n >= 10 else f"{n:.1f}{unit}"
        n /= 1024
    return str(n)


def _date(t: float) -> str:
    return datetime.fromtimestamp(t).strftime("%b %d %H:%M")


HELP = ("This is a pretend machine in the HaRM demo. Try: ls, cd, cat, pwd, df -h, free -h, uptime, ip -br a,\n"
        "uname -a, whoami, hostname, ps, systemctl status, docker ps, qm list, pvesm status, echo, mkdir, touch,\n"
        "rm, history, clear, exit. In your own HaRM this is a real SSH session.")


class Shell:
    def __init__(self, m: Machine):
        self.m, self.cwd, self.history = m, m.home, []

    def path(self, p: str) -> str:
        if not p or p == "~":
            return self.m.home
        if p.startswith("~/"):
            p = self.m.home + p[1:]
        return posixpath.normpath(posixpath.join(self.cwd, p))

    def prompt(self) -> str:
        where = "~" + self.cwd[len(self.m.home):] if self.cwd.startswith(self.m.home) else self.cwd
        sign = "#" if self.m.user == "root" else "$"
        return f"\x1b[1;32m{self.m.user}@{self.m.name}\x1b[0m:\x1b[1;34m{where}\x1b[0m{sign} "

    def run(self, line: str) -> tuple[str, int]:
        """What a command prints (with \\n line ends) and its exit code. Pipes and && run left to right."""
        out, code = "", 0
        for part in line.split("&&"):
            text = part.strip()
            if not text:
                continue
            seg = [s.strip() for s in text.split("|")]
            o, code = self._one(seg[0])
            for filt in seg[1:]:
                o = self._filter(filt, o)
            out += o
            if code:
                break
        return out, code

    def _filter(self, f: str, text: str) -> str:
        w = f.split()
        lines = text.splitlines()
        if w and w[0] == "grep" and len(w) > 1:
            pat = w[-1].strip("'\"")
            return "".join(ln + "\n" for ln in lines if pat.lower() in ln.lower()) if "-i" in w else "".join(ln + "\n" for ln in lines if pat in ln)
        if w and w[0] in ("head", "tail"):
            n = int(w[-1].lstrip("-n") or 10) if len(w) > 1 and w[-1].lstrip("-n").isdigit() else 10
            pick = lines[:n] if w[0] == "head" else lines[-n:]
            return "".join(ln + "\n" for ln in pick)
        if w and w[0] == "wc" and "-l" in w:
            return f"{len(lines)}\n"
        return text

    def _one(self, cmd: str) -> tuple[str, int]:  # noqa: C901  one long list of commands
        w = cmd.split()
        if not w:
            return "", 0
        c, args = w[0], w[1:]
        if c == "sudo":
            return self._one(" ".join(args))
        if c == "export" or ("=" in c and not c.startswith("=")):  # setting a variable
            return "", 0
        if c in ("for", "do", "done", "if", "then", "fi", "else", "[", "while"):  # loops and tests: the demo shell only nods
            return "", 0
        m = self.m
        flags = "".join(a[1:] for a in args if a.startswith("-") and not a.startswith("--"))
        names = [a for a in args if not a.startswith("-")]
        if c in ("help", "?"):
            return HELP + "\n", 0
        if c == "pwd":
            return self.cwd + "\n", 0
        if c == "cd":
            p = self.path(names[0] if names else "~")
            n = m.find(p)
            if not n or n.kind != "d":
                return f"-bash: cd: {names[0] if names else p}: No such file or directory\n", 1
            self.cwd = p
            return "", 0
        if c in ("ls", "ll", "dir"):
            long = "l" in flags or c == "ll"
            hidden = "a" in flags
            out = []
            for target in names or ["."]:
                p = self.path(target)
                n = m.find(p)
                if not n:
                    return f"ls: cannot access '{target}': No such file or directory\n", 2
                items = sorted(n.kids.items()) if n.kind == "d" else [(posixpath.basename(p), n)]
                items = [(k, v) for k, v in items if hidden or not k.startswith(".")]
                if long:
                    out.append(f"total {sum(size_of(v) for _, v in items) // 1024}")
                    for k, v in items:
                        perm = ("d" if v.kind == "d" else "-") + "".join(
                            ("r" if int(x) & 4 else "-") + ("w" if int(x) & 2 else "-") + ("x" if int(x) & 1 else "-") for x in v.mode[-3:])
                        size = 4096 if v.kind == "d" else size_of(v)
                        size_s = _human(size) if "h" in flags else str(size)
                        out.append(f"{perm} 1 {v.owner:<5} {v.owner:<5} {size_s:>6} {_date(v.mtime)} "
                                   + (f"\x1b[1;34m{k}\x1b[0m" if v.kind == "d" else (f"\x1b[1;32m{k}\x1b[0m" if v.mode.endswith("5") else k)))
                else:
                    out.append("  ".join(f"\x1b[1;34m{k}\x1b[0m" if v.kind == "d" else k for k, v in items))
            return "\n".join(x for x in out if x) + ("\n" if any(out) else ""), 0
        if c in ("cat", "less", "more"):
            out = ""
            for n_ in names:
                n = m.find(self.path(n_))
                if not n:
                    return out + f"cat: {n_}: No such file or directory\n", 1
                if n.kind == "d":
                    return out + f"cat: {n_}: Is a directory\n", 1
                if n.fake:
                    return out + f"cat: {n_}: (a binary file: download it in Files instead)\n", 1
                out += n.data.decode(errors="replace").replace("\r\n", "\n")
            return out, 0
        if c in ("nano", "vim", "vi", "mcedit"):
            return f"{c} works in your own HaRM. In the demo, open the file in 📁 Files to edit it.\n", 1
        if c in ("top", "htop", "watch"):
            return f"{c} works in your own HaRM (it's a real terminal there). Try ps or uptime here.\n", 1
        if c == "echo":
            text = " ".join(args)
            if ">" in text:
                body, _, dest = text.partition(">")
                append = dest.startswith(">")
                dest = dest.lstrip("> ").strip()
                p = self.path(dest)
                old = m.find(p)
                data = body.strip().strip("'\"") + "\n"
                m.put(p, ((old.data.decode(errors="replace") if old and append else "") + data))
                return "", 0
            return text.strip("'\"") + "\n", 0
        if c == "touch":
            for n_ in names:
                p = self.path(n_)
                if not m.find(p):
                    m.put(p, "", ago=0)
                    m.find(p).data = b""
                else:
                    m.find(p).mtime = time.time()
            return "", 0
        if c == "mkdir":
            for n_ in names:
                m.put(self.path(n_) + "/", ago=0)
            return "", 0
        if c == "rm":
            for n_ in names:
                p = self.path(n_)
                n = m.find(p)
                if not n:
                    return f"rm: cannot remove '{n_}': No such file or directory\n", 1
                if n.kind == "d" and "r" not in flags:
                    return f"rm: cannot remove '{n_}': Is a directory\n", 1
                parent = m.find(posixpath.dirname(p))
                parent.kids.pop(posixpath.basename(p), None)
            return "", 0
        if c == "whoami":
            return m.user + "\n", 0
        if c == "hostname":
            return m.name + "\n", 0
        if c == "id":
            return ("uid=0(root) gid=0(root) groups=0(root)\n" if m.user == "root"
                    else f"uid=1000({m.user}) gid=1000({m.user}) groups=1000({m.user}),27(sudo),998(docker)\n"), 0
        if c == "uname":
            kern = "6.14.11-4-pve" if m.kind == "pve" else ("6.12.47+rpt-rpi-v8" if m.kind == "pi" else "6.12.48-1-amd64")
            return (f"Linux {m.name} {kern} #1 SMP PREEMPT_DYNAMIC x86_64 GNU/Linux\n" if "a" in flags else "Linux\n"), 0
        if c == "uptime":
            h = sum(map(ord, m.name))
            load = 0.05 + (h % 90) / 100
            return (f" {datetime.now():%H:%M:%S} up {8 + h % 80} days,  {h % 24}:{h % 60:02d},  1 user,  "
                    f"load average: {load:.2f}, {load * .9:.2f}, {load * .8:.2f}\n"), 0
        if c == "date":
            return datetime.now().strftime("%a %b %d %H:%M:%S %Z %Y").replace("  ", " ") + "\n", 0
        if c == "df":
            rows = {"pve": [("/dev/mapper/pve-root", "94G", "32G", "58G", "36%", "/"), ("/dev/sdb1", "39T", "28T", "11T", "71%", "/mnt/media"),
                            ("vault:/volume1/backups", "11T", "4.8T", "6.2T", "44%", "/mnt/pve/vault")],
                    "nas": [("/dev/md0", "2.3G", "1.4G", "820M", "64%", "/"), ("/dev/mapper/cachedev_0", "43T", "19T", "24T", "44%", "/volume1")],
                    "pi": [("/dev/mmcblk0p2", "29G", "6.1G", "22G", "23%", "/"), ("/dev/mmcblk0p1", "510M", "75M", "436M", "15%", "/boot/firmware")]}
            r = rows.get(m.kind, [("/dev/sda1", "124G", "58G", "61G", "49%", "/"), ("/dev/sda15", "124M", "12M", "113M", "10%", "/boot/efi")])
            out = "Filesystem              Size  Used Avail Use% Mounted on\n"
            return out + "".join(f"{a:<23} {b:>5} {c_:>5} {d:>5} {e:>4} {f}\n" for a, b, c_, d, e, f in r), 0
        if c == "free":
            mem = {"pve": ("125Gi", "64Gi", "58Gi"), "pi": ("7.6Gi", "1.1Gi", "5.9Gi"), "nas": ("15Gi", "3.2Gi", "11Gi")}.get(m.kind, ("15Gi", "5.8Gi", "8.9Gi"))
            return (f"               total        used        free\nMem:   {mem[0]:>12} {mem[1]:>11} {mem[2]:>11}\n"
                    "Swap:          8.0Gi          0B       8.0Gi\n"), 0
        if c == "ip":
            ips = {"pve": "10.20.0.10/24", "pi": "192.168.10.53/24", "nas": "10.20.0.20/24"}.get(m.kind, "10.20.0.110/24")
            return f"lo               UNKNOWN        127.0.0.1/8 ::1/128\neth0             UP             {ips}\n", 0
        if c == "ps":
            procs = ["1 root      /sbin/init", "412 root      /usr/sbin/sshd -D", "530 root      /usr/sbin/cron -f"]
            procs += {"pve": ["1021 root      pvedaemon", "1104 root      pveproxy", "2817 root      /usr/bin/kvm -id 100 -name plex",
                              "2904 root      /usr/bin/kvm -id 101 -name home-assistant"],
                      "docker": ["880 root      /usr/bin/dockerd", "1290 root      containerd"],
                      "pi": ["640 pihole    /usr/bin/pihole-FTL -f"]}.get(m.kind, [])
            rows = [p.split(None, 2) for p in procs]
            return "    PID USER      COMMAND\n" + "".join(f"{a:>7} {b:<9} {c_}\n" for a, b, c_ in rows), 0
        if c == "systemctl":
            unit = names[-1] if len(names) > 1 else "ssh"
            return (f"● {unit}.service\n     Loaded: loaded (/lib/systemd/system/{unit}.service; enabled)\n"
                    f"     Active: active (running) since {datetime.fromtimestamp(NOW - 41 * DAY):%a %Y-%m-%d %H:%M:%S}; 41 days ago\n"), 0
        if c == "docker":
            if m.kind != "docker":
                return "-bash: docker: command not found\n", 127
            if names[:1] in (["ps"], ["container"]):
                out = "CONTAINER ID   IMAGE                                      STATUS          NAMES\n"
                for x in m.containers:
                    status = "Up 6 days" + (" (healthy)" if x.get("health") == "healthy" else "") if x["state"] == "running" else "Exited (0) 2 days ago"
                    if x["state"] != "running" and "a" not in flags:
                        continue
                    out += f"{format(sum(map(ord, x['name'])) * 7919, '012x')}   {x['image'][:40]:<42} {status:<15} {x['name']}\n"
                return out, 0
            return "Usage:  docker [OPTIONS] COMMAND  (try docker ps)\n", 0
        if c == "qm" and m.kind == "pve":
            return ("      VMID NAME                 STATUS     MEM(MB)    BOOTDISK(GB) PID\n"
                    "       100 plex                 running    8192              64.00 2817\n"
                    "       101 home-assistant       running    4096              32.00 2904\n"), 0
        if c == "pvesm" and m.kind == "pve":
            return ("Name             Type     Status           Total            Used       Available        %\n"
                    "local             dir     active        98497780        41205592        52242804   41.83%\n"
                    "local-lvm     lvmthin     active       832888832       199893319       632995513   24.00%\n"
                    "vault             nfs     active     11718885376      5126012160      6592873216   43.74%\n"), 0
        if c == "pveversion" and m.kind == "pve":
            return "pve-manager/9.0.11/3bf5476b8a4699e2 (running kernel: 6.14.11-4-pve)\n", 0
        if c == "pihole" and m.kind == "pi":
            return "  [✓] FTL is listening on port 53\n  [✓] Pi-hole blocking is enabled\n", 0
        if c == "racadm":
            return "Server power operation successful\n", 0
        if c == "fan":
            return f"Fan {names[1] if len(names) > 1 else 0}: max speed set to {names[-1] if names else 60}\n", 0
        if c == "power":
            return f"Server power {'on' if 'on' in names else 'off'}: request sent.\n", 0
        if c == "pct" and m.kind == "pve":
            return "VMID       Status     Lock         Name\n", 0
        if c in ("apt", "apt-get") and {"upgrade", "dist-upgrade", "full-upgrade", "install"} & set(names):
            return ("Reading package lists... Done\nBuilding dependency tree... Done\nCalculating upgrade... Done\n"
                    "The following packages will be upgraded:\n  openssl libssl3t64\n2 upgraded, 0 newly installed, 0 to remove.\n"
                    "Setting up openssl (3.5.4-1~deb13u1) ...\n"), 0
        if c == "systemctl" and names[:1] in (["reboot"], ["poweroff"]):
            return "The demo machines stay on. In your own HaRM this would really restart or shut down the machine.\n", 0
        if c == "systemctl" and names[:1] == ["restart"]:
            return "", 0
        if c == "docker" and names[:2] == ["image", "prune"]:
            return "Deleted Images:\nuntagged: nextcloud:29.0.8-apache\nTotal reclaimed space: 1.2GB\n", 0
        if c == "docker" and names[:1] == ["compose"]:
            return "[+] Pulling 2/2\n ✔ app Pulled\n ✔ db Pulled\n[+] Running 2/2\n ✔ Container app Started\n", 0
        if c in ("apt", "apt-get"):
            if names[:1] == ["update"]:
                return "Hit:1 http://deb.debian.org/debian trixie InRelease\nReading package lists... Done\n2 packages can be upgraded.\n", 0
            if names[:1] == ["list"]:
                return "Listing... Done\nopenssl/stable-security 3.5.4-1~deb13u1 amd64 [upgradable from: 3.5.1-1]\n", 0
            return f"{c} is pretend in the demo. In your own HaRM, Health > Install updates does this for you.\n", 0
        if c in ("reboot", "shutdown", "poweroff"):
            return "The demo machines stay on. In your own HaRM this would really restart the machine.\n", 1
        if c == "history":
            return "".join(f"  {i + 1:>3}  {h}\n" for i, h in enumerate(self.history)), 0
        if c == "ping":
            host = names[0] if names else "localhost"
            return (f"PING {host} 56(84) bytes of data.\n" + "".join(f"64 bytes from {host}: icmp_seq={i} ttl=64 time=0.{3 + i} ms\n" for i in range(1, 5))
                    + f"--- {host} ping statistics ---\n4 packets transmitted, 4 received, 0% packet loss\n"), 0
        if c in ("true", ":"):
            return "", 0
        if c == "false":
            return "", 1
        if c == "exit":
            return "", 0
        return f"-bash: {c}: command not found in the demo (type help to see what works here)\n", 127


def run_action(host: str, port: int, user: str, password, mode: str, command: str, sudo: bool = False, legacy: bool = False,
               options=None, timeout: int = 0, stdin_extra: str = "", key=None) -> dict:
    """remote.run_action, answered by the pretend machine at that address."""
    sh = Shell(machine(host, user or "root"))
    out, code = "", 0
    lines = [ln.strip() for ln in command.replace("\r\n", "\n").splitlines()]
    for ln in lines:
        if not ln or ln.startswith("#") or ln.startswith("#!"):
            continue
        o, code = sh.run(ln)
        out += o
        if code and mode != "lines":
            break
    return {"ok": code == 0, "exit_code": code, "output": out.rstrip("\n"), "ms": 180 + len(lines) * 40}


# ---------------------------------------------------------------------------
# The terminal (the same shape as terminal.Session)
# ---------------------------------------------------------------------------

class Terminal:
    def __init__(self, owner: str, label: str, host: str, user: str):
        self.id = secrets.token_urlsafe(16)
        self.owner, self.label = owner, label
        self.started = self.last_input = time.monotonic()
        self.chunks: list[tuple[int, str]] = []
        self.seq = 0
        self.ended: str | None = None
        self.cond = _Cond() if _Cond and not IN_BROWSER else None
        self.sh = Shell(machine(host, user))
        self.line = ""
        self.esc = ""
        m = self.sh.m
        self._add(f"Linux {m.name} · a pretend machine in the HaRM demo. Type \x1b[1mhelp\x1b[0m to see what works here.\r\n"
                  f"Last login: {datetime.fromtimestamp(NOW - 2 * DAY):%a %b %d %H:%M:%S %Y} from 192.168.10.50\r\n" + self.sh.prompt())

    def _add(self, text: str) -> None:
        if not text:
            return
        self.seq += 1
        self.chunks.append((self.seq, text))
        del self.chunks[:-400]
        if self.cond:
            with self.cond:
                self.cond.notify_all()

    def since(self, after: int, wait: float):
        if self.cond and not self.ended and not any(s > after for s, _ in self.chunks):
            with self.cond:
                self.cond.wait(min(wait, 10))
        return [c for c in self.chunks if c[0] > after], self.ended

    def write(self, text: str) -> None:
        if self.ended:
            from .terminal import TerminalError
            raise TerminalError("This terminal has closed")
        self.last_input = time.monotonic()
        out = ""
        for ch in text:
            if self.esc:  # arrow keys and the like: ignored
                self.esc += ch
                if len(self.esc) > 1 and (ch.isalpha() or ch == "~"):
                    self.esc = ""
                continue
            if ch == "\x1b":
                self.esc = ch
            elif ch in "\r\n":
                out += "\r\n"
                line, self.line = self.line.strip(), ""
                if line:
                    self.sh.history.append(line)
                if line == "clear":
                    out += "\x1b[2J\x1b[H"
                elif line in ("exit", "logout"):
                    self._add(out + "logout\r\n")
                    self.end("You signed out of the machine.")
                    return
                elif line:
                    o, _ = self.sh.run(line)
                    out += o.replace("\n", "\r\n")
                out += self.sh.prompt()
            elif ch in "\x7f\b":
                if self.line:
                    self.line = self.line[:-1]
                    out += "\b \b"
            elif ch == "\x03":
                self.line = ""
                out += "^C\r\n" + self.sh.prompt()
            elif ch == "\x0c":
                out += "\x1b[2J\x1b[H" + self.sh.prompt() + self.line
            elif ch == "\t" or ord(ch) < 32:
                pass
            else:
                self.line += ch
                out += ch
        self._add(out)

    def resize(self, cols: int, rows: int) -> None:
        pass

    def end(self, why: str) -> None:
        if self.ended:
            return
        self.ended = why
        if self.cond:
            with self.cond:
                self.cond.notify_all()
        # It stays listed (ended), so the page still hears why it closed.


def terminal_start(owner: str, label: str, host: str, user: str) -> Terminal:
    from . import terminal
    for k in [k for k, v in terminal._open.items() if isinstance(v, Terminal) and v.ended]:  # the closed ones, by now read
        terminal._open.pop(k, None)
    t = Terminal(owner, label, host, user)
    terminal._open[t.id] = t
    return t


# ---------------------------------------------------------------------------
# Files (the same shape as files.Session)
# ---------------------------------------------------------------------------

class Files:
    def __init__(self, owner: str, label: str, host: str, user: str):
        from .files import FilesError
        self.Err = FilesError
        self.id = secrets.token_urlsafe(12)
        self.owner, self.label, self.user = owner, label, user
        self.m = machine(host, user)
        self.home = self.m.home
        self.has_password = True
        self.last_used = time.monotonic()
        self.ended = ""

        class _NoLock:
            def locked(self):
                return False
        self.lock = _NoLock()

    def _node(self, path: str, want: str = "") -> Node:
        n = self.m.find(path)
        if not n:
            raise self.Err("That file or folder isn't there any more", "missing")
        if want and n.kind != want:
            raise self.Err("That's a folder" if n.kind == "d" else "That isn't a folder", "missing")
        return n

    def listdir(self, path: str, sudo: bool = False) -> dict:
        self.last_used = time.monotonic()
        path = posixpath.normpath(path or self.home)
        if self.m.windows and path == "/":
            ents = [{"name": k, "type": "d", "to": "d", "size": 0, "mtime": int(v.mtime), "mode": "", "owner": "", "group": "", "link": ""}
                    for k, v in sorted(self.m.root.kids.items())]
            return {"path": "/", "entries": ents, "cut": False, "windows": True}
        n = self._node(path, "d")
        ents = []
        for k, v in sorted(n.kids.items()):
            ents.append({"name": k, "type": v.kind, "to": v.kind, "size": 0 if v.kind == "d" else size_of(v), "mtime": int(v.mtime),
                         "mode": ("A" if v.kind == "f" else "D") if self.m.windows else v.mode,
                         "owner": "" if self.m.windows else v.owner, "group": "" if self.m.windows else v.owner, "link": ""})
        r = {"path": path, "entries": ents, "cut": False}
        if self.m.windows:
            r["windows"] = True
        return r

    def read_text(self, path: str, sudo: bool = False) -> str:
        n = self._node(path, "f")
        if size_of(n) > 1024 * 1024:
            raise self.Err("That file is over 1 MB: download it instead", "big")
        if n.fake or b"\0" in n.data[:4096]:
            raise self.Err("That isn't a text file: download it instead", "binary")
        return n.data.decode(errors="replace")

    def download(self, path: str, sink, sudo: bool = False) -> None:
        n = self._node(path, "f")
        data = f"(A made-up {_human(n.fake)}B file from the HaRM demo.)\n".encode() if n.fake else n.data
        sink(data)

    def upload(self, path: str, chunks, sudo: bool = False) -> int:
        data = b"".join(chunks)
        parent = self._node(posixpath.dirname(path) or "/", "d")
        parent.kids[posixpath.basename(path)] = Node("f", data, "644", time.time(), "" if self.m.windows else self.user)
        return len(data)

    def tar(self, folder: str, names: list[str], sink, sudo: bool = False) -> None:
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tf:
            def add(node: Node, name: str):
                ti = tarfile.TarInfo(name)
                ti.mtime = int(node.mtime)
                ti.mode = int(node.mode, 8) if node.mode.isdigit() else 0o644
                if node.kind == "d":
                    ti.type = tarfile.DIRTYPE
                    tf.addfile(ti)
                    for k, v in node.kids.items():
                        add(v, f"{name}/{k}")
                else:
                    data = b"(A made-up file from the HaRM demo.)\n" if node.fake else node.data
                    ti.size = len(data)
                    tf.addfile(ti, io.BytesIO(data))
            for n_ in names:
                add(self._node(posixpath.join(folder, n_)), n_)
        sink(buf.getvalue())

    def receive_tar(self, dest: str, data: bytes) -> int:
        with tarfile.open(fileobj=io.BytesIO(data)) as tf:
            for ti in tf:
                p = posixpath.join(dest, ti.name)
                if ti.isdir():
                    self.m.put(p + "/", ago=0)
                else:
                    self.m.put(p, ago=0)
                    self.m.find(p).data = tf.extractfile(ti).read()
        return len(data)

    def mkdir(self, path: str, sudo: bool = False) -> None:
        if self.m.find(path):
            raise self.Err("Something with that name is already there", "exists")
        self._node(posixpath.dirname(path), "d")
        self.m.put(path + "/", ago=0, owner="" if self.m.windows else self.user)

    def rename(self, path: str, to: str, sudo: bool = False) -> None:
        if self.m.find(to):
            raise self.Err("Something with that name is already there", "exists")
        n = self._node(path)
        dest = self._node(posixpath.dirname(to), "d")
        self._node(posixpath.dirname(path)).kids.pop(posixpath.basename(path))
        dest.kids[posixpath.basename(to)] = n

    def delete(self, path: str, sudo: bool = False) -> None:
        if path.rstrip("/") in ("", "/", self.home.rstrip("/")):
            raise self.Err("HaRM won't delete / or the home folder", "refused")
        self._node(path)
        self._node(posixpath.dirname(path)).kids.pop(posixpath.basename(path))

    def command(self, folder: str, cmd: str, sudo: bool = False) -> dict:
        sh = Shell(self.m)
        sh.cwd = folder
        if self.m.windows:
            low = cmd.strip().lower()
            if low in ("dir", "ls", "get-childitem", "gci"):
                n = self._node(folder, "d")
                text = "".join(f"{_date(v.mtime)}  {'<DIR>' if v.kind == 'd' else size_of(v):>14}  {k}\n" for k, v in sorted(n.kids.items()))
                return {"output": text.rstrip(), "exit_code": 0}
            if low in ("hostname",):
                return {"output": self.m.name.upper(), "exit_code": 0}
            return {"output": "In the demo, PowerShell knows dir and hostname. In your own HaRM this runs real PowerShell.", "exit_code": 1}
        out, code = sh.run(cmd)
        return {"output": out.rstrip("\n"), "exit_code": code}

    def end(self, why: str) -> None:
        if self.ended:
            return
        self.ended = why or "This file browser has closed"
        from . import files
        files._open.pop(self.id, None)


def files_start(owner: str, label: str, host: str, user: str) -> Files:
    from . import files
    f = Files(owner, label, host, user)
    files._open[f.id] = f
    return f


def copy_between(src: Files, folder: str, names: list[str], dst: Files, dest: str, sudo: bool = False) -> int:
    parts: list[bytes] = []
    src.tar(folder, names, parts.append, sudo)
    return dst.receive_tar(dest, b"".join(parts))
