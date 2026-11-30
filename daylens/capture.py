"""Consent-based GNOME Wayland capture via the ScreenCast portal."""
import os
import uuid

import dbus
from dbus.mainloop.glib import DBusGMainLoop
import gi
gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst

DEST = "org.freedesktop.portal.Desktop"
PATH = "/org/freedesktop/portal/desktop"
SCREENCAST = DEST.replace(".Desktop", ".ScreenCast")
REQUEST = "org.freedesktop.portal.Request"
SESSION = "org.freedesktop.portal.Session"


class Capture:
    def __init__(self, width=1280):
        self.width = width
        DBusGMainLoop(set_as_default=True)
        Gst.init(None)
        self.bus = dbus.SessionBus()
        self.portal = dbus.Interface(self.bus.get_object(DEST, PATH), SCREENCAST)
        self.session = None
        self.pipeline = None
        self.fd = None
        self.closed = False
        self.closed_match = None

    def request(self, method, *args, options=None):
        token = "daylens_" + uuid.uuid4().hex
        sender = self.bus.get_unique_name()[1:].replace(".", "_")
        path = PATH + "/request/" + sender + "/" + token
        opts = dict(options or {}, handle_token=token)
        loop = GLib.MainLoop()
        response = []

        def receive(code, results):
            response.append((int(code), results))
            loop.quit()

        def timeout():
            response.append((2, {}))
            loop.quit()
            return False

        match = self.bus.add_signal_receiver(
            receive, signal_name="Response", dbus_interface=REQUEST,
            bus_name=DEST, path=path)
        timer = None
        try:
            handle = method(*args, dbus.Dictionary(opts, signature="sv"), timeout=15)
            if str(handle) != path:
                raise RuntimeError("Unexpected portal request path.")
            timer = GLib.timeout_add_seconds(120, timeout)
            if not response:
                loop.run()
            code, result = response[0]
            if code:
                try:
                    dbus.Interface(self.bus.get_object(DEST, path), REQUEST).Close(timeout=2)
                except dbus.DBusException:
                    pass
                raise RuntimeError("Screen-sharing request cancelled, denied or timed out.")
            return result
        finally:
            if timer is not None and GLib.MainContext.default().find_source_by_id(timer):
                GLib.source_remove(timer)
            match.remove()

    def start(self):
        result = self.request(self.portal.CreateSession, options={
            "session_handle_token": "daylens_" + uuid.uuid4().hex})
        self.session = dbus.ObjectPath(result["session_handle"])
        self.closed_match = self.bus.add_signal_receiver(
            lambda *args: setattr(self, "closed", True),
            signal_name="Closed", dbus_interface=SESSION,
            bus_name=DEST, path=str(self.session))
        self.request(self.portal.SelectSources, self.session, options={
            "types": dbus.UInt32(1), "multiple": dbus.Boolean(False),
            "cursor_mode": dbus.UInt32(1)})
        result = self.request(self.portal.Start, self.session, "")
        streams = result.get("streams", [])
        if not streams:
            raise RuntimeError("No screen selected.")
        node = int(streams[0][0])
        fd = self.portal.OpenPipeWireRemote(
            self.session, dbus.Dictionary({}, signature="sv"), timeout=15)
        self.fd = fd.take()
        self.pipeline = Gst.parse_launch(
            f"pipewiresrc fd={self.fd} path={node} do-timestamp=true ! "
            "queue max-size-buffers=1 max-size-bytes=0 max-size-time=0 leaky=downstream ! "
            "videorate drop-only=true ! video/x-raw,framerate=1/1 ! "
            f"videoconvert ! videoscale ! video/x-raw,format=GRAY8,width={self.width},pixel-aspect-ratio=1/1 ! "
            "jpegenc quality=80 ! appsink name=frames max-buffers=1 drop=true sync=false")
        self.sink = self.pipeline.get_by_name("frames")
        if self.pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            raise RuntimeError("Unable to start PipeWire stream.")

    def pump(self):
        context = GLib.MainContext.default()
        while context.pending():
            context.iteration(False)
        if self.closed:
            raise RuntimeError("Screen-sharing session ended.")
        if self.pipeline:
            msg = self.pipeline.get_bus().pop_filtered(Gst.MessageType.ERROR | Gst.MessageType.EOS)
            if msg:
                raise RuntimeError("Screen stream stopped; restart and grant permission again.")

    def locked(self):
        # Fail closed when GNOME's lock state cannot be verified.
        try:
            saver = dbus.Interface(self.bus.get_object(
                "org.gnome.ScreenSaver", "/org/gnome/ScreenSaver"),
                "org.gnome.ScreenSaver")
            return bool(saver.GetActive(timeout=2))
        except dbus.DBusException:
            return True

    def idle_seconds(self):
        try:
            idle = dbus.Interface(self.bus.get_object(
                "org.gnome.Mutter.IdleMonitor", "/org/gnome/Mutter/IdleMonitor/Core"),
                "org.gnome.Mutter.IdleMonitor")
            return int(idle.GetIdletime(timeout=2)) / 1000
        except dbus.DBusException:
            return None

    def sample(self):
        self.pump()
        # Drain any cached frame so we do not reuse a pre-lock image.
        self.sink.emit("try-pull-sample", 0)
        sample = self.sink.emit("try-pull-sample", 2 * Gst.SECOND)
        self.pump()
        if sample is None:
            return None
        buf = sample.get_buffer()
        return buf.extract_dup(0, buf.get_size())

    def close(self):
        if self.pipeline is not None:
            self.pipeline.set_state(Gst.State.NULL)
            self.pipeline = None
        if self.session is not None:
            try:
                dbus.Interface(self.bus.get_object(DEST, self.session), SESSION).Close(timeout=2)
            except dbus.DBusException:
                pass
            self.session = None
        if self.closed_match:
            self.closed_match.remove()
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None
