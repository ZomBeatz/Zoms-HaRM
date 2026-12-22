"""Update now: replace this HaRM with the newest release, when the person presses the button.

    Windows (the installer)   downloads the setup .exe, checks it, and runs it quietly. The setup closes
                              HaRM, replaces it, and starts it again (packaging/windows/zoms-harm.iss).
    Linux AppImage            downloads the new file next to the old one, checks it, tries it with
                              --version, swaps it in, and restarts the server on it.
    .deb, .rpm                on a desktop: downloads and checks the package, then the system's own
                              password prompt (pkexec) installs it with apt-get, dnf or zypper, and the
                              server restarts on the new files. Without a desktop: the one command to run.
    Docker                    the one command to run (a container can't replace itself).
    a git copy                from the control panel: fetches the release's code, checks it's the exact code
                              the release was built from, tries it, and moves the folder to it.
    a git copy (the service)  the one command to run: install-server.sh's service may not change HaRM's own
                              files (ProtectSystem=strict), and that protection stays.

Only this project's own release files are fetched, over HTTPS, and a file is used only when its SHA-256
matches the release's SHA256SUMS.txt, and that list carries ZomBeatz Media's signature (harm/signing.py).
The checksum catches a damaged download; the signature means a changed release on GitHub isn't enough to
get something else installed. A git copy checks its code the same way: source-commit.txt in the release
names the commit, and the signed list covers that file.

The control panel (launcher/harm_launcher.py) updates HaRM too, also while the server is stopped. It runs
this file as its own program, which writes how it's going to a file, one JSON line at a time, and leaves the
restarting to the panel:

    python -m harm.updater check|auto|install VERSION|notify on|off --out FILE     (installed: zoms-harm --update …)
"""

import hashlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import urlparse

from . import __version__, db, signing

REPO = "https://github.com/ZomBeatz/Zoms-HaRM"
RELEASES = f"{REPO}/releases/download"
RELEASES_API = "https://api.github.com/repos/ZomBeatz/Zoms-HaRM/releases/latest"
HOSTS = ("github.com", ".githubusercontent.com")  # where GitHub serves release files from
MAX_BYTES = 600_000_000
WORK = db.DB_PATH.parent / "updates"

_state: dict = {"step": "idle"}
_lock = threading.Lock()
_report = lambda state: None  # noqa: E731  (the control panel's copy of this program writes it to a file)


class UpdateError(Exception):
    pass


# ---------------------------------------------------------------- is there a newer version?

_newest: dict = {}


def _version_tuple(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


def is_newer(latest: str, current: str = __version__) -> bool:
    """Newer than this copy. 0.4.0 is newer than its own betas (0.4.0-beta.1)."""
    a, b = _version_tuple(latest), _version_tuple(current)
    return bool(a) and (a > b or (a == b and "-" in current and "-" not in latest))


def newest(fresh: bool = False) -> dict:
    """The newest published release on GitHub, asked at most twice a day (Check now: at most once a minute)."""
    if _newest.get("at", 0) > time.time() - (60 if fresh else 12 * 3600):
        return _newest["data"]
    req = urllib.request.Request(RELEASES_API, headers={"Accept": "application/vnd.github+json",
                                                        "User-Agent": f"Zoms-HaRM/{__version__}"})
    with urllib.request.urlopen(req, timeout=8) as r:
        rel = json.loads(r.read())
    data = {"latest": str(rel.get("tag_name") or "").lstrip("v"), "url": rel.get("html_url"),
            "published": rel.get("published_at"), "notes": str(rel.get("body") or "")[:8000]}  # its CHANGELOG section
    _newest.update(at=time.time(), data=data)
    return data


# ---------------------------------------------------------------- how this copy updates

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


def how(version: str, panel: bool = False) -> dict:
    """What the page offers: a button (can), the one command to run (command), or both (a .deb or .rpm
    on a desktop: the button, and the command for if the password prompt can't be used).
    A git copy gets its button in the control panel (`panel`); the page points there (in_panel)."""
    k = kind()
    out = {"kind": k, "can": k in ("windows", "appimage"), "command": None, "asks_password": False, "restart": None,
           "in_panel": False}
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
        out["in_panel"] = not service and bool(shutil.which("git"))
        out["can"] = panel and out["in_panel"]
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
    _report(_state)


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


def _install(k: str, version: str) -> Path:
    """Put the new version in place of this one. Returns the program to start."""
    _snapshot()
    if k in ("deb", "rpm"):
        return _package(k, version)
    return {"windows": _windows, "appimage": _appimage, "source": _source}[k](version)


def _run(k: str, version: str, before_restart=None) -> None:
    """Install, then start again on the new version, or (no `before_restart`) say it's installed."""
    try:
        target = _install(k, version)
        if before_restart:
            _restart(target, before_restart)
        else:
            _set("installed")
    except UpdateError as e:
        _set("failed", error=str(e))
    except Exception as e:  # noqa: BLE001  (shown to the person; HaRM keeps running as it was)
        _set("failed", error=f"The update didn't work ({type(e).__name__}: {e})")


def _snapshot() -> None:
    """A copy of the database as it was before the update (secrets inside stay encrypted)."""
    if not db.DB_PATH.exists():  # updated from the control panel before HaRM's first start
        return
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


def _work() -> Path:
    """A new empty folder of our own (a Windows setup program loads DLLs that sit next to it)."""
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(mode=0o700, parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(dir=WORK))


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

def _windows(version: str) -> Path:
    folder = _work()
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

def _appimage(version: str) -> Path:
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
    return target


# ---------------------------------------------------------------- .deb and .rpm

def _package(k: str, version: str) -> Path:
    package = _work() / file_name(k, version)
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
    return target


# ---------------------------------------------------------------- a git copy (from the control panel)

def _cmd(args: list[str], problem: str, **kw) -> str:
    """Run a helper program and return what it printed. If it fails, `problem` and what it said are the error."""
    try:
        p = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=900, **kw)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise UpdateError(f"{problem} ({type(e).__name__})") from e
    if p.returncode != 0:
        said = ((p.stderr or "").strip() or (p.stdout or "").strip()).splitlines()
        said = [x for x in said if x.lower().startswith(("error:", "fatal:"))][:1] or said[-1:]
        raise UpdateError(problem + (f" ({said[0].strip()[:200]})" if said else ""))
    return p.stdout.strip()


