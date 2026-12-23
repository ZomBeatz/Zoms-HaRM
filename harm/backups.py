"""HaRM's own backups: one a day, a copy of it on another disk, and restoring one.

A backup is the whole database in one file (saved logins stay encrypted inside). Three rules:

* A backup only counts once it's complete. It's written under a temporary name, opened and checked,
  and only then gets its real one, so a power cut or a full disk never leaves half a backup that
  looks like today's.
* A backup or copy that fails is said out loud: on Home, and by the alerts if they're on.
* Restoring never destroys anything. The backup is upgraded and its password checked before HaRM's
  own database is touched, and what HaRM held until then is saved first, as a backup of its own.

Restoring writes into the live database (SQLite's backup API, one transaction) instead of swapping
files, so it also works on Windows, where a file in use can't be replaced.
"""

import json
import os
import re
import secrets
import shutil
import sqlite3
import sys
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePath

from . import __version__, alerts, db, monitor

DIR = db.DB_PATH.parent / "backups"
COPY_KEEP = (7, 14, 30, 90)
COPY_LATE = timedelta(days=2)  # a second place that got no copy for this long is a problem to look at
STEP = 4000  # pages (16 MB) put in at a time while restoring
UNDO_KEEP = 5  # "before a restore" backups kept
MAX_UPLOAD = 2 * 1024 ** 3
UPLOAD_LIFE = 3600  # an uploaded backup that wasn't restored is deleted after an hour
TS = "%Y-%m-%d %H:%M:%S"
DAILY = re.compile(r"^harm-\d{8}\.db$")  # only these are ever cleaned up: any other file there is the person's own
# What a backup holds, for "in this backup / in HaRM now".
COUNTED = ("devices", "credentials", "components", "racks", "locations", "networks", "services", "notes")

_lock = threading.RLock()  # one backup or restore at a time
_copy_lock = threading.Lock()  # its own: a share that hangs must not hold up backups and restoring
_failed: dict = {}  # the last daily backup that didn't work: {at, error}; empty when all is well
_uploads: dict[str, tuple[Path, float]] = {}


class BackupError(ValueError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).strftime(TS)


def _why(e: BaseException) -> str:
    """A failed backup in plain words."""
    text = str(getattr(e, "strerror", None) or e)
    low = text.lower()
    if "disk is full" in low or "no space" in low:
        return "the disk is full"
    if is_damage(e):
        return "HaRM's database is damaged"
    if "unable to open" in low or "permission denied" in low or "readonly" in low or "read-only" in low:
        return "HaRM can't write to its backups folder"
    return text or e.__class__.__name__


def is_damage(e: BaseException) -> bool:
    """The file itself is broken (not merely busy, missing or read-only)."""
    return isinstance(e, sqlite3.DatabaseError) and any(
        t in str(e).lower() for t in ("malformed", "not a database", "file is encrypted"))


# --------------------------------------------------------------------------- reading a backup

def _uri(path: PurePath) -> str:
    """A file as an address SQLite takes. A Windows share (\\\\nas\\backups, and a drive letter mapped to one)
    comes out as file://nas/…, which SQLite refuses: it wants file:////nas/…"""
    u = path.as_uri()
    return u if u.startswith("file:///") else "file:////" + u[len("file://"):]


