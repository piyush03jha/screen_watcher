"""Consent-based KDE/GNOME Wayland capture via the ScreenCast portal."""
import os
import uuid
from threading import Event

from .geometry import frame_size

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
        self.is_kde = 'KDE' in os.environ.get('XDG_CURRENT_DESKTOP', '').upper()
        self.lock_warning = False
        self.frame_requested = Event()
        self.sink = None
        self.output_size = None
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
        self.output_size = frame_size(self.width, streams[0][1].get("size"))
        width, height = self.output_size
        print(f"Capture raster fixed at {width}x{height} (grayscale JPEG)", flush=True)
        fd = self.portal.OpenPipeWireRemote(
            self.session, dbus.Dictionary({}, signature="sv"), timeout=15)
        self.fd = fd.take()
        self.pipeline = Gst.parse_launch(
            f"pipewiresrc fd={self.fd} path={node} do-timestamp=true ! "
            "queue name=gate max-size-buffers=1 max-size-bytes=0 max-size-time=0 leaky=downstream ! "
            f"videoconvertscale n-threads=1 add-borders=true ! "
            f"video/x-raw,format=GRAY8,width={width},height={height},pixel-aspect-ratio=1/1 ! "
            "jpegenc quality=75 ! appsink name=frames max-buffers=1 drop=true sync=false async=false")
        # Only convert a frame when the sampling loop requests one. Do not force
        # the compositor to negotiate a fixed frame rate. No conversion while paused.
        gate = self.pipeline.get_by_name("gate").get_static_pad("src")
        gate.add_probe(Gst.PadProbeType.BUFFER, self.throttle)
        self.sink = self.pipeline.get_by_name("frames")
        if self.pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            self.pump()
            raise RuntimeError("Unable to start PipeWire stream.")

    def throttle(self, pad, info):
        if not self.frame_requested.is_set():
            return Gst.PadProbeReturn.DROP
        self.frame_requested.clear()
        return Gst.PadProbeReturn.OK

    def pump(self):
        context = GLib.MainContext.default()
        while context.pending():
            context.iteration(False)
        if self.closed:
            raise RuntimeError("Screen-sharing session ended.")
        if self.pipeline:
            msg = self.pipeline.get_bus().pop_filtered(Gst.MessageType.ERROR | Gst.MessageType.EOS)
            if msg:
                source = msg.src.get_name() if msg.src else "unknown"
                if msg.type == Gst.MessageType.ERROR:
                    error, debug = msg.parse_error()
                    raise RuntimeError(f"GStreamer error [{source}]: {error.message}\nDetails: {debug or 'none'}")
                raise RuntimeError(f"Screen stream ended (EOS from {source}); start a new authorized session.")

    def locked(self):
        # KDE and GNOME expose different screen-lock interfaces. Fail closed.
        service = "org.freedesktop.ScreenSaver" if self.is_kde else "org.gnome.ScreenSaver"
        paths = ("/ScreenSaver", "/org/freedesktop/ScreenSaver") if self.is_kde else ("/org/gnome/ScreenSaver",)
        for path in paths:
            try:
                active = self.bus.call_blocking(service, path, service, "GetActive", "", (), timeout=2)
                self.lock_warning = False
                return bool(active)
            except dbus.DBusException:
                continue
        if not self.lock_warning:
            print("DayLens: cannot verify screen lock state; analysis paused for privacy.", flush=True)
            self.lock_warning = True
        return True

    def idle_seconds(self):
        # KDE explicitly does not support ScreenSaver.GetSessionIdleTime on Wayland.
        # Unknown is preferable to making up inactivity statistics.
        if self.is_kde:
            return None
        try:
            idle = dbus.Interface(self.bus.get_object(
                "org.gnome.Mutter.IdleMonitor", "/org/gnome/Mutter/IdleMonitor/Core"),
                "org.gnome.Mutter.IdleMonitor")
            return int(idle.GetIdletime(timeout=2)) / 1000
        except dbus.DBusException:
            return None

    def sample(self, fresh=False):
        self.pump()
        # Drain any late output from an earlier request. Never retain a backlog.
        self.sink.emit("try-pull-sample", 0)
        self.frame_requested.set()
        try:
            sample = self.sink.emit("try-pull-sample", 2 * Gst.SECOND)
        finally:
            self.frame_requested.clear()
        self.pump()
        if sample is None:
            return None
        caps = sample.get_caps().get_structure(0)
        actual = (caps.get_value("width"), caps.get_value("height"))
        if actual != self.output_size:
            raise RuntimeError(f"Unexpected capture size {actual}; expected {self.output_size}.")
        buf = sample.get_buffer()
        if buf.get_size() > 4 * 1024 * 1024:
            raise RuntimeError("Unexpected oversized JPEG buffer; capture stopped.")
        return buf.extract_dup(0, buf.get_size())

    def close(self):
        self.frame_requested.clear()
        if self.pipeline is not None:
            self.pipeline.set_state(Gst.State.NULL)
            self.pipeline = None
            self.sink = None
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
