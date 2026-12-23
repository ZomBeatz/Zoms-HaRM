"""HaRM's own backups: what happens when one fails halfway, when the second place isn't there, and
restoring one, over the API of a real server and on its own. Uses throwaway databases.

    .venv/bin/python tests/backups_test.py
"""
import http.cookiejar
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path, PureWindowsPath

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="harm-backups-"))
os.environ.update(HARM_DB=str(TMP / "own" / "harm.db"), HARM_AUTO_BACKUP="0", HARM_MONITOR="0")
sys.path.insert(0, str(ROOT))

import pyotp  # noqa: E402

from harm import alerts, backups, crypto, db, updater, upkeep  # noqa: E402

PORT = 8093
PW, NEW_PW = "correct horse battery", "a different password 2"
results = []


def test(fn):
    try:
        fn()
        results.append(None)
        print(f"  ✓ {fn.__doc__}")
    except Exception as e:  # noqa: BLE001
        results.append(e)
        print(f"  ✗ {fn.__doc__}: {e}")
        traceback.print_exc()
    return fn


def sql(q, *a):
    conn = db.connect()
    try:
        rows = conn.execute(q, a).fetchall()
        conn.commit()
        return rows
    finally:
        conn.close()


def meta(key, value=...):
    conn = db.connect()
    try:
        if value is ...:
            return db.get_meta(conn, key)
        db.set_meta(conn, key, value if value is None or isinstance(value, str) else json.dumps(value))
        conn.commit()
    finally:
        conn.close()


def problems():
    conn = db.connect()
    try:
        return backups.problems(conn)
    finally:
        conn.close()


def choose(folder, keep=14):
    conn = db.connect()
    try:
        r = backups.set_copy(conn, str(folder), keep)
        conn.commit()
        return r
    finally:
        conn.close()


def refused(fn, words):
    try:
        fn()
    except backups.BackupError as e:
        assert words in str(e), e
        return
    raise AssertionError(f"expected it to be refused: {words}")


DEK = crypto.new_dek()
TODAY = f"harm-{datetime.now():%Y%m%d}.db"
db.init()

print("Making backups")


@test
def _():
    """a HaRM that isn't set up yet makes none, so it can't push out older ones"""
    assert backups.make() is None and backups.make(fresh=True) is None and not (backups.DIR / TODAY).exists()
    meta("pw", crypto.wrap_dek(PW, DEK, "pw"))
    meta("rc", crypto.wrap_dek("AAAAA-BBBBB", DEK, "rc"))
    sql("INSERT INTO devices (name) VALUES ('nas')")


@test
def _():
    """one a day, private, complete, with its time and version; Back up now makes today's again"""
    assert backups.make() == TODAY and backups.make() is None
    f = backups.DIR / TODAY
    assert os.name == "nt" or f.stat().st_mode & 0o077 == 0
    i = backups.inspect(f)
    assert i["counts"]["devices"] == 1 and i["version"] and i["at"][:10] == datetime.now(timezone.utc).strftime("%Y-%m-%d"), i
    assert meta("backup_info") is None, "only the backup says when it was made"
    sql("INSERT INTO devices (name) VALUES ('pve')")
    assert backups.make() is None and backups.inspect(f)["counts"]["devices"] == 1
    assert backups.make_now() == {"file": TODAY} and backups.inspect(f)["counts"]["devices"] == 2
    assert not list(backups.DIR.glob("*.part*"))


@test
def _():
    """half a backup (the power went out) is made again, and never copied"""
    f = backups.DIR / TODAY
    f.write_bytes(f.read_bytes()[:20000])
    assert backups.make() == TODAY and backups.inspect(f)["counts"]["devices"] == 2
    (backups.DIR / f"{TODAY}.part").write_bytes(b"half")
    backups._sweep()
    assert not (backups.DIR / f"{TODAY}.part").exists() and f.exists()