def _open(path: Path) -> sqlite3.Connection:
    """A backup, read-only. immutable: nothing else writes it, so no -wal or -shm files appear next to it."""
    conn = sqlite3.connect(f"{_uri(Path(path).resolve())}?mode=ro&immutable=1", uri=True, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _check(conn: sqlite3.Connection) -> None:
    row = conn.execute("PRAGMA quick_check(1)").fetchone()
    if not row or row[0] != "ok":
        raise BackupError("the backup is damaged")


def _meta(conn: sqlite3.Connection, key: str) -> str | None:
    try:
        return db.get_meta(conn, key)
    except sqlite3.DatabaseError:
        return None


def _json(text: str | None) -> dict:
    try:
        v = json.loads(text or "{}")
    except ValueError:
        return {}
    return v if isinstance(v, dict) else {}


def counts(conn: sqlite3.Connection) -> dict:
    out = {}
    for t in COUNTED:
        try:
            out[t] = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        except sqlite3.DatabaseError:  # a table an older version didn't have yet
            out[t] = 0
    return out


def inspect(path: Path) -> dict:
    """What's in a backup, once it's sure that it is one, and one this HaRM can restore."""
    try:
        conn = _open(path)
    except sqlite3.Error as e:
        raise BackupError("That file can't be opened") from e
    try:
        try:
            tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            if not {"meta", "devices"} <= tables:
                raise BackupError("That isn't a HaRM backup. Pick a file that ends in .db, from HaRM's backups folder or Download backup")
            _check(conn)
            # HaRM's own database has no triggers, views or virtual tables. A file with any was changed by something else.
            if conn.execute("SELECT 1 FROM sqlite_master WHERE type IN ('trigger', 'view') OR UPPER(sql) LIKE 'CREATE VIRTUAL%'").fetchone():
                raise BackupError("That file has parts HaRM never makes, so it won't be restored")
        except sqlite3.DatabaseError as e:
            raise BackupError("That file is damaged, or isn't a HaRM backup. Try another one") from e
        except BackupError as e:
            raise BackupError("That backup is damaged. Try another one") if "is damaged" in str(e) else e
        info = _json(_meta(conn, "backup_info"))
        try:
            schema = int(_meta(conn, "schema_version") or 1)
        except ValueError:
            schema = 1
        if schema > db.SCHEMA_VERSION:
            made = f" (version {info['version']})" if info.get("version") else ""
            raise BackupError(f"That backup was made by a newer HaRM{made}. Update this one first, then restore it")
        if not _meta(conn, "pw"):
            raise BackupError("That backup is from before a master password was set, so there's nothing in it to restore")
        last = conn.execute("SELECT MAX(ts) FROM audit").fetchone()[0] if "audit" in tables else None
        return {"at": info.get("at") or last or datetime.fromtimestamp(Path(path).stat().st_mtime, timezone.utc).strftime(TS),
                "version": info.get("version"), "counts": counts(conn), "totp": _meta(conn, "totp") is not None,
                "size": Path(path).stat().st_size}
    finally:
        conn.close()


# --------------------------------------------------------------------------- making one

def _instance(conn: sqlite3.Connection) -> str:
    """A made-up name for this HaRM, so two of them never share (and clean up) one folder of copies."""
    v = db.get_meta(conn, "instance")
    if not v:
        v = secrets.token_hex(8)
        db.set_meta(conn, "instance", v)
        conn.commit()
    return v


def snapshot(target: Path) -> None:
    """The database as it is now, in `target`: complete and checked, or not there at all."""
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".part")
    tmp.unlink(missing_ok=True)
    try:
        conn = db.connect()
        try:
            _instance(conn)
            conn.execute("VACUUM INTO ?", (str(tmp),))
        finally:
            conn.close()
        os.chmod(tmp, 0o600)
        made = db.connect(tmp)
        try:
            db.set_meta(made, "backup_info", json.dumps({"at": _now(), "version": __version__}))
            made.commit()
            _check(made)
        finally:
            made.close()
        _to_disk(tmp)
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)


def _to_disk(path: Path) -> None:
    """Past the computer's memory and onto the disk, before the file gets its real name."""
    try:
        with open(path, "rb+") as f:
            os.fsync(f.fileno())
    except OSError:  # some network shares can't
        pass


def daily(folder: Path) -> list[Path]:
    """The daily backups in a folder, oldest first."""
    try:
        return sorted(p for p in folder.iterdir() if DAILY.match(p.name))
    except OSError:
        return []


def make(fresh: bool = False) -> str | None:
    """Today's backup, if it isn't made yet (`fresh`: again, with what's in HaRM now). Keeps as many
    days as Settings says."""
    with _lock:
        conn = db.connect()
        try:
            if db.get_meta(conn, "pw") is None:
                return None  # nothing in it yet (and it mustn't push out older backups)
            keep = monitor.settings(conn)["backup_keep"]
        finally:
            conn.close()
        target = DIR / f"harm-{datetime.now():%Y%m%d}.db"
        if target.exists() and not fresh and _whole(target):
            return None
        snapshot(target)
        for old in daily(DIR)[:-keep]:
            old.unlink(missing_ok=True)
        return target.name


_seen_whole: set = set()


def _whole(path: Path) -> bool:
    """Whether today's file is a complete backup (a HaRM before 0.3.9 could leave half of one). Looked at once."""
    st = path.stat()
    key = (path.name, st.st_size, st.st_mtime_ns)
    if key in _seen_whole:
        return True
    try:
        conn = _open(path)
        try:
            _check(conn)
        finally:
            conn.close()
    except (sqlite3.Error, BackupError):
        return False
    _seen_whole.add(key)
    return True


# --------------------------------------------------------------------------- the second place

