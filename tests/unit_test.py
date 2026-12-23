"""Unit tests for the parts that are hard to reach over the API: the new-device watch (with a
stand-in network scan), uptime arithmetic, quiet hours, power loads, backup copies and reading a
certificate's end date. Uses a throwaway database.

    .venv/bin/python tests/unit_test.py
"""
import asyncio
import os
import shutil
import socket
import ssl
import sys
import tempfile
import threading
import time
import traceback
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = tempfile.mkdtemp(prefix="harm-unit-")
os.environ.update(HARM_DB=os.path.join(TMP, "harm.db"), HARM_AUTO_BACKUP="0", HARM_MONITOR="0")
sys.path.insert(0, str(ROOT))

from harm import alerts, backups, db, discover, docker, main, monitor, netwatch, power, signing, updater  # noqa: E402

db.init()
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
        cur = conn.execute(q, a)
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


@test
def _():
    """uptime: up, down and unknown time, outages and the longest one"""
    now = datetime(2026, 1, 2, tzinfo=timezone.utc)
    start = now - timedelta(days=1)
    ts = lambda h: (start + timedelta(hours=h)).strftime("%Y-%m-%d %H:%M:%S")
    u = monitor._uptime([("down", ts(2)), ("up", ts(3)), ("down", ts(10)), ("up", ts(13))], "up", start, now)
    assert u["outages"] == 2 and u["down_s"] == 4 * 3600 and u["longest_s"] == 3 * 3600, u
    assert abs(u["uptime"] - 20 / 24) < 1e-4, u
    u = monitor._uptime([("up", ts(12))], None, start, now)  # nothing known before noon
    assert u["uptime"] == 1 and u["known_s"] == 12 * 3600, u
    u = monitor._uptime([], "down", start, now)  # down the whole time, since before the window
    assert u["uptime"] == 0 and u["outages"] == 1, u


@test
def _():
    """quiet hours: an evening-to-morning window and a daytime one"""
    at = lambda hm: datetime(2026, 1, 1, *map(int, hm.split(":")))
    night = {"quiet_on": True, "quiet_from": "22:00", "quiet_to": "07:00"}
    assert alerts.in_quiet_hours(night, at("23:30")) and alerts.in_quiet_hours(night, at("03:00"))
    assert not alerts.in_quiet_hours(night, at("07:00")) and not alerts.in_quiet_hours(night, at("12:00"))
    day = {"quiet_on": True, "quiet_from": "09:00", "quiet_to": "17:00"}
    assert alerts.in_quiet_hours(day, at("12:00")) and not alerts.in_quiet_hours(day, at("20:00"))
    assert not alerts.in_quiet_hours({**night, "quiet_on": False}, at("23:30"))


@test
def _():
    """quiet hours: alerts are held, then sent together when they end"""
    sent = []
    real = alerts.send
    alerts.send = lambda title, message, urgent=True, extra=None, only=None: sent.append((title, message)) or []
    try:
        conn = db.connect()
        now = datetime.now().astimezone()
        db.set_meta(conn, "alerts", '{"enabled": true, "quiet_on": true, "quiet_from": "%s", "quiet_to": "%s"}' % (
            (now - timedelta(hours=1)).strftime("%H:%M"), (now + timedelta(hours=1)).strftime("%H:%M")))
        conn.commit()
        conn.close()
        alerts.deliver([{"state": "down", "title": "pve2 is offline", "message": "x"}])
        assert sent == [], sent
        alerts.flush_held()
        assert sent == [], "still quiet"
        conn = db.connect()
        db.set_meta(conn, "alerts", '{"enabled": true, "quiet_on": false}')
        conn.commit()
        conn.close()
        alerts.flush_held()
        assert len(sent) == 1 and "quiet hours" in sent[0][0] and "pve2 is offline" in sent[0][1], sent
        alerts.flush_held()
        assert len(sent) == 1, "sent once"
    finally:
        alerts.send = real


@test
def _():
    """power: a UPS's load includes what's plugged into its PDU; loops are refused"""
    ups = sql("INSERT INTO devices (name, device_type, status, connected, power_capacity_w) VALUES ('UPS', 'UPS', 'Active', 1, 1000)")
    pdu = sql("INSERT INTO devices (name, device_type, status, connected, powered_by_id) VALUES ('PDU', 'PDU', 'Active', 1, ?)", ups)
    rack = sql("INSERT INTO racks (name, kind, height_u, power_budget_w) VALUES ('R', 'Rack', 42, 700)")
    sql("INSERT INTO devices (name, status, connected, power_draw_w, powered_by_id, rack_id) VALUES ('big', 'Active', 1, 600, ?, ?)", pdu, rack)
    sql("INSERT INTO devices (name, status, connected, power_draw_w, powered_by_id) VALUES ('small', 'Active', 1, 250, ?)", ups)
    sql("INSERT INTO devices (name, status, connected, power_draw_w, powered_by_id) VALUES ('unplugged', 'Spare', 0, 500, ?)", ups)
    sql("INSERT INTO devices (name, status, connected, powered_by_id) VALUES ('unknown', 'Active', 1, ?)", pdu)
    conn = db.connect()
    try:
        s = power.summary(conn)
        u = next(x for x in s["supplies"] if x["name"] == "UPS")
        assert u["load_w"] == 850 and u["level"] == "warn" and u["without_draw"] == ["unknown"], u
        r = next(x for x in s["racks"] if x["name"] == "R")
        assert r["draw_w"] == 600 and r["level"] == "warn", r
        assert {w["name"] for w in power.warnings(conn)} == {"UPS", "R"}
        try:
            power.check_loop(conn, ups, pdu)
            raise AssertionError("a loop was allowed")
        except ValueError:
            pass
        power.check_loop(conn, None, pdu)
    finally:
        conn.close()


@test
def _():
    """new-device watch: the first scan learns, later ones list and alert what's new"""
    lan = sql("INSERT INTO networks (name, kind, cidr) VALUES ('Home LAN', 'LAN', '192.168.50.0/24')")
    guest = sql("INSERT INTO networks (name, kind, cidr) VALUES ('Guest Wi-Fi', 'Guest', '192.168.60.0/24')")
    d = sql("INSERT INTO devices (name, status, connected) VALUES ('nas', 'Active', 1)")
    sql("INSERT INTO interfaces (device_id, ip, mac) VALUES (?, '192.168.50.10', 'AA:BB:CC:00:00:10')", d)
    hosts = {"192.168.50.0/24": [{"ip": "192.168.50.10", "mac": "aa:bb:cc:00:00:10"}, {"ip": "192.168.50.20", "mac": None, "hostname": "printer"}],
             "192.168.60.0/24": [{"ip": "192.168.60.5", "mac": "aa:bb:cc:00:00:99"}]}
    scanned = []

    async def fake_scan(cidr, timeout=0.8):
        scanned.append(cidr)
        return {"cidr": cidr, "hosts": hosts[cidr]}
    sent = []
    real_scan, real_deliver = discover.scan, alerts.deliver
    discover.scan, alerts.deliver = fake_scan, lambda ev: sent.extend(ev)
    try:
        conn = db.connect()
        for bad in ({"enabled": True, "networks": []}, {"enabled": True, "networks": [9999]}, {"interval": 7}):
            try:
                netwatch.save(conn, bad)
                raise AssertionError(f"accepted {bad}")
            except ValueError:
                pass
        netwatch.save(conn, {"enabled": True, "networks": [lan], "interval": 15})
        conn.commit()
        conn.close()
        r = asyncio.run(netwatch.scan_now())
        assert r["baseline"] and r["new"] == [] and scanned == ["192.168.50.0/24"], (r, scanned)  # the guest Wi-Fi isn't scanned
        hosts["192.168.50.0/24"].append({"ip": "192.168.50.77", "mac": "aa:bb:cc:00:00:77", "hostname": "Sams-iPhone"})
        r = asyncio.run(netwatch.scan_now())
        assert [n["ip"] for n in r["new"]] == ["192.168.50.77"] and not r["baseline"], r
        assert sent and sent[0]["title"] == "New on Home LAN: Sams-iPhone", sent
        conn = db.connect()
        p = netwatch.pending(conn)
        assert [x["ip"] for x in p] == ["192.168.50.77"], p
        netwatch.mark(conn, p[0]["id"], "ignored")
        conn.commit()
        assert netwatch.pending(conn) == []
        conn.close()
        sent.clear()
        asyncio.run(netwatch.scan_now())
        assert sent == [], "an ignored device doesn't alert again"
        _ = guest
    finally:
        discover.scan, alerts.deliver = real_scan, real_deliver


