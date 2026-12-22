"""The desktop control panel's updates (launcher/harm_launcher.py), drawn off-screen. The server, GitHub and
the update program are stand-ins, so nothing on this computer is started, stopped or installed.

    python3 tests/panel_test.py        (needs PySide6: requirements-desktop.txt)
"""
import json
import os
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="harm-panel-"))
os.environ.update(HARM_DATA=str(TMP), QT_QPA_PLATFORM="offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "launcher"))

import harm_launcher as L  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

app = QApplication([])
servers, asked, did, script = [], [], [], {}
HOW = {"can": True, "command": None, "asks_password": False, "restart": None}
NEW = {"step": "checked", "current": "1.0.0", "ready": True, "enabled": True, "latest": "1.1.0", "newer": True, "notes": "**New.**\n\n- One",
       "url": "https://github.com/ZomBeatz/Zoms-HaRM/releases/tag/v1.1.0", "how": HOW}
SAME = {**NEW, "latest": "1.0.0", "newer": False, "how": None}
OFF = {"step": "checked", "current": "1.0.0", "ready": True, "enabled": False}


class Helper:
    """Stands in for `python -m harm.updater`: gives the states in script[command], one for each look."""

    def __init__(self, *args):
        asked.append(args)
        self.states = list(script[args[0]])

    def read(self):
        return self.states.pop(0), not self.states


L.Helper = Helper
L.harm_ready = lambda: True
L.harm_servers = lambda: servers
L.port_open = lambda port: bool(servers)
L.server_version = lambda port, https: script.get("server", "1.0.0")
L.installed_version = lambda: L.VERSION
L.VERSION = "1.0.0"
L.lan_ips = lambda: []
L.cert_names = lambda: set()
L.AUTOSTART = TMP / "none.desktop"
L.Panel.start = lambda self: did.append("start")
L.Panel.stop = lambda self, wait=False: did.append("stop")
L.Panel.reload_self = lambda self: did.append("reload")
QMessageBox.exec = lambda self: did.append("asked") or 0
QMessageBox.information = lambda *a: did.append("told")
QMessageBox.clickedButton = lambda self: next(b for b in self.buttons() if b.text() == script["answer"])


def wait(until, secs=8):
    end = time.time() + secs
    while not until() and time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    assert until(), "waited too long"


def panel(background=False, auto=OFF, **conf):
    """A new panel, after its own first look for a newer version."""
    for x in (asked, did):
        x.clear()
    script.update(auto=[{}, auto], answer="Update now")
    L.CONF.write_text(json.dumps(conf))
    p = L.Panel(app, background)
    told = []
    p.told = told
    if p.tray:
        p.tray.showMessage = lambda title, *a: told.append(title)
    wait(lambda: ("auto",) in asked and p.helper is None)
    return p


def shown(p):
    return None if p.up_card.isHidden() else (p.up_title.text(), p.up_text.text())


def close(p):
    for t in (p.timer, p.clock, p.helper_timer, p.check_timer):
        t.stop()
    p.quitting = True
    p.close()


def checks():
    """Quiet until there's something to say; the button always answers, also offline"""
    p = panel()
    assert shown(p) is None and p.version.text() == "Version 1.0.0" and not p.c_news.isHidden() and not p.c_news.isChecked()
    script["check"] = [{}, {**SAME, "enabled": False}]
    p.b_check.click()
    assert p.version.text() == "Checking…" and not p.b_check.isEnabled()
    wait(lambda: p.helper is None)
    assert shown(p) is None and p.version.text() == "1.0.0, the newest" and p.b_check.isEnabled()
    script["check"] = [{**OFF, "error": "GitHub didn't answer"}]
    p.b_check.click()
    wait(lambda: p.helper is None)
    assert shown(p) == ("Couldn't check for updates", "GitHub didn't answer. Is this computer online?"), shown(p)
    script["check"] = [NEW]
    p.b_check.click()
    wait(lambda: p.helper is None)
    assert shown(p) == ("Zom's HaRM 1.1.0 is out", "You have 1.0.0.") and not p.b_update.isHidden() and not p.b_news.isHidden()
    script["notify"] = [OFF]
    p.c_news.click()
    wait(lambda: p.helper is None)
    assert asked[-1] == ("notify", "off") and shown(p)[0] == "Zom's HaRM 1.1.0 is out", asked
    close(p)


def by_itself():
    """A check nobody pressed says when there's a newer version (once in the tray), and nothing when offline"""
    p = panel(auto={**OFF, "enabled": True, "error": "GitHub didn't answer"})
    assert shown(p) is None and p.c_news.isChecked()
    close(p)
    p = panel(background=True, auto=NEW)
    assert did == ["start"] and shown(p)[0] == "Zom's HaRM 1.1.0 is out"
    assert not p.tray or p.told == ["Zom's HaRM 1.1.0 is out"], p.told
    p.checked(NEW)
    assert len(p.told) <= 1
    close(p)


def updates():
    """Update now: asks first, shows progress, then stops the old server and opens the new panel, which starts it"""
    servers[:] = [{"pid": 1, "host": "127.0.0.1", "port": 8077, "https": False, "started": time.time()}]
    p = panel(auto=NEW)
    script["answer"] = "Not now"
    p.b_update.click()
    assert did == ["asked"] and not p.updating
    script.update(answer="Update now", install=[{"step": "downloading", "pct": 40}, {"step": "checking"}, {"step": "installed"}])
    did.clear()
    p.b_update.click()
    assert p.updating and asked[-1] == ("install", "1.1.0") and shown(p)[0] == "Updating to 1.1.0"
    wait(lambda: "40%" in p.up_text.text())
    p.refresh()
    assert not p.b_stop.isEnabled() and not p.b_restart.isEnabled() and p.b_update.isHidden()
    p.quit_app()
    assert not p.quitting and did == ["asked", "told"], "quit in the middle of an update"
    wait(lambda: "reload" in did)
    assert did == ["asked", "told", "stop", "reload"], did
    note = json.loads(L.CONF.read_text())
    assert note["updating"] == {"from": "1.0.0", "to": "1.1.0", "running": True}
    close(p)
    # The panel that opens next, on the new version, with the server stopped.
    servers.clear()
    L.VERSION = "1.1.0"
    try:
        p = panel(background=True, auto={**SAME, "current": "1.1.0", "latest": "1.1.0"}, updating=note["updating"])
        assert did == ["start"] and p.isVisible() and shown(p) == ("Updated to 1.1.0", "You had 1.0.0."), (did, shown(p))
        assert not p.b_news.isHidden() and "updating" not in json.loads(L.CONF.read_text())
        close(p)
    finally:
        L.VERSION = "1.0.0"


def problems():
    """An update that doesn't work says why and changes nothing; one that was cut short says so; no button means the command"""
    p = panel(auto=NEW)
    script["install"] = [{"step": "downloading", "pct": None}, {"step": "failed", "error": "The download doesn't match its checksum"}]
    p.b_update.click()
    wait(lambda: not p.updating)
    assert shown(p) == ("Not updated", "The download doesn't match its checksum."), shown(p)
    assert p.b_update.text().strip() == "Try again" and did == ["asked"] and "updating" not in json.loads(L.CONF.read_text())
    script["install"] = [{}]  # the program stopped without a word
    p.b_update.click()
    wait(lambda: not p.updating)
    assert "stopped before it finished" in shown(p)[1] and "reload" not in did
    close(p)
    p = panel(updating={"from": "1.0.0", "to": "1.1.0", "running": False})
    assert shown(p) == ("Not updated", "The update to 1.1.0 didn't finish, so you still have 1.0.0.") and did == [], (shown(p), did)
    close(p)
    p = panel(auto={**NEW, "how": {**HOW, "can": False, "command": "sudo apt install ./x.deb", "restart": "panel"}})
    script["answer"] = "Copy"
    p.b_update.click()
    assert L.QGuiApplication.clipboard().text() == "sudo apt install ./x.deb" and not p.updating
    close(p)


def old_server():
    """A server that still runs an older version than the one installed: says to press Restart"""
    servers[:] = [{"pid": 7, "host": "127.0.0.1", "port": 8077, "https": False, "started": time.time()}]
    script["server"] = "0.9.0"
    p = panel()
    wait(lambda: shown(p) is not None)
    assert shown(p) == ("Zom's HaRM 1.0.0 is installed", "The server still runs 0.9.0. Press Restart to use 1.0.0."), shown(p)
    servers[:] = [{**servers[0], "pid": 8}]
    script["server"] = "1.0.0"
    wait(lambda: shown(p) is None)
    close(p)
    servers.clear()


failed = 0
for fn in (checks, by_itself, updates, problems, old_server):
    try:
        fn()
        print(f"  ✓ {fn.__doc__}")
    except Exception as e:  # noqa: BLE001
        failed += 1
        print(f"  ✗ {fn.__doc__}: {e}")
        traceback.print_exc()
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{5 - failed}/5 passed")
sys.exit(1 if failed else 0)