def copy_conf(conn: sqlite3.Connection) -> dict:
    return {"dir": "", "keep": 14, "last": None, **_json(db.get_meta(conn, "backup_copy"))}


def _mount(folder: Path) -> str:
    """The drive or share a folder is on: where it's mounted (/mnt/nas, D:\\)."""
    p = folder.resolve()
    while p != p.parent and not os.path.ismount(p):
        p = p.parent
    return str(p)


def _disk(folder: Path) -> str:
    """Which disk a folder is on. Linux names it, so two parts of one btrfs disk count as one."""
    at = _mount(folder)
    if sys.platform.startswith("linux"):
        try:
            found = None
            for line in Path("/proc/self/mountinfo").read_text().splitlines():
                left, _, right = line.partition(" - ")
                f, r = left.split(), right.split()
                if re.sub(r"\\(\d{3})", lambda m: chr(int(m[1], 8)), f[4]) == at:
                    found = f"{r[0]}:{r[1]}" if r[1].startswith("/") else f"{r[0]}:{r[1]}:{f[2]}"
            if found:
                return found
        except (OSError, IndexError):
            pass
    return str(os.stat(folder).st_dev)


def same_disk(folder: Path) -> bool:
    try:
        return _disk(folder) == _disk(db.DB_PATH.parent)
    except OSError:
        return False


def _identity(path: Path) -> tuple[str | None, set]:
    conn = _open(path)
    try:
        return _meta(conn, "instance"), {v for v in (_meta(conn, "pw"), _meta(conn, "rc")) if v}
    finally:
        conn.close()


def _someone_elses(folder: Path) -> bool:
    """Whether the copies there are another HaRM's: this one would clean them up as its own."""
    for p in reversed(daily(folder)):
        try:
            theirs, their_keys = _identity(p)
        except sqlite3.Error:
            continue
        if not theirs and not their_keys:  # damaged: it says nothing about whose it is
            continue
        conn = db.connect()
        try:
            mine = db.get_meta(conn, "instance")
            keys = {v for v in (db.get_meta(conn, "pw"), db.get_meta(conn, "rc")) if v}
        finally:
            conn.close()
        return theirs != mine if theirs and mine else not (their_keys & keys)
    return False


OTHERS = ("Another HaRM's backups are in that folder. Make a new folder for this one, "
          "so neither deletes the other's")


def set_copy(conn: sqlite3.Connection, folder: str, keep: int) -> dict:
    """Choose the second place ("" for none). Raises BackupError when it wouldn't work."""
    conf = copy_conf(conn)
    if keep not in COPY_KEEP:
        raise BackupError("keep: 7, 14, 30 or 90")
    if folder:
        p = Path(folder).expanduser()
        if not p.is_absolute():
            raise BackupError("dir: enter the whole path, like /mnt/nas/harm-backups or D:\\HaRM backups")
        if not p.is_dir():
            raise BackupError(f"dir: {p} doesn't exist on the HaRM computer. Connect the drive or share, or create the folder")
        if p.resolve() == DIR.resolve():
            raise BackupError("dir: that's where HaRM already keeps its backups. Pick another disk")
        try:
            probe = p / ".harm-write-test"
            probe.write_bytes(b"ok")
            probe.unlink()
        except OSError as e:
            raise BackupError(f"dir: HaRM can't write there ({e.strerror or e})") from e
        if _someone_elses(p):
            raise BackupError(f"dir: {OTHERS}")
        folder = str(p)
        if folder != conf["dir"]:
            conf.update(last=None, ok_at=None)
        conf.update(mount=_mount(p), same_disk=same_disk(p), since=_now())
    conf.update(dir=folder, keep=keep)
    db.set_meta(conn, "backup_copy", json.dumps(conf))
    return conf


def _same(a: Path, b: Path) -> bool:
    """Byte for byte."""
    if a.stat().st_size != b.stat().st_size:
        return False
    with open(a, "rb") as x, open(b, "rb") as y:
        while True:
            p, q = x.read(1 << 20), y.read(1 << 20)
            if p != q:
                return False
            if not p:
                return True