@test
def _():
    """backup copies: copied to the second place, the oldest pruned, a missing folder reported"""
    target = Path(TMP) / "second-place"
    target.mkdir()
    for day in range(1, 10):
        (target / f"harm-202601{day:02d}.db").write_bytes(b"old")
    conn = db.connect()
    db.set_meta(conn, "pw", "{}")  # set up: an empty HaRM isn't backed up
    db.set_meta(conn, "backup_copy", '{"dir": "%s", "keep": 7}' % str(target).replace("\\", "\\\\"))
    conn.commit()
    conn.close()
    r = backups.copy()
    assert r["ok"], r
    copies = sorted(p.name for p in target.glob("harm-*.db"))
    assert len(copies) == 7 and copies[-1] == r["file"], copies
    shutil.rmtree(target)
    r = backups.copy()
    assert not r["ok"] and "connected" in r["error"], r


@test
def _():
    """certificates: the end date of a service's certificate, even a self-signed one"""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test.local")])
    end = datetime.now(timezone.utc) + timedelta(days=10)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(1).not_valid_before(datetime.now(timezone.utc) - timedelta(days=1)).not_valid_after(end)
            .sign(key, hashes.SHA256()))
    pem = Path(TMP) / "c.pem"
    pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM)
                    + key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(pem)
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(4)

    def serve():
        for _ in range(2):
            c, _a = srv.accept()
            try:
                with ctx.wrap_socket(c, server_side=True) as t:
                    t.recv(1024)
                    t.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            except (OSError, ssl.SSLError):
                pass
    threading.Thread(target=serve, daemon=True).start()
    url = f"https://127.0.0.1:{srv.getsockname()[1]}/"
    r = monitor._http_sync(url)
    assert r["state"] == "up" and r["cert_expires"] == end.strftime("%Y-%m-%d"), r


@test
def _():
    """certificates: one alert when one runs out within 14 days, not again for the same date"""
    d = sql("INSERT INTO devices (name, status, connected) VALUES ('nas2', 'Active', 1)")
    sv = sql("INSERT INTO services (device_id, name, url) VALUES (?, 'DSM', 'https://10.0.0.9:5001')", d)
    soon = (datetime.now(timezone.utc) + timedelta(days=9)).strftime("%Y-%m-%d")
    far = (datetime.now(timezone.utc) + timedelta(days=90)).strftime("%Y-%m-%d")
    sql("INSERT INTO service_status (service_id, device_id, state, checked_at, changed_at, cert_expires) VALUES (?, ?, 'up', '2026-01-01 00:00:00', '2026-01-01 00:00:00', ?)", sv, d, soon)
    conn = db.connect()
    try:
        db.set_meta(conn, "alerts", '{"enabled": true, "certs": true}')
        ev = [e for e in alerts.due(conn) if e["kind"] == "certificate"]
        assert len(ev) == 1 and "DSM on nas2 runs out soon" in ev[0]["title"], ev
        assert not [e for e in alerts.due(conn) if e["kind"] == "certificate"], "alerted twice"
        conn.execute("UPDATE service_status SET cert_expires = ? WHERE service_id = ?", (far, sv))  # renewed
        assert not [e for e in alerts.due(conn) if e["kind"] == "certificate"]
        assert [x["name"] for x in monitor.certs_expiring(conn, 30)] == [], "renewed: no warning on Home"
    finally:
        conn.close()


@test
def _():
    """docker: reading containers, update checks and the scripts sent (run against a stand-in docker)"""
    import json as _json
    import subprocess
    fake = Path(TMP) / "bin"
    fake.mkdir(exist_ok=True)
    stack = Path(TMP) / "media stack"  # a Compose folder with a space in its name
    stack.mkdir(exist_ok=True)
    plex = {"name": "/plex", "image": "lscr.io/linuxserver/plex:latest", "image_id": "sha256:aaa", "state": "running",
            "health": "healthy", "started": "2026-11-01T10:00:00Z", "restarts": 0, "project": "media", "service": "plex",
            "workdir": str(stack), "configs": str(stack / "compose.yml"),
            "ports": {"32400/tcp": [{"HostIp": "0.0.0.0", "HostPort": "32400"}], "1900/udp": None}}
    old = {**plex, "name": "/old-thing", "state": "exited", "health": None, "project": "", "service": "", "workdir": "",
           "configs": "", "image": "nginx:1.25", "ports": {}}
    log = Path(TMP) / "docker.log"
    (fake / "docker").write_text("#!/bin/sh\n"
        f"echo \"$@\" >> '{log}'\n"
        'case "$1" in\n'
        "  ps) [ \"$2\" = \"-aq\" ] && printf 'a\\nb\\n'; [ \"$2\" = \"-a\" ] && printf 'lscr.io/linuxserver/plex:latest\\nnginx:1.25\\n'; [ \"$2\" = \"-q\" ] && echo a;;\n"
        f"  inspect) [ \"$2\" = \"-f\" ] && echo sha256:aaa || printf '%s\\n%s\\n' '{_json.dumps(plex)}' '{_json.dumps(old)}';;\n"
        "  image) case \"$4\" in *version*) echo 1.40.0;; *) echo 'lscr.io/linuxserver/plex@sha256:111 ';; esac;;\n"
        "  buildx) case \"$5$6\" in *version*plex*) echo 'linux/arm64=1.41.9 linux/amd64=1.41.0 ';; *plex*) echo '\"sha256:222\"';; *) echo '';; esac;;\n"
        "  compose) exit 0;;\n"
        "esac\n")
    (fake / "docker").chmod(0o755)
    run = lambda script: subprocess.run(["sh", "-c", script], capture_output=True, text=True,
                                        env={**os.environ, "PATH": f"{fake}:{os.environ['PATH']}"}).stdout
    rows = docker.parse_list(run(docker.LIST_SCRIPT))
    assert [r["name"] for r in rows] == ["old-thing", "plex"], rows
    assert rows[1]["ports"] == ["32400→32400/tcp"] and rows[1]["health"] == "healthy", rows[1]
    ups, vers = docker.parse_check(run(docker.CHECK_SCRIPT))
    assert ups == {"lscr.io/linuxserver/plex:latest": "update", "nginx:1.25": "unknown"}, ups
    want = "1.41.9" if os.uname().machine == "aarch64" else "1.41.0"
    assert vers["lscr.io/linuxserver/plex:latest"] == {"now": "1.40.0", "new": want}, vers
    out = run(docker.op_script(rows[1], "update"))
    assert "HARM_RESULT=same" in out and docker.op_result("update", out) == "Already up to date.", out
    sent = log.read_text()
    assert f"-p media -f {stack}/compose.yml pull plex" in sent and "up -d plex" in sent, sent  # quoted path arrived whole
    assert "pulled-only" in docker.op_script(rows[0], "update")  # not Compose: download only
    for bad in ("x; rm -rf /", "-v", "$(id)"):
        try:
            docker.op_script({**rows[1], "name": bad}, "restart")
            raise AssertionError(f"accepted {bad!r}")
        except docker.DockerError:
            pass
    try:
        docker.parse_list("HARM_NO_DOCKER")
        raise AssertionError("no error without docker")
    except docker.DockerError as e:
        assert "isn't installed" in str(e)
    for op in docker.OPS:
        assert subprocess.run(["sh", "-n", "-c", docker.op_script(rows[1], op)]).returncode == 0, op

    # The endpoints, with SSH stood in by this shell (and the stand-in docker).
    from starlette.requests import Request
    sent = []

    def fake_ssh(host, port, user, pw, mode, script, sudo=False, *a, **k):
        sent.append((host, user, sudo))
        p = subprocess.run(["sh", "-c", script], capture_output=True, text=True, env={**os.environ, "PATH": f"{fake}:{os.environ['PATH']}"})
        return {"ok": p.returncode == 0, "exit_code": p.returncode, "output": p.stdout + p.stderr, "ms": 1}

    def req(body):
        async def receive():
            return {"type": "http.request", "body": _json.dumps(body).encode()}
        return Request({"type": "http", "method": "POST", "path": "/", "headers": [], "client": ("127.0.0.1", 1), "query_string": b""}, receive)

    real, main.remote.run_action = main.remote.run_action, fake_ssh
    did = sql("INSERT INTO devices (name) VALUES ('dockerhost')")
    cid = sql("INSERT INTO credentials (label, username, device_id) VALUES ('ssh', 'admin', ?)", did)
    conn, sess = db.connect(), {"dek": b"0" * 32}
    try:
        r = asyncio.run(main.docker_read(did, req({"host": "10.0.0.9", "credential_id": cid, "sudo": True}), sess, conn))
        assert len(r["snap"]["containers"]) == 2 and sent[-1] == ("10.0.0.9", "admin", True), (r, sent)
        r = asyncio.run(main.docker_check(did, req({}), sess, conn))
        assert r["snap"]["updates"]["lscr.io/linuxserver/plex:latest"] == "update", r["snap"]
        assert main.docker_summary(conn, did) == {"at": r["snap"]["at"], "total": 2, "problems": ["old-thing"], "updates": ["plex"]}
        r = asyncio.run(main.docker_op(did, req({"name": "plex", "op": "update"}), sess, conn))
        assert r["ok"] and r["message"] == "Already up to date." and len(r["snap"]["containers"]) == 2, r
        r = asyncio.run(main.docker_op(did, req({"name": "plex", "op": "logs"}), sess, conn))
        assert r["ok"], r
        try:
            asyncio.run(main.docker_op(did, req({"name": "nope; reboot", "op": "restart"}), sess, conn))
            raise AssertionError("ran an operation on an unknown container")
        except main.HTTPException as e:
            assert e.status_code == 400
        assert [x["action"] for x in conn.execute("SELECT action FROM audit WHERE entity_id = ? AND entity = 'devices' ORDER BY id", (did,))][:2] == ["docker-read", "docker-update"]
    finally:
        main.remote.run_action = real
        conn.close()


