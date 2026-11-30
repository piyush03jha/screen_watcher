"""Optional temporary KDE Plasma 6 active-window context; no title persistence."""
import json
import tempfile
import uuid
from pathlib import Path

import dbus
import dbus.service

IFACE = "org.daylens.WindowContext"
OBJECT = "/org/daylens/WindowContext"


class WindowContext(dbus.service.Object):
    def __init__(self, bus):
        self.bus = bus
        self.value = ("", "")
        self.label = "daylens_" + uuid.uuid4().hex
        self.owner = str(bus.get_name_owner("org.kde.KWin"))
        self.scripting = dbus.Interface(bus.get_object("org.kde.KWin", "/Scripting"),
                                        "org.kde.kwin.Scripting")
        self.loaded = False
        self.directory = tempfile.TemporaryDirectory(prefix="daylens-kwin-")
        super().__init__(bus, OBJECT)

    @dbus.service.method(IFACE, in_signature="ss", out_signature="", sender_keyword="sender")
    def Update(self, app, title, sender=None):
        if str(sender) == self.owner:
            self.value = (str(app)[:256], str(title)[:512])

    def start(self):
        destination = json.dumps(self.bus.get_unique_name())
        code = """
var active = null;
function publish() {
    var app = active ? String(active.resourceClass || active.desktopFileName || "") : "";
    var title = active ? String(active.caption || "") : "";
    callDBus(DEST, "/org/daylens/WindowContext", "org.daylens.WindowContext",
             "Update", app.slice(0, 256), title.slice(0, 512));
}
function activated(w) {
    if (active) {
        try { active.captionChanged.disconnect(publish); } catch (e) {}
    }
    active = w;
    if (active) active.captionChanged.connect(publish);
    publish();
}
workspace.windowActivated.connect(activated);
activated(workspace.activeWindow);
""".replace("DEST", destination)
        path = Path(self.directory.name) / "main.js"
        path.write_text(code, encoding="utf-8")
        number = int(self.scripting.loadScript(str(path), self.label, timeout=5))
        if number < 0:
            raise RuntimeError("KWin rejected the temporary context script.")
        self.loaded = True
        script = dbus.Interface(self.bus.get_object("org.kde.KWin", f"/Scripting/Script{number}"),
                                "org.kde.kwin.Script")
        script.run(timeout=5)

    def close(self):
        self.value = ("", "")
        if self.loaded:
            try:
                self.scripting.unloadScript(self.label, timeout=5)
            except dbus.DBusException:
                print("DayLens: temporary KWin script could not be unloaded; log out to remove it.", flush=True)
        self.remove_from_connection()
        self.directory.cleanup()