def _source(version: str) -> Path:
    """Move this folder to the release's code: the exact commit the release was built from, tried first."""
    env = {**clean_env(), "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"}

    def git(*args: str, problem: str = "Git didn't work here, so nothing was updated") -> str:
        return _cmd(["git", "-C", str(SOURCE), *args], problem, env=env)

    if git("status", "--porcelain", "--untracked-files=no"):
        raise UpdateError("Files in HaRM's folder were changed by hand, so nothing was updated. Commit or undo those changes first")
    folder = _work()
    try:
        _fetch(version, "source-commit.txt", folder / "source-commit.txt")
        signed = (folder / "source-commit.txt").read_text().strip()
        _set("downloading", pct=None)
        git("fetch", "--quiet", "--no-tags", REPO, f"refs/tags/v{version}", problem="Couldn't download the update. HaRM wasn't changed")
        commit = git("rev-parse", "--verify", "FETCH_HEAD^{commit}")
        _set("checking")
        if commit != signed:
            raise UpdateError("The code on GitHub isn't what the release was built from, so nothing was installed")
        git("merge-base", "--is-ancestor", "HEAD", commit,
            problem="This folder has commits of its own, so HaRM can't move it to the new version. Merge it yourself")
        # Try it in a folder of its own first, with its packages and an empty data folder.
        new = folder / "new"
        new.mkdir()
        git("archive", "--format=zip", "-0", "-o", str(folder / "new.zip"), commit, "harm", "requirements.txt", "requirements-desktop.txt")
        with zipfile.ZipFile(folder / "new.zip") as z:
            z.extractall(new)
        _set("installing")
        lists = ["requirements.txt"]
        if importlib.util.find_spec("PySide6"):  # the control panel's packages live here too
            lists.append("requirements-desktop.txt")
        changed = [f for f in lists if not (SOURCE / f).exists() or (SOURCE / f).read_bytes() != (new / f).read_bytes()]
        if changed:
            _cmd([sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                  *[x for f in changed for x in ("-r", str(new / f))]], "Couldn't install the packages the new version needs", env=env, cwd=folder)
        trial = {**{k: v for k, v in env.items() if k != "HARM_DB"}, "HARM_DATA": str(folder / "data"), "PYTHONDONTWRITEBYTECODE": "1"}
        got = _cmd([sys.executable, "-c", "import harm.main; print(harm.main.__version__)"],
                   "The new version didn't start on this computer, so the old one was kept", env=trial, cwd=new)
        if got.splitlines()[-1:] != [version]:
            raise UpdateError("The new version didn't start on this computer, so the old one was kept")
        git("merge", "--quiet", "--ff-only", commit, problem="Git couldn't move HaRM's folder to the new version")
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return Path(sys.executable)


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


# ---------------------------------------------------------------- for the control panel

def _reporter(out: Path):
    """Add each new state to `out` as a line of JSON (adding never disturbs the panel reading it)."""
    last = []

    def report(state: dict) -> None:
        if last != [state]:
            last[:] = [dict(state)]
            with open(out, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(state) + "\n")
    return report


def _notify(on: bool | None = None) -> dict:
    """HaRM's own "Check for new versions" setting, read or changed. Without a database yet, there's none."""
    from . import monitor
    if not db.DB_PATH.exists():
        return {"ready": False, "enabled": False}
    try:
        conn = db.connect()
        try:
            if on is not None:
                monitor.save_settings(conn, {"update_check": on})
                conn.commit()
            return {"ready": True, "enabled": monitor.settings(conn)["update_check"]}
        finally:
            conn.close()
    except sqlite3.Error:
        return {"ready": False, "enabled": False}


def main(args: list[str]) -> int:
    """What the control panel runs (see the top of this file). auto checks only if the person said yes to it."""
    global _report, _state
    if len(args) < 3 or args[-2] != "--out" or args[0] not in ("check", "auto", "install", "notify"):
        print("usage: python -m harm.updater check|auto|install VERSION|notify on|off --out FILE", file=sys.stderr)
        return 2
    what, rest, _report = args[0], args[1:-2], _reporter(Path(args[-1]))
    if what == "install":
        version = rest[0] if rest else ""
        _state = {"step": "downloading", "version": version, "pct": None}
        _report(_state)
        if not how(version, panel=True)["can"] or not is_newer(version):
            _set("failed", error="This HaRM can't update itself to that version")
        else:
            _run(kind(), version)
        return 0 if _state["step"] == "installed" else 1
    out = {"step": "checked", "current": __version__, **_notify({"on": True, "off": False}.get(rest[0]) if rest else None)}
    if what == "check" or out["enabled"]:
        try:
            rel = newest()
            new = is_newer(rel["latest"])
            out.update(rel, newer=new, how=how(rel["latest"], panel=True) if new else None)
        except Exception:  # noqa: BLE001  (offline, or GitHub is busy)
            out["error"] = "GitHub didn't answer"
    _report(out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