def copy(fresh: bool = False) -> dict | None:
    """Copy the newest daily backup to the second place (a NAS share or USB drive connected to this
    computer), and keep the newest `keep` there. `fresh`: first back up what's in HaRM now, and
    compare the copy even if it looks fine. Returns what happened, or None when it's not set up."""
    with _copy_lock:
        conn = db.connect()
        try:
            conf = copy_conf(conn)
        finally:
            conn.close()
        if not conf["dir"]:
            return None
        target, now = Path(conf["dir"]), _now()
        result = {"at": now, "ok": False}
        try:
            make(fresh)
            newest = daily(DIR)[-1:]
            if not newest:
                raise BackupError("There's no backup to copy yet")
            src = newest[0]
            if not target.is_dir():
                raise BackupError(f"{target} isn't there. Is the drive or share connected?")
            at, was = _mount(target), conf.get("mount") or ""
            if at != was and was and Path(was).is_relative_to(at):
                # Its empty folder is still there, on HaRM's own disk: a copy in it would protect nothing.
                raise BackupError(f"{target} is only an empty folder right now. Is the drive or share connected?")
            conf["mount"] = at
            dest = target / src.name
            st = src.stat()
            looks_fine = dest.exists() and dest.stat().st_size == st.st_size and abs(dest.stat().st_mtime - st.st_mtime) < 3
            if not looks_fine or (fresh and not _same(src, dest)):
                if _someone_elses(target):
                    raise BackupError(OTHERS)
                tmp = target / (src.name + ".part")
                try:
                    shutil.copyfile(src, tmp)
                    _to_disk(tmp)
                    if not _same(src, tmp):
                        raise BackupError("The copy came out different from the backup. That disk may be failing")
                    os.utime(tmp, (st.st_atime, st.st_mtime))
                    os.replace(tmp, dest)
                finally:
                    tmp.unlink(missing_ok=True)
            for old in daily(target)[:-int(conf["keep"])]:
                old.unlink(missing_ok=True)
            result.update(ok=True, file=src.name, copies=len(daily(target)))
            conf["ok_at"] = now
            conf["same_disk"] = same_disk(target)
        except BackupError as e:
            result["error"] = str(e)
        except (OSError, sqlite3.Error) as e:
            result["error"] = _why(e)
        conf["last"] = result
        conf.setdefault("since", now)
        conn = db.connect()
        try:
            if copy_conf(conn)["dir"] == conf["dir"]:  # not changed in Settings meanwhile
                db.set_meta(conn, "backup_copy", json.dumps(conf))
                conn.commit()
        finally:
            conn.close()
        return result


# --------------------------------------------------------------------------- what needs a look

def _sentence(text: str) -> str:
    return text if text[-1:] in ".?!" else text + "."


def problems(conn: sqlite3.Connection) -> list[dict]:
    """For Home and the alerts: the daily backup didn't work, or the second place stopped getting copies."""
    out = []
    if _failed:
        out.append({"key": "daily", "level": "bad", "text": _sentence(f"HaRM's daily backup didn't work: {_failed['error']}")})
    conf = copy_conf(conn)
    last = conf["last"] or {}
    if conf["dir"] and last and not last.get("ok"):
        good = conf.get("ok_at") or conf.get("since") or last["at"]
        try:
            late = datetime.now(timezone.utc) - datetime.strptime(good, TS).replace(tzinfo=timezone.utc)
        except ValueError:
            late = COPY_LATE
        if late >= COPY_LATE:
            out.append({"key": "copy", "level": "warn",
                        "text": _sentence(f"No copy of HaRM's backup reached the second place for {late.days} days: {last.get('error') or 'it failed'}")})
    return out


_told: set | None = None


def tell(conn: sqlite3.Connection) -> list[dict]:
    """Alerts for backup problems, once each, and when they're over."""
    global _told
    if _told is None:
        try:
            _told = set(json.loads(db.get_meta(conn, "backup_alerted") or "[]"))
        except ValueError:
            _told = set()
    found = {p["key"]: p for p in problems(conn)}
    new, over, _told = set(found) - _told, _told - set(found), set(found)
    if new or over:
        try:
            db.set_meta(conn, "backup_alerted", json.dumps(sorted(found)) if found else None)
            conn.commit()
        except sqlite3.Error:  # a full disk: remembered until HaRM restarts
            conn.rollback()
    conf = alerts.config(conn)
    if not conf["enabled"]:
        return []
    events = [{"kind": "backup", "state": "down", "title": "HaRM's backup needs a look", "message": found[k]["text"]} for k in sorted(new)]
    if conf["recovery"]:
        events += [{"kind": "backup", "state": "up", "title": "HaRM's backups work again",
                    "message": "The daily backup was made." if k == "daily" else "The newest backup was copied to the second place."} for k in sorted(over)]
    return events