def subprocess_ok(script: str) -> bool:
    import subprocess
    return subprocess.run(["sh", "-n", "-c", script]).returncode == 0


SAMPLE = """HARM_SEC=os
PRETTY_NAME="Debian GNU/Linux 12 (bookworm)"
ID=debian
VERSION_ID="12"
KERNEL=6.1.0-25-amd64
HOST=nas
ROOT=0
HARM_SEC=uptime
864000.5 100.0
0.52 0.40 0.30 1/200 999
8
HARM_SEC=mem
MemTotal:       16000000 kB
MemAvailable:    8000000 kB
SwapTotal:             0 kB
SwapFree:              0 kB
HARM_SEC=df
Filesystem     Type  1B-blocks  Used Available Capacity Mounted on
/dev/sda2      ext4  100000 96000 4000 96% /
/dev/sdb1      xfs   42000000000000 21000000000000 21000000000000 50% /mnt/big array
/dev/sdb1      xfs   42000000000000 21000000000000 21000000000000 50% /srv/bind
HARM_SEC=reboot
NEEDED=packages
linux-image-6.1.0-26-amd64
HARM_SEC=updates
MANAGER=apt
REFRESHED=1
openssl/stable-security 3.0.15-1~deb12u1 amd64 [upgradable from: 3.0.14-1~deb12u2]
plexmediaserver/public 1.41.0.1 amd64 [upgradable from: 1.40.5.1]
HARM_SEC=disks
NAME="sda" SIZE="500107862016" ROTA="0" TYPE="disk" TRAN="sata" VENDOR="ATA     " MODEL="Samsung SSD 870" SERIAL="S1"
NAME="sdb" SIZE="42000000000000" ROTA="1" TYPE="disk" TRAN="" VENDOR="DELL" MODEL="PERC H730P Mini" SERIAL="VD0"
NAME="sdc" SIZE="4000787030016" ROTA="1" TYPE="disk" TRAN="sata" VENDOR="ATA" MODEL="WDC WD40EFRX" SERIAL="WD-1"
HARM_SEC=smart
HARM_DISK=sda
SMART overall-health self-assessment test result: PASSED
  9 Power_On_Hours          0x0032   095   095   000    Old_age   Always       -       21034
  5 Reallocated_Sector_Ct   0x0033   100   100   010    Pre-fail  Always       -       0
HARM_DISK=sdb
Product:              PERC H730P Mini
HARM_DISK=sdc
SMART overall-health self-assessment test result: FAILED!
  5 Reallocated_Sector_Ct   0x0033   100   100   010    Pre-fail  Always       -       12
HARM_SEC=zpool
tank	8000	4000	4000	DEGRADED
HARM_SEC=zsnap
tank/media	1700000000
HARM_SEC=md
md0 : active raid1 sdd1[0]
      1000 blocks super 1.2 [2/1] [U_]
HARM_SEC=folders
HARM_FOLDER=/mnt/backups
1700000000 2048 /mnt/backups/a.tar
"""


@test
def _():
    """machine check: disks, SMART, pools, RAID, updates, reboot, backups, labels and drive health"""
    from harm import machine, upkeep
    bk = machine.clean_backups([{"kind": "folder", "path": "/mnt/backups/", "hours": 24}, {"kind": "zfs", "path": "tank", "hours": 48}])
    assert bk[0]["path"] == "/mnt/backups"
    for bad in ({"kind": "folder", "path": "relative"}, {"kind": "zfs", "path": "tank; rm -rf /"}, {"kind": "folder", "path": "/x", "hours": 5}):
        try:
            machine.clean_backups([bad])
            raise AssertionError(f"accepted {bad}")
        except machine.MachineError:
            pass
    assert "'/mnt/my backups'" in machine.check_script([{"kind": "folder", "path": "/mnt/my backups", "hours": 24}])
    assert machine.check_script([], True).startswith("HARM_SU=1\n") and "HARM_SU" not in machine.check_script([]).split("\n")[0]
    snap = machine.parse(SAMPLE, bk)
    assert [v["mount"] for v in snap["volumes"]] == ["/", "/mnt/big array"], snap["volumes"]  # the bind mount once
    assert snap["updates"]["count"] == 2 and snap["updates"]["security"] == 1 and snap["updates"]["packages"][0]["name"] == "openssl"
    assert snap["reboot"]["needed"] and snap["disks"][0]["model"] == "Samsung SSD 870"
    assert snap["disks"][1]["virtual"] and snap["disks"][1]["smart"]["note"] == "virtual drive"
    assert snap["disks"][0]["smart"]["hours"] == 21034 and snap["disks"][2]["smart"]["health"] == "failing"
    assert snap["md"][0]["degraded"] and snap["pools"][0]["health"] == "DEGRADED"
    assert machine.drive_health(snap["disks"][0]) == "SMART OK, 21k hours"
    texts = " | ".join(p["text"] for p in machine.problems(snap))
    for want in ("/ is 96% full", "failing (SMART)", "ZFS pool tank is DEGRADED", "md0 is degraded", "1 security update",
                 "Needs a restart", "Backup /mnt/backups: the newest is", "Backup tank: the newest is"):
        assert want in texts, (want, texts)
    labels = {"vol:/": {"ignore": True}, "disk:WD-1": {"name": "Bay 3"}}
    texts = " | ".join(p["text"] for p in machine.problems(snap, labels))
    assert "/ is 96%" not in texts and "Bay 3: the drive reports" in texts, texts

    # Stored through upkeep: SMART goes into the matching part's Health, and an alert goes out once.
    did = sql("INSERT INTO devices (name, alerts) VALUES ('nas3', 1)")
    part = sql("INSERT INTO components (category, serial, device_id, status, quantity) VALUES ('Drive', 's1', ?, 'Installed', 1)", did)
    conn = db.connect()
    try:
        db.set_meta(conn, "alerts", '{"enabled": true}')
        upkeep.save(conn, f"machine_backups:{did}", bk)
        upkeep.store(conn, did, SAMPLE)
        assert conn.execute("SELECT health FROM components WHERE id = ?", (part,)).fetchone()[0] == "SMART OK, 21k hours"
        ev = upkeep.track(conn, did)
        assert ev and all(e["state"] == "down" for e in ev) and any("DEGRADED" in e["title"] for e in ev), ev
        assert upkeep.track(conn, did) == [], "alerted twice"
        upkeep.save(conn, f"machine:{did}", {**upkeep.load(conn, f"machine:{did}"), "pools": []})
        assert [e["state"] for e in upkeep.track(conn, did)] == ["up"]
        # Containers: one that was running and stopped, with its log in the alert.
        upkeep.save(conn, f"docker:{did}", {"containers": [{"name": "web", "state": "exited", "restarts": 0}], "was_running": {"web": 0}})
        ev = upkeep.track(conn, did, {"web": "panic: out of memory"})
        assert len(ev) == 1 and "web stopped" in ev[0]["title"] and "out of memory" in ev[0]["message"], ev
        # The background login: sealed with its own key, readable back, gone when turned off.
        upkeep.bg_set(conn, did, "harm-ro", "pw-123", "read-only (harm-ro)", "limited")
        assert upkeep.bg_get(conn, did) == {"user": "harm-ro", "pw": "pw-123", "sudo": "limited"} and "pw-123" not in (db.get_meta(conn, "bg_logins") or "")
        upkeep.bg_forget(conn, did)
        assert upkeep.bg_get(conn, did) is None
    finally:
        conn.close()
    for sc in (machine.CHECK_SCRIPT, machine.UPGRADE_SCRIPT, machine.REBOOT_SCRIPT, upkeep.script(bk, True)):
        assert subprocess_ok(sc), sc[:80]