@test
def _():
    """a backup that fails leaves the old one alone, shows on Home, alerts once, and says when it's over"""
    sent, real, real_snap = [], alerts.deliver, backups.snapshot
    meta("alerts", {"enabled": True, "ntfy_on": True, "recovery": True})
    alerts.deliver = sent.extend
    f = backups.DIR / TODAY
    f.unlink()

    def full(_target):
        raise sqlite3.OperationalError("database or disk is full")
    try:
        backups.snapshot = full
        backups.run()
        backups.run()
        assert [p["text"] for p in problems()] == ["HaRM's daily backup didn't work: the disk is full."], problems()
        assert [e["state"] for e in sent] == ["down"] and "disk is full" in sent[0]["message"], sent
        backups.snapshot = real_snap
        backups.run()
        assert problems() == [] and f.exists() and [e["state"] for e in sent] == ["down", "up"], sent
    finally:
        alerts.deliver, backups.snapshot = real, real_snap
        meta("alerts", None)


@test
def _():
    """only HaRM's daily backups are cleaned up or copied, not other files in the folder"""
    for d in range(1, 21):
        shutil.copyfile(backups.DIR / TODAY, backups.DIR / f"harm-202601{d:02d}.db")
        (backups.DIR / f"harm-backup-202601{d:02d}-120000.db").write_bytes(b"downloaded")
    backups.make(fresh=True)
    assert len(backups.daily(backups.DIR)) == 14 and backups.daily(backups.DIR)[-1].name == TODAY
    assert len(list(backups.DIR.glob("harm-backup-*"))) == 20
    second = TMP / "second"
    second.mkdir()
    choose(second)
    assert backups.copy()["file"] == TODAY
    for f in backups.DIR.glob("harm-backup-*"):
        f.unlink()


@test
def _():
    """the update's backup before installing is a checked one too"""
    updater._snapshot()
    assert backups.inspect(backups.DIR / "before-update.db")["counts"]["devices"] == 2


print("The second place")


@test
def _():
    """copies are compared with the backup; a damaged one is repaired; Copy now takes what's in HaRM now"""
    second = TMP / "second"
    dest = second / TODAY
    good = dest.read_bytes()
    dest.write_bytes(b"\0" * len(good))
    os.utime(dest, (0, time.time() + 60))
    assert backups.copy()["ok"] and dest.read_bytes() == (backups.DIR / TODAY).read_bytes()
    st = dest.stat()
    dest.write_bytes(b"\0" * len(good))  # the same size and time: only looking inside shows it
    os.utime(dest, (st.st_atime, st.st_mtime))
    assert backups.copy(fresh=True)["ok"]
    sql("INSERT INTO devices (name) VALUES ('switch')")
    assert backups.copy(fresh=True)["ok"] and backups.inspect(dest)["counts"]["devices"] == 3


@test
def _():
    """a share that isn't mounted is noticed, though its empty folder is there"""
    second = TMP / "second"
    real = backups._mount
    try:
        backups._mount = lambda p: str(second) if Path(p) == second else real(p)
        choose(second)
        assert backups.copy()["ok"]
        backups._mount = real  # unmounted: the folder is now on HaRM's own disk
        (second / TODAY).unlink()
        r = backups.copy()
        assert not r["ok"] and "connected" in r["error"] and not (second / TODAY).exists(), r
        assert problems() == [], "not a problem yet: a USB drive may be away for a day"
        conf = json.loads(meta("backup_copy"))
        meta("backup_copy", {**conf, "ok_at": (datetime.now(timezone.utc) - timedelta(days=5)).strftime(backups.TS)})
        assert "for 5 days" in problems()[0]["text"], problems()
        choose(second)  # chosen again on purpose: fine
        assert backups.copy()["ok"] and problems() == []
    finally:
        backups._mount = real


@test
def _():
    """a folder on HaRM's own disk is pointed out, and another HaRM's folder is refused"""
    assert choose(TMP / "second")["same_disk"] is True
    theirs = TMP / "theirs"
    theirs.mkdir()
    shutil.copyfile(backups.DIR / TODAY, theirs / TODAY)
    choose(theirs)  # its own copies: fine
    for with_id in (True, False):  # a backup from before 0.3.9 has no id: its keys tell
        c = sqlite3.connect(theirs / TODAY)
        c.execute("DELETE FROM meta WHERE key IN ('instance', 'pw', 'rc')")
        c.execute("INSERT INTO meta VALUES ('pw', 'other')")
        if with_id:
            c.execute("INSERT INTO meta VALUES ('instance', 'other')")
        c.commit()
        c.close()
        refused(lambda: choose(theirs), "Another HaRM")
    refused(lambda: choose("relative"), "whole path")
    refused(lambda: choose(TMP / "nowhere"), "doesn't exist")
    refused(lambda: choose(backups.DIR), "already keeps")
    choose("")
    assert backups.copy() is None