def run() -> None:
    """Hourly: today's backup if it's due, its copy, and a word if either doesn't work."""
    _sweep()
    try:
        make()
        _failed.clear()
    except Exception as e:  # noqa: BLE001  (never take the app down over a backup)
        _failed.update(at=_now(), error=_why(e))
        print(f"daily backup failed: {e}")
    try:
        copy()
    except Exception as e:  # noqa: BLE001
        print(f"backup copy failed: {e}")
    conn = db.connect()
    try:
        events = tell(conn)
    finally:
        conn.close()
    if events:
        alerts.deliver(events)


def make_now() -> dict:
    """Back up now: today's backup again, with everything in HaRM at this moment."""
    try:
        name = make(fresh=True)
    except Exception as e:  # noqa: BLE001
        _failed.update(at=_now(), error=_why(e))
        raise BackupError(f"The backup didn't work: {_failed['error']}") from e
    _failed.clear()
    return {"file": name}


# --------------------------------------------------------------------------- which ones there are

def _kind(name: str) -> str:
    return ("daily" if DAILY.match(name) else "update" if name == "before-update.db"
            else "undo" if name.startswith("before-restore-") else "other")


def listing(folder: Path, place: str) -> list[dict]:
    """The backups in a folder that can be restored, newest first. place: "here" or "copy" (the
    second place, where only the daily ones are HaRM's)."""
    out = []
    try:
        files = [p for p in folder.iterdir() if p.suffix == ".db" and p.is_file()]
    except OSError:
        return []
    for p in files:
        kind = _kind(p.name)
        if place == "copy" and kind != "daily":
            continue
        st = p.stat()
        out.append({"id": f"{place}:{p.name}", "name": p.name, "kind": kind, "place": place, "size": st.st_size,
                    "at": datetime.fromtimestamp(st.st_mtime, timezone.utc).strftime(TS)})
    return sorted(out, key=lambda b: b["at"], reverse=True)


def find(conn: sqlite3.Connection, ref: str) -> Path:
    """The file for an id from listing(), or an upload's. Anything else is refused, so an id can't
    reach a file outside the two folders."""
    place, _, name = str(ref).partition(":")
    if place == "upload":
        path, _at = _uploads.get(name, (None, 0))
        if path and path.exists():
            return path
        raise BackupError("That file isn't there any more. Choose it again")
    folder = {"here": str(DIR), "copy": copy_conf(conn)["dir"]}.get(place)
    if folder and name.endswith(".db") and not name.startswith(".") and not re.search(r"[/\\:\0]", name):
        path = Path(folder) / name
        if path.is_file() and not path.is_symlink():
            return path
    raise BackupError("That backup isn't there any more")


# --------------------------------------------------------------------------- a backup from a file

def new_upload() -> tuple[str, Path]:
    """A place for a file sent from the browser. One at a time: a new one replaces the last."""
    for token in list(_uploads):
        drop_upload(token)
    DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    token = secrets.token_urlsafe(16)
    path = DIR / f".upload-{token}.tmp"
    _uploads[token] = (path, time.monotonic())
    return token, path


def drop_upload(token: str) -> None:
    path, _at = _uploads.pop(token, (None, 0))
    if path:
        path.unlink(missing_ok=True)


def _sweep() -> None:
    """Leftovers: uploads nobody restored, and files a crash left half written."""
    for token, (_path, at) in list(_uploads.items()):
        if time.monotonic() - at > UPLOAD_LIFE:
            drop_upload(token)
    keep = {p for p, _ in _uploads.values()}
    with _lock:
        for pattern in (".upload-*.tmp*", ".restore-*.tmp*", "*.db.part*"):
            for p in DIR.glob(pattern):
                if p not in keep:
                    p.unlink(missing_ok=True)


# --------------------------------------------------------------------------- restoring

@contextmanager
def prepared(path: Path):
    """A copy of a backup, brought up to this version, ready to go in. The backup itself isn't touched."""
    inspect(path)
    DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = DIR / f".restore-{secrets.token_hex(6)}.tmp"
    try:
        shutil.copyfile(path, tmp)
        os.chmod(tmp, 0o600)
        db.init(tmp)
        conn = db.connect(tmp)
        try:
            yield conn
        finally:
            conn.close()
    except sqlite3.Error as e:
        raise BackupError(f"That backup couldn't be read: {_why(e)}") from e
    finally:
        for end in ("", "-wal", "-shm", "-journal"):
            Path(f"{tmp}{end}").unlink(missing_ok=True)