@test
def _():
    """pinned certificates: the first one is remembered, a different one is refused before the token goes out"""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    from harm import tlspin

    def server(cn):
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1)
                .not_valid_before(datetime.now(timezone.utc) - timedelta(days=1)).not_valid_after(datetime.now(timezone.utc) + timedelta(days=9))
                .sign(key, hashes.SHA256()))
        pem = Path(TMP) / f"{cn}.pem"
        pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM)
                        + key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(pem)
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(4)
        got = []

        def serve():
            for _ in range(2):
                c, _a = srv.accept()
                try:
                    with ctx.wrap_socket(c, server_side=True) as t:
                        got.append(t.recv(4096))
                        t.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 11\r\nConnection: close\r\n\r\n{"data": 1}')
                except (OSError, ssl.SSLError):
                    pass
        threading.Thread(target=serve, daemon=True).start()
        return f"https://127.0.0.1:{srv.getsockname()[1]}", got

    url, _ = server("pve-a")
    op, seen = tlspin.opener(False, None)
    op.open(urllib.request.Request(url + "/x"), timeout=5).read()
    pin = seen["fp"]
    assert len(pin) == 64
    url2, got = server("impostor")
    op2, _ = tlspin.opener(False, pin)
    try:
        op2.open(urllib.request.Request(url2 + "/x", headers={"Authorization": "PVEAPIToken=secret"}), timeout=5)
        raise AssertionError("a different certificate was accepted")
    except tlspin.PinMismatch:
        pass
    time.sleep(0.2)
    assert not any(b"secret" in g for g in got), "the token was sent to the impostor"


@test
def _():
    """terminal: typing reaches the program, output comes back in order, resizing works, closing ends it"""
    from harm import terminal
    if os.name == "nt":
        return
    t = terminal.Session("me", "test", ["sh"], {"PATH": os.environ["PATH"], "PS1": "$ "}, 100, 30)
    t.write("stty size; echo HARM_$((40+2))\n")
    out, seen, ended = "", 0, None
    for _ in range(50):
        chunks, ended = t.since(seen, 0.2)
        for seq, text in chunks:
            seen, out = seq, out + text
        if "HARM_42" in out.split("echo", 1)[-1]:
            break
    assert "30 100" in out and "HARM_42" in out, out
    t.resize(120, 40)
    t.write("stty size\n")
    for _ in range(50):
        chunks, ended = t.since(seen, 0.2)
        for seq, text in chunks:
            seen, out = seq, out + text
        if "40 120" in out:
            break
    assert "40 120" in out, out
    try:
        terminal.get(t.id, "someone-else")
        raise AssertionError("another sign-in reached the terminal")
    except terminal.TerminalError:
        pass
    t.end("bye")
    assert t.since(seen, 0.1)[1] == "bye" and t.proc.wait(5) is not None
    try:
        t.write("x")
        raise AssertionError("wrote to a closed terminal")
    except terminal.TerminalError:
        pass


@test
def _():
    """logins: Bitwarden exports in and out, and the password-change script takes only the marked line"""
    import json as _json
    import subprocess
    from harm import vaultio
    export = {"encrypted": False, "folders": [{"id": "f1", "name": "Servers"}], "items": [
        {"type": 1, "name": "pve1 root", "folderId": "f1", "notes": "rack A",
         "login": {"username": "root", "password": "p@ss:word", "totp": "JBSWY3DPEHPK3PXP", "uris": [{"uri": "https://10.20.0.10:8006"}, {"uri": "ssh://10.20.0.10"}]},
         "fields": [{"name": "pin", "value": "1234", "type": 0}, {"name": "hidden", "value": "x", "type": 1}]},
        {"type": 2, "name": "a secure note"},
        {"type": 1, "name": "NAS admin", "login": {"username": "admin", "password": "y", "uris": []}}]}
    items = vaultio.parse_bitwarden(export)
    assert [i["label"] for i in items] == ["pve1 root", "NAS admin"] and items[0]["folder"] == "Servers"
    assert "pin: 1234" in items[0]["notes"] and "hidden" not in items[0]["notes"] and "Also: ssh://10.20.0.10" in items[0]["notes"]
    vaultio.match_devices(items, [{"id": 4, "name": "pve1", "hostname": "pve1.home.lan", "ips": "10.20.0.10, 10.30.0.10"},
                                  {"id": 7, "name": "nas", "hostname": None, "ips": ""}])
    assert items[0]["device"] == {"id": 4, "name": "pve1"} and items[1]["device"] == {"id": 7, "name": "nas"}, items
    for bad in ({"encrypted": True, "items": []}, {"hello": 1}, []):
        try:
            vaultio.parse_bitwarden(bad)
            raise AssertionError(f"read {bad}")
        except vaultio.VaultIOError:
            pass
    back = vaultio.parse_bitwarden(_json.loads(_json.dumps(vaultio.to_bitwarden([{"label": "x", "username": "u", "password": "p", "url": "https://h",
                                                                                     "totp_secret": "T", "secret_notes": "n", "device_name": "d"}]))))
    assert back[0]["password"] == "p" and back[0]["totp"] == "T" and "HaRM device: d" in back[0]["notes"], back

    fake = Path(TMP) / "pwbin"
    fake.mkdir(exist_ok=True)
    got = Path(TMP) / "chpasswd.txt"
    (fake / "chpasswd").write_text(f"#!/bin/sh\ncat > '{got}'\n")
    (fake / "id").write_text('#!/bin/sh\n[ "$1" = "-u" ] && echo 0 && exit 0\n[ "$1" = "admin" ]\n')
    for f in ("chpasswd", "id"):
        (fake / f).chmod(0o755)
    script = vaultio.change_script("admin")
    env = {**os.environ, "PATH": f"{fake}:{os.environ['PATH']}"}
    new = "n3w pass%s\\x$(id)"
    for stdin in ("old-sudo-password\n" + vaultio.change_input(new), vaultio.change_input(new)):  # sudo read its line, or didn't
        got.unlink(missing_ok=True)
        out = subprocess.run(["sh", "-c", script], input=stdin, capture_output=True, text=True, env=env).stdout
        assert vaultio.change_result(out) is None and got.read_text() == f"admin:{new}\n", (out, got.read_text())
    assert "old-sudo-password" not in got.read_text()
    out = subprocess.run(["sh", "-c", vaultio.change_script("nobody")], input=vaultio.change_input(new), capture_output=True, text=True, env=env).stdout
    assert vaultio.change_result(out) == "There's no such user on that machine", out
    for bad in ("root; reboot", "-x", ""):
        try:
            vaultio.change_script(bad)
            raise AssertionError(f"accepted {bad!r}")
        except vaultio.VaultIOError:
            pass
    assert vaultio.strong_enough("short") and vaultio.strong_enough("long enough but: colon") and not vaultio.strong_enough("a-good-long-password")
    assert vaultio.previous_note("old", "keep\nPrevious password (until 2020-01-01): older").splitlines()[0] == "keep"



