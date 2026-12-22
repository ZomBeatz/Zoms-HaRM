"""Update now: replace this HaRM with the newest release, when the person presses the button.

    Windows (the installer)   downloads the setup .exe, checks it, and runs it quietly. The setup closes
                              HaRM, replaces it, and starts it again (packaging/windows/zoms-harm.iss).
    Linux AppImage            downloads the new file next to the old one, checks it, tries it with
                              --version, swaps it in, and restarts the server on it.
    .deb, .rpm                on a desktop: downloads and checks the package, then the system's own
                              password prompt (pkexec) installs it with apt-get, dnf or zypper, and the
                              server restarts on the new files. Without a desktop: the one command to run.
    Docker                    the one command to run (a container can't replace itself).
    a git copy (the service)  the one command to run: install-server.sh's service may not change HaRM's own
                              files (ProtectSystem=strict), and that protection stays.

Only this project's own release files are fetched, over HTTPS, and a file is used only when its SHA-256
matches the release's SHA256SUMS.txt, and that list carries ZomBeatz Media's signature (harm/signing.py).
The checksum catches a damaged download; the signature means a changed release on GitHub isn't enough to
get something else installed.
"""

import hashlib
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from . import __version__, db, signing

RELEASES = "https://github.com/ZomBeatz/Zoms-HaRM/releases/download"
HOSTS = ("github.com", ".githubusercontent.com")  # where GitHub serves release files from
MAX_BYTES = 600_000_000
WORK = db.DB_PATH.parent / "updates"

_state: dict = {"step": "idle"}
_lock = threading.Lock()


class UpdateError(Exception):
    pass


def kind() -> str:
    """How this HaRM was installed: windows, appimage, deb, rpm, docker or source."""
    if os.environ.get("HARM_IN_DOCKER") or Path("/.dockerenv").exists():
        return "docker"
    if not getattr(sys, "frozen", False):
        return "source"
    if os.name == "nt":
        return "windows"
    if Path(os.environ.get("APPIMAGE") or "/nonexistent").is_file():
        return "appimage"
    return "deb" if Path("/var/lib/dpkg/info/zoms-harm.list").exists() else "rpm"


def file_name(k: str, version: str) -> str:
    """The release file for each kind (the names .github/workflows/build.yml makes)."""
    return {"windows": f"Zoms-HaRM_{version}_x64-setup.exe", "appimage": f"Zoms-HaRM_{version}_amd64.AppImage",
            "deb": f"zoms-harm_{version}_amd64.deb", "rpm": f"zoms-harm-{version}-1.x86_64.rpm"}[k]


SOURCE = Path(__file__).resolve().parent.parent  # a copy run from source: the repository folder
SERVICE = Path("/etc/systemd/system/zoms-harm.service")  # made by scripts/install-server.sh