def _carry_over(conn: sqlite3.Connection, live: sqlite3.Connection) -> None:
    """What belongs to this computer and this moment, not to the backup."""
    here = copy_conf(live)
    if here["dir"]:  # an older backup must not quietly turn the second place off
        db.set_meta(conn, "backup_copy", json.dumps(here))
    if not db.get_meta(conn, "instance"):
        db.set_meta(conn, "instance", db.get_meta(live, "instance"))
    for k in ("backup_info", "backup_alerted", "alerts_held", "damaged"):
        db.set_meta(conn, k, None)
    # Its online states are old news: no "back online after 9 days" for each of them.
    conn.execute("UPDATE device_status SET alerted = 0")
    conn.execute("UPDATE service_status SET alerted = 0")
    conf = alerts.config(conn)
    if conf["enabled"]:
        db.set_meta(conn, "alerts", json.dumps({**conf, "enabled_at": _now()}))


def put_in(conn: sqlite3.Connection, wait: float = 30) -> str | None:
    """Replace HaRM's data with a prepared() backup's. Returns the id of the backup of how it was."""
    with _lock:
        live = db.connect()
        try:
            had = db.get_meta(live, "pw") is not None
            _carry_over(conn, live)
            conn.commit()
        finally:
            live.close()
        undo = None
        if had:
            stamp = f"before-restore-{datetime.now():%Y%m%d-%H%M%S}"
            name = next(n for i in range(1, 1000) if not (DIR / (n := f"{stamp}{f'-{i}' if i > 1 else ''}.db")).exists())
            try:
                snapshot(DIR / name)
            except (OSError, sqlite3.Error, BackupError) as e:
                raise BackupError(f"HaRM couldn't save how it is now first ({_why(e)}), so nothing was changed") from e
            undo = f"here:{name}"
        end = time.monotonic() + wait

        def progress(status, _remaining, _total):  # 101: SQLITE_DONE (while it's waiting, SQLite says 0 remaining)
            if status != 101 and time.monotonic() > end:
                raise BackupError("HaRM was too busy to restore it, so nothing was changed. Try again in a minute")

        live = db.connect()
        try:
            live.execute("PRAGMA busy_timeout = 500")
            conn.backup(live, pages=STEP, progress=progress, sleep=0.1)
        except sqlite3.Error as e:
            raise BackupError(f"Restoring it didn't work ({_why(e)}), so nothing was changed") from e
        finally:
            live.close()
        for old in sorted(DIR.glob("before-restore-*.db"))[:-UNDO_KEEP]:
            old.unlink(missing_ok=True)
        _failed.clear()
        return undo


def enter_again(conn: sqlite3.Connection) -> list[str]:
    """Saved secrets this computer can't open: their key files (alerts.key, background.key) aren't in
    backups, so on another computer they have to be entered once more."""
    from . import upkeep
    out = []
    sealed = _json(db.get_meta(conn, "alerts_secrets"))
    names = {"ntfy_token": "the ntfy token", "email_password": "the email password", "webhook_url": "the webhook address"}
    lost = [names[k] for k in names if k in sealed and k not in alerts.secrets(conn)]
    if lost:
        out.append(f"Alerts: enter {' and '.join(lost)} again in Settings > Status and actions")
    logins = upkeep.bg_logins(conn)
    gone = [d for d in logins if upkeep.bg_get(conn, int(d)) is None]
    if gone:
        out.append(f"Background checks: turn them on again for {len(gone)} machine{'s' if len(gone) != 1 else ''}, on the machine's Health tab")
    if db.get_meta(conn, "bg_proxmox") and upkeep.bg_proxmox(conn) is None:
        out.append("Background checks: turn them on again for Proxmox, in Settings > Status and actions")
    return out


# --------------------------------------------------------------------------- a database that won't open

def open_or_set_aside() -> None:
    """At startup. A database that's too damaged to open is moved out of the way (never deleted), and
    HaRM starts empty and offers its newest backup, instead of not starting at all."""
    try:
        db.init()
        return
    except sqlite3.DatabaseError as e:
        if not is_damage(e):
            raise
        print(f"the database is damaged: {e}")
    stamp = f"{datetime.now():%Y%m%d-%H%M%S}"
    name = f"harm-damaged-{stamp}.db"
    for end in ("", "-wal", "-shm"):
        src = Path(f"{db.DB_PATH}{end}")
        if src.exists():
            os.replace(src, db.DB_PATH.with_name(name + end))
    print(f"it was put aside as {name}; restore a backup from the first screen")
    db.init()
    conn = db.connect()
    try:
        db.set_meta(conn, "damaged", name)
        conn.commit()
    finally:
        conn.close()