@test
def _():
    """SSH key: a key ssh can read, encrypted at rest, and authorized_keys edited once and put back"""
    import subprocess
    from harm import crypto, sshkey
    priv, pub = sshkey.generate("zoms-harm@test")
    assert pub.startswith("ssh-ed25519 ") and pub.endswith(" zoms-harm@test")
    with sshkey.KeyFile(priv) as path:
        assert (os.stat(path).st_mode & 0o777) == 0o600
        if shutil.which("ssh-keygen"):  # ssh reads it, and it matches the public key
            got = subprocess.run(["ssh-keygen", "-y", "-f", path], capture_output=True, text=True).stdout.split()
            assert got[:2] == pub.split()[:2], got
    assert not Path(path).exists()
    conn = db.connect()
    dek = crypto.new_dek()
    sshkey.save(conn, dek, priv, pub)
    assert sshkey.public(conn) == pub and sshkey.private(conn, dek) == priv and sshkey.private(conn, None) is None
    assert priv not in (db.get_meta(conn, "ssh_key") or "") and sshkey.private(conn, crypto.new_dek()) is None
    sshkey.mark(conn, 7, "root", "10.0.0.5", 22, True)
    assert sshkey.has(conn, 7, "root", "10.0.0.5", 22) and not sshkey.has(conn, 7, "root", "10.0.0.5", 2222)
    new = crypto.new_dek()
    sshkey.rewrap(conn, dek, new)  # same key, so it's still on the same machines
    assert sshkey.private(conn, new) == priv and sshkey.has(conn, 7, "root", "10.0.0.5", 22)
    sshkey.mark(conn, 7, "root", "10.0.0.5", 22, False)
    assert sshkey.places(conn) == {}
    sshkey.mark(conn, 7, "root", "10.0.0.5", 22, True)
    sshkey.save(conn, new, *sshkey.generate("zoms-harm@test"))  # a new key isn't on any machine yet
    assert sshkey.places(conn) == {}
    sshkey.remove(conn)
    conn.close()
    home = Path(TMP) / "keyhome"
    home.mkdir()
    (home / ".ssh").mkdir()
    (home / ".ssh" / "authorized_keys").write_text("ssh-rsa AAAA other@laptop\n")
    run = lambda sc: subprocess.run(["sh", "-c", sc], capture_output=True, text=True, env={**os.environ, "HOME": str(home)}).stdout
    for _ in range(2):  # twice: still only one line
        assert "HARM_RESULT=added" in run(sshkey.install_script(pub))
    assert (home / ".ssh" / "authorized_keys").read_text() == f"ssh-rsa AAAA other@laptop\n{pub}\n"
    assert "HARM_RESULT=removed" in run(sshkey.remove_script(pub))
    assert (home / ".ssh" / "authorized_keys").read_text() == "ssh-rsa AAAA other@laptop\n"
    for bad in ("ssh-ed25519 AAAA x\nssh-rsa evil", "ssh-rsa AAAA x"):
        try:
            sshkey.install_script(bad)
            raise AssertionError("accepted a bad key")
        except ValueError:
            pass



@test
def _():
    """screens: what Find screens reads, what it advises, and setup scripts the shell accepts"""
    import subprocess
    from harm import screens
    v = screens.parse("os=Linux\nlisten=5900 127.0.0.1\nlisten=5901 0.0.0.0\nlisten=5901 [::]\n"
                      "session=Type=x11 Class=user State=active Desktop=xfce\nxdisplay=0\npm=apt-get\nsystemd=yes\nharm=active")
    assert v["ports"] == [{"port": 5900, "local": True}, {"port": 5901, "local": False}] and v["can_setup"] and v["harm"] == "active", v
    assert screens.free_port(v) == 5902
    way = screens.parse("os=Linux\nsession=Type=wayland Class=user State=active Desktop=GNOME\nxdisplay=0\npm=apt-get\nsystemd=yes")
    assert not way["can_setup"] and way["kind"] == "wayland" and "gnome-remote-desktop" in way["advice"], way
    base = "os=Linux\nme=sam\npm=apt-get\nsystemd=yes\n"
    g = screens.parse(base + "session=Type=wayland Class=user State=active Desktop=GNOME Name=sam\ngrdctl=vnc")
    assert g["can_setup"] and g["how"] == "gnome", g
    g = screens.parse(base + "session=Type=wayland Class=user State=active Desktop=GNOME Name=sam\ngrdctl=novnc")
    assert not g["can_setup"] and ".rdp" in g["advice"], g
    sway = screens.parse(base + "session=Type=wayland Class=user State=active Desktop= Name=sam\ncomp=sway\nwsock=wayland-1\nwayvnc=wayvnc: 0.8.0")
    assert sway["can_setup"] and sway["how"] == "wayvnc" and sway["wayvnc"] == [0, 8] and sway["wsock"] == ["wayland-1"], sway
    other = screens.parse(base.replace("me=sam", "me=admin") + "session=Type=wayland Class=user State=active Desktop=sway Name=sam\nwsock=wayland-1")
    assert not other["can_setup"] and "login for sam" in other["advice"], other
    kde = screens.parse(base + "session=Type=wayland Class=user State=active Desktop=KDE Name=sam")
    assert not kde["can_setup"] and "krfb" in kde["advice"], kde
    assert screens.parse(base + "harmuser=active")["harm"] == "active"
    ws = screens.wayvnc_script(5901, "wayland-1")
    assert "address=127.0.0.1" in ws and "port=5901" in ws and "WAYLAND_DISPLAY=wayland-1" in ws and "rsa_private_key_file" in ws
    try:
        screens.wayvnc_script(5901, "wayland-1; rm -rf ~")
        raise AssertionError("a bad socket name got in")
    except ValueError:
        pass
    for sc in (ws, screens.WAYVNC_REMOVE, screens.GNOME_SETUP, screens.GNOME_REMOVE, screens.install_script("pacman", "wayvnc")):
        assert subprocess.run(["sh", "-n"], input=sc, text=True, capture_output=True).returncode == 0, sc[:80]
    vline = next(x for x in ws.splitlines() if x.startswith("set -- "))  # reads wayvnc's version
    got = subprocess.run(["sh", "-c", vline.replace("wayvnc -V", "echo 'wayvnc: 0.9.1'") + '; echo "$1 $2"'], capture_output=True, text=True).stdout
    assert got.split() == ["0", "9"], got
    assert screens.parse("os=Linux\npm=dnf\nsystemd=yes")["kind"] == "headless"
    assert screens.parse("os=Darwin")["kind"] == "mac"
    assert screens.parse("os=Linux\nxdisplay=0")["kind"] == "other"  # no systemd or package manager
    pw = screens.new_password()
    assert len(pw) == 8 and pw.isalnum()
    for pm in ("apt-get", "dnf", "zypper", "pacman", "apk"):
        sc = screens.setup_script(5901, 0, pm)
        assert "-localhost" in sc and "-rfbport 5901" in sc and "-display :0" in sc
        assert subprocess.run(["sh", "-n"], input=sc, text=True, capture_output=True).returncode == 0, pm
    for sc in (screens.REMOVE, screens.CHECK):
        assert subprocess.run(["sh", "-n"], input=sc, text=True, capture_output=True).returncode == 0


@test
def _():
    """files on Windows: paths both ways, PowerShell quoting, tar's command line, a short fixed ssh command"""
    from harm import files
    assert files.win_path("/") == "" and files.win_path("/C:") == "C:\\" and files.win_path("/C:/Users/a b/") == "C:\\Users\\a b"
    assert files.from_win("C:\\") == "/C:" and files.from_win("D:\\Data\\x") == "/D:/Data/x"
    assert files.psq("it's") == "'it''s'" and files.psq("a\u2019b") == "'a\u2019\u2019b'"
    assert files._win_args("C:\\", ["a b", "-x"]) == '-C "C:\\." ".\\a b" ".\\-x"'
    assert len(files.PS_COMMAND) < 1000 and files.PS_COMMAND.startswith("powershell ")
    import base64
    boot = base64.b64decode(files.PS_COMMAND.split()[-1]).decode("utf-16-le")
    assert "ReadLine" in boot and "scriptblock" in boot
    for script in (files._PS_HEAD, files._PS_LIST):  # every brace and bracket closes (the try opens in the head)
        whole = files._PS_HEAD + files._PS_LIST + files._PS_TAIL if script is files._PS_LIST else files._PS_HEAD + files._PS_TAIL
        for a, b in ("{}", "()", "[]"):
            assert whole.count(a) == whole.count(b), (a, whole.count(a), whole.count(b))