print("What can be restored")


@test
def _():
    """files that aren't a HaRM backup are refused, each with its reason"""
    bad = TMP / "bad.db"
    bad.write_bytes(b"hello")
    refused(lambda: backups.inspect(bad), "isn't a HaRM backup")
    bad.write_bytes(b"")
    refused(lambda: backups.inspect(bad), "isn't a HaRM backup")
    whole = (backups.DIR / TODAY).read_bytes()
    bad.write_bytes(whole[:len(whole) // 2])
    refused(lambda: backups.inspect(bad), "damaged")

    def changed(statement, words):
        bad.write_bytes(whole)
        c = sqlite3.connect(bad)
        c.execute(statement)
        c.commit()
        c.close()
        refused(lambda: backups.inspect(bad), words)
    changed("UPDATE meta SET value = '999' WHERE key = 'schema_version'", "newer HaRM")
    changed("DELETE FROM meta WHERE key = 'pw'", "before a master password")
    changed("CREATE TRIGGER t AFTER INSERT ON devices BEGIN DELETE FROM credentials; END", "never makes")


@test
def _():
    """addresses of files: odd names, and a NAS share on Windows"""
    odd = TMP / "a b#c%20é"
    odd.mkdir()
    shutil.copyfile(backups.DIR / TODAY, odd / "x.db")
    assert backups.inspect(odd / "x.db")["counts"]["devices"] == 3
    assert backups._uri(PureWindowsPath(r"\\nas\HaRM backups\x.db")) == "file:////nas/HaRM%20backups/x.db"
    assert backups._uri(PureWindowsPath(r"D:\b\x.db")) == "file:///D:/b/x.db"


@test
def _():
    """an id can't reach a file outside the backup folders"""
    conn = db.connect()
    try:
        assert backups.find(conn, f"here:{TODAY}") == backups.DIR / TODAY
        for ref in ("here:../harm.db", "here:/etc/passwd", "copy:" + TODAY, "here:", "", "here:nope.db", "upload:nope", "x:" + TODAY,
                    "here:..\\harm.db", "here:.upload-a.db"):
            refused(lambda: backups.find(conn, ref), "isn't there any more")
        if os.name != "nt":
            (backups.DIR / "link.db").symlink_to(db.DB_PATH)
            refused(lambda: backups.find(conn, "here:link.db"), "isn't there any more")
            (backups.DIR / "link.db").unlink()
    finally:
        conn.close()


@test
def _():
    """restoring: back to how it was, what it was is kept, and this computer's own settings stay"""
    second = TMP / "second"
    backups.make(fresh=True)
    n = backups.inspect(backups.DIR / TODAY)["counts"]["devices"]
    shutil.copyfile(backups.DIR / TODAY, TMP / "old.db")
    choose(second, 30)
    sql("INSERT INTO devices (name) VALUES ('after')")
    meta("alerts_held", "[1]")
    with backups.prepared(TMP / "old.db") as b:
        undo = backups.put_in(b)
    assert sql("SELECT COUNT(*) FROM devices")[0][0] == n
    conf = json.loads(meta("backup_copy"))
    assert conf["dir"] == str(second) and conf["keep"] == 30, "an old backup must not turn the second place off"
    assert meta("alerts_held") is None and meta("backup_info") is None
    was = backups.inspect(backups.DIR / undo.partition(":")[2])
    assert was["counts"]["devices"] == n + 1, was
    with backups.prepared(backups.DIR / undo.partition(":")[2]) as b:  # and back again
        backups.put_in(b)
    assert sql("SELECT name FROM devices ORDER BY id DESC LIMIT 1")[0][0] == "after"
    assert not list(backups.DIR.glob(".restore-*"))
    assert sql("PRAGMA integrity_check")[0][0] == "ok" and sql("PRAGMA journal_mode")[0][0] == "wal"


@test
def _():
    """a backup from an older version is brought up to date on the way in, and isn't touched itself"""
    old = TMP / "older.db"
    shutil.copyfile(TMP / "old.db", old)
    c = sqlite3.connect(old)
    for col in ("favorite", "lists", "icon", "color", "buttons"):  # what version 11 of the database added
        c.execute(f"ALTER TABLE services DROP COLUMN {col}")
    c.execute("UPDATE meta SET value = '10' WHERE key = 'schema_version'")
    c.commit()
    c.close()
    before = old.read_bytes()
    with backups.prepared(old) as b:
        assert db.get_meta(b, "schema_version") == str(db.SCHEMA_VERSION)
        b.execute("SELECT favorite, buttons FROM services")
    assert old.read_bytes() == before


@test
def _():
    """HaRM killed (or the power out) halfway through a restore: everything is as it was before"""
    n = sql("SELECT COUNT(*) FROM devices")[0][0]
    code = f"""
import os, sqlite3, sys
from pathlib import Path
from harm import backups, db
backups.STEP = 3
steps = [0]
class Clock:
    def __getattr__(self, k): return getattr(sys.modules['time'], k)
    def monotonic(self):
        steps[0] += 1
        if steps[0] == 12: os._exit(9)
        return 0
with backups.prepared(Path({str(TMP / 'old.db')!r})) as b:
    backups.time = Clock()
    backups.put_in(b)
"""
    p = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert p.returncode == 9, (p.returncode, p.stderr[-500:])
    assert sql("SELECT COUNT(*) FROM devices")[0][0] == n and sql("PRAGMA integrity_check")[0][0] == "ok"
    assert list(backups.DIR.glob(".restore-*"))
    backups._sweep()
    assert not list(backups.DIR.glob(".restore-*")), "its leftovers are cleaned up"


@test
def _():
    """a restore that can't finish changes nothing, and one with no room to save the old state doesn't start"""
    n = sql("SELECT COUNT(*) FROM devices")[0][0]
    busy = db.connect()
    busy.execute("BEGIN IMMEDIATE")
    busy.execute("INSERT INTO devices (name) VALUES ('writing')")
    real = backups.snapshot
    try:
        with backups.prepared(TMP / "old.db") as b:
            refused(lambda: backups.put_in(b, wait=1), "nothing was changed")
        busy.rollback()

        def full(_t):
            raise OSError(28, "No space left on device")
        backups.snapshot = full
        with backups.prepared(TMP / "old.db") as b:
            refused(lambda: backups.put_in(b), "disk is full")
    finally:
        backups.snapshot = real
        busy.close()
    assert sql("SELECT COUNT(*) FROM devices")[0][0] == n and sql("PRAGMA integrity_check")[0][0] == "ok"


@test
def _():
    """on another computer: it says which passwords have to be entered again"""
    conn = db.connect()
    try:
        db.set_meta(conn, "alerts_secrets", json.dumps({"email_password": crypto.b64e(crypto.seal(alerts._key(), b"x", alerts.AAD + b"email_password"))}))
        upkeep.bg_set(conn, 1, "harm-check", "pw", "x")
        conn.commit()
        assert backups.enter_again(conn) == []
        alerts.KEY_FILE.unlink()
        upkeep.KEY_FILE.unlink()
        told = backups.enter_again(conn)
        assert len(told) == 2 and "email password" in told[0] and "1 machine," in told[1], told
    finally:
        conn.close()


# --------------------------------------------------------------------------- over the API

class Server:
    def __init__(self, folder: Path):
        self.db = folder / "harm.db"
        self.dir = folder / "backups"

    def __enter__(self):
        self.log = open(TMP / "server.log", "ab")
        self.p = subprocess.Popen([sys.executable, "-m", "uvicorn", "harm.main:app", "--port", str(PORT)], cwd=ROOT,
                                  env={**os.environ, "HARM_DB": str(self.db)}, stdout=self.log, stderr=self.log)
        for _i in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/auth/status", timeout=2).read()
                return self
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("the server didn't start")

    def __exit__(self, *_a):
        self.p.terminate()
        self.p.wait(10)
        self.log.close()


class Client:
    def __init__(self):
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def __call__(self, m, p, body=None, expect=200, data=None):
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api{p}", method=m, headers={"X-HaRM": "1"},
                                     data=json.dumps(body).encode() if body is not None else data)
        try:
            r = self.op.open(req, timeout=60)
            code, raw = r.status, r.read()
        except urllib.error.HTTPError as e:
            code, raw = e.code, e.read()
        try:
            raw = json.loads(raw)
        except ValueError:
            pass
        assert code == expect, f"{m} {p}: expected {expect}, got {code}: {str(raw)[:300]}"
        return raw


print("Restoring in HaRM")
A, B = TMP / "a", TMP / "b"
S = {}

with Server(A) as srv:
    c, other = Client(), Client()

    @test
    def _():
        """back up now, look inside, and restore with the password it was made with"""
        c("GET", "/backups")  # before setup anyone may see which there are
        c("POST", "/auth/setup", {"password": PW})
        d = c("POST", "/devices", {"name": "pve1"})
        c("POST", "/credentials", {"label": "root", "username": "root", "password": "s3cret", "device_id": d["id"]})
        Client()("GET", "/backups", expect=401)
        made = c("POST", "/backups", {})["file"]
        lst = c("GET", "/backups")
        assert [b["name"] for b in lst["backups"]] == [made] and lst["problems"] == [], lst
        S["raw"] = (srv.dir / made).read_bytes()
        c("POST", "/devices", {"name": "added later"})
        c("POST", "/auth/change-password", {"current_password": PW, "new_password": NEW_PW})
        i = c("POST", "/backups/inspect", {"id": f"here:{made}"})
        assert (i["counts"]["devices"], i["now"]["devices"]) == (1, 2), i
        other("POST", "/auth/login", {"password": NEW_PW})
        r = c("POST", "/backups/restore", {"id": f"here:{made}", "password": NEW_PW}, expect=403)
        assert "doesn't open" in r["detail"] and len(c("GET", "/devices")) == 2, r
        r = c("POST", "/backups/restore", {"id": f"here:{made}", "password": PW})
        S["undo"] = r["undo"]
        assert [x["name"] for x in c("GET", "/devices")] == ["pve1"], "still signed in, on the restored data"
        cred = c("GET", "/credentials")[0]
        assert c("POST", f"/credentials/{cred['id']}/reveal", {})["password"] == "s3cret"
        other("GET", "/devices", expect=401)  # everyone else has to unlock again
        assert any(a["action"] == "backup_restored" for a in c("GET", "/audit"))

    @test
    def _():
        """changed your mind: the state before the restore comes back, with its own password"""
        c("POST", "/backups/restore", {"id": S["undo"], "password": NEW_PW})
        assert len(c("GET", "/devices")) == 2
        Client()("POST", "/auth/login", {"password": NEW_PW})
        kinds = [b["kind"] for b in c("GET", "/backups")["backups"]]
        assert kinds.count("undo") == 2 and "daily" in kinds, kinds

    @test
    def _():
        """a 2FA backup needs its code; with the recovery code, HaRM asks for a new master password"""
        t = c("POST", "/auth/totp/begin", {})
        c("POST", "/auth/totp/enable", {"code": pyotp.TOTP(t["secret"]).now()})
        rc = c("POST", "/auth/recovery-code", {"password": NEW_PW})["recovery_code"]
        made = "here:" + c("POST", "/backups", {})["file"]
        assert c("POST", "/backups/inspect", {"id": made})["totp"] is True
        c("POST", "/backups/restore", {"id": made, "password": NEW_PW}, expect=403)
        c("POST", "/backups/restore", {"id": made, "password": NEW_PW, "totp": "000000"}, expect=403)
        c("POST", "/backups/restore", {"id": made, "password": NEW_PW, "totp": pyotp.TOTP(t["secret"]).now()})
        c("POST", "/backups/restore", {"id": made, "recovery_code": "WRONG"}, expect=403)
        r = c("POST", "/backups/restore", {"id": made, "recovery_code": rc.lower()})
        assert r["recover"] is True
        c("GET", "/devices", expect=401)  # not signed in by the code alone
        c("POST", "/auth/recover", {"recovery_code": rc, "new_password": NEW_PW})
        assert len(c("GET", "/devices")) == 2

    @test
    def _():
        """uploads: signed in only, checked, and gone once they're used or replaced"""
        Client()("POST", "/backups/upload", data=S["raw"], expect=401)
        c("POST", "/backups/upload", data=b"not a database", expect=400)
        assert not list(srv.dir.glob(".upload-*"))
        u = c("POST", "/backups/upload", data=S["raw"])
        assert u["counts"]["devices"] == 1 and u["now"]["devices"] == 2 and "password" not in json.dumps(u), u
        v = c("POST", "/backups/upload", data=S["raw"])
        c("POST", "/backups/inspect", {"id": u["id"]}, expect=400)
        c("POST", "/backups/restore", {"id": v["id"], "password": PW})
        assert len(c("GET", "/devices")) == 1 and not list(srv.dir.glob(".upload-*"))

    @test
    def _():
        """restoring while other pages keep reading and saving"""
        stop, errors = threading.Event(), []

        def hammer():
            h = Client()
            try:
                h("POST", "/auth/login", {"password": PW})
            except AssertionError as e:
                errors.append(e)
            while not stop.is_set():
                for m, p, b in (("GET", "/dashboard", None), ("POST", "/devices", {"name": "noise"})):
                    try:
                        h(m, p, b)
                    except AssertionError as e:
                        if "got 401" not in str(e):
                            errors.append(e)
                        else:
                            stop.wait(0.02)
        ts = [threading.Thread(target=hammer) for _i in range(4)]
        [t.start() for t in ts]
        time.sleep(1)
        u = c("POST", "/backups/upload", data=S["raw"])
        c("POST", "/backups/restore", {"id": u["id"], "password": PW})
        time.sleep(0.5)
        stop.set()
        [t.join() for t in ts]
        assert not errors, errors[:3]
        assert len(c("GET", "/devices")) == 1, "nothing saved by a page that was open before"
        x = sqlite3.connect(srv.db)
        assert x.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        x.close()

with Server(B) as srv:
    c = Client()

    @test
    def _():
        """a new computer: the first screen takes a backup instead of making a new vault"""
        assert c("GET", "/auth/status")["setup"] is False
        u = c("POST", "/backups/upload", data=S["raw"])
        c("POST", "/backups/restore", {"id": u["id"], "password": "wrong password"}, expect=403)
        assert c("GET", "/auth/status")["setup"] is False
        r = c("POST", "/backups/restore", {"id": u["id"], "password": PW})
        assert r["undo"] is None and [d["name"] for d in c("GET", "/devices")] == ["pve1"], r
        c("POST", "/auth/setup", {"password": PW}, expect=409)
        c("POST", "/backups", {})


@test
def _():
    """a damaged database: HaRM still starts, keeps the damaged file, and offers its backups"""
    for end in ("-wal", "-shm"):
        Path(f"{B / 'harm.db'}{end}").unlink(missing_ok=True)
    damaged = b"\0" * 8192 + (B / "harm.db").read_bytes()[8192:]
    (B / "harm.db").write_bytes(damaged)
    with Server(B):
        c = Client()
        st = c("GET", "/auth/status")
        assert st["setup"] is False and st["damaged"].startswith("harm-damaged-"), st
        assert (B / st["damaged"]).read_bytes() == damaged, "the damaged file is kept as it was"
        lst = c("GET", "/backups")["backups"]
        i = c("POST", "/backups/inspect", {"id": lst[0]["id"]})
        assert "counts" not in i and i["totp"] is False, i  # nothing about what's in it before the password
        c("POST", "/backups/restore", {"id": lst[0]["id"], "password": PW})
        assert [d["name"] for d in c("GET", "/devices")] == ["pve1"] and c("GET", "/auth/status")["damaged"] is None


bad = [r for r in results if r]
print(f"\n{len(results) - len(bad)}/{len(results)} passed")
if not bad:
    shutil.rmtree(TMP, ignore_errors=True)
else:
    print(f"server log: {TMP / 'server.log'}")
sys.exit(1 if bad else 0)