def _asks_password() -> bool:
    """A .deb or .rpm on a desktop: the system's own password prompt can install the package."""
    return (os.name != "nt" and hasattr(os, "geteuid") and os.geteuid() != 0 and bool(shutil.which("pkexec"))
            and bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")))


def _installer(k: str, package: Path) -> list[str] | None:
    """The package tool that installs a downloaded .deb or .rpm, as an absolute path for pkexec."""
    if k == "deb" and shutil.which("apt-get"):
        return [shutil.which("apt-get"), "install", "-y", str(package)]
    if k == "rpm" and shutil.which("zypper"):
        return [shutil.which("zypper"), "--non-interactive", "install", "--allow-unsigned-rpm", str(package)]
    if k == "rpm" and shutil.which("dnf"):
        return [shutil.which("dnf"), "install", "-y", str(package)]
    return None


def how(version: str) -> dict:
    """What the page offers: a button (can), the one command to run (command), or both (a .deb or .rpm
    on a desktop: the button, and the command for if the password prompt can't be used)."""
    k = kind()
    out = {"kind": k, "can": k in ("windows", "appimage"), "command": None, "asks_password": False, "restart": None}
    if not re.fullmatch(r"\d+\.\d+\.\d+", version or ""):
        return {**out, "can": False}
    if k == "docker":
        out["command"] = "docker compose pull && docker compose up -d"
    elif k == "deb":
        name = file_name(k, version)
        out["command"] = f"curl -fLO {RELEASES}/v{version}/{name} && sudo apt install ./{name}"
    elif k == "rpm":
        tool = "zypper install --allow-unsigned-rpm" if shutil.which("zypper") else "dnf install"
        out["command"] = f"sudo {tool} {RELEASES}/v{version}/{file_name(k, version)}"
    elif k == "source" and os.name != "nt" and (SOURCE / ".git").exists() and (SOURCE / "requirements.txt").exists():
        service = SERVICE.exists()
        out["command"] = (f"cd {shlex.quote(str(SOURCE))} && git fetch --tags && git merge --ff-only v{version}"
                          f" && .venv/bin/pip install -r requirements.txt" + (" && sudo systemctl restart zoms-harm" if service else ""))
        out["restart"] = None if service else "panel"
    if k in ("deb", "rpm"):
        out["restart"] = "panel"
        if _asks_password() and _installer(k, Path("x")):
            out["can"] = out["asks_password"] = True
    return out


def state() -> dict:
    return dict(_state)


def _set(step: str, **more) -> None:
    global _state
    _state = {"step": step, "version": _state.get("version"), **more}


def start(version: str, before_restart=lambda: None) -> None:
    """Start updating to `version` in the background. state() says how it's going."""
    global _state
    k = kind()
    if not how(version)["can"]:
        raise UpdateError("This HaRM can't replace itself. Use the command shown instead")
    if not re.fullmatch(r"\d+\.\d+\.\d+", version or ""):
        raise UpdateError("There's no newer version to install")
    with _lock:
        if _state["step"] not in ("idle", "failed"):
            raise UpdateError("An update is already running")
        _state = {"step": "downloading", "version": version, "pct": 0}
    threading.Thread(target=_run, args=(k, version, before_restart), daemon=True).start()


def _run(k: str, version: str, before_restart) -> None:
    try:
        _snapshot()
        {"windows": _windows, "appimage": _appimage}.get(k, lambda v, b: _package(k, v, b))(version, before_restart)
    except UpdateError as e:
        _set("failed", error=str(e))
    except Exception as e:  # noqa: BLE001  (shown to the person; HaRM keeps running as it was)
        _set("failed", error=f"The update didn't work ({type(e).__name__}: {e})")


def _snapshot() -> None:
    """A copy of the database as it was before the update (secrets inside stay encrypted)."""
    folder = db.DB_PATH.parent / "backups"
    folder.mkdir(mode=0o700, exist_ok=True)
    target = folder / "before-update.db"
    target.unlink(missing_ok=True)
    conn = db.connect()
    try:
        conn.execute("VACUUM INTO ?", (str(target),))
    finally:
        conn.close()
    os.chmod(target, 0o600)


# ---------------------------------------------------------------- downloading and checking

def _open(url: str):
    r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": f"Zoms-HaRM/{__version__}"}), timeout=30)
    at = urlparse(r.geturl())  # after GitHub's redirect to its file server
    if at.scheme != "https" or not (at.hostname == HOSTS[0] or (at.hostname or "").endswith(HOSTS[1])):
        r.close()
        raise UpdateError("The download went somewhere unexpected, so nothing was installed")
    return r


def _expected(version: str, name: str) -> str:
    """The file's SHA-256 from the release's SHA256SUMS.txt, once its signature checks out."""
    with _open(f"{RELEASES}/v{version}/SHA256SUMS.txt") as r:
        data = r.read(100_000)
    try:
        with _open(f"{RELEASES}/v{version}/SHA256SUMS.txt.minisig") as r:
            sig = r.read(10_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise UpdateError("The release isn't signed, so nothing was installed. Download it from the release page instead") from e
        raise
    try:
        trusted = signing.verify(data, sig)
    except (signing.SignatureError, ValueError) as e:
        raise UpdateError(f"The release's signature doesn't check out ({e}), so nothing was installed") from e
    if trusted != signing.trusted_comment(version):
        raise UpdateError("The release's signature is for another version, so nothing was installed")
    text = data.decode("utf-8", "replace")
    for line in text.splitlines():
        m = re.fullmatch(r"([0-9a-fA-F]{64})\s+\*?(.+)", line.strip())
        if m and m.group(2) == name:
            return m.group(1).lower()
    raise UpdateError("The release has no checksum for this file, so nothing was installed")


def _fetch(version: str, name: str, dest: Path) -> None:
    """Download a release file to `dest` and check it. Raises (and removes it) unless it matches."""
    try:
        want = _expected(version, name)
        digest, got = hashlib.sha256(), 0
        with _open(f"{RELEASES}/v{version}/{name}") as r, open(dest, "wb") as fh:
            size = int(r.headers.get("Content-Length") or 0)
            while chunk := r.read(1 << 18):
                got += len(chunk)
                if got > MAX_BYTES:
                    raise UpdateError("The download is far bigger than HaRM, so nothing was installed")
                fh.write(chunk)
                digest.update(chunk)
                _set("downloading", pct=min(100, got * 100 // size) if size else None)
            fh.flush()
            os.fsync(fh.fileno())
        _set("checking")
        if digest.hexdigest() != want:
            raise UpdateError("The download doesn't match its checksum, so nothing was installed. Try again")
    except UpdateError:
        dest.unlink(missing_ok=True)
        raise
    except OSError as e:
        dest.unlink(missing_ok=True)
        raise UpdateError(f"Couldn't download the update ({getattr(e, 'reason', None) or e}). HaRM wasn't changed") from e


def clean_env() -> dict:
    """The environment for the new version: without what PyInstaller and the AppImage added for this one."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("_PYI_", "_MEIPASS")) and k not in ("APPIMAGE", "APPDIR", "ARGV0", "OWD", "HARM_LOG")}
    if "LD_LIBRARY_PATH_ORIG" in env:
        env["LD_LIBRARY_PATH"] = env.pop("LD_LIBRARY_PATH_ORIG")
    elif getattr(sys, "frozen", False):
        env.pop("LD_LIBRARY_PATH", None)
    return env


# ---------------------------------------------------------------- Windows

def _windows(version: str, _before_restart) -> None:
    # A new empty folder of our own: a setup program loads DLLs that sit next to it.
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=WORK))
    setup = folder / file_name("windows", version)
    _fetch(version, setup.name, setup)
    _set("installing")
    p = subprocess.Popen([str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-"], cwd=folder,
                         env=clean_env(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=0x00000200 | 0x00000008)  # its own group, no console: it outlives HaRM
    # The setup closes this program, so getting past here means it stopped before that.
    code = p.wait()
    raise UpdateError(f"The installer stopped before it finished (code {code}). Download it from the release page instead")


# ---------------------------------------------------------------- AppImage

def _appimage(version: str, before_restart) -> None:
    target = Path(os.environ["APPIMAGE"]).resolve()
    if not os.access(target.parent, os.W_OK):
        raise UpdateError(f"HaRM can't write to {target.parent}. Download the new AppImage and replace the file there yourself")
    # Next to the old file, so putting it in place is one step: it's the old one or the new one, never half.
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".zoms-harm-", suffix=".part")
    os.close(fd)
    new = Path(tmp)
    try:
        _fetch(version, file_name("appimage", version), new)
        os.chmod(new, target.stat().st_mode & 0o777 | 0o100)
        p = subprocess.run([str(new), "--version"], capture_output=True, text=True, timeout=90, env=clean_env(), cwd="/")
        if p.returncode != 0 or p.stdout.strip() != version:
            raise UpdateError("The new version didn't start on this computer, so the old one was kept")
        os.replace(new, target)
    finally:
        new.unlink(missing_ok=True)
    _restart(target, before_restart)


# ---------------------------------------------------------------- .deb and .rpm

def _package(k: str, version: str, before_restart) -> None:
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(mode=0o700, parents=True, exist_ok=True)
    package = Path(tempfile.mkdtemp(dir=WORK)) / file_name(k, version)
    _fetch(version, package.name, package)
    tool = _installer(k, package)
    if not tool:
        raise UpdateError("HaRM couldn't find apt-get, dnf or zypper here. Use the command instead")
    _set("asking")  # the system's password prompt is on the computer's screen now
    try:
        p = subprocess.run([shutil.which("pkexec") or "pkexec", *tool], stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=900, env=clean_env(), cwd="/")
    except subprocess.TimeoutExpired:
        raise UpdateError("Nobody typed the computer's password, so nothing was installed")
    finally:
        package.unlink(missing_ok=True)
    if p.returncode in (126, 127):  # pkexec: the prompt was closed, the password was wrong, or there's no prompt
        raise UpdateError("The computer didn't get its password, so nothing was installed")
    if p.returncode != 0:
        last = ((p.stderr or "").strip() or (p.stdout or "").strip()).splitlines()[-1:]
        raise UpdateError("Installing didn't work" + (f" ({last[0][:200]})" if last else ""))
    target = Path(sys.executable).resolve()
    v = subprocess.run([str(target), "--version"], capture_output=True, text=True, timeout=90, env=clean_env(), cwd="/")
    if v.returncode != 0 or v.stdout.strip() != version:
        raise UpdateError("The new version is installed, but this one is still running. Press Restart in the Zom's HaRM app")
    _restart(target, before_restart)


def _restart(target: Path, before_restart) -> None:
    _set("restarting")
    time.sleep(1.5)  # let the page hear about it
    before_restart()
    # The same process, now running the new file with the same options: the control panel still finds it.
    os.chdir("/")
    env = clean_env()
    if os.environ.get("HARM_LOG"):
        env["HARM_LOG"] = os.environ["HARM_LOG"]
    os.execve(target, [str(target), "--server", *sys.argv[1:]], env)


def sweep() -> None:
    """At startup: remove the last update's setup file."""
    shutil.rmtree(WORK, ignore_errors=True)