@test
def demo_machines():
    """the demo's pretend machines: a shell, files shared with it, and actions (nothing reaches the network)"""
    from harm import demosim
    demosim._machines.clear()
    demosim.resolve = lambda host: {"10.0.0.1": {"name": "pve1", "os": "Proxmox VE 9.0", "device_type": "Hypervisor Host"},
                                    "10.0.0.2": {"name": "pc", "os": "Windows 11", "device_type": "Workstation",
                                                 "containers": []}}.get(host)
    sh = demosim.Shell(demosim.machine("10.0.0.1", "root"))
    assert sh.run("hostname")[0] == "pve1\n" and "plex" in sh.run("qm list")[0]
    out, code = sh.run("cd /etc/pve/qemu-server && cat 100.conf | grep name")
    assert code == 0 and out == "name: plex\n", out
    assert sh.run("nosuchcommand")[1] == 127 and "help" in sh.run("nosuchcommand")[0]
    sh.run("echo hello > /root/x.txt")
    f = demosim.Files("o", "root@pve1", "10.0.0.1", "root")  # same machine: sees the terminal's file
    assert f.read_text("/root/x.txt") == "hello\n"
    iso = next(e for e in f.listdir("/var/lib/vz/template/iso")["entries"] if e["name"].startswith("ubuntu"))
    assert iso["size"] > 10**9  # big files only pretend to be big
    chunks = []
    f.download(f"/var/lib/vz/template/iso/{iso['name']}", chunks.append)
    assert b"made-up" in b"".join(chunks)
    r = demosim.run_action("10.0.0.1", 22, "root", None, "script", "export X=1\napt-get update\napt-get -y upgrade")
    assert r["ok"] and "upgraded" in r["output"], r
    w = demosim.Files("o", "alex@pc", "10.0.0.2", "alex")
    assert w.home == "/C:/Users/alex" and [e["name"] for e in w.listdir("/")["entries"]] == ["C:", "D:"]
    t = demosim.Terminal("o", "root@pve1", "10.0.0.1", "root")
    t.write("pwd\r")
    assert "/root" in "".join(x for _, x in t.since(0, 0)[0])
    t.write("exit\r")
    assert t.ended
    # HaRM's own scripts get the answer that means they worked, and the real parsers accept what comes back.
    from harm import collect, screens, sshkey
    assert demosim.run_action("10.0.0.1", 22, "root", None, "script", sshkey.install_script("ssh-ed25519 AAAA x"))["output"] == "HARM_RESULT=added"
    vm = {"10.0.0.3": {"name": "docker", "os": "Debian 13", "device_type": "Virtual Machine"}}
    demosim.resolve = lambda host: vm.get(host)
    v = screens.parse(demosim.run_action("10.0.0.3", 22, "alex", None, "script", screens.CHECK)["output"])
    assert v["can_setup"] and v["how"] == "x11vnc", v
    assert demosim.run_action("10.0.0.3", 22, "alex", None, "script", screens.setup_script(5900, 0, "apt-get"))["output"] == "HARM_RESULT=ok"
    assert screens.parse(demosim.run_action("10.0.0.3", 22, "alex", None, "script", screens.CHECK)["output"])["harm"] == "active"
    specs = collect.parse(demosim.collect_output({"name": "pve1", "manufacturer": "Dell", "model": "PowerEdge R730", "device_type": "Hypervisor Host"}))
    assert specs["device"]["model"] == "PowerEdge R730" and specs["memory"][0]["quantity"] == 8 and len(specs["disks"]) == 7
    import asyncio
    found = asyncio.run(demosim.scan("192.168.10.0/24"))["hosts"]
    assert found and all(h["ip"].startswith("192.168.10.") for h in found)
    from harm import ai
    assert ai.parse(demosim.ai_reply({}, None, "", [])["text"])["items"]


TEST_KEY = signing.new_key()  # (secret, public): stands in for ZomBeatz Media's release key


def _update_fixture(version, script, sums=None, sig=None, kind="appimage"):
    """A stand-in for GitHub's release files, signed with TEST_KEY unless `sig` says otherwise
    ("missing", or a signature of its own). Returns what was asked for."""
    import hashlib
    import io
    import urllib.error
    name = "source-commit.txt" if kind == "source" else updater.file_name(kind, version)
    body = script.encode()
    sums = sums or f"{hashlib.sha256(body).hexdigest()}  {name}\n"
    sig = sig or signing.sign(sums.encode(), TEST_KEY[0], signing.trusted_comment(version))
    asked = []

    class Reply(io.BytesIO):
        headers = {"Content-Length": str(len(body))}

    def fake_open(url):
        asked.append(url)
        if url.endswith(".minisig"):
            if sig == "missing":
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            return Reply(sig.encode())
        return Reply(sums.encode() if url.endswith("SHA256SUMS.txt") else body)
    return asked, fake_open


@test
def update_now():
    """Update now: checks the file, tries it, swaps the AppImage in one step, and keeps the old one if anything's wrong"""
    import stat
    folder = Path(TMP) / "apps"
    folder.mkdir()
    old = folder / "HaRM.AppImage"
    restarted, real = [], (updater._open, os.execve, updater.kind, sys.argv, os.getcwd(), signing.PUBLIC_KEYS)
    ran = lambda: restarted.append("closed")  # noqa: E731

    def run(version, script, sums=None, sig=None):
        old.write_text("#!/bin/sh\necho old\n")
        old.chmod(0o755)
        restarted.clear()
        updater._state = {"step": "idle"}
        asked, updater._open = _update_fixture(version, script, sums, sig)
        updater.start(version, ran)
        end = time.time() + 15
        while updater.state()["step"] not in ("failed", "restarting") and time.time() < end:
            time.sleep(0.02)
        if updater.state()["step"] == "restarting":
            while len(restarted) < 2 and time.time() < end:
                time.sleep(0.02)
        assert not [f for f in folder.iterdir() if f.name.startswith(".zoms-harm-")], "left a part file behind"
        return updater.state(), asked
    try:
        signing.PUBLIC_KEYS = (TEST_KEY[1],)
        os.environ["APPIMAGE"] = str(old)
        updater.kind = lambda: "appimage"
        os.execve = lambda path, args, env: restarted.append((str(path), args, env))
        sys.argv = ["uvicorn", "harm.main:app", "--port", "8077"]
        s, asked = run("9.9.9", "#!/bin/sh\necho 9.9.9\n")
        assert s["step"] == "restarting", s
        assert "9.9.9" in old.read_text() and old.stat().st_mode & stat.S_IXUSR
        assert restarted[0] == "closed" and restarted[1][1] == [str(old), "--server", "harm.main:app", "--port", "8077"], restarted
        assert "APPIMAGE" not in restarted[1][2]
        assert all(u.startswith("https://github.com/ZomBeatz/Zoms-HaRM/releases/download/v9.9.9/") for u in asked), asked
        assert (db.DB_PATH.parent / "backups" / "before-update.db").stat().st_mode & 0o077 == 0
        name = updater.file_name("appimage", "9.9.9")
        for script, sums, says in (("#!/bin/sh\necho 9.9.9\n", "0" * 64 + f"  {name}\n", "checksum"),
                                   ("#!/bin/sh\necho 9.9.9\n", "0" * 64 + "  other.exe\n", "no checksum"),
                                   ("#!/bin/sh\necho 1.0.0\n", None, "didn't start"),
                                   ("#!/bin/sh\nexit 1\n", None, "didn't start")):
            s, _ = run("9.9.9", script, sums)
            assert s["step"] == "failed" and says in s["error"], s
            assert "old" in old.read_text() and not restarted
        # The checksums must carry the release key's signature, for this version.
        good = "#!/bin/sh\necho 9.9.9\n"
        sums = f"{__import__('hashlib').sha256(good.encode()).hexdigest()}  {name}\n"
        other = signing.new_key()[0]
        for sig, says in (("missing", "isn't signed"),
                          (signing.sign(sums.encode(), other, signing.trusted_comment("9.9.9")), "doesn't check out"),
                          (signing.sign(b"something else\n", TEST_KEY[0], signing.trusted_comment("9.9.9")), "doesn't check out"),
                          (signing.sign(sums.encode(), TEST_KEY[0], signing.trusted_comment("9.9.8")), "another version")):
            s, _ = run("9.9.9", good, sums, sig)
            assert s["step"] == "failed" and says in s["error"], (says, s)
            assert "old" in old.read_text() and not restarted
    finally:
        updater._open, os.execve, updater.kind, sys.argv = real[:4]
        signing.PUBLIC_KEYS = real[5]
        os.chdir(real[4])
        os.environ.pop("APPIMAGE", None)
        updater._state = {"step": "idle"}


@test
def update_package():
    """A .deb on a desktop: checked download, the system's password prompt installs it, and HaRM restarts on it"""
    bin_ = Path(TMP) / "fake-bin"
    bin_.mkdir()
    log = Path(TMP) / "installed.txt"
    # Stand-ins: pkexec runs the tool (or acts as if the prompt was closed), apt-get notes what it got.
    (bin_ / "pkexec").write_text('#!/bin/sh\n[ -n "$FAKE_PKEXEC" ] && exit "$FAKE_PKEXEC"\nexec "$@"\n')
    (bin_ / "apt-get").write_text(f'#!/bin/sh\necho "$@" > {log}\n[ -n "$FAKE_APT" ] && {{ echo "E: $FAKE_APT" >&2; exit 100; }}\nexit 0\n')
    app = Path(TMP) / "opt-zoms-harm"
    for f in ("pkexec", "apt-get"):
        (bin_ / f).chmod(0o755)
    restarted = []
    real = (updater._open, os.execve, updater.kind, sys.argv, sys.executable, os.environ.get("PATH"), os.environ.get("DISPLAY"),
            os.getcwd(), signing.PUBLIC_KEYS)

    def run(installed="9.9.9", **env):
        app.write_text(f"#!/bin/sh\necho {installed}\n")  # the installed program, after the package tool ran
        app.chmod(0o755)
        restarted.clear()
        log.unlink(missing_ok=True)
        for k in ("FAKE_PKEXEC", "FAKE_APT"):
            os.environ.pop(k, None)
        os.environ.update(env)
        updater._state = {"step": "idle"}
        _, updater._open = _update_fixture("9.9.9", "the package", kind="deb")
        updater.start("9.9.9", lambda: restarted.append("closed"))
        end = time.time() + 15
        while updater.state()["step"] not in ("failed", "restarting") and time.time() < end:
            time.sleep(0.02)
        while updater.state()["step"] == "restarting" and len(restarted) < 2 and time.time() < end:
            time.sleep(0.02)
        return updater.state()
    try:
        signing.PUBLIC_KEYS = (TEST_KEY[1],)
        os.environ["PATH"] = f"{bin_}:{os.environ.get('PATH', '')}"
        os.environ["DISPLAY"] = ":0"
        updater.kind = lambda: "deb"
        sys.executable = str(app)
        sys.argv = ["uvicorn", "harm.main:app", "--port", "8077"]
        os.execve = lambda path, args, env: restarted.append((str(path), args))
        if os.geteuid() == 0:
            return  # the password prompt is only offered to a normal user
        s = run()
        assert s["step"] == "restarting", s
        got = log.read_text().split()
        assert got[:2] == ["install", "-y"] and got[2].startswith(str(updater.WORK)) and got[2].endswith("/zoms-harm_9.9.9_amd64.deb"), got
        assert restarted == ["closed", (str(app.resolve()), [str(app.resolve()), "--server", "harm.main:app", "--port", "8077"])], restarted
        assert not list(updater.WORK.rglob("*.deb")), "left the package behind"
        for env, says in (({"FAKE_PKEXEC": "126"}, "didn't get its password"), ({"FAKE_APT": "broken packages"}, "E: broken packages")):
            s = run(**env)
            assert s["step"] == "failed" and says in s["error"] and not restarted, s
        s = run(installed="9.9.8")  # the package tool said yes, but the old program is still there
        assert s["step"] == "failed" and "Press Restart" in s["error"] and not restarted, s
    finally:
        updater._open, os.execve, updater.kind, sys.argv, sys.executable = real[:5]
        for k, v in (("PATH", real[5]), ("DISPLAY", real[6])):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        os.environ.pop("FAKE_PKEXEC", None)
        os.environ.pop("FAKE_APT", None)
        os.chdir(real[7])
        signing.PUBLIC_KEYS = real[8]
        updater._state = {"step": "idle"}


@test
def update_source():
    """A git copy, from the control panel: moves to the exact code the release was built from, tried first, or stays as it was"""
    import subprocess
    up, copy_ = Path(TMP) / "upstream", Path(TMP) / "my harm"
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}

    def git(where, *args):
        return subprocess.run(["git", "-C", str(where), *args], check=True, capture_output=True, text=True, env=env).stdout.strip()

    def release(version, main_py="from . import __version__\n", needs="pip>=1\n"):
        (up / "harm" / "__init__.py").write_text(f'__version__ = "{version}"\n')
        (up / "harm" / "main.py").write_text(main_py)
        (up / "requirements.txt").write_text(needs)
        git(up, "add", "-A")
        git(up, "commit", "-qm", version)
        git(up, "tag", f"v{version}")
        return git(up, "rev-parse", "HEAD")

    def run(version, signed, sig=None):
        updater._state = {"step": "idle"}
        _, updater._open = _update_fixture(version, signed + "\n", sig=sig, kind="source")
        head = git(copy_, "rev-parse", "HEAD")
        updater._run("source", version)
        assert not list(updater.WORK.iterdir()), "left files behind"
        if updater.state()["step"] == "failed":
            assert git(copy_, "rev-parse", "HEAD") == head, "moved anyway"
        return updater.state()

    real = updater._open, updater.SOURCE, updater.REPO, signing.PUBLIC_KEYS
    try:
        (up / "harm").mkdir(parents=True)
        (up / "requirements-desktop.txt").write_text("")
        git(up, "init", "-q", "-b", "main")
        release("9.9.7", needs="")
        subprocess.run(["git", "clone", "-q", str(up), str(copy_)], check=True, capture_output=True, env=env)
        good = release("9.9.8")
        broken = release("9.9.9", main_py="raise SystemExit('no')\n")
        updater.SOURCE, updater.REPO, signing.PUBLIC_KEYS = copy_, str(up), (TEST_KEY[1],)
        for signed, sig, says in ((broken, None, "isn't what the release was built from"), (good, "missing", "isn't signed")):
            s = run("9.9.8", signed, sig)
            assert s["step"] == "failed" and says in s["error"], s
        s = run("9.9.9", broken)
        assert s["step"] == "failed" and "didn't start" in s["error"], s
        (copy_ / "harm" / "main.py").write_text("# mine\n")
        s = run("9.9.8", good)
        assert s["step"] == "failed" and "changed by hand" in s["error"] and (copy_ / "harm" / "main.py").read_text() == "# mine\n", s
        git(copy_, "checkout", "-q", "--", ".")
        (copy_ / "notes.txt").write_text("not part of HaRM")  # a file of the person's own doesn't stop it, and stays
        s = run("9.9.8", good)
        assert s["step"] == "installed" and git(copy_, "rev-parse", "HEAD") == good, s
        assert "9.9.8" in (copy_ / "harm" / "__init__.py").read_text() and (copy_ / "notes.txt").exists()
        git(copy_, "commit", "-q", "--allow-empty", "-m", "mine")
        fixed = release("9.9.10")
        s = run("9.9.10", fixed)
        assert s["step"] == "failed" and "commits of its own" in s["error"], s
    finally:
        updater._open, updater.SOURCE, updater.REPO, signing.PUBLIC_KEYS = real
        updater._state = {"step": "idle"}


@test
def update_from_panel():
    """The control panel's update program: asks GitHub only when told to, keeps HaRM's setting, and never goes back a version"""
    import json
    out, asked = Path(TMP) / "panel.json", []
    real = updater.newest, updater.kind, updater._report, updater._asks_password

    def run(*args):
        out.write_text("")
        code = updater.main([*args, "--out", str(out)])
        return code, [json.loads(x) for x in out.read_text().splitlines()]

    def newest(fresh=False):
        asked.append(1)
        return {"latest": "99.0.0", "url": "https://github.com/x", "notes": "**New.**"}

    def offline(fresh=False):
        raise OSError("offline")
    try:
        updater.newest, updater.kind = newest, lambda: "appimage"
        code, lines = run("notify", "off")
        assert code == 0 and lines == [{"step": "checked", "current": main.__version__, "ready": True, "enabled": False}] and not asked, lines
        assert run("auto")[1][-1].get("latest") is None and not asked, "asked GitHub without being told to"
        s = run("check")[1][-1]
        assert len(asked) == 1 and s["newer"] and s["how"]["can"] and s["enabled"] is False, s
        s = run("notify", "on")[1][-1]
        conn = db.connect()
        assert s["enabled"] and s["newer"] and monitor.settings(conn)["update_check"] and monitor.settings(conn)["update_asked"], s
        conn.close()
        assert run("auto")[1][-1]["latest"] == "99.0.0"
        updater.newest = offline
        s = run("check")[1][-1]
        assert s["error"] and "newer" not in s, s
        for v in (main.__version__, "0.0.1", "99.0.0; id", ""):
            code, lines = run("install", v)
            assert code == 1 and lines[-1]["step"] == "failed", (v, lines)
        assert run()[0] == 2 and updater.main(["install"]) == 2
        # A database that isn't there yet: no setting, and nothing is made.
        path, db.DB_PATH = db.DB_PATH, Path(TMP) / "none" / "harm.db"
        try:
            assert run("notify", "on")[1][-1]["ready"] is False and not db.DB_PATH.parent.exists()
        finally:
            db.DB_PATH = path
    finally:
        updater.newest, updater.kind, updater._report, updater._asks_password = real
        updater._state = {"step": "idle"}


@test
def release_signing():
    """Release signatures: minisign's format, the built-in key matches packaging/release-key.pub, and changes are caught"""
    pub = (Path(__file__).resolve().parent.parent / "packaging" / "release-key.pub").read_text().splitlines()
    assert pub[0].startswith("untrusted comment:") and signing.PUBLIC_KEYS and pub[1] == signing.PUBLIC_KEYS[0]
    signing._public(signing.PUBLIC_KEYS[0])  # a well-formed key
    secret, public = signing.new_key()
    assert signing.public_of(secret) == public and secret.startswith(signing.SECRET_PREFIX)
    data = b"0123  Zoms-HaRM_1.2.3_amd64.AppImage\n"
    sig = signing.sign(data, secret, signing.trusted_comment("1.2.3"))
    lines = sig.splitlines()
    assert len(lines) == 4 and lines[0].startswith("untrusted comment: ") and lines[2] == "trusted comment: Zom's HaRM 1.2.3, SHA256SUMS.txt"
    import base64
    raw = base64.b64decode(lines[1])
    assert raw[:2] == b"ED" and raw[2:10] == base64.b64decode(public)[2:10] and len(raw) == 74  # minisign, prehashed
    assert signing.verify(data, sig, (public,)) == signing.trusted_comment("1.2.3")
    for d, sg, keys in ((data + b"x", sig, (public,)),  # the file changed
                        (data, sig.replace("1.2.3", "1.2.4"), (public,)),  # the trusted comment changed
                        (data, sig, (signing.new_key()[1],)),  # another key
                        (data, sig, ()),
                        (data, "not a signature", (public,)),
                        (data, sig.replace(lines[1], base64.b64encode(b"Ed" + raw[2:]).decode()), (public,))):  # not prehashed
        try:
            signing.verify(d, sg, keys)
            raise AssertionError("passed")
        except signing.SignatureError:
            pass
    try:
        signing.sign(data, "RWQ" + secret[20:], "x")
        raise AssertionError("signed with a public key")
    except ValueError:
        pass


@test
def update_ways():
    """Each kind of install gets a button or its one command, and nothing odd gets into the command"""
    real = updater.kind, updater._asks_password, updater.SOURCE, updater.SERVICE
    try:
        updater._asks_password = lambda: False  # no desktop: a .deb or .rpm gets the command
        updater.SOURCE = Path(TMP) / "not-a-git-copy"
        for k, can, has in (("windows", True, None), ("appimage", True, None), ("docker", False, "docker compose pull"),
                            ("deb", False, "zoms-harm_1.2.3_amd64.deb"), ("rpm", False, "zoms-harm-1.2.3-1.x86_64.rpm"), ("source", False, None)):
            updater.kind = lambda k=k: k
            h = updater.how("1.2.3")
            assert h["can"] is can and (has in h["command"] if has else h["command"] is None), h
        # On a desktop the system's password prompt installs the package; the command stays for if it can't.
        updater._asks_password = lambda: True
        updater.kind = lambda: "deb"
        if updater._installer("deb", Path("x")):
            h = updater.how("1.2.3")
            assert h["can"] and h["asks_password"] and h["command"] and h["restart"] == "panel", h
        # A git copy (the Linux service): the commands to bring it to the release, then restart.
        git = Path(TMP) / "git copy"
        (git / ".git").mkdir(parents=True)
        (git / "requirements.txt").write_text("")
        updater.SOURCE, updater.kind = git, lambda: "source"
        updater.SERVICE = Path(TMP) / "no.service"
        h = updater.how("1.2.3")
        assert h["command"] == f"cd '{git}' && git fetch --tags && git merge --ff-only v1.2.3 && .venv/bin/pip install -r requirements.txt", h
        assert h["restart"] == "panel" and not h["can"]  # the page points to the control panel, which has the button
        assert h["in_panel"] == bool(shutil.which("git")) == updater.how("1.2.3", panel=True)["can"], h
        updater.SERVICE = Path(TMP) / "zoms-harm.service"
        updater.SERVICE.write_text("")
        h = updater.how("1.2.3")
        assert h["command"].endswith(" && sudo systemctl restart zoms-harm") and h["restart"] is None, h
        assert not h["in_panel"] and not updater.how("1.2.3", panel=True)["can"], h
        updater._asks_password = lambda: False
        updater.kind = lambda: "deb"
        assert updater.how("1.2.3; rm -rf ~")["command"] is None
        updater.kind = lambda: "windows"
        assert updater.how("1.2.3/../x")["can"] is False
        for k in ("docker", "source"):
            updater.kind = lambda k=k: k
            try:
                updater.start("9.9.9")
                raise AssertionError("started")
            except updater.UpdateError:
                pass
    finally:
        updater.kind, updater._asks_password, updater.SOURCE, updater.SERVICE = real


@test
def update_newer():
    """New versions: newer numbers count, the same or older don't, and a beta is offered its finished version"""
    real = main.__version__
    try:
        for have, latest, want in (("0.3.6", "0.3.7", True), ("0.3.6", "0.3.10", True), ("0.3.6", "0.3.6", False), ("0.4.0", "0.3.9", False),
                                   ("0.4.0-beta.1", "0.4.0", True), ("0.4.0-beta.1", "0.3.9", False), ("0.3.6", "", False)):
            main.__version__ = have
            assert main._is_newer(latest) is want, (have, latest)
    finally:
        main.__version__ = real


@test
def update_hosts():
    """An update is only fetched from GitHub over HTTPS, also after a redirect"""
    import io
    real = urllib.request.urlopen

    class R(io.BytesIO):
        def __init__(self, at):
            super().__init__(b"x")
            self.at = at

        def geturl(self):
            return self.at
    try:
        for at, ok in (("https://release-assets.githubusercontent.com/a", True), ("https://github.com/a", True), ("http://github.com/a", False),
                       ("https://github.com.evil.example/a", False), ("https://evilgithubusercontent.com/a", False)):
            urllib.request.urlopen = lambda *a, at=at, **k: R(at)
            try:
                updater._open("https://github.com/x")
                assert ok, at
            except updater.UpdateError:
                assert not ok, at
    finally:
        urllib.request.urlopen = real


failed = [r for r in results if r]
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{len(results) - len(failed)}/{len(results)} passed")
sys.exit(1 if failed else 0)
